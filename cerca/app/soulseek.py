"""Soulseek (con slskd): la musica direttamente dagli utenti della rete Soulseek.

Per la musica è la prima fonte: c'è anche il singolo brano (si scarica solo quel file, non un
album intero), ci sono album rari e versioni che sugli indexer mancano. Se il brano da solo non
si trova (spesso il file ha un nome strano), si cerca la cartella del suo album e si scarica
l'album intero: le cartelle degli album si trovano molto più facilmente dei singoli file. Ogni file arriva da una
sola persona: si sceglie chi ha un posto libero, la coda corta e la connessione veloce. Se non
manda niente si prova un altro utente, e alla fine gli indexer di Prowlarr (musica_download.py).

slskd salva i file in downloads/soulseek/mediabox-<id>/; a download finito Cerca li sposta nella
cartella della musica (Musica/Artista/Album/), che Jellyfin e Navidrome leggono da sole.
"""

from __future__ import annotations

import asyncio
import contextlib
import re
import uuid
from pathlib import PurePosixPath
from urllib.parse import quote

import httpx

from .archive import normalizza
from .rete import ErroreServizio, non_raggiungibile

ESTENSIONI_AUDIO = (".mp3", ".flac", ".m4a", ".aac", ".ogg", ".opus", ".wav", ".alac", ".wma")
ESTENSIONI_COPERTINA = (".jpg", ".jpeg", ".png")
MAX_COPERTINA = 10 * 1024**2
ATTESA_RICERCA = 20  # secondi in cui gli utenti rispondono a una ricerca
MAX_ATTESA_RICERCA = 45  # oltre, si prendono le risposte arrivate fino a lì
RICERCHE_INSIEME = 2  # la rete Soulseek non ama troppe ricerche dallo stesso utente
# versioni diverse dal brano voluto: si scartano, a meno che il titolo stesso non le chieda
RE_ALTRA_VERSIONE = re.compile(r"\b(live|remix|rmx|instrumental|strumentale|karaoke|acoustic|acustica|"
                               r"cover|edit|mix|demo|reprise|8d|sped up|slowed|nightcore)\b", re.I)
RE_DISCOGRAFIA = re.compile(r"\b(discograph\w*|discografia|collection|collezione|anthology|"
                            r"greatest hits|best of|the best|raccolta)\b", re.I)


# --- funzioni pure (testate) ---------------------------------------------------

def parti(percorso: str) -> list[str]:
    """Le cartelle e il nome di un file remoto: su Soulseek i percorsi sono di Windows (\\)."""
    return [p for p in re.split(r"[\\/]+", percorso or "") if p]


def nome_file(percorso: str) -> str:
    pezzi = parti(percorso)
    return pezzi[-1] if pezzi else ""


def cartella_remota(percorso: str) -> str:
    """La cartella che contiene il file, così come la scrive l'altro utente."""
    return percorso[: max(percorso.rfind("\\"), percorso.rfind("/"))] if re.search(r"[\\/]", percorso) else ""


def _estensione(percorso: str) -> str:
    return PurePosixPath(nome_file(percorso).lower()).suffix


def e_audio(f: dict) -> bool:
    return _estensione(f.get("filename", "")) in ESTENSIONI_AUDIO


def _contiene(testo: str, cosa: str) -> bool:
    return bool(cosa) and f" {cosa} " in f" {testo} "


def qualita(f: dict) -> int:
    """Più alto è meglio: MP3 di buona qualità (leggero e va ovunque), poi FLAC, poi il resto."""
    estensione = _estensione(f.get("filename", ""))
    bitrate = f.get("bitRate") or 0
    if estensione == ".mp3":
        return 3 if bitrate >= 256 or not bitrate else 1 if bitrate >= 160 else 0
    if estensione == ".flac":
        return 2
    return 1 if bitrate >= 192 else 0


def _altra_versione(nome: str, titolo: str) -> bool:
    """"Brano (Live)" o "Brano - Remix" quando si cerca il brano originale."""
    voluto = set(RE_ALTRA_VERSIONE.findall(titolo.lower()))
    return any(v.lower() not in voluto for v in RE_ALTRA_VERSIONE.findall(nome))


def _chiave_utente(r: dict) -> tuple:
    """Chi conviene: posto libero, poca coda, connessione veloce."""
    return (bool(r.get("hasFreeUploadSlot")), -min(int(r.get("queueLength") or 0), 50), int(r.get("uploadSpeed") or 0))


def scegli_brano(risposte: list[dict], artista: str, titolo: str,
                 esclusi: set[str] = frozenset()) -> tuple[str, dict] | None:
    """(utente, file) del brano: l'artista nel percorso, il titolo nel nome del file, la versione originale."""
    a, t = normalizza(artista), normalizza(titolo)
    if not a or not t:
        return None
    candidati = []
    for r in risposte:
        utente = r.get("username") or ""
        if not utente or utente in esclusi:
            continue
        for f in r.get("files") or []:
            percorso = f.get("filename", "")
            if not e_audio(f) or not f.get("size"):
                continue
            nome = PurePosixPath(nome_file(percorso)).stem
            if not _contiene(normalizza(" ".join(parti(percorso))), a) or not _contiene(normalizza(nome), t):
                continue
            if _altra_versione(nome, titolo):
                continue
            libero, coda, velocita = _chiave_utente(r)
            candidati.append(((qualita(f) > 0, libero, coda, qualita(f), velocita), utente, f))
    if not candidati:
        return None
    _, utente, f = max(candidati, key=lambda c: c[0])
    return utente, f


def _ha_il_brano(audio: list[dict], brano: str) -> bool:
    """Nella cartella c'è il file di quel brano, nella versione originale."""
    voluto = normalizza(brano)
    for f in audio:
        nome = PurePosixPath(nome_file(f.get("filename", ""))).stem
        if _contiene(normalizza(nome), voluto) and not _altra_versione(nome, brano):
            return True
    return False


def scegli_album(risposte: list[dict], artista: str, titolo: str, brani: int = 0,
                 esclusi: set[str] = frozenset(), con_brano: str = "") -> tuple[str, list[dict]] | None:
    """(utente, file) dell'album: una cartella sola con il titolo dell'album nel percorso, l'artista
    nel percorso o nei nomi dei file, e (se Deezer lo sa) circa il numero giusto di brani.
    Con i brani ci sono le copertine della stessa cartella, per Jellyfin e Navidrome.
    `con_brano`: si cerca un brano, e l'album va bene solo se dentro c'è proprio quello."""
    a, t = normalizza(artista), normalizza(titolo)
    if not a or not t:
        return None
    candidati = []
    for r in risposte:
        utente = r.get("username") or ""
        if not utente or utente in esclusi:
            continue
        cartelle: dict[str, list[dict]] = {}
        for f in r.get("files") or []:
            cartelle.setdefault(cartella_remota(f.get("filename", "")), []).append(f)
        for cartella, file in cartelle.items():
            audio = [f for f in file if e_audio(f) and f.get("size")]
            if not audio or RE_DISCOGRAFIA.search(cartella) and not RE_DISCOGRAFIA.search(titolo):
                continue
            percorso = normalizza(" ".join(parti(cartella)))
            if not _contiene(percorso, t):
                continue
            if not _contiene(percorso, a) and not all(_contiene(normalizza(nome_file(f["filename"])), a) for f in audio):
                continue
            if brani and not (brani * 0.8 <= len(audio) <= brani * 2 + 2):
                continue  # un album a metà, o una cartella con dentro tutt'altro
            if not brani and len(audio) > 40:
                continue
            if con_brano and not _ha_il_brano(audio, con_brano):
                continue
            voti = [qualita(f) for f in audio]
            formati = {_estensione(f["filename"]) for f in audio}
            copertine = [f for f in file if _estensione(f.get("filename", "")) in ESTENSIONI_COPERTINA
                         and 0 < (f.get("size") or 0) <= MAX_COPERTINA]
            libero, coda, velocita = _chiave_utente(r)
            chiave = (min(voti) > 0, libero, coda, len(formati) == 1, sum(voti) / len(voti), velocita)
            candidati.append((chiave, utente, audio + copertine))
    if not candidati:
        return None
    _, utente, file = max(candidati, key=lambda c: c[0])
    return utente, file


def stato_file(stato: str) -> str:
    """Lo stato di un file in slskd ("Queued, Remotely", "Completed, Succeeded"…): in_corso, finito o errore."""
    stato = stato or ""
    if "Completed" in stato:
        return "finito" if "Succeeded" in stato else "errore"
    return "in_corso"


def file_del_download(utenti: list[dict], utente: str, voluti: set[str]) -> list[dict]:
    """Dall'elenco dei trasferimenti di slskd, quelli di un download (utente e file)."""
    for u in utenti:
        if u.get("username") != utente:
            continue
        return [f for d in u.get("directories") or [] for f in d.get("files") or [] if f.get("filename") in voluti]
    return []


# --- client --------------------------------------------------------------------

class Soulseek:
    def __init__(self, config, client: httpx.AsyncClient) -> None:
        self.config = config
        self.client = client
        self.base = f"{config.soulseek_url}/api/v0"
        self._ricerche: asyncio.Semaphore | None = None
        self._ciclo: asyncio.AbstractEventLoop | None = None

    @property
    def attivo(self) -> bool:
        return bool(self.config.soulseek_url)

    def _turno(self) -> asyncio.Semaphore:
        ciclo = asyncio.get_running_loop()
        if self._ricerche is None or self._ciclo is not ciclo:
            self._ricerche, self._ciclo = asyncio.Semaphore(RICERCHE_INSIEME), ciclo
        return self._ricerche

    async def _richiesta(self, metodo: str, percorso: str, **kw) -> httpx.Response:
        try:
            return await self.client.request(metodo, f"{self.base}/{percorso}", **kw)
        except httpx.HTTPError as exc:
            raise non_raggiungibile("Soulseek (slskd)", "/soulseek") from exc

    async def cerca(self, testo: str, attesa: float = ATTESA_RICERCA) -> list[dict]:
        """Le risposte degli utenti a una ricerca: [{username, files, hasFreeUploadSlot, …}]."""
        async with self._turno():
            id_ricerca = str(uuid.uuid4())
            r = await self._richiesta("POST", "searches", json={
                "id": id_ricerca, "searchText": testo, "searchTimeout": int(attesa * 1000),
                "filterResponses": True, "minimumResponseFileCount": 1, "responseLimit": 300, "fileLimit": 20000})
            if r.status_code == 429:  # slskd ne accetta una alla volta: si riprova tra poco
                await asyncio.sleep(1)
                r = await self._richiesta("POST", "searches", json={"id": id_ricerca, "searchText": testo,
                                                                    "searchTimeout": int(attesa * 1000)})
            if r.status_code == 409:  # slskd acceso ma non collegato alla rete
                raise ErroreServizio("Soulseek non è collegato alla rete.",
                                     "Guarda la pagina Controllo servizi: dice cosa fare.")
            if not r.is_success:
                raise ErroreServizio("Soulseek non accetta la ricerca.",
                                     "Controlla che slskd sia collegato: aprilo da /soulseek.")
            try:
                trascorsi = 0.0
                while trascorsi < MAX_ATTESA_RICERCA:
                    await asyncio.sleep(2)
                    trascorsi += 2
                    stato = await self._richiesta("GET", f"searches/{id_ricerca}")
                    if stato.is_success and stato.json().get("isComplete"):
                        break
                risposte = await self._richiesta("GET", f"searches/{id_ricerca}/responses")
                return risposte.json() if risposte.is_success else []
            finally:
                with contextlib.suppress(ErroreServizio):
                    await self._richiesta("DELETE", f"searches/{id_ricerca}")

    async def scarica(self, utente: str, file: list[dict], cartella: str) -> None:
        """Mette in coda i file da un utente; slskd li salva in downloads/soulseek/<cartella>/."""
        r = await self._richiesta("POST", "transfers/downloads/batches", json={
            "username": utente, "files": [{"filename": f["filename"], "size": f["size"]} for f in file],
            "options": {"destination": cartella}})
        if r.status_code == 404:
            raise ErroreServizio(f"L'utente {utente} di Soulseek non è più collegato.", "")
        if r.status_code == 200 or not r.is_success:  # 200: nessun file accettato
            raise ErroreServizio(f"L'utente {utente} di Soulseek non accetta il download.", "")

    async def trasferimenti(self) -> list[dict]:
        """Tutti i download di slskd, per utente: [{username, directories: [{files: [...]}]}]."""
        r = await self._richiesta("GET", "transfers/downloads")
        if not r.is_success:
            raise ErroreServizio("Soulseek (slskd) non risponde.", "Controlla con \"mediabox status\".")
        return r.json()

    async def togli(self, utente: str, file: list[dict]) -> None:
        """Ferma (se serve) e toglie dall'elenco di slskd i trasferimenti di un download."""
        for f in file:
            if f.get("id"):
                with contextlib.suppress(ErroreServizio):
                    await self._richiesta("DELETE", f"transfers/downloads/{quote(utente, safe='')}/{f['id']}",
                                          params={"remove": "true"})
