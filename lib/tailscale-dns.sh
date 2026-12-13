#!/usr/bin/env bash
# Il DNS di mediabox: fa funzionare "mediabox.local" anche fuori casa e, con AdGuard Home
# acceso, filtra la pubblicità per la casa e per i dispositivi su Tailscale.
#
# Fuori casa mediabox.local non si trova da solo (l'annuncio mDNS vale solo nella rete di casa):
# qui un piccolo DNS (dnsmasq) risponde a "mediabox.local" con l'indirizzo giusto.
#
# Senza AdGuard (WITH_ADGUARD=no, come sempre): risponde solo a mediabox.local, con l'indirizzo
# Tailscale del PC (100.x.x.x) e solo sull'interfaccia di Tailscale. Tailscale lo usa per i
# telefoni grazie allo "Split DNS" (una volta sola, su login.tailscale.com → DNS: vedi il README).
#
# Con AdGuard (WITH_ADGUARD=si): ascolta anche sulla rete di casa e risponde a tutto:
#   - mediabox.local → l'indirizzo di casa a chi chiede dalla rete di casa, quello Tailscale a chi
#     chiede da Tailscale (dnsmasq sceglie l'indirizzo della rete da cui arriva la domanda);
#   - il resto lo passa ad AdGuard (127.0.0.1:5335), che blocca pubblicità e tracker;
#   - se AdGuard non risponde (fermo, in aggiornamento, rotto), passa da solo a un DNS normale
#     (Cloudflare e Quad9): Internet e mediabox.local continuano a funzionare, senza filtro, e
#     arriva un avviso sul telefono. Quando AdGuard torna, torna anche il filtro.
# Non tocca mai il DNS del PC (systemd-resolved, 127.0.0.53): ascolta solo sugli indirizzi della
# rete di casa e di Tailscale, quindi non c'è conflitto sulla porta 53 e il PC risolve come prima.
#
# Avviato da systemd (mediabox-tailscale-dns.service), come amministratore (porta 53). Controlla
# ogni 30 secondi; se cambia un indirizzo o la scelta di AdGuard (dalle impostazioni) si adegua
# da solo. Se questo file viene aggiornato (aggiornamento di mediabox), riparte con quello nuovo.
# Se sul PC c'è già il servizio dnsmasq (chi l'ha configurato a mano), riscrive il suo file
# /etc/dnsmasq.d/mediabox.conf invece di avviarne un altro: due insieme si darebbero fastidio.
set -uo pipefail

NOME="${1:-mediabox.local}"
CONF_SISTEMA=/etc/dnsmasq.d/mediabox.conf
QUI="$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")"
MEDIABOX_DIR="${MEDIABOX_DIR:-$(dirname "$QUI")}"
ENV_FILE="${ENV_FILE:-$MEDIABOX_DIR/.env}"
ADGUARD_PORTA=5335
DNS_DI_RISERVA=(1.1.1.1 9.9.9.9)
# file di lavoro (la cartella /run si svuota a ogni accensione)
LAVORO="${LAVORO:-/run/mediabox-dns}"
AVVIATO="${AVVIATO:-/run/mediabox-dns.avviato}"

leggi_voce() {
  sed -n "s/^$1=//p" "$ENV_FILE" 2>/dev/null | tail -n1 | tr -d '\r"'"'"
}

adguard_scelto() {
  [[ "$(leggi_voce PIATTAFORMA)" != windows ]] || return 1
  case "$(leggi_voce WITH_ADGUARD | tr '[:upper:]' '[:lower:]')" in
    si|sì|yes|true|1|on) return 0 ;;
    *) return 1 ;;
  esac
}

ip_tailscale() {
  ip -4 -o addr show dev tailscale0 2>/dev/null | awk '{print $4}' | cut -d/ -f1 | grep '^100\.' | head -n1
}

# L'interfaccia e l'indirizzo della rete di casa (quelli usati per andare su Internet)
rete_casa() {
  ip -4 route get 1.1.1.1 2>/dev/null \
    | awk '{for (i = 1; i < NF; i++) { if ($i == "dev") d = $(i + 1); if ($i == "src") s = $(i + 1) }} END {if (d != "" && s != "") print d, s}'
}

# AdGuard risponde? (porta DNS aperta sul PC). Si può cambiare nelle prove.
adguard_risponde() {
  timeout 3 bash -c "exec 3<>/dev/tcp/127.0.0.1/$ADGUARD_PORTA" 2>/dev/null
}

dnsmasq_di_sistema() {
  systemctl is-enabled dnsmasq >/dev/null 2>&1
}

# Solo mediabox.local, solo su Tailscale (com'era prima di AdGuard)
conf_per() {
  printf 'bind-dynamic\nlisten-address=%s\nno-resolv\naddress=/%s/%s\n' "$1" "$NOME" "$1"
}

# Con AdGuard: $1 indirizzo Tailscale (può mancare), $2 interfaccia di casa, $3 indirizzo di casa,
# $4 "si" se AdGuard risponde, $5 file con gli indirizzi di mediabox.local
conf_adguard() {
  local ts="$1" iface="$2" casa="$3" con_adguard="$4" hosts="$5" s
  # gli indirizzi anche qui: se ne cambia uno, dnsmasq riparte e rilegge il file degli indirizzi
  printf '# mediabox.local: casa %s, tailscale %s\n' "${casa:--}" "${ts:--}"
  printf 'bind-dynamic\n'
  [[ -n "$ts" ]] && printf 'interface=tailscale0\n'
  [[ -n "$iface" ]] && printf 'interface=%s\n' "$iface"
  # mai sul PC stesso: lì c'è il DNS del sistema (127.0.0.53)
  printf 'except-interface=lo\nno-resolv\nno-hosts\nstrict-order\n'
  # a ognuno l'indirizzo di mediabox.local della rete da cui chiede
  printf 'localise-queries\naddn-hosts=%s\n' "$hosts"
  # i nomi .local non escono mai di casa (se no Internet risponde "non esiste")
  printf 'local=/local/\n'
  printf 'domain-needed\nbogus-priv\ncache-size=1000\n'
  if [[ "$con_adguard" == si ]]; then
    printf 'server=127.0.0.1#%s\n' "$ADGUARD_PORTA"
  else
    for s in "${DNS_DI_RISERVA[@]}"; do printf 'server=%s\n' "$s"; done
  fi
}

hosts_per() {
  local ts="$1" casa="$2"
  [[ -n "$casa" ]] && printf '%s %s\n' "$casa" "$NOME"
  [[ -n "$ts" ]] && printf '%s %s\n' "$ts" "$NOME"
  return 0
}

notifica() {
  local topic server
  topic="$(leggi_voce NTFY_TOPIC)"
  [[ -n "$topic" ]] || return 0
  server="$(leggi_voce NTFY_SERVER)"
  curl -fsS -m 20 -H "Title: mediabox" -d "$1" "${server:-https://ntfy.sh}/$topic" >/dev/null 2>&1 || true
}

# dnsmasq del sistema: scrive il file solo se cambia e lo fa ripartire
aggiorna_sistema() {
  local nuovo="$1"
  if [[ "$(cat "$CONF_SISTEMA" 2>/dev/null)" != "$nuovo" ]]; then
    mkdir -p "$(dirname "$CONF_SISTEMA")"
    printf '%s\n' "$nuovo" > "$CONF_SISTEMA"
    systemctl restart dnsmasq || true
  elif ! systemctl is-active dnsmasq >/dev/null 2>&1; then
    systemctl restart dnsmasq || true
  fi
}

pid=""
servito=""
adguard_giu_dal=""
avvisato=""
firma_file=""

ferma() {
  [[ -n "$pid" ]] && kill "$pid" 2>/dev/null
  pid=""
}

# Il file di questo script: se un aggiornamento lo cambia, si riparte con quello nuovo
firma_script() {
  stat -c '%i %Y' "$QUI/tailscale-dns.sh" 2>/dev/null
}

un_giro() {
  local ts conf casa iface con_adguard=no
  ts="$(ip_tailscale || true)"
  if adguard_scelto; then
    read -r iface casa < <(rete_casa || true) || true
    if adguard_risponde; then
      con_adguard=si
      if [[ -n "$avvisato" ]]; then
        notifica "AdGuard Home risponde di nuovo: il blocco della pubblicità è tornato attivo."
        avvisato=""
      fi
      adguard_giu_dal=""
    else
      # avviso solo se resta fermo più di 3 minuti (non per un riavvio o un aggiornamento)
      adguard_giu_dal="${adguard_giu_dal:-$(date +%s)}"
      if [[ -z "$avvisato" ]] && (( $(date +%s) - adguard_giu_dal > 180 )); then
        notifica "AdGuard Home non risponde: per ora uso un DNS normale (Internet e mediabox.local funzionano, ma senza filtro). Riparte da solo; se no, apri le impostazioni di mediabox."
        avvisato=si
      fi
    fi
    [[ -n "$ts" || -n "$casa" ]] || return 0
    mkdir -p "$LAVORO"
    hosts_per "$ts" "$casa" > "$LAVORO/hosts.nuovo" && mv -f "$LAVORO/hosts.nuovo" "$LAVORO/hosts"
    conf="$(conf_adguard "$ts" "$iface" "$casa" "$con_adguard" "$LAVORO/hosts")"
  else
    adguard_giu_dal=""
    avvisato=""
    # Tailscale non ancora collegato (o spento): si riprova al prossimo giro
    [[ -n "$ts" ]] || { ferma; servito=""; return 0; }
    conf="$(conf_per "$ts")"
  fi
  if dnsmasq_di_sistema; then
    ferma
    aggiorna_sistema "$conf"
    servito="$conf"
  elif [[ "$conf" != "$servito" || -z "$pid" ]] || ! kill -0 "$pid" 2>/dev/null; then
    ferma
    mkdir -p "$LAVORO"
    printf '%s\n' "$conf" > "$LAVORO/dnsmasq.conf"
    dnsmasq --keep-in-foreground --conf-file="$LAVORO/dnsmasq.conf" --no-hosts --pid-file= --user=nobody --group=nogroup &
    pid=$!
    servito="$conf"
  fi
}

principale() {
  trap 'ferma; exit 0' TERM INT
  # per "mediabox prepara-cartella": il servizio è partito con questa versione dello script
  touch "$AVVIATO" 2>/dev/null || true
  firma_file="$(firma_script)"
  while true; do
    un_giro
    sleep 30
    if [[ "$(firma_script)" != "$firma_file" ]]; then
      ferma
      exec "$QUI/tailscale-dns.sh" "$NOME"
    fi
  done
}

# Incluso dalle prove (tests/test_dns.sh): solo le funzioni, senza partire
if [[ "${BASH_SOURCE[0]}" == "$0" ]]; then
  principale
fi
