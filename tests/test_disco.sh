#!/usr/bin/env bash
# shellcheck disable=SC2016  # le espressioni tra apici le valuta "verifica"
# Disco dei media scollegato e ricollegato: avviso, pausa, ripartenza, cartella che resta quella.
set -euo pipefail
RADICE="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
# shellcheck source=../lib/comune.sh
source "$RADICE/lib/comune.sh"
# shellcheck source=../lib/docker.sh
source "$RADICE/lib/docker.sh"

fallimenti=0
verifica() { if eval "$2"; then echo "  ✔ $1"; else echo "  ✘ $1"; fallimenti=$((fallimenti + 1)); fi; }

prova="$(mktemp -d)"
trap 'rm -rf "$prova"' EXIT
MEDIABOX_DIR="$prova/mediabox"
ENV_FILE="$MEDIABOX_DIR/.env"
usb="$prova/usb/mediabox"
mkdir -p "$MEDIABOX_DIR/generato" "$usb/media" "$usb/downloads"
touch "$MEDIABOX_DIR/generato/docker-compose.yml"
printf 'MEDIA_DIR=%s\n' "$usb" > "$ENV_FILE"

# finti: Docker, Compose e le notifiche scrivono solo cosa avrebbero fatto
registro="$prova/registro"
: > "$registro"
compose() { echo "compose $*" >> "$registro"; [[ "$1" != ps ]] || echo id-jellyfin; }
DOCKER=(finto_docker)
finto_docker() {
  case "$1" in
    inspect) echo "id-jellyfin|$usb|" ;;
    *) echo "docker $*" >> "$registro" ;;
  esac
}
notifica_ntfy() { echo "ntfy $1" >> "$registro"; }

controlla_disco
verifica "installazione di prima: la cartella viene riconosciuta e segnata" '[[ -f "$usb/.mediabox-disco" ]]'
verifica "con il disco collegato non succede niente" '! grep -q "ntfy\|stop" "$registro"'

mv "$prova/usb" "$prova/usb-staccato"   # il disco si scollega
controlla_disco
verifica "disco scollegato: avviso sul telefono" 'grep -q "ntfy Il disco di film e musica non è collegato" "$registro"'
verifica "disco scollegato: i programmi che lo usano vanno in pausa" 'grep -q "docker stop id-jellyfin" "$registro"'
verifica "disco scollegato: la pagina lo sa" '[[ -f "$MEDIABOX_DIR/.disco-scollegato" ]]'
verifica "la cartella scelta resta quella" '[[ "$(leggi_env MEDIA_DIR "$ENV_FILE")" == "$usb" ]]'
verifica "la cartella NON viene ricreata sul disco di sistema" '! ( assicura_cartella "$usb" ) 2>/dev/null && [[ ! -e "$usb" ]]'
verifica "i programmi non si riaccendono senza disco" '! ( richiedi_disco_media ) 2>/dev/null'
: > "$registro"
controlla_disco
verifica "un avviso solo, non uno al minuto" '! grep -q ntfy "$registro"'

mv "$prova/usb-staccato" "$prova/usb"   # ricollegato
controlla_disco
verifica "ricollegato: i programmi ripartono da soli" 'grep -q "compose up -d" "$registro"'
verifica "ricollegato: avviso sul telefono" 'grep -q "ntfy Il disco di film e musica è di nuovo collegato" "$registro"'
verifica "ricollegato: tolto l'avviso dalla pagina" '[[ ! -f "$MEDIABOX_DIR/.disco-scollegato" ]]'

nuova="$prova/altro/mediabox"
printf 'MEDIA_DIR=%s\n' "$nuova" > "$ENV_FILE"
verifica "una cartella appena scelta si può creare" '( assicura_cartella "$nuova" ) && [[ -d "$nuova" ]]'

# "Riavvia" nella pagina Controllo servizi: il controllo di ogni minuto esegue le richieste di Cerca
richieste="$MEDIABOX_DIR/richieste"
mkdir -p "$richieste"
compose() {
  echo "compose $*" >> "$registro"
  case "$1" in
    config) printf 'cerca\nradarr\nslskd\n' ;;
    restart) [[ "$2" != radarr ]] ;;  # radarr non riparte
  esac
}
: > "$registro"
touch "$richieste/riavvia-slskd" "$richieste/riavvia-radarr" "$richieste/riavvia-caddy" "$richieste/riavvia-..x"
rispondi_richieste_riavvio >/dev/null
verifica "riavvio chiesto dalla pagina: eseguito" 'grep -qx "compose restart slskd" "$registro"'
verifica "solo i servizi di mediabox" '! grep -q "restart caddy\|restart \.\." "$registro"'
verifica "le richieste non restano" '! compgen -G "$richieste/riavvia-*" >/dev/null'
verifica "l'esito finisce nel registro" 'grep -q "	slskd	ok$" "$richieste/riavvii.log" && grep -q "	radarr	errore$" "$richieste/riavvii.log"'
: > "$registro"
rispondi_richieste_riavvio >/dev/null
verifica "senza richieste non si tocca niente" '[[ ! -s "$registro" ]]'

ip() {
  case "$*" in
    "-4 route show default") echo 'default via 192.168.10.1 dev eno1 proto dhcp metric 100' ;;
    "-o link show dev eno1") echo '2: eno1: <UP> mtu 1500 link/ether 02:ab:cd:ef:12:34' ;;
    "-o -4 addr show dev eno1 scope global") echo '2: eno1 inet 192.168.10.28/24 scope global' ;;
    "-o -4 addr show dev tailscale0") echo '6: tailscale0    inet 100.78.40.2/32 scope global' ;;
    *) echo "ip inatteso" >> "$registro"; return 1 ;;
  esac
}
scrivi_rete_pc
printf '%s\n' eno1 192.168.10.28/24 02:ab:cd:ef:12:34 192.168.10.1 100.78.40.2 > "$prova/rete-attesa"
verifica "rete del PC e Tailscale in sola lettura" 'cmp -s "$prova/rete-attesa" "$richieste/rete-pc" && [[ ! -s "$registro" ]]'
unset -f ip

touch "$richieste/diagnosi-pc"
rispondi_richieste_riavvio
verifica "diagnosi del PC dal Pannello" '[[ -s "$richieste/diagnosi-pc.log" && ! -f "$richieste/diagnosi-pc" ]]'
verifica "la diagnosi legge lo stato senza riavviare" 'grep -q "compose ps" "$registro" && ! grep -q restart "$registro"'

# evcc: l'adattatore USB-RS485 collegato o staccato
configuratore_genera() { echo "genera" >> "$registro"; }
export SERIALI_DIR="$prova/seriali"
mkdir -p "$SERIALI_DIR"
: > "$registro"
controlla_seriale
verifica "evcc spento: l'adattatore non interessa" '[[ ! -s "$registro" ]]'
printf 'WITH_EVCC=si\n' >> "$ENV_FILE"
touch "$SERIALI_DIR/usb-FTDI_RS485-if00"
controlla_seriale
verifica "adattatore collegato: rigenera e ricrea solo evcc" \
  'grep -qx genera "$registro" && grep -qx "compose up -d evcc" "$registro" && [[ "$(leggi_env SERIALE_RILEVATA "$ENV_FILE")" == "$SERIALI_DIR/usb-FTDI_RS485-if00" ]]'
: > "$registro"
controlla_seriale
verifica "niente cambia: niente si rifà" '[[ ! -s "$registro" ]]'
rm "$SERIALI_DIR/usb-FTDI_RS485-if00"
controlla_seriale
verifica "adattatore staccato: evcc riparte senza" 'grep -qx "compose up -d evcc" "$registro" && [[ -z "$(leggi_env SERIALE_RILEVATA "$ENV_FILE")" ]]'
: > "$registro"
printf 'EVCC_SERIALE=/dev/ttyUSB3\n' >> "$ENV_FILE"
touch "$SERIALI_DIR/usb-altro"
controlla_seriale
verifica "scelto a mano nel .env: non si tocca" '[[ ! -s "$registro" ]]'

if ((fallimenti)); then echo "✘ $fallimenti test falliti"; exit 1; fi
echo "✔ Test del disco dei media e dei riavvii dalla pagina"
