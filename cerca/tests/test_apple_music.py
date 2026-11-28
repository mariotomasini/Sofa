"""Importare una playlist di Apple Music dal link di condivisione."""

import asyncio
import json
from pathlib import Path

import httpx
import pytest

from app.apple_music import id_link, leggi_pagina
from app.config import Config
from app.db import Archivio
from app.importa_musica import ImportaMusica
from app.rete import ErroreServizio

LINK = "https://music.apple.com/it/playlist/brani-preferiti/pl.u-WMUdxLP1re"


def pagina_apple(nome="Favorite Songs", brani=None, totale=None):
    """La pagina di Apple Music ridotta all'osso, con la stessa struttura di quella vera."""
    brani = brani or [("Te Imagino", "Myke Towers", "Te Imagino - Single"),
                      ("No contest", "Miyagi & Эндшпиль", "ANABIOS"),
                      ("Te Imagino", "Myke Towers", "Te Imagino - Single")]
    elementi = [{"id": f"track-lockup - pl.u-x - {i}", "title": t, "artistName": a, "duration": 180000,
                 "subtitleLinks": [{"title": a}], "tertiaryLinks": [{"title": al}]}
                for i, (t, a, al) in enumerate(brani)]
    dati = {"data": [{"data": {"sections": [
        {"id": "header", "itemKind": "containerDetailHeaderLockup",
         "items": [{"title": nome, "trackCount": totale or len(brani)}]},
        {"id": "tracks", "itemKind": "trackLockup", "items": elementi},
    ]}}]}
    return ('<html><script type="application/json" id="serialized-server-data">'
            + json.dumps(dati, ensure_ascii=False) + "</script></html>")


def test_link_valido_e_no():
    assert id_link(LINK) == ("it", "pl.u-WMUdxLP1re")
    assert id_link("https://music.apple.com/us/playlist/pl.f4d106fed2bd41149aaacabb233eb5eb?l=en")[1] \
        == "pl.f4d106fed2bd41149aaacabb233eb5eb"
    for sbagliato in ("https://open.spotify.com/playlist/123", "https://music.apple.com/it/album/x/6823686091",
                      "https://music.apple.com.truffa.example/it/playlist/x/pl.u-1"):
        with pytest.raises(ErroreServizio):
            id_link(sbagliato)


def test_legge_la_pagina():
    p = leggi_pagina(pagina_apple())
    assert p["nome"] == "Brani preferiti" and p["totale"] == 3  # il nome che si vede nell'app in italiano
    assert p["brani"][1] == {"titolo": "No contest", "artista": "Miyagi & Эндшпиль", "album": "ANABIOS"}
    assert leggi_pagina(pagina_apple("Estate"))["nome"] == "Estate"
    with pytest.raises(ErroreServizio):
        leggi_pagina("<html>playlist privata</html>")


def importatore(tmp_path: Path, risposta: httpx.Response) -> tuple[ImportaMusica, list]:
    richieste = []

    def gestore(r: httpx.Request) -> httpx.Response:
        richieste.append(r)
        return risposta

    client = httpx.AsyncClient(transport=httpx.MockTransport(gestore))
    config = Config(navidrome_url="http://navidrome:4533", utente="admin", password="x")
    return ImportaMusica(config, Archivio(tmp_path / "cerca.db"), client, None, None), richieste


def test_importa_dal_link(tmp_path):
    imp, richieste = importatore(tmp_path, httpx.Response(200, text=pagina_apple()))
    anna = {"id": "u-anna", "nome": "Anna", "admin": False}
    r = asyncio.run(imp.nuova_da_link(anna, LINK))
    # i doppioni si tolgono; i "Brani preferiti" diventano preferiti; per cercare basta il primo artista
    assert (r["nome"], r["tipo"], r["totale"], r["utente"]) == ("Brani preferiti", "preferiti", 2, "Anna")
    lavoro = imp._lavori()[0]
    assert [b["artista"] for b in lavoro["brani"]] == ["Myke Towers", "Miyagi"]
    assert str(richieste[0].url) == "https://music.apple.com/it/playlist/pl.u-WMUdxLP1re"
    # la stessa playlist mentre la sto ancora importando: no; un'altra persona sì
    with pytest.raises(ErroreServizio, match="Sto già importando"):
        asyncio.run(imp.nuova_da_link(anna, LINK))
    asyncio.run(imp.nuova_da_link({"id": "u-luca", "nome": "Luca", "admin": False}, LINK))
    assert len(imp.elenco(anna)) == 1 and len(imp.elenco(None)) == 2


def test_link_che_non_esiste_e_navidrome_spento(tmp_path):
    imp, _ = importatore(tmp_path, httpx.Response(404))
    with pytest.raises(ErroreServizio, match="non esiste"):
        asyncio.run(imp.nuova_da_link(None, LINK))
    spento = ImportaMusica(Config(navidrome_url=""), Archivio(tmp_path / "altro.db"), None, None, None)
    with pytest.raises(ErroreServizio, match="spento"):
        asyncio.run(spento.nuova_da_link(None, LINK))
