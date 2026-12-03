"""Scaricare la musica: un brano o un album, con un tocco.

Da Deezer arrivano artista, titolo e album. La prima fonte è Soulseek (se è acceso): si sceglie
l'utente migliore e si scarica solo il brano, o la cartella dell'album (soulseek.py). Se su
Soulseek non c'è, o nessuno lo manda, Prowlarr cerca nella categoria Audio dei tuoi indexer,
Cerca sceglie il torrent migliore e qBittorrent lo salva subito nella cartella della musica
(Musica/Artista/…), che Jellyfin legge da sola. Per un brano preso da un album intero si
scarica solo quel file. Se non c'è nemmeno lì, le ultime fonti sono YouTube e poi SoundCloud
(audio_web.py): un brano alla volta, solo l'audio, più compresso ma meglio di niente.

Non serve Lidarr: funziona con gli indexer che hai già.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import re
import shutil
import time
from pathlib import Path

from .archive import normalizza
from .audio_web import TENTATIVI, candidati, tagga
from .rete import ErroreServizio
from .soulseek import scegli_album, scegli_brano

log = logging.getLogger("cerca.musica")

CATEGORIA_AUDIO = 3000
CATEGORIA_QBIT = "musica"
ESTENSIONI_AUDIO = (".mp3", ".flac", ".m4a", ".aac", ".ogg", ".opus", ".wav", ".alac", ".wma")
RE_DISCOGRAFIA = re.compile(r"\b(discograph\w*|discografia|collection|collezione|anthology|complete works|"
                            r"greatest hits|best of|the best|raccolta)\b", re.I)
RE_MP3 = re.compile(r"\b(mp3|320\s?kbps|320k|320)\b", re.I)
MAX_BRANO = 3 * 1024**3
MAX_ALBUM = 6 * 1024**3
MAX_UTENTI_SOULSEEK = 3  # utenti di Soulseek provati per un download, poi si passa agli indexer
FONTE_IMPORTAZIONE = "importazione"


def _contiene(nome: str, testo: str) -> bool:
    return bool(testo) and f" {testo} " in f" {nome} "


def adatto(r: dict, artista: str, titoli: list[str]) -> bool:
    """Il torrent parla di quell'artista e di quel brano o album."""
    nome = normalizza(r.get("title", ""))
    return _contiene(nome, normalizza(artista)) and any(_contiene(nome, normalizza(t)) for t in titoli if t)


def scegli(risultati: list[dict], artista: str, titoli: list[str], massimo: int, min_fonti: int = 3) -> dict | None:
    """Il torrent da scaricare: giusto, con abbastanza fonti per finire, non una discografia intera,
    meglio MP3 (più leggero)."""
    candidati = [r for r in risultati
                 if r.get("protocol") == "torrent" and (r.get("seeders") or 0) > 0
                 and (r.get("size") or 0) <= massimo and adatto(r, artista, titoli)]
    if not candidati:
        return None

    def chiave(r: dict) -> tuple:
        nome = r.get("title", "")
        seed = r.get("seeders") or 0
        return (seed >= min_fonti, not RE_DISCOGRAFIA.search(nome), bool(RE_MP3.search(nome)), seed)

    return max(candidati, key=chiave)


def nome_cartella(testo: str) -> str:
    """Un nome di cartella valido anche su Windows."""
    pulito = re.sub(r'[<>:"/\\|?*\x00-\x1f]', " ", testo).strip(" .")
    return " ".join(pulito.split())[:80] or "Sconosciuto"


def parole_ricerca(*pezzi: str) -> str:
    """Il testo per Soulseek: solo lettere e numeri ("-parola" vorrebbe dire "senza parola")."""
    return " ".join(re.sub(r"[^\w\s]", " ", " ".join(p for p in pezzi if p)).split())


def file_da_saltare(file: list[dict], titolo: str) -> list[int]:
    """Gli indici dei brani da non scaricare: tutti gli audio tranne quello col titolo giusto.
    Se nessun file ha quel titolo si scarica tutto (meglio un album intero che niente)."""
    voluto = normalizza(titolo)
    audio = [f for f in file if f.get("name", "").lower().endswith(ESTENSIONI_AUDIO)]
    giusti = [f for f in audio if _contiene(normalizza(Path(f["name"]).stem), voluto)]
    if not giusti:
        return []
    tenuti = {f["index"] for f in giusti}
    return [f["index"] for f in audio if f["index"] not in tenuti]


class ScaricaMusica:
    def __init__(self, config, deezer, prowlarr, download, soulseek=None, fonti_web=()) -> None:
        self.config = config
        self.deezer = deezer
        self.prowlarr = prowlarr
        self.download = download
        self.soulseek = soulseek
        self.fonti_web = list(fonti_web)  # YouTube, poi SoundCloud (audio_web.py)

    @property
    def con_soulseek(self) -> bool:
        return self.soulseek is not None and self.soulseek.attivo

    @property
    def web_attive(self) -> list:
        return [f for f in self.fonti_web if f.attivo]

    def _fonti(self, ultima: str) -> str:
        """"su Soulseek, sui tuoi indexer, su YouTube e su SoundCloud" (con "né" al posto di "e" per dire
        che non c'è)."""
        fonti = ["su Soulseek"] * self.con_soulseek + ["sui tuoi indexer"] + [f"su {f.nome}" for f in self.web_attive]
        return fonti[0] if len(fonti) == 1 else f"{', '.join(fonti[:-1])} {ultima} {fonti[-1]}"

    async def _cerca_indexer(self, testi: list[str]) -> list[dict]:
        """Con YouTube o SoundCloud di riserva, Prowlarr spento o senza indexer non ferma la ricerca."""
        if not self.web_attive:
            return await self._cerca(testi)
        try:
            return await self._cerca(testi)
        except ErroreServizio as exc:
            log.info("Indexer non disponibili, provo YouTube e SoundCloud: %s", exc.cosa)
            return []

    async def _cerca(self, testi: list[str]) -> list[dict]:
        """Le ricerche partono insieme: una dopo l'altra, con indexer lenti, ci volevano minuti."""
        testi = list(dict.fromkeys(t.strip() for t in testi if t and t.strip()))
        risposte = await asyncio.gather(*(self.prowlarr._cerca_testo(t, categoria=CATEGORIA_AUDIO) for t in testi),
                                        return_exceptions=True)
        if risposte and all(isinstance(r, BaseException) for r in risposte):
            raise risposte[0]
        risultati: dict[str, dict] = {}
        for risposta in risposte:
            if isinstance(risposta, BaseException):
                continue
            for r in risposta:
                risultati.setdefault(f"{r.get('indexerId')}|{r.get('guid')}", r)
        return list(risultati.values())

    def _non_trovato(self, cosa: str) -> ErroreServizio:
        return ErroreServizio(
            f"Non trovo {cosa} {self._fonti('né')}.",
            "I brani molto nuovi o di artisti piccoli spesso non ci sono: prova l'album intero, "
            "riprova tra qualche giorno o aggiungi in Prowlarr un indexer che ha musica.")

    def _in_elenco(self, artista: str, titolo: str, copertina: str, origine: str, fonte: str = "prowlarr") -> int:
        """La voce compare subito nella pagina Download ("Cerco"), prima della ricerca,
        che con molti indexer dura anche un minuto o due."""
        return self.download.archivio.nuovo_download(
            tmdb_id=None, titolo=f"{artista} · {titolo}", anno="", poster=copertina, fonte=fonte,
            tipo="torrent", url=origine, categoria=CATEGORIA_QBIT, stato="ricerca")

    async def _avvia(self, id_download: int, scelto: dict, artista: str, titolo: str, copertina: str,
                     solo_brano: str = "") -> int:
        magnet, file_torrent = await self.prowlarr.scarica_torrent(scelto)
        cartella = str(Path(self.config.cartella_musica) / nome_cartella(artista))
        voce = self.download.archivio.download(id_download)
        if voce and voce.get("tipo") != "torrent":  # dopo un tentativo su Soulseek
            self.download.archivio.aggiorna_download(
                id_download, tipo="torrent", nome_file="", percorso="",
                fonte=FONTE_IMPORTAZIONE if voce.get("fonte") == FONTE_IMPORTAZIONE else "prowlarr")
        return await self.download.da_torrent(
            fonte="prowlarr", categoria=CATEGORIA_QBIT, film=None, titolo=f"{artista} · {titolo}",
            magnet=magnet, file_torrent=file_torrent, poster=copertina, cartella=cartella, solo_brano=solo_brano,
            id_download=id_download)

    async def _soulseek(self, testo: str, scegli, id_download: int, dove: str, provati: list[str],
                        nota: str = "") -> bool:
        """Prova su Soulseek: True se un utente ha il file e il download è partito."""
        if not self.con_soulseek or len(provati) >= MAX_UTENTI_SOULSEEK:
            return False
        try:
            risposte = await self.soulseek.cerca(testo)
        except ErroreServizio as exc:  # slskd spento o non collegato: si va sugli indexer
            log.info("Soulseek non disponibile: %s", exc.cosa)
            return False
        esclusi = set(provati)
        while (scelto := scegli(risposte, esclusi)) is not None:
            utente, file = scelto
            try:
                await self.download.da_soulseek(id_download, utente, file if isinstance(file, list) else [file],
                                                dove, provati, nota)
                return True
            except ErroreServizio as exc:  # quell'utente non è collegato: il prossimo
                log.info("Soulseek, %s", exc.cosa)
                esclusi.add(utente)
                if len(esclusi) >= MAX_UTENTI_SOULSEEK + len(provati):
                    break
        return False

    async def _brano_dal_web(self, fonti: list, artista: str, titolo: str, durata: int, cartella: Path,
                             avanzamento, errori: list[ErroreServizio]) -> tuple[Path, str] | None:
        """Un brano dalla prima fonte che ce l'ha (YouTube, poi SoundCloud): file e nome della fonte.
        Una fonte che blocca o non risponde si salta e si ricorda in `errori`."""
        for fonte in fonti:
            try:
                trovati = candidati(await fonte.cerca(parole_ricerca(artista, titolo)), artista, titolo, durata)
                for v in trovati[:TENTATIVI]:
                    with contextlib.suppress(FileNotFoundError):  # protetto, sparito o anteprima: il prossimo
                        return await fonte.scarica(v, cartella, avanzamento, durata), fonte.chiave
            except ErroreServizio as exc:
                log.info("%s non disponibile per \"%s\": %s", fonte.nome, titolo, exc.cosa)
                errori.append(exc)
        return None

    async def _dal_web(self, id_download: int, artista: str, album: str, anno: str, tracce: list[tuple[str, int]],
                       dove: str, copertina: str) -> bool:
        """Le ultime fonti: i brani uno alla volta da YouTube o SoundCloud, in una cartella a parte che a
        fine download si sposta nella musica (download.py). False se non trova nessun brano.
        `tracce`: titolo e durata (secondi) di ogni brano; più di uno = un album."""
        fonti = self.web_attive
        if not fonti or not tracce:
            return False
        archivio = self.download.archivio
        cartella = Path(self.config.cartella_download) / "audio_web" / f"mediabox-{id_download}"
        await asyncio.to_thread(shutil.rmtree, cartella, True)  # gli avanzi di un tentativo di prima
        voce = archivio.download(id_download) or {}
        importazione = voce.get("fonte") == FONTE_IMPORTAZIONE
        nomi = " o ".join(f.nome for f in fonti)
        archivio.aggiorna_download(
            id_download, stato="in_corso", tipo="audio_web", hash="", percorso=str(cartella), nome_file="",
            fonte=FONTE_IMPORTAZIONE if importazione else fonti[0].chiave,
            scaricati=0, totale=0, velocita=0, messaggio=f"Lo prendo da {nomi}.")
        fatti, mancanti, byte_fatti, errori = 0, [], 0, []
        for numero, (titolo, durata) in enumerate(tracce, 1):
            if len(tracce) > 1:
                archivio.aggiorna_download(id_download, messaggio=f"Da {nomi}: brano {numero} di {len(tracce)}.")

            def avanzamento(scaricati: int, totale: int, velocita: int, prima: int = byte_fatti,
                            ultimo: list[float] = [0.0]) -> None:  # noqa: B006 - un orologio per brano
                if time.monotonic() - ultimo[0] >= 1:
                    ultimo[0] = time.monotonic()
                    archivio.aggiorna_download(id_download, scaricati=prima + scaricati,
                                               totale=prima + max(totale, scaricati), velocita=velocita)

            preso = await self._brano_dal_web(fonti, artista, titolo, durata, cartella / "in_corso",
                                              avanzamento, errori)
            if preso is None:
                mancanti.append(titolo)
                continue
            file, chiave = preso
            if not importazione:  # nella pagina Download: da dove arriva (l'ultimo brano preso)
                archivio.aggiorna_download(id_download, fonte=chiave)
            nome = f"{numero:02d} - {nome_cartella(titolo)}" if len(tracce) > 1 else nome_cartella(titolo)
            file = await tagga(file, cartella / nome, {
                "title": titolo, "artist": artista, "album_artist": artista, "album": album or titolo,
                "track": f"{numero}/{len(tracce)}" if len(tracce) > 1 else "", "date": anno})
            fatti += 1
            byte_fatti += (await asyncio.to_thread(file.stat)).st_size
        await asyncio.to_thread(shutil.rmtree, cartella / "in_corso", True)
        if not fatti:
            await asyncio.to_thread(shutil.rmtree, cartella, True)
            if errori and len(errori) >= len(fonti) * len(tracce):
                raise errori[-1]  # nessuna fonte ha risposto: meglio dire perché (es. YouTube blocca)
            return False
        await self._copertina(copertina, cartella / "cover.jpg")
        nota = f"Non trovati su {' né su '.join(f.nome for f in fonti)}: {', '.join(mancanti)}." if mancanti else ""
        archivio.aggiorna_download(id_download, stato="completato", scaricati=byte_fatti, totale=byte_fatti,
                                   velocita=0, messaggio="", nome_file=json.dumps({"dove": dove, "nota": nota}))
        self.download.musica_finita(id_download)
        return True

    async def _copertina(self, copertina: str, destinazione: Path) -> None:
        """La copertina grande di Deezer accanto ai brani (se non arriva, Jellyfin la cerca da solo)."""
        client = getattr(self.download, "client", None)
        if not copertina or client is None:
            return
        try:
            risposta = await client.get(copertina.replace("/250x250-", "/1000x1000-"), timeout=20)
            if risposta.status_code == 200 and risposta.content:
                await asyncio.to_thread(destinazione.write_bytes, risposta.content)
        except Exception as exc:  # noqa: BLE001 - la copertina non è indispensabile
            log.info("Copertina non scaricata: %s", exc)

    async def _dati_brano(self, id_brano: int) -> tuple[str, str, str, str]:
        t = await self.deezer._get(f"track/{id_brano}", durata=7 * 24 * 3600)
        artista = (t.get("artist") or {}).get("name", "")
        titolo = t.get("title_short") or t.get("title") or ""
        album = (t.get("album") or {})
        if not artista or not titolo:
            raise ErroreServizio("Deezer non mi dà i dati di questo brano.", "Riprova tra poco.")
        return artista, titolo, album.get("title", ""), album.get("cover_medium") or ""

    async def _durata_brano(self, id_brano: int) -> int:
        return int((await self.deezer._get(f"track/{id_brano}", durata=7 * 24 * 3600)).get("duration") or 0)

    async def _tracce_album(self, id_album: int) -> list[tuple[str, int]]:
        """Titolo e durata dei brani dell'album, in ordine (per YouTube e SoundCloud)."""
        a = await self.deezer._get(f"album/{id_album}", durata=7 * 24 * 3600)
        return [(t.get("title_short") or t.get("title") or "", int(t.get("duration") or 0))
                for t in (a.get("tracks") or {}).get("data") or [] if t.get("title_short") or t.get("title")]

    async def _dati_album(self, id_album: int) -> tuple[str, str, str, str, int]:
        a = await self.deezer._get(f"album/{id_album}", durata=7 * 24 * 3600)
        artista = (a.get("artist") or {}).get("name", "")
        titolo = a.get("title", "")
        if not artista or not titolo:
            raise ErroreServizio("Deezer non mi dà i dati di questo album.", "Riprova tra poco.")
        return artista, titolo, (a.get("release_date") or "")[:4], a.get("cover_medium") or "", int(a.get("nb_tracks") or 0)

    async def _scarica_brano(self, id_download: int, artista: str, titolo: str, nome_album: str, copertina: str,
                             provati: list[str] | None = None, durata: int = 0, solo_web: bool = False) -> None:
        dove = f"{nome_cartella(artista)}/{nome_cartella(nome_album or titolo)}"
        if solo_web:  # il torrent era fermo (download.py): restano YouTube e SoundCloud
            if await self._dal_web(id_download, artista, nome_album, "", [(titolo, durata)], dove, copertina):
                return
            raise self._non_trovato(f"\"{titolo}\" di {artista}")
        if await self._soulseek(parole_ricerca(artista, titolo),
                                lambda r, esclusi: scegli_brano(r, artista, titolo, esclusi),
                                id_download, dove, provati or []):
            return
        # il brano da solo non c'è: la cartella del suo album, intera (si trova molto più facilmente)
        if nome_album and normalizza(nome_album) != normalizza(titolo) and await self._soulseek(
                parole_ricerca(artista, nome_album),
                lambda r, esclusi: scegli_album(r, artista, nome_album, 0, esclusi, con_brano=titolo),
                id_download, dove, provati or [],
                nota=f"Il brano da solo non c'era: c'è tutto l'album \"{nome_album}\"."):
            return
        risultati = await self._cerca_indexer([f"{artista} {titolo}", f"{artista} {nome_album}"])
        # prima un torrent del brano stesso (o del singolo); se no l'album che lo contiene, solo quel file
        scelto = scegli(risultati, artista, [titolo], MAX_BRANO, self.config.min_fonti)
        if scelto is None and nome_album and normalizza(nome_album) != normalizza(titolo):
            scelto = scegli(risultati, artista, [nome_album], MAX_ALBUM, self.config.min_fonti)
        if scelto is None:
            if await self._dal_web(id_download, artista, nome_album, "", [(titolo, durata)], dove, copertina):
                return
            raise self._non_trovato(f"\"{titolo}\" di {artista}")
        # in un album o in una raccolta si scarica solo il file di questo brano
        await self._avvia(id_download, scelto, artista, titolo, copertina, solo_brano=titolo)

    async def _scarica_album(self, id_download: int, artista: str, titolo: str, anno: str, copertina: str,
                             brani: int = 0, provati: list[str] | None = None,
                             tracce: list[tuple[str, int]] | None = None, solo_web: bool = False) -> None:
        cartella_album = f"{titolo} ({anno})" if anno else titolo
        dove = f"{nome_cartella(artista)}/{nome_cartella(cartella_album)}"
        if solo_web:
            if await self._dal_web(id_download, artista, titolo, anno, tracce or [], dove, copertina):
                return
            raise self._non_trovato(f"l'album \"{titolo}\" di {artista}")
        if await self._soulseek(parole_ricerca(artista, titolo),
                                lambda r, esclusi: scegli_album(r, artista, titolo, brani, esclusi),
                                id_download, dove, provati or []):
            return
        scelto = scegli(await self._cerca_indexer([f"{artista} {titolo}", f"{artista} {titolo} {anno}"]),
                        artista, [titolo], MAX_ALBUM, self.config.min_fonti)
        if scelto is None:
            if await self._dal_web(id_download, artista, titolo, anno, tracce or [], dove, copertina):
                return
            raise self._non_trovato(f"l'album \"{titolo}\" di {artista}")
        await self._avvia(id_download, scelto, artista, titolo, copertina)

    def _dove_cerco(self) -> str:
        return self._fonti("e")

    async def brano(self, id_brano: int, fonte: str = "prowlarr") -> dict:
        """fonte="importazione": dall'importazione delle playlist, senza un avviso per ogni brano."""
        artista, titolo, nome_album, copertina = await self._dati_brano(id_brano)
        id_download = self._in_elenco(artista, titolo, copertina, f"deezer:brano:{id_brano}", fonte)
        durata = await self._durata_brano(id_brano)
        self.download.cerca_in_sottofondo(
            id_download, self._scarica_brano(id_download, artista, titolo, nome_album, copertina, durata=durata))
        return {"id": id_download,
                "messaggio": f"\"{titolo}\" di {artista} è nella pagina Download: lo cerco {self._dove_cerco()} e "
                             "appena finisce lo trovi in Jellyfin, nella Musica."}

    async def album(self, id_album: int) -> dict:
        artista, titolo, anno, copertina, brani = await self._dati_album(id_album)
        id_download = self._in_elenco(artista, titolo, copertina, f"deezer:album:{id_album}")
        tracce = await self._tracce_album(id_album)
        self.download.cerca_in_sottofondo(
            id_download, self._scarica_album(id_download, artista, titolo, anno, copertina, brani, tracce=tracce))
        return {"id": id_download,
                "messaggio": f"L'album \"{titolo}\" di {artista} è nella pagina Download: lo cerco {self._dove_cerco()} "
                             "e appena finisce lo trovi in Jellyfin, nella Musica."}

    def _lavoro(self, voce: dict, provati: list[str] | None = None, solo_web: bool = False):
        """La ricerca da rifare per una voce (None se non è un brano o un album di Deezer)."""
        origine = (voce.get("url") or "").split(":")
        if len(origine) != 3 or origine[0] != "deezer" or not origine[2].isdigit():
            return None
        id_download, id_deezer = voce["id"], int(origine[2])

        async def lavoro() -> None:
            if origine[1] == "album":
                artista, titolo, anno, copertina, brani = await self._dati_album(id_deezer)
                await self._scarica_album(id_download, artista, titolo, anno, copertina, brani, provati,
                                          await self._tracce_album(id_deezer), solo_web=solo_web)
            else:
                artista, titolo, nome_album, copertina = await self._dati_brano(id_deezer)
                await self._scarica_brano(id_download, artista, titolo, nome_album, copertina, provati,
                                          await self._durata_brano(id_deezer), solo_web=solo_web)

        return lavoro()

    async def riprova(self, voce: dict) -> bool:
        """Rifà la ricerca di una voce rimasta senza torrent (anche dopo YouTube o SoundCloud).
        False se la voce non è di questo tipo."""
        if voce.get("hash"):
            return False
        lavoro = self._lavoro(voce)
        if lavoro is None:
            return False
        self.download.archivio.aggiorna_download(voce["id"], stato="ricerca", messaggio="")
        self.download.cerca_in_sottofondo(voce["id"], lavoro)
        return True

    def senza_torrent(self, voce: dict):
        """Il torrent è fermo (nessuno lo condivide): la ricerca da rifare su YouTube e SoundCloud,
        o None se sono spenti o la voce non viene da Deezer (allora si aspetta il torrent)."""
        return self._lavoro(voce, solo_web=True) if self.web_attive else None

    async def ripiego(self, voce: dict, provati: list[str]) -> None:
        """Un utente di Soulseek non ha mandato i file: un altro utente, o gli indexer."""
        lavoro = self._lavoro(voce, provati)
        if lavoro is None:
            raise ErroreServizio("Il download da Soulseek non è riuscito.", "Premi \"Riprova\".")
        await lavoro
