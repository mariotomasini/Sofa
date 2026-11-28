"""Test dei suggerimenti musicali, del controllo del disco e della pulizia."""

import os
import time
from pathlib import Path

from app.musica import interpreta_tendenze, normalizza, unisci_simili
from app.pulizia import Pulizia, protetto, trova_abbandonati
from app.stato import messaggio_disco

# --- musica ---------------------------------------------------------------------------


def test_normalizza_nomi_artisti():
    assert normalizza("The Beatles") == "beatles"
    assert normalizza("Måneskin") == "maneskin"
    assert normalizza("AC/DC") == "ac dc"


def test_simili_a_piu_artisti_salgono_e_quelli_in_libreria_spariscono():
    risposte = {
        "Nirvana": [
            {"artist_mbid": "a", "name": "Pearl Jam", "score": 100},
            {"artist_mbid": "b", "name": "Soundgarden", "score": 80},
            {"artist_mbid": "c", "name": "Foo Fighters", "score": 60},
        ],
        "Alice in Chains": [
            {"artist_mbid": "b", "name": "Soundgarden", "score": 50},
            {"artist_mbid": "d", "name": "Stone Temple Pilots", "score": 40},
        ],
    }
    risultato = unisci_simili(risposte, da_escludere={"foo fighters"})
    nomi = [r["nome"] for r in risultato]
    assert nomi[0] == "Soundgarden"  # simile a entrambi
    assert "Foo Fighters" not in nomi  # già in libreria
    assert risultato[0]["simile_a"] == ["Nirvana", "Alice in Chains"]


def test_tendenze_segna_quelli_gia_in_libreria():
    dati = {"payload": {"artists": [
        {"artist_mbid": "x", "artist_name": "BTS", "listen_count": 500},
        {"artist_mbid": "y", "artist_name": "Måneskin", "listen_count": 300},
        {"artist_mbid": None, "artist_name": "Senza id", "listen_count": 1},
    ]}}
    risultato = interpreta_tendenze(dati, {"maneskin"})
    assert [(r["nome"], r["in_libreria"]) for r in risultato] == [("BTS", False), ("Måneskin", True)]


# --- disco -------------------------------------------------------------------------------


def test_messaggio_disco():
    msg = messaggio_disco({"libero": 50 * 1024**3, "libero_percento": 4.6})
    assert "restano 50 GB (5%)" in msg and "mediabox impostazioni" in msg


# --- pulizia -------------------------------------------------------------------------------


def _vecchio(percorso, giorni):
    t = time.time() - giorni * 86400
    os.utime(percorso, (t, t))


def test_trova_abbandonati_rispetta_download_in_uso_e_recenti(tmp_path):
    dl = tmp_path / "downloads"
    (dl / "cerca" / "Vecchio (1990)").mkdir(parents=True)
    (dl / "cerca" / "Vecchio (1990)" / "film.mkv.part").write_bytes(b"x" * 100)
    (dl / "manuale").mkdir()
    (dl / "manuale" / "in_uso.mkv").write_bytes(b"y" * 10)
    (dl / "manuale" / "recente.mkv").write_bytes(b"z" * 10)
    vecchia = dl / "cerca" / "Vecchio (1990)"
    for p in (vecchia / "film.mkv.part", vecchia, dl / "manuale" / "in_uso.mkv"):
        _vecchio(p, 30)
    in_uso = {str(dl / "manuale" / "in_uso.mkv")}
    trovati = trova_abbandonati(dl, in_uso, time.time())
    assert [t["nome"] for t in trovati] == ["Vecchio (1990)"]
    assert trovati[0]["dimensione"] == 100 and trovati[0]["giorni"] >= 29


def test_protetto():
    in_uso = {"/data/downloads/cerca/A/film.mkv"}
    assert protetto(Path("/data/downloads/cerca/A"), in_uso)  # contiene un file in uso
    assert not protetto(Path("/data/downloads/cerca/B"), in_uso)


def test_la_pulizia_non_tocca_mai_film_ed_episodi(tmp_path):
    """Si tolgono da soli solo i download abbandonati: la libreria, anche già vista, resta."""
    import asyncio
    from types import SimpleNamespace

    download = tmp_path / "downloads"
    (download / "cerca").mkdir(parents=True)
    abbandonato = download / "cerca" / "vecchio.mkv"
    abbandonato.write_bytes(b"x" * 10)
    vecchio = time.time() - 30 * 86400
    os.utime(abbandonato, (vecchio, vecchio))
    film = tmp_path / "film" / "Visto (2000)" / "visto.mkv"
    film.parent.mkdir(parents=True)
    film.write_bytes(b"x" * 10)
    os.utime(film, (vecchio, vecchio))

    class Qbit:
        async def tutti(self):
            return []

    class Archivio:
        registro: list = []

        def elenco_download(self, _n):
            return []

        def registra_pulizia(self, cosa, dimensione, motivo):
            self.registro.append(cosa)

    class Avvisi:
        async def notifica(self, *_a):
            pass

    config = SimpleNamespace(cartella_download=download, indirizzo_pubblico="", root_path="")
    esito = asyncio.run(Pulizia(config, Archivio(), Qbit(), Avvisi()).libera("prova"))
    assert esito["tolti"] == 1
    assert not abbandonato.exists()
    assert film.exists()


# --- disco lento (Windows) --------------------------------------------------------------

def test_disco_lento_non_blocca_le_pagine(monkeypatch):
    """Se misurare lo spazio si pianta, le pagine usano l'ultima misura e Cerca resta libero."""
    import asyncio
    import threading
    from types import SimpleNamespace

    from app import stato

    sblocca = threading.Event()

    def spazio_piantato(_percorso):
        sblocca.wait(5)
        return {"totale": 100, "libero": 50, "usato": 50, "libero_percento": 50.0}

    monkeypatch.setattr(stato, "spazio", spazio_piantato)
    monkeypatch.setattr(stato, "TEMPO_DISCO", 0.2)
    config = SimpleNamespace(cartella_download=Path("/data/downloads"), soglia_disco=10)
    disco = stato.ControlloDisco(config, archivio=None, avvisami=None)

    async def prova():
        inizio = time.monotonic()
        info = await disco.aggiorna()
        assert time.monotonic() - inizio < 1  # non aspetta il disco
        assert info == {"disponibile": False}
        assert disco.stato() == {"disponibile": False}  # le pagine non toccano il disco
        sblocca.set()
        await asyncio.sleep(0.1)
        info = await disco.aggiorna()  # riusa la misura rimasta in corso
        assert info["disponibile"] and info["libero_percento"] == 50.0

    asyncio.run(prova())
