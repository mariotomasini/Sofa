"""YouTube e SoundCloud, le ultime fonti della musica (con yt-dlp).

Si usano solo se un brano non c'è né su Soulseek né sui tuoi indexer: prima YouTube, poi
SoundCloud. Fra i risultati si sceglie quello che è davvero il brano: meglio i canali
"Artista - Topic" di YouTube Music (l'audio del disco, senza parlato) e i profili dell'artista,
con la durata del brano su Deezer, senza "live", "cover", "remix"… se il brano non lo dice. Si
scarica solo l'audio, così com'è (niente ricodifica: perderebbe qualità), e ffmpeg scrive
artista, titolo e album nel file, che Jellyfin e Navidrome ordinano da soli.

L'audio è sempre compresso: YouTube Opus o AAC (circa 130–160 kbps), SoundCloud MP3 a 128 kbps.
Su SoundCloud i brani ufficiali delle grandi etichette sono protetti (DRM) o solo anteprime di
30 secondi: si saltano. Serve soprattutto per artisti indipendenti, mixtape e brani che su
YouTube non ci sono, o quando YouTube blocca i download.
"""

from __future__ import annotations

import asyncio
import contextlib
import importlib.util
import json
import logging
import re
import shutil
import sys
from collections.abc import Callable
from pathlib import Path

from .archive import normalizza
from .rete import ErroreServizio

log = logging.getLogger("cerca.youtube")

RISULTATI = 10  # video guardati per ogni brano
TENTATIVI = 3  # video provati, uno dopo l'altro, se YouTube non ne manda uno
DURATA_MASSIMA = 15 * 60  # oltre è un mix, un concerto o un album intero
ATTESA_RICERCA = 60
ATTESA_DOWNLOAD = 15 * 60
# versioni diverse dal disco: si scartano, a meno che non siano nel titolo del brano stesso
RE_VERSIONI = re.compile(
    r"\b(live|dal vivo|cover|karaoke|remix|instrumental|strumentale|sped up|slowed|reverb|nightcore|8d|"
    r"reaction|tutorial|lezione|piano version|acoustic|acustic[ao]|unplugged|bass boosted|"
    r"mashup|parodia|parody|bootleg|rework|edit|flip)\b", re.I)
RE_DATA = re.compile(r"\b\d{1,2}[/.-]\d{1,2}[/.-]\d{2,4}\b")  # "30/06/22 - …": un concerto ripreso
RE_AUDIO = re.compile(r"\b(official audio|audio ufficiale|audio)\b", re.I)
RE_VIDEO = re.compile(r"\b(official (music )?video|video ufficiale|videoclip)\b", re.I)
RE_BLOCCO = re.compile(r"sign in to confirm|not a bot|confirm you.re not|http error 429|too many requests", re.I)
RE_NON_DISPONIBILE = re.compile(r"video unavailable|not available|private video|removed|copyright|"
                                r"age.restricted|members.only|premieres? in|drm protected|geo.?restrict", re.I)
ANTEPRIMA = 0.8  # un file più corto di così rispetto al brano è un'anteprima (SoundCloud: 30 secondi)


def _contiene(testo: str, parte: str) -> bool:
    return bool(parte) and f" {parte} " in f" {testo} "


def _scarto_durata(durata_video: float, durata: int) -> float | None:
    """Di quanti secondi il video è più lungo o più corto del brano (None se troppo)."""
    if not durata or not durata_video:
        return 0.0
    scarto = abs(durata_video - durata)
    return scarto if scarto <= max(15, durata * 0.12) else None


def candidati(video: list[dict], artista: str, titolo: str, durata: int = 0) -> list[dict]:
    """I video che sono quel brano, dal migliore. `durata`: i secondi del brano su Deezer (0 = non si sa)."""
    art, tit = normalizza(artista), normalizza(titolo)
    if not art or not tit:
        return []
    buoni = []
    for v in video:
        if not v.get("id"):
            continue
        nome = v.get("title") or ""
        nome_n = normalizza(nome)
        canale_n = normalizza(v.get("channel") or v.get("uploader") or "")
        secondi = float(v.get("duration") or 0)
        if not _contiene(nome_n, tit) or secondi > DURATA_MASSIMA or RE_DATA.search(nome):
            continue
        if not (_contiene(canale_n, art) or _contiene(nome_n, art)):
            continue
        if any(not _contiene(tit, normalizza(p)) for p in RE_VERSIONI.findall(nome)):
            continue
        scarto = _scarto_durata(secondi, durata)
        if scarto is None:
            continue
        topic = canale_n.endswith(" topic") and _contiene(canale_n, art)
        punti = (3 if topic else 2 if canale_n == art else 0) + (1 if _contiene(canale_n, art) else 0) \
            + (1 if RE_AUDIO.search(nome) else 0) - (0.5 if RE_VIDEO.search(nome) else 0) - scarto / 30
        buoni.append((punti, v))
    buoni.sort(key=lambda c: c[0], reverse=True)
    return [v for _, v in buoni]


def leggi_progresso(riga: str) -> tuple[int, int, int] | None:
    """La riga di avanzamento di yt-dlp ("mbx scaricati totale stima velocità") → byte e byte/s."""
    pezzi = riga.split()
    if len(pezzi) != 5 or pezzi[0] != "mbx":
        return None

    def numero(t: str) -> int:
        try:
            return int(float(t))
        except ValueError:  # "NA": yt-dlp non lo sa
            return 0

    scaricati, totale, stima, velocita = (numero(p) for p in pezzi[1:])
    return scaricati, totale or stima, velocita


def errore_fonte(nome: str, messaggio: str) -> ErroreServizio:
    if RE_BLOCCO.search(messaggio):
        return ErroreServizio(f"{nome} ha bloccato i download per un po' (chiede di dimostrare che non sei un robot).",
                              "Riprova più tardi: di solito passa da solo in qualche ora.")
    return ErroreServizio(f"{nome} non ha mandato il brano.",
                          "Riprova tra poco. Se succede sempre aggiorna mediabox (\"mediabox update\"): "
                          f"{nome} cambia spesso e serve la versione nuova di yt-dlp.")


async def durata_file(file: Path) -> float:
    """I secondi del file secondo ffprobe (0 se non si sa)."""
    ffprobe = shutil.which("ffprobe")
    if not ffprobe:
        return 0.0
    processo = await asyncio.create_subprocess_exec(
        ffprobe, "-v", "error", "-show_entries", "format=duration", "-of", "default=nw=1:nk=1", str(file),
        stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL)
    try:
        uscita, _ = await asyncio.wait_for(processo.communicate(), 30)
        return float(uscita.decode().strip() or 0)
    except (TimeoutError, ValueError):
        return 0.0
    finally:
        if processo.returncode is None:
            with contextlib.suppress(ProcessLookupError):
                processo.kill()


class FonteAudio:
    """Un sito da cui yt-dlp prende l'audio: si cerca, si sceglie, si scarica."""

    nome = ""  # come si mostra: "YouTube"
    chiave = ""  # la fonte nella pagina Download: "youtube"
    ricerca = ""  # il prefisso di ricerca di yt-dlp: "ytsearch"
    opzione = ""  # l'interruttore nella configurazione: "musica_youtube"

    def __init__(self, config) -> None:
        self.config = config

    @property
    def attivo(self) -> bool:
        return bool(getattr(self.config, self.opzione, False)) and importlib.util.find_spec("yt_dlp") is not None

    def indirizzo(self, video: dict) -> str:
        raise NotImplementedError

    async def _esegui(self, argomenti: list[str], attesa: int,
                      su_riga: Callable[[str], None] | None = None) -> tuple[int, list[str], str]:
        """Lancia yt-dlp. Se il compito viene annullato (o non finisce in tempo) il processo si ferma."""
        processo = await asyncio.create_subprocess_exec(
            sys.executable, "-m", "yt_dlp", "--ignore-config", "--no-warnings", "--no-color", "--no-playlist",
            *argomenti, stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
        righe: list[str] = []

        async def leggi_uscita() -> None:
            while riga := await processo.stdout.readline():
                testo = riga.decode("utf-8", "replace").strip()
                if su_riga is not None and testo.startswith("mbx "):
                    su_riga(testo)
                elif testo:
                    righe.append(testo)

        async def leggi_errori() -> str:
            coda = b""
            while blocco := await processo.stderr.read(65536):
                coda = (coda + blocco)[-4000:]
            return coda.decode("utf-8", "replace")

        try:
            _, errori = await asyncio.wait_for(asyncio.gather(leggi_uscita(), leggi_errori()), attesa)
            return await processo.wait(), righe, errori
        except TimeoutError as exc:
            raise ErroreServizio(f"{self.nome} non risponde.", "Riprova tra poco.") from exc
        finally:
            if processo.returncode is None:
                with contextlib.suppress(ProcessLookupError):
                    processo.kill()
                with contextlib.suppress(Exception):
                    await asyncio.wait_for(processo.wait(), 5)

    async def cerca(self, testo: str) -> list[dict]:
        """I primi risultati per quel testo: id, titolo, canale e durata (senza scaricare niente)."""
        codice, righe, errori = await self._esegui(
            ["--flat-playlist", "--dump-single-json", f"{self.ricerca}{RISULTATI}:{testo}"], ATTESA_RICERCA)
        if codice != 0 or not righe:
            log.info("%s, ricerca \"%s\": %s", self.nome, testo, errori[-300:])
            raise errore_fonte(self.nome, errori)
        try:
            dati = json.loads(righe[-1])
        except ValueError as exc:
            raise errore_fonte(self.nome, "") from exc
        return [e for e in dati.get("entries") or [] if isinstance(e, dict)]

    async def scarica(self, video: dict, cartella: Path,
                      avanzamento: Callable[[int, int, int], None] | None = None, durata: int = 0) -> Path:
        """Solo l'audio, senza ricodifica, in `cartella`. Il percorso del file.
        FileNotFoundError: questo risultato no (protetto, sparito, solo anteprima), si prova il prossimo."""
        cartella.mkdir(parents=True, exist_ok=True)

        def su_riga(riga: str) -> None:
            if avanzamento is not None and (dati := leggi_progresso(riga)):
                avanzamento(*dati)

        codice, righe, errori = await self._esegui(
            ["-f", "bestaudio[ext=m4a]/bestaudio/best", "-x", "--newline", "--no-part", "--no-mtime",
             "--progress-template",
             "download:mbx %(progress.downloaded_bytes)s %(progress.total_bytes)s "
             "%(progress.total_bytes_estimate)s %(progress.speed)s",
             "--print", "after_move:filepath", "-o", str(cartella / f"{self.chiave}-{video['id']}.%(ext)s"),
             self.indirizzo(video)],
            ATTESA_DOWNLOAD, su_riga)
        file = Path(righe[-1]) if righe else None
        if codice != 0 or file is None or not file.is_file():
            log.info("%s, download di %s: %s", self.nome, video["id"], errori[-300:])
            if RE_NON_DISPONIBILE.search(errori) and not RE_BLOCCO.search(errori):
                raise FileNotFoundError(video["id"])
            raise errore_fonte(self.nome, errori)
        if durata and 0 < (secondi := await durata_file(file)) < durata * ANTEPRIMA:
            log.info("%s, %s è un'anteprima (%.0f secondi su %s)", self.nome, video["id"], secondi, durata)
            file.unlink(missing_ok=True)
            raise FileNotFoundError(video["id"])
        return file


class YouTube(FonteAudio):
    nome, chiave, ricerca, opzione = "YouTube", "youtube", "ytsearch", "musica_youtube"

    def indirizzo(self, video: dict) -> str:
        return f"https://www.youtube.com/watch?v={video['id']}"


class SoundCloud(FonteAudio):
    nome, chiave, ricerca, opzione = "SoundCloud", "soundcloud", "scsearch", "musica_soundcloud"

    def indirizzo(self, video: dict) -> str:
        return video.get("url") or f"https://api.soundcloud.com/tracks/{video['id']}"


async def tagga(file: Path, destinazione: Path, etichette: dict[str, str]) -> Path:
    """Copia l'audio in `destinazione` (stessa estensione) con artista, titolo, album… scritti dentro.
    Senza ffmpeg, o se ffmpeg non ce la fa, il file si tiene com'è (Jellyfin lo trova lo stesso)."""
    finale = destinazione.with_name(destinazione.name + file.suffix)  # with_suffix taglierebbe "Mr. Brightside"
    ffmpeg = shutil.which("ffmpeg")
    if ffmpeg:
        metadati = [x for k, v in etichette.items() if v for x in ("-metadata", f"{k}={v}")]
        processo = await asyncio.create_subprocess_exec(
            ffmpeg, "-nostdin", "-y", "-loglevel", "error", "-i", str(file), "-map", "0:a:0", "-c", "copy",
            "-map_metadata", "-1", *metadati, str(finale),
            stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.PIPE)
        try:
            _, errori = await asyncio.wait_for(processo.communicate(), 120)
        except (TimeoutError, asyncio.CancelledError):
            with contextlib.suppress(ProcessLookupError):
                processo.kill()
            raise
        if processo.returncode == 0 and finale.is_file():
            file.unlink(missing_ok=True)
            return finale
        log.info("ffmpeg, etichette di %s: %s", file.name, errori.decode("utf-8", "replace")[-300:])
        finale.unlink(missing_ok=True)
    file.replace(finale)
    return finale
