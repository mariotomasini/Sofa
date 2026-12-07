#!/usr/bin/env bash
# shellcheck disable=SC2016,SC2329  # le espressioni tra apici le valuta "verifica"; i finti li chiama lib/docker.sh
# Cambio di PC: l'installer trova la configurazione sul disco dei media e la riprende.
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
mkdir -p "$MEDIABOX_DIR"

# due dischi montati: su uno la configurazione vecchia, sull'altro quella di ieri
vecchio="$prova/mnt/vecchio/mediabox/$CARTELLA_TRASLOCO"
nuovo="$prova/media/utente/USB/mediabox/$CARTELLA_TRASLOCO"
mkdir -p "$vecchio" "$nuovo" "$prova/media/utente/USB/mediabox/media/film/Un film (2020)/$CARTELLA_TRASLOCO"
touch "$vecchio/mediabox-backup-2024-05-01_0430.tar.gz" \
      "$nuovo/mediabox-backup-2026-12-06_0431.tar.gz" "$nuovo/mediabox-backup-2026-12-05_0433.tar.gz" \
      "$prova/media/utente/USB/mediabox/media/film/Un film (2020)/$CARTELLA_TRASLOCO/mediabox-backup-2099-01-01_0000.tar.gz"
_punti_montaggio() { printf '%s\n' "$prova/mnt/vecchio" "$prova/media/utente/USB"; }
_partizioni_non_montate() { :; }

verifica "trova la copia più recente sui dischi collegati" \
  '[[ "$(trova_trasloco)" == "$nuovo/mediabox-backup-2026-12-06_0431.tar.gz" ]]'
verifica "non cerca tra i film (nessuna sorpresa da cartelle con lo stesso nome)" \
  '! trova_trasloco | grep -q 2099'
verifica "la data del backup in chiaro" '[[ "$(data_backup "$nuovo/mediabox-backup-2026-12-06_0431.tar.gz")" == "06/12/2026 alle 04:31" ]]'

_punti_montaggio() { echo "$prova/vuoto"; }
verifica "senza dischi con la configurazione: installazione nuova" '[[ -z "$(trova_trasloco)" ]]'

# il PC nuovo: i volumi si rimettono una volta sola, dentro "applica"
registro="$prova/registro"
: > "$registro"
compose() { echo "compose $*" >> "$registro"; }
printf '/data/%s/mediabox-backup-2026-12-06_0431.tar.gz\n' "$CARTELLA_TRASLOCO" > "$MEDIABOX_DIR/$TRASLOCO_DA_RIPRISTINARE"
ripristina_volumi_trasloco >/dev/null
verifica "i programmi riprendono la configurazione dal disco" \
  'grep -q "ripristina --senza-env /data/$CARTELLA_TRASLOCO/mediabox-backup-2026-12-06_0431.tar.gz" "$registro"'
: > "$registro"
ripristina_volumi_trasloco >/dev/null
verifica "una volta sola" '[[ ! -s "$registro" ]]'

if ((fallimenti)); then echo "✘ $fallimenti test falliti"; exit 1; fi
echo "✔ Test del trasloco su un altro PC"
