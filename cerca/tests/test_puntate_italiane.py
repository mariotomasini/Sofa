import asyncio
import json

from app.config import Config
from app.db import Archivio
from app.puntate_italiane import (
    PuntateItaliane,
    da_annullare,
    in_altra_lingua,
    ricorda_titoli,
    scegli,
    titoli_ricordati,
)


def ris(id_, titolo, contenuto, seed=20, poche=False):
    return {"id": id_, "titolo": titolo, "contenuto": contenuto, "seed": seed, "protocollo": "torrent",
            "poche_fonti": poche}


def test_scegli_puntata_singola_solo_in_italiano_e_con_fonti():
    risultati = [
        ris("a", "The.Sea.Beyond.S05E01.1080p", "Stagione 5 · Episodio 1"),  # inglese
        ris("b", "Mare.Fuori.S05E01.iTALiAN.1080p", "Stagione 5 · Episodio 1", poche=True),  # senza fonti
        ris("c", "Mare.Fuori.S05E01.ITA.720p", "Stagione 5 · Episodio 1"),
        ris("d", "Mare.Fuori.S05E02.ITA.720p", "Stagione 5 · Episodio 2"),
    ]
    assert scegli(risultati, [(101, 5, 1)], "it", set()) == [(risultati[2], [101])]
    # un torrent già provato non si riprende
    assert scegli(risultati, [(101, 5, 1)], "it", {"c"}) == []


def test_scegli_stagione_intera_se_ne_mancano_piu_puntate():
    pacchetto = ris("s", "Mare.Fuori.S04.ITA.1080p", "Stagione 4")
    singola = ris("e", "Mare.Fuori.S04E03.ITA.1080p", "Stagione 4 · Episodio 3")
    scelti = scegli([singola, pacchetto], [(1, 4, 2), (2, 4, 3)], "it", set())
    assert scelti == [(pacchetto, [1, 2])]
    # con una sola puntata mancante, la puntata e non la stagione
    assert scegli([pacchetto, singola], [(2, 4, 3)], "it", set()) == [(singola, [2])]


def test_titoli_ricordati_italiano_prima(tmp_path):
    a = Archivio(tmp_path / "c.db")
    ricorda_titoli(a, 7, ["", "The Sea Beyond"])
    ricorda_titoli(a, 7, ["Mare fuori", "The Sea Beyond"])
    assert titoli_ricordati(a, 7) == ["Mare fuori", "The Sea Beyond"]
    assert titoli_ricordati(a, 8) == []


class FintaSerie:
    attivo = True

    async def _api(self, metodo, percorso, **kw):
        if percorso == "queue":
            return {"records": [{"episodeId": 3}], "totalRecords": 1}
        if percorso == "wanted/missing":
            serie = {"id": 7, "title": "The Sea Beyond", "alternateTitles": [],
                     "images": [{"coverType": "poster", "remoteUrl": "http://p/x.jpg"}]}
            return {"records": [
                {"id": 1, "seriesId": 7, "seasonNumber": 5, "episodeNumber": 1, "series": serie},
                {"id": 2, "seriesId": 7, "seasonNumber": 0, "episodeNumber": 1, "series": serie},  # speciale
                {"id": 3, "seriesId": 7, "seasonNumber": 5, "episodeNumber": 2, "series": serie},  # già in coda
            ], "totalRecords": 3}
        raise AssertionError(percorso)


class FintoProwlarr:
    def __init__(self):
        self.titoli = None

    async def cerca_serie(self, serie_id, titoli):
        self.titoli = titoli
        return {"risultati": [ris("x", "Mare.Fuori.S05E01.iTALiAN.1080p", "Stagione 5 · Episodio 1")]}

    def risultato_originale(self, serie_id, id_ris, tipo):
        return {"magnetUrl": "magnet:?xt=urn:btih:abc"}

    async def scarica_torrent(self, originale):
        return originale["magnetUrl"], None


class FintoDownload:
    def __init__(self):
        self.avviati = []

    async def da_torrent(self, **kw):
        self.avviati.append(kw)
        return 1


def test_giro_scarica_la_puntata_nuova_e_non_la_ripete(tmp_path, monkeypatch):
    monkeypatch.setenv("PROWLARR_API_KEY", "k")
    a = Archivio(tmp_path / "c.db")
    ricorda_titoli(a, 7, ["Mare fuori", "The Sea Beyond"])
    prowlarr, download = FintoProwlarr(), FintoDownload()
    p = PuntateItaliane(Config(), a, FintaSerie(), prowlarr, download)
    assert asyncio.run(p.giro()) == 1
    assert prowlarr.titoli[0] == "Mare fuori"
    kw = download.avviati[0]
    assert kw["serie"] == 7 and kw["magnet"].startswith("magnet:") and kw["poster"] == "http://p/x.jpg"
    assert kw["titolo"] == "Mare fuori · Stagione 5 · Episodio 1"
    assert "1" in json.loads(a.stato_leggi("puntate_italiane"))["avviate"]
    # al giro dopo la puntata è già avviata: niente doppioni
    assert asyncio.run(p.giro()) == 0 and len(download.avviati) == 1


# --- puntate che Sonarr sta scaricando in un'altra lingua ------------------------------------

def coda(id_voce, puntata, lingua, scaricato=0.3, hash_="h", stato="downloading"):
    return {"id": id_voce, "episodeId": puntata, "downloadId": hash_, "status": stato,
            "trackedDownloadState": "downloading", "size": 1000, "sizeleft": int(1000 * (1 - scaricato)),
            "languages": [{"name": lingua}] if lingua else [], "customFormats": []}


def test_in_altra_lingua():
    lingue = ("it", "en")
    assert in_altra_lingua(coda(1, 1, "English"), lingue)
    assert not in_altra_lingua(coda(1, 1, "Italian"), lingue)
    assert not in_altra_lingua(coda(1, 1, ""), lingue)  # lingua sconosciuta (un MULTi): non si tocca
    importando = {**coda(1, 1, "English"), "trackedDownloadState": "importPending"}
    assert not in_altra_lingua(importando, lingue)  # già scaricato: lo sostituirà dopo


def test_da_annullare_stagioni_intere_e_quasi_finiti():
    voci = [coda(10, 1, "English", hash_="a"),
            coda(11, 2, "English", hash_="b"), coda(12, 3, "English", hash_="b"),  # stagione: due puntate
            coda(13, 4, "English", hash_="c", scaricato=0.95)]  # quasi finito
    assert da_annullare(voci, {1, 2}) == [10]  # la stagione solo se le copre tutte
    assert da_annullare(voci, {1, 2, 3, 4}) == [10, 11, 12]  # il quasi finito si lascia arrivare


class SerieInDownload(FintaSerie):
    def __init__(self):
        self.tolte = []

    async def _api(self, metodo, percorso, **kw):
        if metodo == "DELETE":
            self.tolte.append((percorso, kw["params"]["blocklist"]))
            return None
        if percorso == "queue":
            return {"records": [coda(30, 3, "English")], "totalRecords": 1}
        if percorso == "wanted/missing":
            serie = {"id": 7, "title": "The Sea Beyond", "alternateTitles": [], "images": []}
            return {"records": [{"id": 3, "seriesId": 7, "seasonNumber": 5, "episodeNumber": 2, "series": serie}],
                    "totalRecords": 1}
        raise AssertionError(percorso)


class ProwlarrPuntata2(FintoProwlarr):
    async def cerca_serie(self, serie_id, titoli):
        return {"risultati": [ris("y", "Mare.Fuori.S05E02.iTALiAN.1080p", "Stagione 5 · Episodio 2")]}


def test_in_download_in_inglese_parte_quella_italiana_e_si_annulla_l_altra(tmp_path, monkeypatch):
    monkeypatch.setenv("PROWLARR_API_KEY", "k")
    a = Archivio(tmp_path / "c.db")
    serie, download = SerieInDownload(), FintoDownload()
    p = PuntateItaliane(Config(), a, serie, ProwlarrPuntata2(), download)
    assert asyncio.run(p.giro(solo_in_download=True)) == 1
    assert download.avviati[0]["titolo"].endswith("Stagione 5 · Episodio 2")
    assert serie.tolte == [("queue/30", "true")]


def test_giro_veloce_non_cerca_le_mancanti(tmp_path, monkeypatch):
    monkeypatch.setenv("PROWLARR_API_KEY", "k")
    a = Archivio(tmp_path / "c.db")
    download = FintoDownload()
    p = PuntateItaliane(Config(), a, FintaSerie(), FintoProwlarr(), download)
    assert asyncio.run(p.giro(solo_in_download=True)) == 0 and not download.avviati


# --- ricerca forzata di puntate già scaricate ---------------------------------------------

class SerieConFile:
    attivo = True

    def __init__(self):
        self.cercate = []

    async def _api(self, metodo, percorso, **kw):
        if percorso == "episode":
            return [{"id": 1, "seasonNumber": 5, "episodeNumber": 1, "hasFile": True},
                    {"id": 3, "seasonNumber": 5, "episodeNumber": 2, "hasFile": True},
                    {"id": 9, "seasonNumber": 5, "episodeNumber": 9, "hasFile": True}]
        if percorso == "series/7":
            return {"id": 7, "title": "The Sea Beyond", "alternateTitles": [], "images": []}
        raise AssertionError(percorso)

    async def scarica_puntate(self, ids):
        self.cercate.append(ids)


def test_forza_scarica_in_italiano_anche_se_gia_provato_e_il_resto_a_sonarr(tmp_path, monkeypatch):
    monkeypatch.setenv("PROWLARR_API_KEY", "k")
    a = Archivio(tmp_path / "c.db")
    a.stato_scrivi("puntate_italiane", json.dumps({"avviate": {}, "tentati": ["x"]}))  # già provato una volta
    serie, download = SerieConFile(), FintoDownload()
    p = PuntateItaliane(Config(), a, serie, FintoProwlarr(), download)
    messaggio = asyncio.run(p.forza(7, [1, 3]))
    assert len(download.avviati) == 1 and download.avviati[0]["serie"] == 7  # la 5×01 trovata in italiano
    assert serie.cercate == [[3]]  # la 5×02 no: la cerca Sonarr
    assert "1 puntate su 2" in messaggio


def test_forza_niente_in_italiano(tmp_path, monkeypatch):
    monkeypatch.setenv("PROWLARR_API_KEY", "k")
    serie, download = SerieConFile(), FintoDownload()
    p = PuntateItaliane(Config(), Archivio(tmp_path / "c.db"), serie, FintoProwlarr(), download)
    assert "non la trovo" in asyncio.run(p.forza(7, [9]))
    assert not download.avviati and serie.cercate == [[9]]
