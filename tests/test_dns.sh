#!/usr/bin/env bash
# shellcheck disable=SC2016,SC2034  # le espressioni tra apici le valuta "verifica"
# Test del DNS di mediabox (lib/tailscale-dns.sh), con e senza AdGuard Home (eseguito da "make check").
# Non avvia nessun DNS vero: dnsmasq, Tailscale e la rete sono finti.
set -euo pipefail
RADICE="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

fallimenti=0
verifica() { if eval "$2"; then echo "  ✔ $1"; else echo "  ✘ $1"; fallimenti=$((fallimenti + 1)); fi; }

cartella="$(mktemp -d)"
trap 'kill $(jobs -p) 2>/dev/null || true; rm -rf "$cartella"' EXIT
export MEDIABOX_DIR="$cartella" ENV_FILE="$cartella/.env" LAVORO="$cartella/lavoro" AVVIATO="$cartella/avviato"
# shellcheck source=../lib/tailscale-dns.sh
source "$RADICE/lib/tailscale-dns.sh"
set +e  # come nel servizio vero

# il mondo finto
TS_FINTO="100.101.102.103"
CASA_FINTA="eth0 192.168.1.10"
RISPONDE=si
ip_tailscale() { [[ -n "$TS_FINTO" ]] && echo "$TS_FINTO"; }
rete_casa() { echo "$CASA_FINTA"; }
adguard_risponde() { [[ "$RISPONDE" == si ]]; }
dnsmasq_di_sistema() { return 1; }
notifica() { echo "$1" >> "$cartella/notifiche"; }
dnsmasq() { echo "avvio" >> "$cartella/avvii"; sleep 300; }
avvii() { wc -l < "$cartella/avvii" 2>/dev/null || echo 0; }
conf() { cat "$LAVORO/dnsmasq.conf"; }

printf 'WITH_ADGUARD=no\nNTFY_TOPIC=prova\n' > "$ENV_FILE"
un_giro
verifica "senza AdGuard: solo mediabox.local, solo su Tailscale (come prima)" \
  '[[ "$(conf)" == "$(printf "bind-dynamic\nlisten-address=100.101.102.103\nno-resolv\naddress=/mediabox.local/100.101.102.103")" ]]'
verifica "senza AdGuard: la rete di casa non si tocca" '! conf | grep -q eth0'

un_giro
verifica "niente cambia: dnsmasq non riparte" '[[ "$(avvii)" -eq 1 ]]'

printf 'WITH_ADGUARD=si\nNTFY_TOPIC=prova\n' > "$ENV_FILE"
un_giro
verifica "AdGuard acceso dalle impostazioni: si passa da solo al DNS completo" '[[ "$(avvii)" -eq 2 ]]'
verifica "ascolta su Tailscale e sulla rete di casa" 'conf | grep -qx "interface=tailscale0" && conf | grep -qx "interface=eth0"'
verifica "mai sul PC stesso (niente conflitti con systemd-resolved)" 'conf | grep -qx "except-interface=lo" && ! conf | grep -q "listen-address=127"'
verifica "il resto va ad AdGuard" 'conf | grep -qx "server=127.0.0.1#5335"'
verifica "a ognuno l'indirizzo della sua rete" 'conf | grep -qx localise-queries && grep -qx "192.168.1.10 mediabox.local" "$LAVORO/hosts" && grep -qx "100.101.102.103 mediabox.local" "$LAVORO/hosts"'
verifica "i nomi .local non escono di casa" 'conf | grep -qx "local=/local/"'

RISPONDE=no
un_giro
verifica "AdGuard fermo: subito un DNS normale (niente casa senza Internet)" 'conf | grep -qx "server=1.1.1.1" && ! conf | grep -q 5335'
verifica "AdGuard fermo da poco: nessun avviso" '[[ ! -s "$cartella/notifiche" ]]'
adguard_giu_dal=$(( $(date +%s) - 200 ))
un_giro
un_giro
verifica "AdGuard fermo da più di 3 minuti: un avviso solo" '[[ "$(grep -c "non risponde" "$cartella/notifiche")" -eq 1 ]]'
RISPONDE=si
un_giro
verifica "AdGuard torna: filtro di nuovo attivo e avviso" 'conf | grep -qx "server=127.0.0.1#5335" && grep -q "di nuovo" "$cartella/notifiche"'

prima="$(avvii)"
CASA_FINTA="eth0 192.168.1.20"
un_giro
verifica "cambia l'indirizzo di casa: dnsmasq riparte con quello nuovo" '[[ "$(avvii)" -gt "$prima" ]] && grep -qx "192.168.1.20 mediabox.local" "$LAVORO/hosts"'

TS_FINTO=""
un_giro
verifica "senza Tailscale con AdGuard: la casa ha comunque il DNS" 'conf | grep -qx "interface=eth0" && ! conf | grep -q tailscale0'

printf 'WITH_ADGUARD=si\nPIATTAFORMA=windows\n' > "$ENV_FILE"
verifica "su Windows AdGuard non si usa" '! adguard_scelto'
printf 'WITH_ADGUARD=no\n' > "$ENV_FILE"
TS_FINTO="100.101.102.103"
un_giro
verifica "AdGuard spento: si torna da solo a come prima" 'conf | grep -qx "address=/mediabox.local/100.101.102.103" && ! conf | grep -q eth0'

ferma
if ((fallimenti)); then echo "✘ $fallimenti test falliti"; exit 1; fi
echo "✔ Test del DNS (mediabox.local e AdGuard Home)"
