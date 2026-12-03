"""'Segui l'artista': Lidarr scarica tutti i suoi album ed EP, non i dischi dove è solo ospite."""

import asyncio
import json
from types import SimpleNamespace

import httpx

from app.musica import PROFILO_DISCHI, Musica, profilo_dischi

STANDARD = {
    "id": 1, "name": "Standard",
    "primaryAlbumTypes": [{"albumType": {"id": i, "name": n}, "allowed": n == "Album"}
                          for i, n in enumerate(["Album", "EP", "Single", "Broadcast", "Other"])],
    "secondaryAlbumTypes": [{"albumType": {"id": i, "name": n}, "allowed": True}
                            for i, n in enumerate(["Studio", "Compilation", "Soundtrack", "Live", "Remix"])],
    "releaseStatuses": [{"releaseStatus": {"id": i, "name": n}, "allowed": n == "Official"}
                        for i, n in enumerate(["Official", "Promotion", "Bootleg"])],
}


def ammessi(profilo, campo, chiave):
    return {v[chiave]["name"] for v in profilo[campo] if v["allowed"]}


def test_profilo_solo_i_suoi_dischi():
    p = profilo_dischi(STANDARD)
    assert p["name"] == PROFILO_DISCHI
    assert ammessi(p, "primaryAlbumTypes", "albumType") == {"Album", "EP"}
    assert ammessi(p, "secondaryAlbumTypes", "albumType") == {"Studio"}  # niente raccolte, colonne sonore, live…
    assert ammessi(p, "releaseStatuses", "releaseStatus") == {"Official"}


class LidarrFinto:
    def __init__(self, artisti=(), album=()):
        self.profili = [dict(STANDARD)]
        self.artisti = list(artisti)
        self.album = list(album)
        self.chiamate = []

    def __call__(self, req: httpx.Request) -> httpx.Response:
        percorso = req.url.path.removeprefix("/lidarr/api/v1/")
        corpo = json.loads(req.content) if req.content else None
        self.chiamate.append((req.method, percorso, corpo))
        if percorso == "metadataprofile" and req.method == "GET":
            return httpx.Response(200, json=self.profili)
        if percorso == "metadataprofile" and req.method == "POST":
            self.profili.append({**corpo, "id": 7})
            return httpx.Response(201, json={**corpo, "id": 7})
        if percorso == "artist" and req.method == "GET":
            return httpx.Response(200, json=self.artisti)
        if percorso == "artist/lookup":
            return httpx.Response(200, json=[{"artistName": "Mina", "foreignArtistId": "mb-1"}])
        if percorso == "rootfolder":
            return httpx.Response(200, json=[{"path": "/data/media/musica", "defaultQualityProfileId": 2,
                                              "defaultMetadataProfileId": 1}])
        if percorso == "album":
            return httpx.Response(200, json=self.album)
        return httpx.Response(201 if req.method == "POST" else 202, json={})


def musica(finto):
    config = SimpleNamespace(lidarr_url="http://lidarr:8686/lidarr", lidarr_chiave="x")
    client = httpx.AsyncClient(transport=httpx.MockTransport(finto))
    return Musica(config, None, client, None)


def test_segui_un_artista_nuovo_scarica_tutti_i_suoi_dischi():
    finto = LidarrFinto()
    messaggio = asyncio.run(musica(finto).aggiungi_a_lidarr("mb-1"))
    aggiunto = next(c for m, p, c in finto.chiamate if m == "POST" and p == "artist")
    assert aggiunto["addOptions"] == {"monitor": "all", "searchForMissingAlbums": True}
    assert aggiunto["monitorNewItems"] == "all"
    assert aggiunto["metadataProfileId"] == 7  # il profilo "Solo i suoi dischi", creato apposta
    assert "tutti i suoi album" in messaggio


def test_segui_di_nuovo_chi_aveva_solo_l_ultimo_album():
    gia = {"id": 5, "artistName": "Mina", "foreignArtistId": "mb-1", "monitored": True,
           "monitorNewItems": "none", "metadataProfileId": 1}
    finto = LidarrFinto(artisti=[gia], album=[{"id": 10, "monitored": True}, {"id": 11, "monitored": False}])
    asyncio.run(musica(finto).aggiungi_a_lidarr("mb-1"))
    put_artista = next(c for m, p, c in finto.chiamate if m == "PUT" and p == "artist/5")
    assert put_artista["monitorNewItems"] == "all" and put_artista["metadataProfileId"] == 7
    assert ("PUT", "album/monitor", {"albumIds": [11], "monitored": True}) in finto.chiamate
    assert ("POST", "command", {"name": "ArtistSearch", "artistId": 5}) in finto.chiamate
    assert not any(m == "POST" and p == "artist" for m, p, _ in finto.chiamate)
