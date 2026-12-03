"""Le app di musica (Arpeggi, Amperfy…) trovano e scaricano anche quello che a casa non c'è."""

import xml.etree.ElementTree as ET
from types import SimpleNamespace

import httpx
from starlette.applications import Starlette
from starlette.routing import Route
from starlette.testclient import TestClient

from app.fuori_catalogo import MASSIMO, SEGNO, FuoriCatalogo, contiene, id_altri, pertinenti
from app.fuori_catalogo import testo_da_id as ricerca_da_id

ND = "http://navidrome:4533/navidrome/rest"
CASA = {"status": "ok", "version": "1.16.1", "searchResult3": {
    "song": [{"id": "s1", "title": "Almeno tu nell'universo", "artist": "Mia Martini", "album": "Raccolta"}],
    "album": [], "artist": [{"id": "a1", "name": "Mia Martini"}]}}
BRANO = {"id": 5, "titolo": "Gli uomini non cambiano", "artista": "Mia Martini", "artista_id": 9,
         "album": "Lacrime", "album_id": 77, "durata": 280}


class DeezerFinto:
    async def cerca(self, testo, quanti=10):
        return {"artisti": [{"id": 9, "nome": "Mia Martini"}, {"id": 10, "nome": "Loredana Bertè"}],
                "brani": [{**BRANO, "id": 4, "titolo": "Almeno tu nell'universo"}, BRANO,
                          {**BRANO, "id": 6, "titolo": "Beast", "artista": "Mia X", "album": "Unlady Like"}],
                "album": [{"id": 77, "titolo": "Lacrime", "artista": "Mia Martini", "artista_id": 9, "anno": "1992",
                           "uscita": "1992-03-01"}]}

    async def pagina_album(self, n):
        return {"id": n, "titolo": "Lacrime", "artista": "Mia Martini", "artista_id": 9, "anno": "1992",
                "uscita": "1992-03-01", "brani": [{**BRANO, "numero": 1}]}


def prepara(utente_valido=True):
    chiamate, scaricati = [], []

    def navidrome(req: httpx.Request) -> httpx.Response:
        chiamate.append((req.url.path.rsplit("/", 1)[-1], dict(req.url.params)))
        if req.url.path.endswith("/ping"):
            return httpx.Response(200, json={"subsonic-response": {"status": "ok"} if utente_valido else {
                "status": "failed", "error": {"code": 40, "message": "Wrong username or password"}}})
        if req.url.path.endswith("/search3"):
            return httpx.Response(200, json={"subsonic-response": CASA})
        return httpx.Response(200, headers={"content-type": "application/json"},
                              stream=httpx.ByteStream(b'{"subsonic-response": {"status": "ok"}}'))

    async def brano(n):
        scaricati.append(("brano", n))

    async def album(n):
        scaricati.append(("album", n))

    fc = FuoriCatalogo(SimpleNamespace(navidrome_url="http://navidrome:4533"),
                       httpx.AsyncClient(transport=httpx.MockTransport(navidrome)), DeezerFinto(),
                       SimpleNamespace(brano=brano, album=album), None)

    async def rotta(request):
        return await fc.gestisci(request, request.path_params["metodo"])

    app = Starlette(routes=[Route("/subsonic/rest/{metodo}", rotta, methods=["GET", "POST"])])
    return TestClient(app), chiamate, scaricati


AUTH = {"u": "mario", "t": "x", "s": "y", "v": "1.16.1", "c": "Arpeggi"}


def test_la_ricerca_aggiunge_quello_che_a_casa_non_c_e():
    client, _, _ = prepara()
    r = client.get("/subsonic/rest/search3", params={**AUTH, "f": "json", "query": "mia martini"}).json()
    risultato = r["subsonic-response"]["searchResult3"]
    titoli = [s["title"] for s in risultato["song"]]
    assert titoli == ["Almeno tu nell'universo", SEGNO + "Gli uomini non cambiano"]  # quello di casa una volta sola
    assert [a["name"] for a in risultato["artist"]] == ["Mia Martini"]  # Loredana Bertè non c'entra
    assert [a["id"] for a in risultato["album"]] == ["dza-77", id_altri("mia martini")]


def test_solo_risultati_pertinenti_e_pochi():
    assert contiene(["mia", "mart"], "Mia Martini", "Minuetto")
    assert not contiene(["mia", "martini"], "Mia X", "Beast")
    tanti = {"brani": [{"id": i, "titolo": f"Brano {i}", "artista": "Mina"} for i in range(10)]
             + [{"id": 99, "titolo": "Minuetto", "artista": "Mia Martini"}]}
    scelti, altri = pertinenti("mina", tanti)
    assert len(scelti["brani"]) == MASSIMO["brani"] and altri
    assert all(b["artista"] == "Mina" for b in scelti["brani"])


def test_altri_risultati_mostra_tutto_prima_i_pertinenti():
    client, _, _ = prepara()
    assert ricerca_da_id(id_altri("mia martini")) == "mia martini"
    r = client.get("/subsonic/rest/getAlbum", params={**AUTH, "f": "json", "id": id_altri("mia martini")}).json()
    album = r["subsonic-response"]["album"]
    assert album["name"] == SEGNO + "Altri risultati per «mia martini»"
    assert [s["id"] for s in album["song"]] == ["dzt-4", "dzt-5", "dzt-6"]  # anche Mia X, in fondo


def test_xml_per_le_app_che_non_usano_json():
    client, _, _ = prepara()
    r = client.get("/subsonic/rest/search3.view", params={**AUTH, "query": "mia martini"})
    radice = ET.fromstring(r.content)
    ns = {"s": "http://subsonic.org/restapi"}
    assert radice.get("status") == "ok"
    assert [s.get("id") for s in radice.findall("s:searchResult3/s:song", ns)] == ["s1", "dzt-5"]


def test_la_sincronizzazione_della_libreria_resta_quella_di_casa():
    client, _, _ = prepara()
    r = client.get("/subsonic/rest/search3", params={**AUTH, "f": "json", "query": '""', "songOffset": "0"}).json()
    assert len(r["subsonic-response"]["searchResult3"]["song"]) == 1


def test_album_fuori_catalogo_e_cuore_che_scarica():
    client, chiamate, scaricati = prepara()
    album = client.get("/subsonic/rest/getAlbum", params={**AUTH, "f": "json", "id": "dza-77"}).json()
    assert album["subsonic-response"]["album"]["song"][0]["id"] == "dzt-5"
    client.get("/subsonic/rest/star", params={**AUTH, "f": "json", "id": "dzt-5"})
    client.get("/subsonic/rest/star", params={**AUTH, "f": "json", "albumId": "dza-77"})
    assert scaricati == [("brano", 5), ("album", 77)]
    # il cuore su un brano di casa va a Navidrome come sempre
    client.get("/subsonic/rest/star", params={**AUTH, "f": "json", "id": "s1"})
    assert chiamate[-1][0] == "star" and chiamate[-1][1]["id"] == "s1"


def test_senza_un_utente_di_casa_non_si_scarica_niente():
    client, _, scaricati = prepara(utente_valido=False)
    r = client.get("/subsonic/rest/star", params={**AUTH, "f": "json", "id": "dzt-5"}).json()
    assert r["subsonic-response"]["status"] == "failed"
    assert not scaricati


def test_download_dall_app_scarica_a_casa_e_non_salva_l_anteprima():
    client, _, scaricati = prepara()
    for _ in range(3):  # l'app riprova: a casa parte una volta sola
        r = client.get("/subsonic/rest/download", params={**AUTH, "f": "json", "id": "dzt-5"})
        assert r.headers["content-type"].startswith("application/json")  # niente mp3 da salvare
        assert r.json()["subsonic-response"]["error"]["code"] == 70
    client.get("/subsonic/rest/download", params={**AUTH, "f": "json", "id": "dza-77"})
    assert scaricati == [("brano", 5), ("album", 77)]


def test_download_dall_app_senza_utente_di_casa_non_parte():
    client, _, scaricati = prepara(utente_valido=False)
    client.get("/subsonic/rest/download", params={**AUTH, "f": "json", "id": "dzt-5"})
    assert not scaricati
