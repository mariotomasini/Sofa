"""La priorità dei download: urgentissimo, urgente, medio (per tutti, se non lo cambi) e basso.

Si dà a una scheda della pagina Download: un film, o una serie intera (anche le puntate che
arriveranno dopo). qBittorrent scarica 8 torrent insieme, o di più se vanno piano (coda_adattiva.py;
quelli lenti non contano), e tra questi la priorità è la banda:

- chi ha la priorità più alta tra quelli che stanno scaricando va a tutta velocità;
- tutti gli altri si dividono la banda che il più urgente lascia libera (se ha poche fonti
  e va piano, la linea non resta vuota), mai sotto il minimo (LENTO): non si fermano,
  restano collegati alle fonti e ripartono a tutta velocità appena il più urgente finisce.

Vale per i torrent (di Cerca e di Radarr/Sonarr) e per i download diretti (Internet Archive,
siti degli anime). Nelle code dei siti degli anime (pochi alla volta) passa avanti il più
urgente; con la coda di qBittorrent accesa, in coda vanno prima i più urgenti.

"Urgentissimo" scavalca tutto, film o serie, da qualunque fonte:
- un torrent va in cima alla coda di qBittorrent (parte appena si libera un posto: i download
  insieme restano al massimo quelli impostati);
- un download diretto entra anche se i posti del suo sito sono tutti occupati;
- la musica da Soulseek, YouTube o SoundCloud urgentissima fa rallentare anche torrent e download diretti;
- se la scheda aspetta ancora Radarr o Sonarr, la ricerca di una fonte parte subito (main.py).

Un limite di velocità messo a mano in qBittorrent non si tocca: si toglie solo il nostro.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import time
from collections.abc import Callable

from .gruppi_download import chiave_cerca
from .rete import ErroreServizio

log = logging.getLogger("cerca.priorita")

LIVELLI = ("basso", "medio", "urgente", "urgentissimo")
PREDEFINITO = "medio"
VALORE = {nome: i for i, nome in enumerate(LIVELLI)}
URGENTISSIMO = VALORE["urgentissimo"]
CHIAVE = "download_priorita"
# torrent con l'avvio forzato messo dalle versioni vecchie: lo si toglie, così rispettano la coda
CHIAVE_FORZATI = "download_forzati"
LENTO = 100 * 1024  # byte al secondo: abbastanza per non perdere le fonti, poco per non rubare banda
QUOTA_CIMA = 0.15  # della banda lasciata libera per i più urgenti, perché possano accelerare
ARROTONDA = 64 * 1024  # i limiti a multipli di 64 KiB: cambiano meno spesso
CHIAVE_LIMITI = "download_limiti_nostri"  # hash → limite messo da qui (per non toccare quelli a mano)
STATI_ATTIVI_QBIT = {"downloading", "forcedDL"}  # sta davvero scaricando (non fermo, non senza fonti)
DIMENTICA_DOPO = 3 * 24 * 3600  # una scheda che non si vede da 3 giorni: la sua priorità non serve più
OGNI = 60  # secondi tra un aggiornamento delle schede di Radarr/Sonarr e l'altro


# --- funzioni pure (testate) ---------------------------------------------------------

def valore(livello: str | None) -> int:
    return VALORE.get(livello or PREDEFINITO, VALORE[PREDEFINITO])


def limite_lenti(banda: int, velocita_cima: int, quanti: int) -> int:
    """Il limite di ciascun download meno urgente: si prendono la banda che l'urgente lascia
    libera (tenendogli QUOTA_CIMA di margine per crescere), divisa tra loro; mai sotto LENTO.

    Senza la banda (0) è LENTO, come prima. Con un urgente che va piano perché ha poche fonti,
    gli altri non restano a 100 KB/s mentre la linea è quasi vuota."""
    if banda <= 0 or quanti <= 0:
        return LENTO
    libera = banda * (1 - QUOTA_CIMA) - velocita_cima
    per_uno = int(libera / quanti) // ARROTONDA * ARROTONDA
    return max(LENTO, per_uno)


def limiti_voluti(torrent: list[dict], livello_hash: Callable[[dict], int],
                  http_attivi: dict[int, int], altri: list[int] = (), banda: int = 0,
                  velocita_fuori: dict[int, int] | None = None) -> tuple[dict[str, int], set[int]]:
    """(hash → limite voluto, download diretti da rallentare). Limite 0 = tutta velocità.
    `altri`: i livelli dei download che contano ma non si rallentano da qui (Soulseek, YouTube).
    `banda`: la banda della linea in byte/s (0 = sconosciuta: i meno urgenti vanno a LENTO).
    `velocita_fuori`: livello → velocità dei download che non sono torrent (diretti, musica).

    Conta solo chi sta davvero scaricando: un torrent urgente senza fonti non deve rallentare
    tutti gli altri per niente."""
    attivi = {t["hash"].lower(): livello_hash(t) for t in torrent
              if t.get("state") in STATI_ATTIVI_QBIT and (t.get("progress") or 0) < 1}
    livelli = list(attivi.values()) + list(http_attivi.values()) + list(altri)
    if not livelli:
        return {}, set()
    cima = max(livelli)
    lenti = [h for h, v in attivi.items() if v < cima]
    velocita_cima = sum(int(t.get("dlspeed") or 0) for t in torrent
                        if attivi.get(t["hash"].lower(), -1) == cima)
    velocita_cima += (velocita_fuori or {}).get(cima, 0)
    limite = limite_lenti(banda, velocita_cima, len(lenti))
    voluti = {h: (limite if v < cima else 0) for h, v in attivi.items()}
    lenti_http = {i for i, v in http_attivi.items() if v < cima}
    return voluti, lenti_http


def _nostro(h: str, ora: int, nostri: dict[str, int]) -> bool:
    """Il limite che ha adesso il torrent l'abbiamo messo noi (LENTO: le versioni vecchie)?"""
    return ora > 0 and (ora == LENTO or abs(nostri.get(h, -1) - ora) <= ARROTONDA // 2)


def da_cambiare(torrent: list[dict], voluti: dict[str, int],
                nostri: dict[str, int] | None = None) -> dict[int, list[str]]:
    """{limite: [hash]} solo per i torrent che vanno cambiati. Un limite messo a mano resta.
    `nostri`: hash → limite messo da qui (per riconoscerlo). Un limite già vicino a quello
    voluto (entro il 25%) non si riscrive: niente richieste a qBittorrent a ogni giro."""
    nostri = nostri or {}
    attuali = {t["hash"].lower(): max(int(t.get("dl_limit") or 0), 0) for t in torrent}  # -1 = nessuno
    cambi: dict[int, list[str]] = {}
    for h, limite in voluti.items():
        ora = attuali.get(h, 0)
        if ora and not _nostro(h, ora, nostri):
            continue  # messo a mano
        if limite == 0:
            if ora:
                cambi.setdefault(0, []).append(h)
        elif not ora or abs(ora - limite) > limite * 0.25:
            cambi.setdefault(limite, []).append(h)
    # chi non sta più scaricando (finito, fermo) ma ha ancora il nostro limite: lo si toglie
    for h, ora in attuali.items():
        if h not in voluti and _nostro(h, ora, nostri):
            cambi.setdefault(0, []).append(h)
    return cambi


# --- gestore -------------------------------------------------------------------------

class PrioritaDownload:
    def __init__(self, archivio, qbit, automatici=None) -> None:
        self.archivio = archivio
        self.qbit = qbit
        self.automatici = automatici
        self._dati: dict[str, dict] | None = None
        self._gruppi_auto: dict[str, str] = {}  # hash di Radarr/Sonarr → scheda
        self._lenti_http: set[int] = set()
        self._forzati: set[str] | None = None
        self._nostri: dict[str, int] | None = None  # hash → limite messo da qui
        self.banda: Callable[[], int] | None = None  # la banda della linea (CodaAdattiva, da main.py)

    # --- lettura e scrittura -------------------------------------------------------------
    def _tutti(self) -> dict[str, dict]:
        if self._dati is None:
            try:
                dati = json.loads(self.archivio.stato_leggi(CHIAVE) or "{}")
            except ValueError:
                dati = {}
            self._dati = {k: v for k, v in dati.items() if isinstance(v, dict) and v.get("livello") in VALORE}
        return self._dati

    def _salva(self) -> None:
        self.archivio.stato_scrivi(CHIAVE, json.dumps(self._tutti()))

    def livello(self, gruppo: str) -> str:
        voce = self._tutti().get(gruppo)
        return voce["livello"] if voce else PREDEFINITO

    def imposta(self, gruppo: str, livello: str) -> None:
        if livello not in VALORE:
            raise ValueError(f"Priorità sconosciuta: {livello}")
        dati = self._tutti()
        if livello == PREDEFINITO:
            dati.pop(gruppo, None)
        else:
            dati[gruppo] = {"livello": livello, "visto": time.time()}
        self._salva()

    def visti(self, gruppi: set[str]) -> None:
        """Le schede ancora sulla pagina tengono la loro priorità; le altre, dopo 3 giorni, la perdono."""
        dati = self._tutti()
        adesso = time.time()
        cambiato = False
        for g in list(dati):
            if g in gruppi:
                if adesso - dati[g].get("visto", 0) > 3600:  # si riscrive al massimo una volta l'ora
                    dati[g]["visto"] = adesso
                    cambiato = True
            elif adesso - dati[g].get("visto", 0) > DIMENTICA_DOPO:
                del dati[g]
                cambiato = True
        if cambiato:
            self._salva()

    # --- da un download alla sua scheda ------------------------------------------------------
    def ricorda_coda(self, coda: list[dict]) -> None:
        """Le voci di Radarr/Sonarr con il loro torrent: così si sa a che scheda appartiene."""
        self._gruppi_auto = {v["hash"].lower(): v["gruppo"] for v in coda if v.get("hash") and v.get("gruppo")}

    def livello_download(self, voce: dict) -> int:
        return valore(self.livello(chiave_cerca(voce)[0]))

    def livello_torrent(self, t: dict) -> int:
        from .download import ids_da_etichette  # qui sotto: download.py usa già questo modulo

        h = (t.get("hash") or "").lower()
        livelli = []
        if h in self._gruppi_auto:
            livelli.append(valore(self.livello(self._gruppi_auto[h])))
        for i in ids_da_etichette(t.get("tags", "")):
            if voce := self.archivio.download(i):
                livelli.append(self.livello_download(voce))
        if not livelli and (voce := self.archivio.download_per_hash(h)):
            livelli.append(self.livello_download(voce))
        return max(livelli, default=valore(PREDEFINITO))

    def livello_hash(self, h: str) -> int:
        return self.livello_torrent({"hash": h})

    # --- applicazione ------------------------------------------------------------------------
    def rallentato(self, id_download: int) -> bool:
        return id_download in self._lenti_http

    def _nostri_forzati(self) -> set[str]:
        if self._forzati is None:
            try:
                self._forzati = set(json.loads(self.archivio.stato_leggi(CHIAVE_FORZATI) or "[]"))
            except (ValueError, TypeError):
                self._forzati = set()
        return self._forzati

    def _altri_attivi(self) -> list[int]:
        """I livelli della musica da Soulseek, YouTube o SoundCloud che sta scaricando adesso."""
        return [self.livello_download(v) for v in self.archivio.download_per_stato("in_corso")
                if v.get("tipo") in ("soulseek", "audio_web") and (v.get("velocita") or 0) > 0]

    async def _togli_forzati(self, torrent: list[dict]) -> None:
        """Toglie l'avvio forzato messo dalle versioni vecchie agli urgentissimi: ora vanno solo in
        cima alla coda, senza superare il numero massimo di download insieme. Quello messo a mano resta."""
        nostri = self._nostri_forzati()
        if not nostri:
            return
        forzati = {t["hash"].lower() for t in torrent if t.get("force_start")}
        try:
            await self.qbit.forza_avvio(sorted(nostri & forzati), False)
        except ErroreServizio:
            return  # qBittorrent non risponde: si riprova al prossimo giro
        self._forzati = set()
        self.archivio.stato_scrivi(CHIAVE_FORZATI, "[]")

    def _limiti_nostri(self) -> dict[str, int]:
        if self._nostri is None:
            try:
                dati = json.loads(self.archivio.stato_leggi(CHIAVE_LIMITI) or "{}")
                self._nostri = {str(h): int(v) for h, v in dati.items()}
            except (ValueError, TypeError, AttributeError):
                self._nostri = {}
        return self._nostri

    def _velocita_fuori(self, livelli_http: dict[int, int]) -> dict[int, int]:
        """livello → velocità dei download diretti e della musica (non torrent) che scaricano adesso."""
        velocita: dict[int, int] = {}
        voci = [v for i in livelli_http if (v := self.archivio.download(i))]
        voci += [v for v in self.archivio.download_per_stato("in_corso") if v.get("tipo") in ("soulseek", "audio_web")]
        for v in voci:
            livello = self.livello_download(v)
            velocita[livello] = velocita.get(livello, 0) + int(v.get("velocita") or 0)
        return velocita

    async def applica(self, torrent: list[dict], http_attivi: set[int]) -> None:
        """Mette i limiti di velocità giusti (chiamata a ogni giro del controllo dei download)."""
        nostri = self._limiti_nostri()
        if not self._tutti() and not self._lenti_http and not self._nostri_forzati() and not nostri and not any(
                int(t.get("dl_limit") or 0) == LENTO for t in torrent):
            return  # tutti "medio" e nessun nostro limite in giro: niente da fare
        livelli_http = {}
        for i in http_attivi:
            if voce := self.archivio.download(i):
                livelli_http[i] = self.livello_download(voce)
        banda = self.banda() if self.banda else 0
        voluti, self._lenti_http = limiti_voluti(
            torrent, self.livello_torrent, livelli_http, self._altri_attivi(),
            banda=banda, velocita_fuori=self._velocita_fuori(livelli_http) if banda else None)
        prima = dict(nostri)
        for limite, hash_torrent in da_cambiare(torrent, voluti, nostri).items():
            try:
                await self.qbit.limita_download(hash_torrent, limite)
            except ErroreServizio:
                continue
            for h in hash_torrent:
                if limite:
                    nostri[h] = limite
                else:
                    nostri.pop(h, None)
        presenti = {t["hash"].lower() for t in torrent}
        for h in [h for h in nostri if h not in presenti]:  # torrent tolti da qBittorrent
            del nostri[h]
        if nostri != prima:
            self.archivio.stato_scrivi(CHIAVE_LIMITI, json.dumps(nostri))
        await self._togli_forzati(torrent)

    async def aggiorna_schede(self) -> None:
        if self.automatici is None:
            return
        coda = await self.automatici.coda()
        self.ricorda_coda(coda)
        gruppi = {v["gruppo"] for v in coda if v.get("gruppo")}
        gruppi |= {chiave_cerca(d)[0] for d in self.archivio.elenco_download(200)
                   if d["stato"] not in ("importato",)}
        self.visti(gruppi)

    async def ciclo(self) -> None:
        while True:
            try:
                await self.aggiorna_schede()
            except Exception:  # noqa: BLE001 - Radarr o Sonarr spenti: si riprova al prossimo giro
                log.debug("Schede dei download non aggiornate", exc_info=True)
            await asyncio.sleep(OGNI)


class TurnoConPriorita:
    """Come un semaforo con `posti` posti, ma quando se ne libera uno entra il più urgente
    (a parità, chi aspetta da più tempo). Il livello si legge al momento: se lo cambi mentre
    aspetta, conta quello nuovo. Un urgentissimo entra subito, anche oltre i posti."""

    def __init__(self, posti: int) -> None:
        self.posti = posti
        self.occupati = 0
        self._attese: list[tuple[int, Callable[[], int], asyncio.Future]] = []
        self._numero = 0

    def locked(self) -> bool:
        return self.occupati >= self.posti

    async def entra(self, livello: Callable[[], int]) -> None:
        # un urgentissimo non aspetta: entra anche se i posti sono tutti occupati
        if self.occupati < self.posti and not self._attese or livello() >= URGENTISSIMO:
            self.occupati += 1
            return
        self._numero += 1
        futuro = asyncio.get_running_loop().create_future()
        voce = (self._numero, livello, futuro)
        self._attese.append(voce)
        try:
            await futuro
        except asyncio.CancelledError:
            if voce in self._attese:
                self._attese.remove(voce)
            elif futuro.done() and not futuro.cancelled():
                self.esci()  # il posto era già suo: lo lascia al prossimo
            raise

    def esci(self) -> None:
        self.occupati -= 1
        self._attese = [a for a in self._attese if not a[2].done()]
        if self._attese and self.occupati < self.posti:
            prossimo = max(self._attese, key=lambda a: (a[1](), -a[0]))
            self._attese.remove(prossimo)
            self.occupati += 1
            prossimo[2].set_result(None)

    @contextlib.asynccontextmanager
    async def turno(self, livello: Callable[[], int]):
        await self.entra(livello)
        try:
            yield
        finally:
            self.esci()
