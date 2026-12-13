"""evcc (ricarica dell'auto elettrica con il sole, solo con WITH_EVCC=si).

Si configura tutto dalla sua pagina (impianto, batteria, auto, wallbox): niente evcc.yaml da
scrivere. I dati stanno nel volume evcc_dati, che va nel backup. Qui si aspetta solo che
risponda e si manda la notifica con l'indirizzo e il primo passo.
"""

from __future__ import annotations

from pathlib import Path

from ..impostazioni import Impostazioni
from ..messaggi import info
from ..rete import attendi
from . import casa

INDIRIZZO = "http://evcc:7070"


def configura(imp: Impostazioni, esito, cartella_mediabox: Path | None = None) -> None:
    from ..impostazioni import CARTELLA_MEDIABOX

    attendi("evcc", f"{INDIRIZZO}/", timeout=300)
    v = imp.valori
    if casa.annuncia(v, cartella_mediabox or CARTELLA_MEDIABOX, "evcc"):
        info("Notifica mandata sul telefono con l'indirizzo e il primo passo")
    seriale = imp.get("EVCC_SERIALE") or imp.get("SERIALE_RILEVATA")
    dove = f" Adattatore RS485 collegato: in evcc è /dev/ttyUSB0 ({seriale})." if seriale else ""
    esito.nota(f"evcc: {casa.indirizzo(v, 'evcc')}: impianto, auto e wallbox si aggiungono dalla sua pagina.{dove}")
