"""Impostazioni di Cerca, lette dalle variabili d'ambiente (vengono dal .env)."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

VERO = {"si", "sì", "yes", "true", "1"}


def _env(nome: str, predefinito: str = "") -> str:
    return os.environ.get(nome, predefinito).strip()


def _numero(testo: str, predefinito: int) -> int:
    try:
        return max(1, int(testo))
    except (TypeError, ValueError):
        return predefinito


def _decimale(testo: str, predefinito: float) -> float:
    """Un numero come "10" o "7,5"; se nel .env c'è scritto male si usa quello di partenza."""
    try:
        valore = float((testo or "").replace(",", "."))
    except ValueError:
        return predefinito
    return valore if 0 <= valore <= 100 else predefinito


@dataclass(frozen=True)
class Config:
    tmdb_chiave: str = field(default_factory=lambda: _env("TMDB_API_KEY"))

    @property
    def con_tmdb(self) -> bool:
        """La chiave TMDB è facoltativa: senza, Cerca usa fonti che non chiedono chiavi."""
        return bool(self.tmdb_chiave) and self.tmdb_chiave != "da-impostare"
    tmdb_api: str = field(default_factory=lambda: _env("TMDB_API_URL", "https://api.themoviedb.org/3").rstrip("/"))
    paese: str = field(default_factory=lambda: _env("PAESE", "IT"))
    # canali gratuiti su Internet per la TV in diretta: si, nazionali, no o l'indirizzo di un elenco M3U
    tv_internet: str = field(default_factory=lambda: _env("TV_INTERNET", "si"))
    lingua: str = field(default_factory=lambda: _env("LINGUA", "it"))
    prowlarr_url: str = field(default_factory=lambda: _env("PROWLARR_URL", "http://prowlarr:9696/prowlarr"))
    prowlarr_chiave: str = field(default_factory=lambda: _env("PROWLARR_API_KEY"))
    radarr_url: str = field(default_factory=lambda: _env("RADARR_URL", "http://radarr:7878/radarr"))
    radarr_chiave: str = field(default_factory=lambda: _env("RADARR_API_KEY"))
    qbit_url: str = field(default_factory=lambda: _env("QBIT_URL", "http://qbittorrent:8080"))
    jellyfin_url: str = field(default_factory=lambda: _env("JELLYFIN_URL", "http://jellyfin:8096/jellyfin"))
    lidarr_url: str = field(default_factory=lambda: _env("LIDARR_URL"))
    lidarr_chiave: str = field(default_factory=lambda: _env("LIDARR_API_KEY"))
    # Soulseek (slskd): la prima fonte della musica (vuoto = spento)
    soulseek_url: str = field(default_factory=lambda: _env("SOULSEEK_URL").rstrip("/"))
    # YouTube (yt-dlp): l'ultima fonte della musica, se non c'è né su Soulseek né sugli indexer
    musica_youtube: bool = field(
        default_factory=lambda: _env("MUSICA_YOUTUBE", "si").lower() not in ("no", "0", "false", "off"))
    # SoundCloud (yt-dlp): dopo YouTube, per artisti indipendenti e mixtape
    musica_soundcloud: bool = field(
        default_factory=lambda: _env("MUSICA_SOUNDCLOUD", "si").lower() not in ("no", "0", "false", "off"))
    # Navidrome: la musica nelle app per telefono (vuoto = spento)
    navidrome_url: str = field(default_factory=lambda: _env("NAVIDROME_URL"))
    lingue_audio: tuple[str, ...] = field(default_factory=lambda: tuple(
        c.strip().lower() for c in (_env("LINGUE_AUDIO", "it,es,en") or "it,es,en").split(",") if c.strip()
    ) or ("it", "es", "en"))
    sonarr_url: str = field(default_factory=lambda: _env("SONARR_URL"))
    sonarr_chiave: str = field(default_factory=lambda: _env("SONARR_API_KEY"))
    # AnimeUnity e AnimeWorld, fonti dirette (HTTP) degli anime: preferite ai torrent. Vuoto = spenta.
    # Il sito cambia spesso dominio: si aggiorna qui.
    animeunity_url: str = field(default_factory=lambda: _env("ANIMEUNITY_URL", "https://animeunity.cx").rstrip("/"))
    animeworld_url: str = field(default_factory=lambda: _env("ANIMEWORLD_URL", "https://www.animeworld.ac").rstrip("/"))
    # StreamingCommunity (film e serie): spento finché non scrivi l'indirizzo, che cambia spesso
    streamingcommunity_url: str = field(default_factory=lambda: _env("STREAMINGCOMMUNITY_URL").rstrip("/"))
    # un valore scritto male nel .env non deve impedire a Cerca di partire
    # velocità che i download dovrebbero raggiungere insieme (MB/s): sotto, con torrent in coda,
    # qBittorrent ne scarica di più alla volta (coda_adattiva.py)
    velocita_obiettivo: float = field(default_factory=lambda: _decimale(
        _env("DOWNLOAD_VELOCITA_OBIETTIVO", "4"), 4.0) * 1024**2 or 4.0 * 1024**2)
    soglia_disco: float = field(default_factory=lambda: _decimale(_env("SOGLIA_DISCO_LIBERO", "10"), 10.0))
    utente: str = field(default_factory=lambda: _env("ADMIN_USER", "admin"))
    password: str = field(default_factory=lambda: _env("ADMIN_PASSWORD"))
    ntfy_topic: str = field(default_factory=lambda: _env("NTFY_TOPIC"))
    ntfy_server: str = field(default_factory=lambda: _env("NTFY_SERVER", "https://ntfy.sh").rstrip("/"))
    indirizzo_pubblico: str = field(default_factory=lambda: _env("INDIRIZZO_PUBBLICO", "http://mediabox.local"))
    cartella_dati: Path = field(default_factory=lambda: Path(_env("CARTELLA_DATI", "/dati")))
    # le richieste di riavvio della pagina Controllo servizi (le esegue il PC)
    cartella_richieste: Path = field(default_factory=lambda: Path(_env("CARTELLA_RICHIESTE", "/richieste")))
    cartella_download: Path = field(default_factory=lambda: Path(_env("CARTELLA_DOWNLOAD", "/data/downloads")))
    min_fonti: int = field(default_factory=lambda: _numero(_env("MIN_FONTI", "3"), 3))
    cartella_musica: str = field(default_factory=lambda: _env("CARTELLA_MUSICA", "/data/media/musica"))
    cartella_film_radarr: str = field(default_factory=lambda: _env("CARTELLA_FILM_RADARR", "/data/media/film"))
    # Cerca è la pagina principale di mediabox: sta alla radice (http://mediabox.local/)
    root_path: str = field(default_factory=lambda: _env("ROOT_PATH", "").rstrip("/"))
    # il Pannello (tessere dei servizi e stato del PC) ha la sua porta
    pannello_porta: str = field(default_factory=lambda: _env("PANNELLO_PORT", "8081"))

    @property
    def lingua_tmdb(self) -> str:
        """TMDB vuole lingua-PAESE, es. it-IT."""
        return f"{self.lingua}-{self.paese}" if "-" not in self.lingua else self.lingua
