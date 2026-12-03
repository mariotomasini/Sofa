"""Configurazione di Lidarr (musica, solo con WITH_LIDARR=si)."""

from __future__ import annotations

from ..impostazioni import Impostazioni
from ..messaggi import ErroreMediabox, avviso, ok
from .arr import Arr, campi_qbittorrent

CARTELLA_MUSICA = "/data/media/musica"

# Artista/Album (Anno)/NN - Brano: la struttura che Jellyfin legge meglio
NOMI = {
    "renameTracks": True,
    "replaceIllegalCharacters": True,
    "standardTrackFormat": "{Album Title} ({Release Year})/{track:00} - {Track Title}",
    "multiDiscTrackFormat": "{Album Title} ({Release Year})/{Medium Format} {medium:00}/{track:00} - {Track Title}",
    "artistFolderFormat": "{Artist Name}",
}


# "Segui l'artista" scarica tutti i suoi dischi: gli album e gli EP ufficiali dove è lui l'artista.
# Niente raccolte, colonne sonore, live, remix o mixtape (lì di solito compare solo con un brano o
# in un "ft."): Lidarr guarda chi firma il disco, non chi canta in un brano.
PROFILO_METADATI = "Solo i suoi dischi"
TIPI_PRINCIPALI = {"Album", "EP"}
TIPI_SECONDARI = {"Studio"}
STATI_USCITA = {"Official"}


def profilo_voluto(base: dict) -> dict:
    def scegli(voci: list[dict], chiave: str, ammessi: set[str]) -> list[dict]:
        return [{**v, "allowed": (v.get(chiave) or {}).get("name") in ammessi} for v in voci or []]
    return {**base, "name": PROFILO_METADATI,
            "primaryAlbumTypes": scegli(base.get("primaryAlbumTypes"), "albumType", TIPI_PRINCIPALI),
            "secondaryAlbumTypes": scegli(base.get("secondaryAlbumTypes"), "albumType", TIPI_SECONDARI),
            "releaseStatuses": scegli(base.get("releaseStatuses"), "releaseStatus", STATI_USCITA)}


def assicura_profilo_metadati(arr: Arr) -> int:
    """Crea (o rimette a posto) il profilo "Solo i suoi dischi" e ne restituisce l'id."""
    profili = arr.get("metadataprofile")
    esistente = next((p for p in profili if p.get("name") == PROFILO_METADATI), None)
    if esistente:
        voluto = profilo_voluto(esistente)
        if voluto != esistente:
            arr.put(f"metadataprofile/{esistente['id']}", voluto, "aggiornare il profilo dei dischi")
        return esistente["id"]
    base = next((p for p in profili if p.get("name") == "Standard"), profili[0])
    nuovo = {k: v for k, v in profilo_voluto(base).items() if k != "id"}
    return arr.post("metadataprofile", nuovo, "creare il profilo dei dischi")["id"]


def lidarr(imp: Impostazioni) -> Arr:
    return Arr("Lidarr", "http://lidarr:8686/lidarr", imp.obbligatorio("LIDARR_API_KEY"), versione="v1")


def assicura_root_folder(arr: Arr, profilo_m: int | None) -> None:
    esistente = next((r for r in arr.get("rootfolder") if r.get("path", "").rstrip("/") == CARTELLA_MUSICA), None)
    if profilo_m is None:  # senza il profilo nuovo: lo "Standard", come prima
        metadati = arr.get("metadataprofile")
        profilo_m = next((p for p in metadati if p["name"] == "Standard"), metadati[0])["id"]
    if esistente:
        # chi aveva già mediabox: gli artisti seguiti d'ora in poi prendono tutti i loro dischi
        voluto = {**esistente, "defaultMetadataProfileId": profilo_m, "defaultMonitorOption": "all",
                  "defaultNewItemMonitorOption": "all"}
        if voluto != esistente:
            arr.put(f"rootfolder/{esistente['id']}", voluto, "aggiornare la cartella della musica")
        return
    qualita = arr.get("qualityprofile")
    profilo_q = next((p for p in qualita if p["name"] == "Any"), qualita[0])
    arr.post(
        "rootfolder",
        {
            "name": "Musica",
            "path": CARTELLA_MUSICA,
            "defaultQualityProfileId": profilo_q["id"],
            "defaultMetadataProfileId": profilo_m,
            "defaultMonitorOption": "all",
            "defaultNewItemMonitorOption": "all",
            "defaultTags": [],
        },
        f"aggiungere la cartella {CARTELLA_MUSICA}",
    )


def configura(imp: Impostazioni, esito) -> None:
    arr = lidarr(imp)
    arr.attendi()
    # il profilo è un di più: se Lidarr lo rifiuta la configurazione va avanti (lo riprova Cerca al primo "Segui")
    profilo_m = None
    try:
        profilo_m = assicura_profilo_metadati(arr)
        ok(f"Profilo \"{PROFILO_METADATI}\": album ed EP dell'artista, senza raccolte e partecipazioni")
    except ErroreMediabox as exc:
        avviso(f"Lidarr non ha accettato il profilo \"{PROFILO_METADATI}\": {exc.cosa}")
    try:
        assicura_root_folder(arr, profilo_m)
    except ErroreMediabox as exc:
        if not any(r.get("path", "").rstrip("/") == CARTELLA_MUSICA for r in arr.get("rootfolder")):
            raise  # senza cartella della musica Lidarr non serve: questo sì che va detto
        avviso(f"Non ho aggiornato la cartella della musica in Lidarr: {exc.cosa}")
    ok(f"Cartella della musica: {CARTELLA_MUSICA}")
    arr.aggiorna_config("naming", NOMI)
    arr.aggiorna_config("mediamanagement", {"copyUsingHardlinks": True, "deleteEmptyFolders": True})
    ok("Rinomina attiva: Artista/Album (Anno)/NN - Brano")
    arr.assicura_da_schema(
        "downloadclient",
        "QBittorrent",
        "qBittorrent",
        campi_qbittorrent(imp, "musicCategory", "lidarr"),
        extra={"removeCompletedDownloads": True, "removeFailedDownloads": True, "priority": 1},
    )
    ok("qBittorrent collegato (categoria \"lidarr\")")
