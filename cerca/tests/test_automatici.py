import asyncio

from app.automatici import Automatici, lingua_da, percentuale
from app.config import Config


def test_lingua_da_formati_e_da_radarr():
    assert lingua_da([{"name": "Lingua · MULTI"}, {"name": "Lingua · Spagnolo"}]) == "Spagnolo"
    assert lingua_da([], [{"name": "Italian"}]) == "Italiano"
    assert lingua_da(None, None) == ""
    assert lingua_da([{"name": "Lingua · Spagnolo"}, {"name": "Lingua · Italiano"}]) == "Italiano"
    assert lingua_da([{"name": "Lingua · Spagnolo"}, {"name": "Lingua · Italiano"}], ordine=("es", "it")) == "Spagnolo"
    assert percentuale(200, 50) == 75.0 and percentuale(0, 0) == 0.0


class FintoRadarr:
    async def _r(self, metodo, percorso, **kw):
        if percorso == "queue":
            return {"records": [
                {"movie": {"title": "Dune", "year": 2024}, "title": "Dune.2024.SPANISH.1080p", "size": 100,
                 "sizeleft": 40, "status": "downloading", "customFormats": [{"name": "Lingua · Spagnolo"}]},
                {"movie": {"title": "Alien", "year": 1979}, "title": "Alien.1979.iTALiAN.1080p", "size": 10,
                 "sizeleft": 0, "customFormats": [{"name": "Lingua · Italiano"}]},
            ]}
        if percorso == "wanted/cutoff":
            return {"records": [
                {"title": "Heat", "year": 1995,
                 "movieFile": {"relativePath": "Heat.mkv", "customFormats": [{"name": "Lingua · Inglese"}]}},
                {"title": "Up", "year": 2009, "movieFile": {"customFormats": [{"name": "Lingua · Italiano"}]}},
            ]}
        return None


class FintaSerie:
    attivo = False


def test_coda_e_attesa(monkeypatch):
    monkeypatch.setenv("LINGUE_AUDIO", "it,es,en")
    a = Automatici(Config(), FintoRadarr(), FintaSerie())
    coda = asyncio.run(a.coda())
    assert [(v["titolo"], v["lingua"], v["preferita"]) for v in coda] == [
        ("Dune (2024)", "Spagnolo", False), ("Alien (1979)", "Italiano", True)]
    assert coda[0]["percentuale"] == 60.0
    attesa = asyncio.run(a.in_attesa())
    assert [(v["titolo"], v["lingua"]) for v in attesa] == [("Heat (1995)", "Inglese")]


def test_lingua_preferita_cambia(monkeypatch):
    monkeypatch.setenv("LINGUE_AUDIO", "es,it")
    assert Automatici(Config(), FintoRadarr(), FintaSerie()).preferita == "Spagnolo"


def test_stato_in_parole_semplici():
    from app.automatici import stato_coda

    assert stato_coda({"status": "downloading"}) == ("download", "In download")
    assert stato_coda({"status": "queued"})[0] == "coda"
    assert stato_coda({"status": "delay"})[1] == "Trovato: parte tra poco"
    assert stato_coda({"status": "completed", "trackedDownloadState": "importPending"})[0] == "importazione"
    problema = stato_coda({"trackedDownloadStatus": "warning", "statusMessages": [{"messages": ["Nessun seed"]}]})
    assert problema == ("problema", "Problema: Nessun seed")


def test_velocita_tempo_e_fonte():
    from app.automatici import fonte, secondi

    assert secondi("01:02:03") == 3723 and secondi("1.00:00:10") == 86410 and secondi(None) == 0
    assert fonte({"downloadClient": "Telegram (tgarr)"}) == "Telegram"
    assert fonte({"protocol": "torrent", "downloadClient": "qBittorrent"}) == "Torrent"

    class Qbit:
        async def tutti(self):
            return [{"hash": "abc", "dlspeed": 2_000_000}]

    a = Automatici(Config(), FintoRadarr(), FintaSerie(), Qbit())
    asyncio.run(a._leggi_qbit())
    torrent = a._da_coda({"downloadId": "ABC", "status": "downloading", "size": 100, "sizeleft": 50}, "X", "film", [1])
    assert torrent["velocita"] == 2_000_000 and torrent["fonte"] == "Torrent"
    telegram = a._da_coda({"downloadId": "t1", "status": "downloading", "size": 1000, "sizeleft": 600,
                           "timeleft": "00:01:00", "downloadClient": "Telegram (tgarr)"}, "Y", "film", [2])
    assert telegram["velocita"] == 10 and telegram["rimanente"] == 60 and telegram["fonte"] == "Telegram"


def test_lingua_dalle_tracce_audio_vere():
    from app.automatici import tracce_audio
    assert tracce_audio({"audioLanguages": "eng/ita"}) == ["Inglese", "Italiano"]
    assert tracce_audio({"audioLanguages": ""}) == [] and tracce_audio(None) == []
    # un "MULTi" con dentro l'italiano è italiano
    assert lingua_da([{"name": "Lingua · MULTI (lingue non scritte)"}], media={"audioLanguages": "eng/ita"}) == "Italiano"
    assert lingua_da([{"name": "Lingua · MULTI (lingue non scritte)"}]) == ""


def test_controlla_tracce_ferma_solo_i_multi_con_la_prima_lingua():
    import asyncio
    from types import SimpleNamespace

    file_multi_ita = {"customFormats": [{"name": "Lingua · MULTI (lingue non scritte)"}],
                      "mediaInfo": {"audioLanguages": "eng/ita"}}
    file_multi_eng = {"customFormats": [{"name": "Lingua · MULTI (lingue non scritte)"}],
                      "mediaInfo": {"audioLanguages": "eng/fre"}}
    file_ita_720p = {"customFormats": [{"name": "Lingua · Italiano"}], "mediaInfo": {"audioLanguages": "ita"}}
    chiamate = []

    class Finto:
        attivo = True

        async def _r(self, metodo, percorso, **kw):
            chiamate.append((metodo, percorso, kw.get("json")))
            if percorso == "wanted/cutoff":
                return {"records": [{"id": 1, "movieFile": file_multi_ita}, {"id": 2, "movieFile": file_multi_eng},
                                    {"id": 3, "movieFile": file_ita_720p}]}

        async def _api(self, metodo, percorso, **kw):
            chiamate.append((metodo, percorso, kw.get("json")))
            if percorso == "wanted/cutoff":
                return {"records": [{"id": 10, "episodeFile": file_multi_ita}, {"id": 11, "episodeFile": {}}]}

    a = Automatici(SimpleNamespace(lingue_audio=("it", "es", "en")), Finto(), Finto())
    assert asyncio.run(a.controlla_tracce()) == 2
    assert ("PUT", "movie/editor", {"movieIds": [1], "monitored": False}) in chiamate
    assert ("PUT", "episode/monitor", {"episodeIds": [10], "monitored": False}) in chiamate


def test_fermi_da_ore():
    from app.automatici import fermi

    t = lambda h, stato, byte, progresso=0.2: {"hash": h, "state": stato, "completed": byte, "progress": progresso}  # noqa: E731
    ore = 3600
    stato, bloccati = fermi({}, [t("A", "stalledDL", 100), t("B", "downloading", 5), t("C", "metaDL", 0)], 0)
    assert set(stato) == {"a", "c"} and bloccati == set()
    # 6 ore dopo: A non si è mosso, C ha scaricato qualcosa (il conto ricomincia)
    stato, bloccati = fermi(stato, [t("A", "stalledDL", 100), t("C", "stalledDL", 50)], 6 * ore)
    assert bloccati == {"a"} and stato["c"] == (50, 6 * ore)
    # finito o in coda (queuedDL): non è fermo
    assert fermi(stato, [t("A", "stalledDL", 100, 1.0), t("C", "queuedDL", 50)], 20 * ore) == ({}, set())


def test_cambia_fermi_mette_in_lista_nera_e_cerca_un_altra_versione():
    import asyncio
    from types import SimpleNamespace

    chiamate = []

    class Qbit:
        async def tutti(self):
            return [{"hash": "ABC", "state": "stalledDL", "completed": 0, "progress": 0}]

    class Arr:
        attivo = True

        async def _r(self, metodo, percorso, **kw):
            chiamate.append((metodo, percorso, kw.get("params")))
            if percorso == "queue":
                return {"records": [{"id": 9, "downloadId": "ABC", "title": "Film.2024.ITA"},
                                    {"id": 10, "downloadId": "ZZZ", "title": "Altro"}]}

        _api = _r

    a = Automatici(SimpleNamespace(lingue_audio=("it",)), Arr(), Arr(), Qbit())
    a._fermi = {"abc": (0, 0.0)}  # fermo da tanto
    assert asyncio.run(a.cambia_fermi()) == ["Film.2024.ITA", "Film.2024.ITA"]  # una volta per Radarr e Sonarr finti
    tolte = [c for c in chiamate if c[0] == "DELETE"]
    assert tolte[0] == ("DELETE", "queue/9", {"removeFromClient": "true", "blocklist": "true", "skipRedownload": "false"})
    assert all(c[1] != "queue/10" for c in tolte)


def test_coda_sonarr_tutte_le_pagine_e_un_torrent_per_voce():
    """Un pacchetto con 170 puntate riempie la prima pagina della coda di Sonarr:
    le altre serie in coda non devono sembrare "da trovare"."""
    from types import SimpleNamespace

    black = {"id": 1, "title": "Black Clover"}
    lotus = {"id": 2, "title": "The White Lotus"}
    coda = [{"id": i, "downloadId": "PACK", "status": "downloading", "size": 100, "sizeleft": 50,
             "episodeId": i, "seriesId": 1, "series": black, "episode": {"seasonNumber": 1, "episodeNumber": i}}
            for i in range(1, 171)]
    coda += [{"id": 1000 + i, "downloadId": f"WL{i}", "status": "queued", "size": 10, "sizeleft": 10,
              "episodeId": 1000 + i, "seriesId": 2, "series": lotus,
              "episode": {"seasonNumber": 3, "episodeNumber": i}} for i in range(1, 4)]
    mancanti = [{"id": 1000 + i, "seriesId": 2, "series": lotus} for i in range(1, 4)]

    class Arr:
        attivo = True

        async def _r(self, metodo, percorso, **kw):
            p = kw.get("params") or {}
            elenco = {"queue": coda}.get(percorso, mancanti if percorso == "wanted/missing" and "includeSeries" in p
                                          else [])
            inizio = (p["page"] - 1) * p["pageSize"]
            return {"records": elenco[inizio:inizio + p["pageSize"]], "totalRecords": len(elenco)}

        _api = _r

    async def senza_radarr(metodo, percorso, **kw):
        return {"records": [], "totalRecords": 0}

    radarr = SimpleNamespace(_r=senza_radarr)
    voci = asyncio.run(Automatici(SimpleNamespace(lingue_audio=("it",)), radarr, Arr()).coda())
    assert [(v["voce"], v["stato"], len(v["ids"])) for v in voci] == [
        ("St. 1 · Ep. 1–170", "download", 170),
        ("St. 3 · Ep. 1", "coda", 1), ("St. 3 · Ep. 2", "coda", 1), ("St. 3 · Ep. 3", "coda", 1)]
    assert not any(v["stato"] == "cerco" for v in voci)


def test_episodi():
    from app.automatici import episodi

    assert episodi([{"seasonNumber": 1, "episodeNumber": 3}]) == "St. 1 · Ep. 3"
    assert episodi([{"seasonNumber": 1, "episodeNumber": n} for n in (1, 2, 3)]) == "St. 1 · Ep. 1–3"
    assert episodi([{"seasonNumber": 1, "episodeNumber": n} for n in (1, 5)]) == "St. 1 · 2 puntate"
    assert episodi([{"seasonNumber": 1, "episodeNumber": 1}, {"seasonNumber": 2, "episodeNumber": 1}]) == \
        "St. 1–2 · 2 puntate"


def test_pagina_non_aspetta_radarr_e_sonarr_lenti(monkeypatch):
    from app import automatici as modulo
    from app.automatici import Automatici

    monkeypatch.setattr(modulo, "PRIMA_ATTESA", 0.05)
    a = Automatici.__new__(Automatici)
    a._compiti, a._ultimi = {}, {}
    via = asyncio.Event()
    chiamate = []

    async def coda():
        chiamate.append("coda")
        await via.wait()
        return [{"voce": "nuova"}]

    async def in_attesa():
        return [{"voce": "attesa"}]

    a.coda, a.in_attesa = coda, in_attesa

    async def prova():
        # Sonarr non risponde: dopo poco la pagina riceve quello che c'è, senza restare appesa
        assert await a.coda_e_attesa(0.05) == ([], [{"voce": "attesa"}], True)
        assert await a.coda_e_attesa(0.05) == ([], [{"voce": "attesa"}], True)
        assert chiamate == ["coda"]  # una sola richiesta alla volta, non una per ogni aggiornamento
        via.set()
        await asyncio.sleep(0)
        await asyncio.sleep(0)
        # arrivata la risposta: la volta dopo è quella
        coda, _, lento = await a.coda_e_attesa(0.05)
        return coda, lento

    assert asyncio.run(prova())[0] == [{"voce": "nuova"}]


def test_urgentissimo_cerca_subito_solo_se_non_scarica_gia():
    from types import SimpleNamespace

    class Radarr:
        def __init__(self):
            self.cercati = []

        async def cerca_di_nuovo(self, id_film):
            self.cercati.append(id_film)

    class Serie:
        attivo = True

        def __init__(self):
            self.comandi = []

        async def _api(self, metodo, percorso, json=None):
            self.comandi.append(json)

    radarr, serie = Radarr(), Serie()
    a = Automatici(SimpleNamespace(lingue_audio=("it",)), radarr, serie)

    async def coda():
        return [{"gruppo": "film:2"}]

    a.coda = coda
    assert asyncio.run(a.cerca_subito("film:1")) and radarr.cercati == [1]
    assert not asyncio.run(a.cerca_subito("film:2"))  # sta già scaricando
    assert asyncio.run(a.cerca_subito("serie:5")) and serie.comandi == [{"name": "SeriesSearch", "seriesId": 5}]
    assert not asyncio.run(a.cerca_subito("tmdb:9"))  # un download di Cerca: niente Radarr


def test_fermi_aspetta_di_piu_la_lingua_preferita():
    from app.automatici import ORE_FERMO, ORE_FERMO_PREFERITA, fermi, nella_preferita

    ore = 3600
    torrent = [{"hash": "A", "name": "Film.2015.iTALiAN.1080p", "state": "stalledDL", "completed": 0, "progress": 0},
               {"hash": "B", "name": "Film.2015.1080p.BluRay", "state": "stalledDL", "completed": 0, "progress": 0}]
    ore_di = lambda t: ORE_FERMO_PREFERITA if nella_preferita(t["name"], "it") else ORE_FERMO  # noqa: E731
    stato, _ = fermi({}, torrent, 0, ore_di=ore_di)
    assert fermi(stato, torrent, 6 * ore, ore_di=ore_di)[1] == {"b"}  # l'inglese dopo 6 ore
    assert fermi(stato, torrent, 24 * ore, ore_di=ore_di)[1] == {"a", "b"}  # l'italiano solo dopo 24
    assert nella_preferita("Film.2015.MULTi.1080p", "it")  # un MULTi può avere l'italiano


def test_scelte_film_ricerca_e_annulla():
    from app.automatici import scelte_film

    lingua = lambda r: r["lingua"]  # noqa: E731
    r = lambda i, film, lingua, size=100, left=100, titolo="x": {  # noqa: E731
        "id": i, "movieId": film, "lingua": lingua, "size": size, "sizeleft": left, "title": titolo}
    coda = [
        r(1, 10, "Inglese", left=90),                     # solo inglese: da ricercare
        r(2, 20, "Inglese", left=50), r(3, 20, "Italiano", left=80),  # l'italiano scarica: via l'inglese
        r(4, 30, "Inglese", left=50), r(5, 30, "Italiano"),           # l'italiano è fermo a zero: si aspetta
        r(6, 40, "Inglese", left=5),                      # quasi finito: si lascia finire
        r(7, 50, "", titolo="Film.MULTi.1080p"),          # MULTi senza lingue: non si tocca
    ]
    cercare, annullare = scelte_film(coda, lingua, "Italiano", {}, 1000.0)
    assert cercare == [10]  # il 30 ha già l'italiano in coda: niente ricerca
    assert [x["id"] for x in annullare] == [2]
    # cercato da poco: non si richiede
    assert scelte_film(coda, lingua, "Italiano", {10: 900.0}, 1000.0)[0] == []
