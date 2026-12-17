"""Casse Alexa in AirPlay (solo con WITH_AIRPLAY=si, solo Linux).

Il ponte (btreitz/alexa-via-airplay, fermo a un commit preciso) fa comparire gli Echo nel menu
AirPlay. Account Amazon, skill ed Echo si scelgono dalla sua pagina e restano nel volume
airplay_dati. Qui si aspetta solo che risponda e si manda la notifica con il primo passo.
"""

from __future__ import annotations

from pathlib import Path

from ..impostazioni import Impostazioni
from ..messaggi import info
from ..rete import attendi
from . import casa


def configura(imp: Impostazioni, esito, cartella_mediabox: Path | None = None) -> None:
    from ..impostazioni import CARTELLA_MEDIABOX

    v = imp.valori
    # usa la rete del PC, come Home Assistant: da qui si raggiunge dal "cancello" della rete interna
    attendi("Casse Alexa in AirPlay", f"http://{casa.gateway(v)}:{casa.porta(v, 'airplay')}/api/health", timeout=300)
    if casa.annuncia(v, cartella_mediabox or CARTELLA_MEDIABOX, "airplay"):
        info("Notifica mandata sul telefono con l'indirizzo e il primo passo")
    esito.nota(f"Casse Alexa in AirPlay: {casa.indirizzo(v, 'airplay')} (accesso ad Amazon, skill ed Echo).")
    if not imp.get("AIRPLAY_TUNNEL_TOKEN"):
        esito.da_fare("Casse Alexa in AirPlay: crea il tunnel Cloudflare e incolla il token nelle impostazioni di "
                      "mediabox (Casa). Senza un indirizzo pubblico gli Echo non possono leggere l'audio.")
