"""Speedtest Tracker (velocità di Internet ogni ora, solo con WITH_SPEEDTEST=si).

L'utente (admin@mediabox.local, password di mediabox) lo crea Speedtest Tracker al primo avvio,
dalle variabili. La notifica quando la velocità scende sotto SPEEDTEST_SOGLIA_MBPS la manda
Speedtest Tracker stesso con ntfy: le due impostazioni stanno nel suo database (tabella
"settings") e qui le scriviamo noi, così non serve aprire la sua pagina.
"""

from __future__ import annotations

import json
import os
import sqlite3
from pathlib import Path

from ..impostazioni import Impostazioni
from ..messaggi import avviso, info, ok
from ..rete import attendi
from . import casa

INDIRIZZO = "http://speedtest:80"
DATABASE = Path("/volumi/speedtest_config/database.sqlite")


def impostazioni_avvisi(imp: Impostazioni) -> dict[tuple[str, str], object]:
    """(gruppo, nome) → valore, come le salva Speedtest Tracker."""
    soglia = casa.soglia_speedtest(imp.valori)
    topic = imp.get("NTFY_TOPIC")
    server = (imp.get("NTFY_SERVER") or "https://ntfy.sh").rstrip("/")
    attivo = bool(soglia and topic)
    return {
        ("threshold", "absolute_enabled"): bool(soglia),
        ("threshold", "absolute_download"): soglia or 0,
        ("notification", "ntfy_enabled"): attivo,
        ("notification", "ntfy_on_threshold_failure"): attivo,
        ("notification", "ntfy_webhooks"): [{"url": server, "topic": topic, "username": "", "password": ""}]
        if topic else [],
    }


def scrivi_avvisi(imp: Impostazioni, database: Path = DATABASE) -> bool:
    """Aggiorna solo le righe che esistono già (le crea Speedtest Tracker al primo avvio).
    Vero se ha cambiato qualcosa."""
    if not database.exists():
        return False
    proprietario = database.stat()
    cambiato = False
    con = sqlite3.connect(database, timeout=30)
    try:
        for (gruppo, nome), valore in impostazioni_avvisi(imp).items():
            nuovo = json.dumps(valore)
            riga = con.execute('SELECT payload FROM settings WHERE "group" = ? AND name = ?', (gruppo, nome)).fetchone()
            if riga is None or riga[0] == nuovo:
                continue
            con.execute('UPDATE settings SET payload = ? WHERE "group" = ? AND name = ?', (nuovo, gruppo, nome))
            cambiato = True
        con.commit()
    finally:
        con.close()
    # i file accanto al database (scritti da qui, come amministratore) tornano a Speedtest Tracker
    for f in database.parent.glob(database.name + "*"):
        try:
            os.chown(f, proprietario.st_uid, proprietario.st_gid)
        except OSError:
            pass
    return cambiato


def configura(imp: Impostazioni, esito, cartella_mediabox: Path | None = None) -> None:
    from ..impostazioni import CARTELLA_MEDIABOX

    attendi("Speedtest Tracker", f"{INDIRIZZO}/", timeout=300)
    try:
        if scrivi_avvisi(imp):
            ok("Speedtest Tracker: avviso sul telefono quando Internet va piano")
    except sqlite3.Error as exc:
        avviso(f"Speedtest Tracker: non riesco a impostare l'avviso ({exc}). Si può fare dalla sua pagina: "
               "Impostazioni → Soglie e Notifiche → ntfy.")
    v = imp.valori
    if casa.annuncia(v, cartella_mediabox or CARTELLA_MEDIABOX, "speedtest"):
        info("Notifica mandata sul telefono con l'indirizzo e il primo passo")
    esito.nota(f"Speedtest Tracker: {casa.indirizzo(v, 'speedtest')} (admin@mediabox.local, password di mediabox).")
