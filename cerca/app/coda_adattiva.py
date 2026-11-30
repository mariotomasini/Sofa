"""Quanti torrent scaricare insieme: si adatta alla velocità, per arrivare all'obiettivo (4 MB/s).

Il configuratore fa partire qBittorrent con 8 download insieme. Con fonti scarse (puntate
vecchie, pochi seeder) ogni torrent va piano e 8 non bastano a riempire la linea: la
velocità totale resta bassa per ore mentre altri torrent aspettano in coda.

Ogni pochi minuti si guarda la velocità media degli ultimi minuti:

- sotto l'obiettivo e con torrent in coda: si aprono 2 posti in più (fino a MASSIMO);
- dopo, si controlla se è servito. Se la velocità non è salita almeno del 10% il collo di
  bottiglia è la linea, non le fonti: si torna indietro e per mezz'ora non si riprova;
- molto sopra l'obiettivo: si chiude un posto alla volta, fino a tornare a 8, così la banda
  si concentra e ogni download finisce prima;
- un numero messo a mano in qBittorrent fuori da [BASE, MASSIMO] non si tocca.

Da qui viene anche la stima della banda della linea (la velocità più alta vista negli ultimi
giorni): serve alle priorità per non rallentare gli altri download quando l'urgente va piano.
"""

from __future__ import annotations

import json
import logging
import time
from collections import deque
from dataclasses import asdict, dataclass

from .rete import ErroreServizio

log = logging.getLogger("cerca.coda_adattiva")

BASE = 8  # come il configuratore: sotto non si scende
MASSIMO = 24  # oltre, il PC e il router fanno fatica (troppe connessioni)
PASSO = 2
FINESTRA = 5 * 60  # secondi: la velocità si giudica sulla media di 5 minuti
ATTESA_DOPO_CAMBIO = 4 * 60  # un torrent appena partito impiega qualche minuto a trovare le fonti
PAUSA_SE_INUTILE = 30 * 60
MIGLIORAMENTO_MINIMO = 1.10  # +10%: altrimenti i posti in più non sono serviti
TROPPO_VELOCE = 1.5  # oltre 1,5 volte l'obiettivo si richiude un posto
GIORNI_BANDA = 7  # la banda della linea è la velocità più alta vista in questi giorni
OGNI = 60  # secondi tra un controllo delle preferenze di qBittorrent e l'altro
CHIAVE = "download_coda_adattiva"
STATI_IN_CODA = {"queuedDL"}  # aspetta un posto (fermo a mano = pausedDL/stoppedDL: non conta)


@dataclass
class Stato:
    massimo: int = BASE  # download insieme impostati in qBittorrent
    ultimo_cambio: float = 0.0
    velocita_prima: float | None = None  # media prima dell'ultimo aumento: per vedere se è servito
    bloccato_fino: float = 0.0  # dopo un aumento inutile non si riprova fino a qui
    banda: dict[str, int] | None = None  # giorno → velocità più alta vista quel giorno

    @classmethod
    def da_testo(cls, testo: str | None) -> Stato:
        try:
            dati = json.loads(testo or "{}")
            return cls(**{k: v for k, v in dati.items() if k in cls.__dataclass_fields__})
        except (ValueError, TypeError):
            return cls()


# --- funzioni pure (testate) ---------------------------------------------------------

def decidi(stato: Stato, media: float, in_coda: int, adesso: float, obiettivo: float) -> tuple[int, str]:
    """(nuovo massimo, perché). Cambia `stato` (tempi e misure); il massimo lo scrive chi applica."""
    attuale = stato.massimo
    if adesso - stato.ultimo_cambio < ATTESA_DOPO_CAMBIO:
        return attuale, ""
    if stato.velocita_prima is not None:
        prima, stato.velocita_prima = stato.velocita_prima, None
        if media < prima * MIGLIORAMENTO_MINIMO:
            stato.bloccato_fino = adesso + PAUSA_SE_INUTILE
            nuovo = max(BASE, attuale - PASSO)
            return nuovo, f"più download insieme non hanno aiutato ({_mb(prima)} → {_mb(media)}): torno a {nuovo}"
    if media < obiettivo and in_coda and attuale < MASSIMO and adesso >= stato.bloccato_fino:
        stato.velocita_prima = media
        nuovo = min(MASSIMO, attuale + PASSO)
        return nuovo, f"{_mb(media)} sotto {_mb(obiettivo)} con {in_coda} in coda: {nuovo} download insieme"
    if media > obiettivo * TROPPO_VELOCE and attuale > BASE:
        return attuale - 1, f"{_mb(media)}, ben sopra l'obiettivo: {attuale - 1} download insieme"
    return attuale, ""


def velocita_totale(torrent: list[dict]) -> int:
    return sum(int(t.get("dlspeed") or 0) for t in torrent)


def in_coda(torrent: list[dict]) -> int:
    return sum(1 for t in torrent if t.get("state") in STATI_IN_CODA)


def ricorda_banda(banda: dict[str, int], velocita: int, adesso: float) -> dict[str, int]:
    """Tiene la velocità più alta di ogni giorno, solo degli ultimi GIORNI_BANDA giorni."""
    oggi = time.strftime("%Y-%m-%d", time.gmtime(adesso))
    limite = time.strftime("%Y-%m-%d", time.gmtime(adesso - GIORNI_BANDA * 86400))
    nuova = {g: v for g, v in banda.items() if g > limite}
    nuova[oggi] = max(nuova.get(oggi, 0), int(velocita))
    return nuova


def _mb(byte_al_secondo: float) -> str:
    return f"{byte_al_secondo / 1024**2:.1f} MB/s".replace(".", ",")


# --- gestore -------------------------------------------------------------------------

class CodaAdattiva:
    def __init__(self, archivio, qbit, obiettivo: float) -> None:
        self.archivio = archivio
        self.qbit = qbit
        self.obiettivo = obiettivo  # byte al secondo
        self._campioni: deque[tuple[float, int]] = deque()
        self._stato: Stato | None = None
        self._ultimo_controllo = 0.0

    def _leggi(self) -> Stato:
        if self._stato is None:
            self._stato = Stato.da_testo(self.archivio.stato_leggi(CHIAVE))
        return self._stato

    def _salva(self) -> None:
        self.archivio.stato_scrivi(CHIAVE, json.dumps(asdict(self._leggi())))

    def banda(self) -> int:
        """La banda della linea, in byte al secondo: mai meno dell'obiettivo (se non la si è
        mai vista piena, si suppone che arrivi almeno lì)."""
        return max(int(self.obiettivo), max((self._leggi().banda or {}).values(), default=0))

    def osserva(self, torrent: list[dict], adesso: float | None = None) -> float:
        """Registra la velocità di adesso; restituisce la media degli ultimi FINESTRA secondi."""
        adesso = time.time() if adesso is None else adesso
        velocita = velocita_totale(torrent)
        self._campioni.append((adesso, velocita))
        while self._campioni and adesso - self._campioni[0][0] > FINESTRA:
            self._campioni.popleft()
        stato = self._leggi()
        banda = ricorda_banda(stato.banda or {}, velocita, adesso)
        if banda != stato.banda:
            stato.banda = banda
            self._salva()
        return sum(v for _, v in self._campioni) / len(self._campioni)

    def _finestra_piena(self, adesso: float) -> bool:
        return bool(self._campioni) and adesso - self._campioni[0][0] >= FINESTRA * 0.8

    async def adatta(self, torrent: list[dict], adesso: float | None = None) -> None:
        """Chiamata a ogni giro del controllo dei download (ogni 15 secondi)."""
        adesso = time.time() if adesso is None else adesso
        media = self.osserva(torrent, adesso)
        stato = self._leggi()
        if (not self._finestra_piena(adesso) or adesso - stato.ultimo_cambio < ATTESA_DOPO_CAMBIO
                or adesso - self._ultimo_controllo < OGNI):
            return
        self._ultimo_controllo = adesso
        try:
            preferenze = await self.qbit.preferenze()
        except ErroreServizio:
            return
        if not preferenze.get("queueing_enabled"):
            return  # coda spenta: scarica già tutto insieme
        attuale = int(preferenze.get("max_active_downloads") or 0)
        if not BASE <= attuale <= MASSIMO:
            return  # messo a mano (o -1 = senza limite): non si tocca
        prima = asdict(stato)
        if attuale != stato.massimo:  # cambiato da fuori (es. il configuratore l'ha rimesso a 8)
            stato.massimo, stato.velocita_prima = attuale, None
        nuovo, perche = decidi(stato, media, in_coda(torrent), adesso, self.obiettivo)
        if nuovo != attuale:
            try:
                await self.qbit.imposta_preferenze({"max_active_downloads": nuovo,
                                                    "max_active_torrents": nuovo + 2})
            except ErroreServizio:
                stato.velocita_prima = None
                return
            log.info("Coda di qBittorrent: %s", perche)
            stato.massimo = nuovo
            stato.ultimo_cambio = adesso
            self._campioni.clear()  # la media riparte: misura solo il dopo
        if asdict(stato) != prima:
            self._salva()
