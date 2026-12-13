"""Home Assistant (domotica ed energia, solo con WITH_HOMEASSISTANT=si, solo Linux).

Installazione "Container" con l'immagine ufficiale, sulla rete del PC (serve per trovare i
dispositivi e per HomeKit Bridge). L'account si crea dal browser al primo accesso.

Le integrazioni personalizzate arrivano già installate in custom_components, con versioni
fissate qui sotto (cambiano con gli aggiornamenti di mediabox):
- se una cartella l'ha messa mediabox e non l'ha toccata nessuno, si aggiorna alla versione nuova;
- se l'hai aggiornata tu con HACS (o messa a mano), resta com'è: mediabox non la sovrascrive.
Le impostazioni delle integrazioni (dispositivi, password, scelte) stanno in .storage, non qui:
aggiornare il codice non le tocca.
"""

from __future__ import annotations

import io
import shutil
import tempfile
import zipfile
from dataclasses import dataclass
from pathlib import Path

import httpx

from ..impostazioni import Impostazioni
from ..messaggi import avviso, info, ok
from ..rete import attendi
from . import casa

CONFIG = Path("/volumi/homeassistant_config")
SEGNO = ".mediabox-versione"  # dentro ogni cartella installata da mediabox


@dataclass(frozen=True)
class Integrazione:
    dominio: str
    nome: str
    repo: str
    versione: str
    archivio: str = ""  # file allegato alla release; vuoto = l'archivio del tag

    def indirizzo(self) -> str:
        if self.archivio:
            return f"https://github.com/{self.repo}/releases/download/{self.versione}/{self.archivio}"
        return f"https://github.com/{self.repo}/archive/refs/tags/{self.versione}.zip"


# Versioni stabili (dicembre 2026). Si aggiornano con mediabox.
INTEGRAZIONI = [
    Integrazione("hacs", "HACS", "hacs/integration", "2.0.5", "hacs.zip"),
    Integrazione("midea_ac_lan", "Midea AC LAN", "wuwentao/midea_ac_lan", "v2026.11.0"),
    Integrazione("meross_lan", "Meross LAN", "krahabb/meross_lan", "v6.0.4"),
    # ZCS Azzurro (Sofar): definizioni sofar_hybrid.yaml (monofase) e sofar_g3hyd.yaml (trifase)
    Integrazione("solarman", "Solarman", "davidrapan/ha-solarman", "v25.08.16"),
]


def estrai_cartella(contenuto: bytes, dominio: str) -> dict[str, bytes]:
    """Dall'archivio: i file dell'integrazione, con il percorso dentro la sua cartella.

    Va bene sia l'archivio di un tag (repo-1.0/custom_components/<dominio>/…) sia un allegato
    con i file direttamente in cima (hacs.zip)."""
    file: dict[str, bytes] = {}
    with zipfile.ZipFile(io.BytesIO(contenuto)) as z:
        nomi = [n for n in z.namelist() if not n.endswith("/")]
        segno = f"custom_components/{dominio}/"
        con_cartella = [n for n in nomi if segno in n]
        for nome in con_cartella or nomi:
            relativo = nome.split(segno, 1)[1] if con_cartella else nome
            parti = Path(relativo).parts
            if not relativo or Path(relativo).is_absolute() or ".." in parti:
                continue
            file[relativo] = z.read(nome)
    if "manifest.json" not in file:
        raise ValueError(f"nell'archivio non c'è l'integrazione {dominio}")
    return file


def da_installare(cartella: Path, integrazione: Integrazione) -> str:
    """"nuova", "aggiorna", "uguale" o "tua" (cambiata da HACS o a mano: non si tocca)."""
    if not cartella.exists():
        return "nuova"
    segno = cartella / SEGNO
    if not segno.exists():
        return "tua"
    return "uguale" if segno.read_text(encoding="utf-8").strip() == integrazione.versione else "aggiorna"


def installa(integrazione: Integrazione, radice: Path, contenuto: bytes) -> None:
    """Sostituisce la cartella tutta insieme: prima la nuova accanto, poi lo scambio."""
    file = estrai_cartella(contenuto, integrazione.dominio)
    radice.mkdir(parents=True, exist_ok=True)
    nuova = Path(tempfile.mkdtemp(prefix=f".{integrazione.dominio}-", dir=radice))
    try:
        for relativo, dati in file.items():
            (nuova / relativo).parent.mkdir(parents=True, exist_ok=True)
            (nuova / relativo).write_bytes(dati)
        (nuova / SEGNO).write_text(integrazione.versione + "\n", encoding="utf-8")
        nuova.chmod(0o755)
        destinazione = radice / integrazione.dominio
        vecchia = radice / f".{integrazione.dominio}-vecchia"
        if destinazione.exists():
            shutil.rmtree(vecchia, ignore_errors=True)
            destinazione.rename(vecchia)
        nuova.rename(destinazione)
        shutil.rmtree(vecchia, ignore_errors=True)
    except BaseException:
        shutil.rmtree(nuova, ignore_errors=True)
        raise


def prepara(config: Path = CONFIG, client: httpx.Client | None = None) -> list[str]:
    """Mette (o aggiorna) le integrazioni personalizzate. Restituisce quelle cambiate.

    Senza Internet non fa niente di male: riprova al prossimo "Salva e applica" o aggiornamento."""
    if not config.exists():
        return []
    radice = config / "custom_components"
    cambiate: list[str] = []
    proprio = client is None
    client = client or httpx.Client(timeout=120, follow_redirects=True)
    try:
        for integrazione in INTEGRAZIONI:
            stato = da_installare(radice / integrazione.dominio, integrazione)
            if stato == "tua":
                info(f"Home Assistant: {integrazione.nome} la gestisci tu (HACS): la lascio com'è")
                continue
            if stato == "uguale":
                continue
            try:
                r = client.get(integrazione.indirizzo())
                r.raise_for_status()
                installa(integrazione, radice, r.content)
            except (httpx.HTTPError, ValueError, zipfile.BadZipFile, OSError) as exc:
                avviso(f"Home Assistant: non riesco a installare {integrazione.nome} ({type(exc).__name__}): "
                       "riprovo al prossimo aggiornamento.")
                continue
            cambiate.append(integrazione.nome)
            ok(f"Home Assistant: {integrazione.nome} {integrazione.versione} "
               + ("installata" if stato == "nuova" else "aggiornata"))
    finally:
        if proprio:
            client.close()
    return cambiate


def configura(imp: Impostazioni, esito, cartella_mediabox: Path | None = None) -> None:
    from ..genera import gateway
    from ..impostazioni import CARTELLA_MEDIABOX

    cartella_mediabox = cartella_mediabox or CARTELLA_MEDIABOX
    # Home Assistant usa la rete del PC: dai contenitori si raggiunge dal "cancello" della rete interna
    attendi("Home Assistant", f"http://{gateway(imp.get('SUBNET', '172.28.64.0/24'))}:8123/manifest.json",
            timeout=900)
    v = imp.valori
    if casa.annuncia(v, cartella_mediabox, "homeassistant"):
        info("Notifica mandata sul telefono con l'indirizzo e il primo passo")
    esito.nota(f"Home Assistant: {casa.indirizzo_ip(v, 'homeassistant')} (l'account lo crei tu al primo accesso).")
    if not imp.get("HA_TOKEN"):
        esito.da_fare("Home Assistant: crea un token di accesso a lungo termine (profilo → Sicurezza) e incollalo "
                      "nelle impostazioni di mediabox, per vedere lo stato nel Pannello.")
