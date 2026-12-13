"""n8n (automazioni, solo con WITH_N8N=si).

Database SQLite nel volume n8n_dati (va nel backup). L'utente proprietario si crea dal
browser al primo accesso. Qui si aspetta che risponda e si manda la notifica.
"""

from __future__ import annotations

from pathlib import Path

from ..impostazioni import Impostazioni
from ..messaggi import info
from ..rete import attendi
from . import casa

INDIRIZZO = "http://n8n:5678"


def configura(imp: Impostazioni, esito, cartella_mediabox: Path | None = None) -> None:
    from ..impostazioni import CARTELLA_MEDIABOX

    attendi("n8n", f"{INDIRIZZO}/healthz", timeout=300, accetta=lambda r: r.status_code == 200)
    v = imp.valori
    if casa.annuncia(v, cartella_mediabox or CARTELLA_MEDIABOX, "n8n"):
        info("Notifica mandata sul telefono con l'indirizzo e il primo passo")
    esito.nota(f"n8n: {casa.indirizzo(v, 'n8n')} (al primo accesso crei l'utente proprietario).")
