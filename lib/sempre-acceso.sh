#!/usr/bin/env bash
# mediabox è un server: schermo, dischi USB e Wi-Fi non vanno mai in risparmio energetico.
# Avviato a ogni accensione da mediabox-sempre-acceso.service, come amministratore.
set -uo pipefail

# Schermo: il terminale di Linux spegne il monitor dopo 10 minuti senza tasti premuti.
# L'impostazione vale per tutti i terminali; la si dà da quello principale (tty1).
if [[ -e /dev/tty1 ]] && command -v setterm >/dev/null 2>&1; then
  TERM=linux setterm --blank 0 --powerdown 0 --powersave off >/dev/tty1 </dev/tty1 2>/dev/null || true
fi

# Dischi USB: Linux può mettere in pausa le porte USB inattive, e il disco dei film sparisce
# per qualche secondo (Jellyfin e i download vanno in errore). Qui restano sempre accese,
# anche quelle collegate dopo (regola udev di mediabox).
if [[ -w /sys/module/usbcore/parameters/autosuspend ]]; then
  echo -1 > /sys/module/usbcore/parameters/autosuspend 2>/dev/null || true
fi
for controllo in /sys/bus/usb/devices/*/power/control; do
  [[ -w "$controllo" ]] && echo on > "$controllo" 2>/dev/null
done
exit 0
