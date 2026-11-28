"""Il pulsante "Riavvia" della pagina Controllo servizi.

Cerca non può riavviare gli altri programmi (non ha accesso a Docker, ed è giusto così). Lascia
invece una richiesta, il file riavvia-<servizio>, nella cartella "richieste" di mediabox. Il PC la
esegue entro un minuto (il controllo del disco su Linux, il controllo nascosto su Windows) e scrive
l'esito in riavvii.log: una riga "quando<TAB>servizio<TAB>ok|errore" per ogni riavvio.
"""

from __future__ import annotations

import os
import re
import time
from pathlib import Path

from .rete import ErroreServizio

RE_SERVIZIO = re.compile(r"[a-z0-9][a-z0-9-]{0,40}")
REGISTRO = "riavvii.log"
PREFISSO = "riavvia-"


def chiedi(cartella: Path, servizio: str) -> None:
    """Lascia la richiesta di riavvio per il PC."""
    if not RE_SERVIZIO.fullmatch(servizio):
        raise ErroreServizio("Questo servizio non si può riavviare da qui.")
    if not cartella.is_dir():
        raise ErroreServizio("Da qui non posso ancora riavviare i servizi.",
                             "Sul PC scrivi \"mediabox configura\" una volta: poi il pulsante funziona.")
    file = cartella / f"{PREFISSO}{servizio}"
    nuovo = cartella / f".{PREFISSO}{servizio}.nuovo"
    try:
        nuovo.write_text(f"{int(time.time())}\n", encoding="utf-8")
        os.replace(nuovo, file)  # il PC non legge mai un file a metà
    except OSError as exc:
        raise ErroreServizio("Non riesco a lasciare la richiesta di riavvio.",
                             "Sul PC scrivi \"mediabox configura\", poi riprova.") from exc


def in_attesa(cartella: Path) -> list[str]:
    """I servizi con una richiesta che il PC non ha ancora eseguito."""
    try:
        return sorted(p.name.removeprefix(PREFISSO) for p in cartella.glob(f"{PREFISSO}*") if p.is_file())
    except OSError:
        return []


def registro(cartella: Path, quanti: int = 10) -> list[dict]:
    """Gli ultimi riavvii fatti dal PC, dal più recente: [{quando, servizio, esito}]."""
    try:
        righe = (cartella / REGISTRO).read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    voci = []
    for riga in reversed(righe):
        pezzi = riga.split("\t")
        if len(pezzi) != 3 or not pezzi[0].isdigit() or not RE_SERVIZIO.fullmatch(pezzi[1]):
            continue
        voci.append({"quando": int(pezzi[0]), "servizio": pezzi[1], "esito": "ok" if pezzi[2] == "ok" else "errore"})
        if len(voci) >= quanti:
            break
    return voci
