import asyncio
import json

from app.config import Config
from app.db import Archivio
from app.puntate_italiane import (
    MAX_SERIE_DA_MIGLIORARE,
    PuntateItaliane,
    da_annullare,
    file_in_altra_lingua,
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


def test_scegli_gruppo_di_puntate_solo_se_le_comprende_tutte():
    gruppo = ris("g", "Law.and.Order.Organized.Crime.S03E01-22.ITA", "Stagione 3 · Episodi 1–22")
    meta = ris("m", "Law.and.Order.Organized.Crime.S03E01-10.ITA", "Stagione 3 · Episodi 1–10")
    mancanti = [(1, 3, 1), (2, 3, 15)]
    assert scegli([meta, gruppo], mancanti, "it", set()) == [(gruppo, [1, 2])]
    # un gruppo non è la puntata singola che ha all'inizio
    assert scegli([meta], [(1, 3, 1)], "it", set()) == []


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


# --- puntate già scaricate in un'altra lingua -----------------------------------------------

def file_ep(lingua_formato=None, lingue=(), tracce=""):
    return {"customFormats": [{"name": f"Lingua · {lingua_formato}"}] if lingua_formato else [],
            "languages": [{"name": x} for x in lingue], "mediaInfo": {"audioLanguages": tracce}}


def test_file_in_altra_lingua():
    lingue = ("it", "es", "en")
    assert file_in_altra_lingua(file_ep("Inglese"), lingue)
    assert file_in_altra_lingua(file_ep(lingue=["English"]), lingue)
    assert not file_in_altra_lingua(file_ep("Italiano"), lingue)
    assert not file_in_altra_lingua(file_ep("Inglese", tracce="eng/ita"), lingue)  # le tracce vere contano
    assert not file_in_altra_lingua(file_ep(), lingue)  # lingua sconosciuta: non si tocca
    assert not file_in_altra_lingua(None, lingue)


class SerieDaMigliorare:
    """Yaga: tre puntate scaricate (due in inglese, una in italiano a 720p); Mare fuori: una nuova."""
    attivo = True

    def __init__(self, mancanti=True):
        self.mancanti = mancanti
        self.chieste = []

    async def _api(self, metodo, percorso, **kw):
        self.chieste.append(percorso)
        yaga = {"id": 8, "title": "Yaga", "alternateTitles": [], "images": []}
        mare = {"id": 7, "title": "The Sea Beyond", "alternateTitles": [], "images": []}
        if percorso == "queue":
            return {"records": [], "totalRecords": 0}
        if percorso == "wanted/missing":
            righe = [{"id": 1, "seriesId": 7, "seasonNumber": 5, "episodeNumber": 1, "series": mare}]
            return {"records": righe if self.mancanti else [], "totalRecords": len(righe) if self.mancanti else 0}
        if percorso == "wanted/cutoff":
            assert kw["params"]["includeEpisodeFile"] == "true"
            return {"records": [
                {"id": 21, "seriesId": 8, "seasonNumber": 1, "episodeNumber": 1, "series": yaga,
                 "episodeFile": file_ep("Inglese")},
                {"id": 22, "seriesId": 8, "seasonNumber": 1, "episodeNumber": 2, "series": yaga,
                 "episodeFile": file_ep(lingue=["English"])},
                {"id": 23, "seriesId": 8, "seasonNumber": 1, "episodeNumber": 3, "series": yaga,
                 "episodeFile": file_ep("Italiano")},  # già in italiano, manca solo il 1080p: non si cerca
            ], "totalRecords": 3}
        raise AssertionError(percorso)


class ProwlarrYaga(FintoProwlarr):
    def __init__(self):
        super().__init__()
        self.cercate = []

    async def cerca_serie(self, serie_id, titoli):
        self.cercate.append(serie_id)
        if serie_id != 8:
            return {"risultati": []}
        return {"risultati": [
            ris("p", "Yaga.S01.iTALiAN.1080p", "Stagione 1"),
            ris("q", "Yaga.S01E03.iTALiAN.1080p", "Stagione 1 · Episodio 3"),
        ]}


def test_giro_cerca_anche_le_puntate_gia_scaricate_in_un_altra_lingua(tmp_path, monkeypatch):
    monkeypatch.setenv("PROWLARR_API_KEY", "k")
    a = Archivio(tmp_path / "c.db")
    serie, prowlarr, download = SerieDaMigliorare(), ProwlarrYaga(), FintoDownload()
    p = PuntateItaliane(Config(), a, serie, prowlarr, download)
    assert asyncio.run(p.giro(da_migliorare=True)) == 1
    assert prowlarr.cercate == [7, 8]  # prima le puntate nuove, poi quelle da migliorare
    assert download.avviati[0]["titolo"] == "Yaga · Stagione 1"  # la stagione: mancano la 1 e la 2
    stato = json.loads(a.stato_leggi("puntate_italiane"))
    assert {"21", "22"} <= set(stato["avviate"]) and "23" not in stato["avviate"]
    assert "8" in stato["migliorate"]
    # al giro dopo sono già avviate: niente doppioni
    assert asyncio.run(p.giro(da_migliorare=True)) == 0 and len(download.avviati) == 1


def test_giro_normale_non_guarda_le_puntate_da_migliorare(tmp_path, monkeypatch):
    monkeypatch.setenv("PROWLARR_API_KEY", "k")
    serie = SerieDaMigliorare()
    p = PuntateItaliane(Config(), Archivio(tmp_path / "c.db"), serie, ProwlarrYaga(), FintoDownload())
    asyncio.run(p.giro())
    asyncio.run(p.giro(solo_in_download=True, da_migliorare=True))
    assert "wanted/cutoff" not in serie.chieste


class SerieMolteDaMigliorare(SerieDaMigliorare):
    async def _api(self, metodo, percorso, **kw):
        if percorso == "wanted/cutoff":
            righe = [{"id": 100 + i, "seriesId": 100 + i, "seasonNumber": 1, "episodeNumber": 1,
                      "series": {"id": 100 + i, "title": f"Serie {i}", "alternateTitles": [], "images": []},
                      "episodeFile": file_ep("Inglese")} for i in range(MAX_SERIE_DA_MIGLIORARE + 3)]
            return {"records": righe, "totalRecords": len(righe)}
        return await super()._api(metodo, percorso, **kw)


def test_le_serie_da_migliorare_si_cercano_a_turno(tmp_path, monkeypatch):
    monkeypatch.setenv("PROWLARR_API_KEY", "k")
    prowlarr = ProwlarrYaga()
    p = PuntateItaliane(Config(), Archivio(tmp_path / "c.db"), SerieMolteDaMigliorare(mancanti=False),
                        prowlarr, FintoDownload())
    asyncio.run(p.giro(da_migliorare=True))
    primo = list(prowlarr.cercate)
    assert len(primo) == MAX_SERIE_DA_MIGLIORARE
    prowlarr.cercate.clear()
    asyncio.run(p.giro(da_migliorare=True))
    assert prowlarr.cercate[:3] == [100 + i for i in range(MAX_SERIE_DA_MIGLIORARE, MAX_SERIE_DA_MIGLIORARE + 3)]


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


# --- anime numerati di fila e ricerca chiesta a Sonarr ------------------------------------------

def test_numero_assoluto_degli_anime():
    from app.prowlarr import numero_assoluto

    assert numero_assoluto("Yomi no Tsugai - 02 [ITA] (1080p)") == 2
    assert numero_assoluto("[SubsPlease] Yomi no Tsugai - 13v2 (1080p) [ABCD].mkv") == 13
    assert numero_assoluto("One Piece Ep 1071 ITA") == 1071
    assert numero_assoluto("Yomi no Tsugai (2026) - 03 ITA") == 3  # l'anno non è una puntata
    assert numero_assoluto("Mare.Fuori.S05E01.ITA") is None  # con la stagione vale quella
    assert numero_assoluto("Yomi no Tsugai - 1080p ITA") is None
    assert numero_assoluto("Yomi no Tsugai ITA") is None


def test_scegli_anime_numerato_di_fila():
    da_fila = {**ris("a", "Yomi no Tsugai - 02 [ITA] (1080p)", ""), "assoluto": 2}
    altra = {**ris("b", "Yomi no Tsugai - 03 [ITA] (1080p)", ""), "assoluto": 3}
    # (id puntata, stagione, numero, numero assoluto)
    assert scegli([altra, da_fila], [(31, 1, 2, 2)], "it", set()) == [(da_fila, [31])]
    # senza numero assoluto conosciuto non si indovina
    assert scegli([da_fila], [(31, 1, 2)], "it", set()) == []


class SerieDaMigliorareChiedeSonarr(SerieDaMigliorare):
    def __init__(self):
        super().__init__(mancanti=False)
        self.chieste_a_sonarr = []

    async def cerca_puntate(self, episodi):
        self.chieste_a_sonarr.append(list(episodi))


def test_quelle_che_cerca_non_trova_le_cerca_anche_sonarr(tmp_path, monkeypatch):
    """Come la lente della serie: Sonarr capisce nomi che Cerca non riconosce e sostituisce il file."""
    monkeypatch.setenv("PROWLARR_API_KEY", "k")
    serie = SerieDaMigliorareChiedeSonarr()
    p = PuntateItaliane(Config(), Archivio(tmp_path / "c.db"), serie, FintoProwlarr(), FintoDownload())
    assert asyncio.run(p.giro(da_migliorare=True)) == 0  # su Prowlarr niente per Yaga
    assert serie.chieste_a_sonarr == [[21, 22]]  # la 23 è già in italiano
    # il giro normale (senza le puntate da migliorare) non disturba Sonarr
    serie.chieste_a_sonarr.clear()
    asyncio.run(p.giro())
    assert serie.chieste_a_sonarr == []


def test_quelle_trovate_da_cerca_non_si_chiedono_a_sonarr(tmp_path, monkeypatch):
    monkeypatch.setenv("PROWLARR_API_KEY", "k")
    serie = SerieDaMigliorareChiedeSonarr()
    p = PuntateItaliane(Config(), Archivio(tmp_path / "c.db"), serie, ProwlarrYaga(), FintoDownload())
    assert asyncio.run(p.giro(da_migliorare=True)) == 1  # la stagione intera copre la 1 e la 2
    assert serie.chieste_a_sonarr == []
