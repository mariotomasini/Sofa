"""Cerca dentro Jellyfin: la pagina di Jellyfin con lo script e i titoli che non sono in libreria."""

import dataclasses
from types import SimpleNamespace

import httpx
from fastapi.testclient import TestClient

from app import in_jellyfin
from app.accesso import COOKIE, Accesso, percorso_libero
from app.config import Config
from app.main import app

PAGINA = "<!DOCTYPE html><html><head></head><body><div id=reactRoot></div></BODY></html>"


def test_script_aggiunto_una_volta_prima_di_body():
    p = in_jellyfin.con_script(PAGINA, "abc")
    assert p.count("jellyfin-cerca.js?v=abc") == 1
    assert p.index("jellyfin-cerca.js") < p.index("</BODY>")
    assert in_jellyfin.con_script(p, "abc") == p
    assert in_jellyfin.con_script("<p>senza body</p>", "x").endswith("</script>")


def test_fuori_libreria_toglie_quello_che_hai():
    film = [
        {"id": 1, "titolo": "Ce l'ho", "poster": "p1", "anno": 1999},
        {"id": 2, "titolo": "Da scaricare", "poster": "p2", "anno": 2001, "trama": "lunga"},
        {"id": 3, "titolo": "Senza locandina", "poster": None},
    ]
    assert in_jellyfin.fuori_libreria(film, {1}) == [{"id": 2, "titolo": "Da scaricare", "anno": 2001, "poster": "p2"}]
    tanti = [{"id": i, "titolo": f"T{i}", "poster": "p"} for i in range(30)]
    assert len(in_jellyfin.fuori_libreria(tanti, set())) == in_jellyfin.MASSIMO


def test_serie_con_gli_id_giusti():
    tmdb = {"id": 5, "titolo": "Serie", "poster": "p", "serie": True, "imdb_id": "tt1", "tvdb": 9}
    tvmaze = {"id": 5, "titolo": "Altra", "poster": "p", "serie": True, "generi_tvmaze": ["Drama"], "tvdb": 7}
    # l'id di TVmaze non è di TMDB: non va confrontato con la libreria né mandato come tmdb
    a, b = in_jellyfin.fuori_libreria([tmdb, tvmaze], {5}, serie=True) + [None]
    assert a["titolo"] == "Altra" and a["tmdb"] is None and a["tvdb"] == 7 and b is None
    assert in_jellyfin.scheda(tmdb) == {"id": 5, "titolo": "Serie", "poster": "p", "serie": True,
                                        "imdb": "tt1", "tvdb": 9, "tmdb": 5}


def test_pagina_di_jellyfin_libera_ma_api_no():
    assert percorso_libero("/jellyfin/web/") and percorso_libero("/jellyfin/web/index.html")
    assert not percorso_libero("/api/jellyfin/cerca")


def servizi_finti(tmp_path, spento=False):
    def jellyfin(r: httpx.Request) -> httpx.Response:
        if spento:
            raise httpx.ConnectError("spento")
        if r.url.path == "/jellyfin/web/index.html":
            return httpx.Response(200, text=PAGINA)
        return httpx.Response(404)

    async def cerca(q):
        return [{"id": 1, "titolo": "Matrix", "poster": "p"}, {"id": 2, "titolo": "Matrix Reloaded", "poster": "p"}]

    async def in_libreria(tipo):
        return {1}

    config = dataclasses.replace(Config(), jellyfin_url="http://jellyfin:8096/jellyfin", sonarr_url="")
    return SimpleNamespace(config=config, accesso=Accesso(tmp_path),
                           client=httpx.AsyncClient(transport=httpx.MockTransport(jellyfin)),
                           tmdb=SimpleNamespace(cerca=cerca), jellyfin=SimpleNamespace(tmdb_in_libreria=in_libreria))


def test_pagina_di_jellyfin_con_lo_script(tmp_path):
    app.state.servizi = servizi_finti(tmp_path)
    r = TestClient(app).get("/jellyfin/web/index.html")
    assert r.status_code == 200 and "jellyfin-cerca.js" in r.text and r.headers["cache-control"] == "no-cache"
    # Jellyfin spento: 502, così Caddy passa la pagina originale
    app.state.servizi = servizi_finti(tmp_path, spento=True)
    assert TestClient(app).get("/jellyfin/web/").status_code == 502


def test_api_solo_quello_che_manca(tmp_path):
    app.state.servizi = s = servizi_finti(tmp_path)
    c = TestClient(app)
    assert c.get("/api/jellyfin/cerca", params={"q": "matrix"}).status_code == 401
    c.cookies.set(COOKIE, s.accesso.cookie({"id": "b" * 32, "nome": "Mario", "admin": False}))
    r = c.get("/api/jellyfin/cerca", params={"q": "matrix"})
    assert r.json() == {"film": [{"id": 2, "titolo": "Matrix Reloaded", "poster": "p"}], "serie": []}
    assert c.get("/api/jellyfin/cerca", params={"q": " m "}).json() == {"film": [], "serie": []}
