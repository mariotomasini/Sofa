"""Test dei canali TV su Internet: ordine come sul televisore, niente doppioni, nomi puliti."""

import asyncio
from types import SimpleNamespace

import httpx
import pytest

from app import canali_tv

ELENCO = '''#EXTM3U
#EXTINF:-1 tvg-id="7Gold.it@SD" tvg-logo="https://x/7gold.jpg" group-title="Entertainment",7 Gold (1080p)
https://esempio/7gold.m3u8
#EXTINF:-1 tvg-id="Canale5.it@SD" group-title="General",Canale 5 [Geo-blocked]
https://esempio/canale5-sd.m3u8
#EXTINF:-1 tvg-id="Canale5.it@HD" tvg-logo="https://x/c5.png" group-title="General",Canale 5 HD (1080p)
https://esempio/canale5-hd.m3u8
#EXTINF:-1 tvg-id="Rai1.it@SD" group-title="General",Rai 1 (1080p)
https://esempio/rai1.m3u8
#EXTINF:-1 tvg-id="Rai1.it@HD" group-title="General",Rai 1 HD (720p) [Not 24/7]
https://esempio/rai1-hd.m3u8
#EXTINF:-1 tvg-id="RaiYoyo.it" http-user-agent="Mozilla/5.0 (KHTML, like Gecko) Chrome" group-title="Kids",Rai Yoyo
#EXTVLCOPT:http-user-agent=Mozilla/5.0 (KHTML, like Gecko) Chrome
https://esempio/yoyo.m3u8
#EXTINF:-1 tvg-id="RadioZeta.it" group-title="Music",Radio Zeta (1080p)
https://esempio/zeta.m3u8
#EXTINF:-1 tvg-id="RTL1025Disco.it" group-title="Music",RTL 102.5 Disco (1080p)
https://esempio/rtl-disco.m3u8
#EXTINF:-1 tvg-id="AntennaSud.it" group-title="Undefined",Antenna Sud
https://esempio/antennasud.m3u8
#EXTINF:-1 tvg-id="Boing.it" group-title="Kids",Boing (Italy) HD (1080p)
https://esempio/boing.m3u8
'''


def test_ordine_come_sul_televisore():
    canali = canali_tv.ordina(ELENCO)
    assert [(c["numero"], c["nome"]) for c in canali] == [
        (1, "Rai 1"), (5, "Canale 5"), (40, "Boing"), (43, "Rai Yoyo"),  # nazionali col loro numero
        (100, "7 Gold"), (101, "Antenna Sud"),  # poi gli altri, in ordine alfabetico
        (700, "Radio Zeta"), (701, "RTL 102.5 Disco"),  # infine le radio in video
    ]
    assert [c["gruppo"] for c in canali][:2] == ["Nazionali", "Nazionali"]


def test_doppioni_tiene_la_versione_migliore():
    canali = {c["nome"]: c for c in canali_tv.ordina(ELENCO)}
    assert canali["Canale 5"]["url"] == "https://esempio/canale5-hd.m3u8"  # 1080p batte la SD
    assert canali["Rai 1"]["url"] == "https://esempio/rai1.m3u8"  # quella sempre in onda batte la "Not 24/7"


def test_virgole_negli_attributi_e_opzioni():
    yoyo = next(c for c in canali_tv.ordina(ELENCO) if c["numero"] == 43)
    assert yoyo["nome"] == "Rai Yoyo"
    assert yoyo["opzioni"] == ["#EXTVLCOPT:http-user-agent=Mozilla/5.0 (KHTML, like Gecko) Chrome"]


def test_solo_nazionali():
    assert [c["numero"] for c in canali_tv.ordina(ELENCO, solo_nazionali=True)] == [1, 5, 40, 43]


def test_fuori_dall_italia_nessun_numero_nazionale():
    canali = canali_tv.ordina(ELENCO, paese="CH")
    assert all(c["numero"] >= 100 for c in canali)


def test_scrivi_m3u_per_jellyfin():
    testo = canali_tv.scrivi(canali_tv.ordina(ELENCO))
    righe = testo.splitlines()
    assert righe[0] == "#EXTM3U"
    assert righe[1] == ('#EXTINF:-1 tvg-id="Rai1.it@SD" tvg-chno="1" tvg-name="Rai 1" group-title="Nazionali",Rai 1')
    assert righe[2] == "https://esempio/rai1.m3u8"
    assert '#EXTVLCOPT:http-user-agent=Mozilla/5.0 (KHTML, like Gecko) Chrome' in righe
    assert 'tvg-logo="https://x/c5.png"' in testo


def test_fonte():
    assert canali_tv.fonte("si", "IT") == "https://iptv-org.github.io/iptv/countries/it.m3u"
    assert canali_tv.fonte("nazionali", "ch") == "https://iptv-org.github.io/iptv/countries/ch.m3u"
    assert canali_tv.fonte("https://mia/lista.m3u", "IT") == "https://mia/lista.m3u"


class ArchivioFinto:
    def __init__(self):
        self.dati, self.scaduti = {}, {}

    def cache_leggi(self, chiave, *, scadute=False):
        return (self.scaduti if scadute else self.dati).get(chiave)

    def cache_scrivi(self, chiave, valore, durata):
        self.dati[chiave] = valore


def test_elenco_scaricato_e_riserva_se_la_fonte_non_risponde():
    chiamate = []

    def gestore(r):
        chiamate.append(str(r.url))
        return httpx.Response(200, text=ELENCO)

    async def prova(gestore, archivio):
        async with httpx.AsyncClient(transport=httpx.MockTransport(gestore)) as client:
            return await canali_tv.elenco(client, archivio, valore="si", paese="IT", solo_nazionali=False)

    archivio = ArchivioFinto()
    assert "Canale 5" in asyncio.run(prova(gestore, archivio))
    asyncio.run(prova(gestore, archivio))
    # Una richiesta per elenco, nessuna diretta aperta. Al secondo giro tutto viene dalla cache.
    assert sorted(chiamate) == sorted([canali_tv.fonte("si", "IT"), canali_tv.FONTE_NAZIONALI, canali_tv.FONTE_VARIANTI])

    rotto = ArchivioFinto()
    rotto.scaduti[canali_tv.CHIAVE_CACHE + canali_tv.fonte("si", "IT")] = ELENCO
    testo = asyncio.run(prova(lambda r: httpx.Response(503), rotto))
    assert "Rai Yoyo" in testo  # l'elenco di ieri


def test_jellyfin_legge_l_elenco_senza_cookie():
    from app.accesso import percorso_libero

    assert percorso_libero("/canali.m3u")
    assert not percorso_libero("/canali.m3u.bak")


RAI = "https://mediapolis.rai.it/relinker/rai1"
RAI_HD = "https://r.eu.cdn-redge.media/rai1/master.m3u8"
RAI_SD = "https://d3k8wzt41aflvx.cloudfront.net/rai1/alt.m3u8"
C5 = "https://live02-seg.msf.cdn.mediaset.net/c5/index.m3u8"
ELENCO_IT = f'''#EXTM3U
#EXTINF:-1 tvg-id="Rai1.it@HD" tvg-logo="https://esempio/rai.png",Rai 1 HD (1080p)
{RAI_HD}
#EXTINF:-1 tvg-id="Canale5.it@HD",Canale 5 HD (1080p)
{C5}
#EXTINF:-1,Locale
https://esempio/locale.m3u8
'''
NAZIONALI = f'''#EXTM3U
#EXTINF:-1 tvg-chno="1",Rai 1
{RAI}
#EXTINF:-1 tvg-chno="5",Canale 5
{C5}
#EXTINF:-1 tvg-chno="35",Focus
https://live02-seg.msf.cdn.mediaset.net/focus/index.m3u8
'''
VARIANTI = f'''#EXTM3U
#EXTINF:-1,Rai 1 HD (1080p)
{RAI_HD}
#EXTINF:-1,Rai 1 (576p)
{RAI_SD}
'''
MASTER = "#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=2000000\nvideo/index.m3u8\n"
VIDEO = "#EXTM3U\n#EXT-X-TARGETDURATION:5\n#EXTINF:5,\n001.ts\n"


def test_alternative_stesso_canale_senza_duplicati_o_perdita_guida():
    canali, dirette = canali_tv._italiani(ELENCO_IT, NAZIONALI, VARIANTI, False)
    assert [(c["numero"], c["nome"]) for c in canali] == [(1, "Rai 1"), (5, "Canale 5"), (35, "Focus"), (100, "Locale")]
    assert canali[0]["attributi"] == {"tvg-id": "Rai1.it@HD", "tvg-logo": "https://esempio/rai.png"}
    assert dirette["1"] == [RAI, RAI_HD, RAI_SD]
    assert dirette["5"] == [C5]
    assert "100" not in dirette


def test_scartati_numero_incoerente_e_sorgente_sconosciuta():
    errati = NAZIONALI.replace('tvg-chno="1"', 'tvg-chno="5"').replace("https://live02-seg.", "https://falso.")
    canali, dirette = canali_tv._italiani(ELENCO_IT, errati, "", True)
    assert [c["numero"] for c in canali] == [1, 5]
    assert dirette == {"1": [RAI_HD], "5": [C5]}


def test_elenco_alternativo_se_l_elenco_principale_e_giu():
    def gestore(r):
        if str(r.url) == canali_tv.FONTE_NAZIONALI:
            return httpx.Response(200, text=NAZIONALI)
        return httpx.Response(503)

    async def prova():
        async with httpx.AsyncClient(transport=httpx.MockTransport(gestore)) as c:
            return await canali_tv.elenco(c, ArchivioFinto(), valore="nazionali", paese="it", solo_nazionali=True)

    canali = canali_tv.leggi(asyncio.run(prova()))
    assert [v["url"] for v in canali[:2]] == [RAI, C5]


def test_lista_200_con_html_non_sovrascrive_la_riserva():
    archivio = ArchivioFinto()
    chiave = canali_tv.CHIAVE_CACHE + canali_tv.FONTE_NAZIONALI
    archivio.scaduti[chiave] = NAZIONALI

    async def prova():
        tr = httpx.MockTransport(lambda r: httpx.Response(200, text="<html>Manutenzione</html>"))
        async with httpx.AsyncClient(transport=tr) as c:
            return await canali_tv.elenco(c, archivio, valore="si", paese="IT", solo_nazionali=True)

    assert RAI in asyncio.run(prova())
    assert chiave not in archivio.dati


@pytest.mark.parametrize(("valore", "paese"), [("https://esempio/mia.m3u", "IT"), ("si", "CH")])
def test_non_cambia_liste_personali_e_altri_paesi(valore, paese):
    chiamate = []

    def gestore(r):
        chiamate.append(str(r.url))
        return httpx.Response(200, text=ELENCO_IT)

    async def prova():
        async with httpx.AsyncClient(transport=httpx.MockTransport(gestore)) as c:
            archivio = ArchivioFinto()
            assert await canali_tv.diretta(c, archivio, 1, valore=valore, paese=paese) is None
            return await canali_tv.elenco(c, archivio, valore=valore, paese=paese, solo_nazionali=False)

    assert RAI_HD in asyncio.run(prova())
    assert chiamate == [canali_tv.fonte(valore, paese)]


def _scegli(gestore, urls):
    archivio = ArchivioFinto()
    archivio.scaduti[canali_tv.CHIAVE_DIRETTE] = {"1": urls}

    async def prova():
        async with httpx.AsyncClient(transport=httpx.MockTransport(gestore), follow_redirects=True) as c:
            return await canali_tv.diretta(c, archivio, 1, valore="si", paese="IT")

    return asyncio.run(prova())


def test_rimando_e_variante_relativa_senza_scaricare_video():
    chiamate = []

    def gestore(r):
        chiamate.append(str(r.url))
        if str(r.url) == RAI:
            return httpx.Response(302, headers={"Location": "https://dirette.rai.it/a/master.m3u8?oggi"})
        return httpx.Response(200, text=MASTER if "master" in r.url.path else VIDEO)

    assert _scegli(gestore, [RAI, RAI_HD]) == RAI
    assert chiamate == [RAI, "https://dirette.rai.it/a/master.m3u8?oggi", "https://dirette.rai.it/a/video/index.m3u8"]


@pytest.mark.parametrize("problema", ["html", "403", "timeout", "variante", "rimando", "troppo_grande", "vuoto"])
def test_ripiego_su_altra_variante_dello_stesso_canale(problema):
    chiamate = []

    def gestore(r):
        url = str(r.url)
        chiamate.append(url)
        if url == RAI_HD:
            return httpx.Response(200, text=VIDEO)
        if url.endswith("/video/index.m3u8"):
            return httpx.Response(404)
        assert url == RAI
        if problema == "403":
            return httpx.Response(403)
        if problema == "timeout":
            raise httpx.ReadTimeout("tempo scaduto")
        if problema == "rimando":
            return httpx.Response(302, headers={"Location": "http://localhost/privato"})
        testi = {"html": "<html>errore</html>", "variante": MASTER,
                 "troppo_grande": VIDEO + "x" * 140000, "vuoto": "#EXTM3U"}
        return httpx.Response(200, text=testi[problema])

    assert _scegli(gestore, [RAI, RAI_HD, RAI_SD]) == RAI_HD
    assert chiamate[0] == RAI and chiamate[-1] == RAI_HD


def test_jellyfin_senza_cookie_un_indirizzo_per_canale_al_cambio(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from app.accesso import Accesso
    from app.config import Config
    from app.main import app

    chiamate = []

    def gestore(r):
        url = str(r.url)
        chiamate.append(url)
        if url == RAI:
            return httpx.Response(503)
        testi = {canali_tv.fonte("si", "IT"): ELENCO_IT, canali_tv.FONTE_NAZIONALI: NAZIONALI,
                 canali_tv.FONTE_VARIANTI: VARIANTI, RAI_HD: VIDEO}
        return httpx.Response(200, text=testi[url])

    servizi = SimpleNamespace(client=httpx.AsyncClient(transport=httpx.MockTransport(gestore)),
                              archivio=ArchivioFinto(), accesso=Accesso(tmp_path),
                              config=Config(tv_internet="si", paese="IT"))
    monkeypatch.setattr(app.state, "servizi", servizi, raising=False)
    c = TestClient(app, base_url="http://cerca:8000", follow_redirects=False)
    elenco = c.get("/canali.m3u?solo=nazionali")
    assert elenco.status_code == 200 and len(chiamate) == 3
    voci = canali_tv.leggi(elenco.text)
    assert [v["nome"] for v in voci] == ["Rai 1", "Canale 5", "Focus"]
    assert voci[1]["url"] == C5
    assert voci[0]["url"] == "http://cerca:8000/canali.m3u?diretta=1"
    assert "cerca:8000" not in c.get("http://mediabox.local/canali.m3u").text
    r = c.get(voci[0]["url"])
    assert r.status_code == 307 and r.headers["location"] == RAI_HD
    assert r.headers["cache-control"] == "no-store"
    assert c.get(voci[0]["url"]).headers["location"] == RAI_HD  # stessa sorgente all'avvio del video
    assert chiamate[3:] == [RAI, RAI_HD]
    assert c.get("/canali.m3u?diretta=100").status_code == 404
    assert c.get("/canali.m3u?diretta=https://esempio").status_code == 422
    servizi.config = Config(tv_internet="no", paese="IT")
    assert c.get(voci[0]["url"]).status_code == 404


def test_relinker_singolo_importato_come_playlist():
    def gestore(r):
        if str(r.url) == canali_tv.FONTE_NAZIONALI:
            return httpx.Response(200, text=NAZIONALI.replace(RAI, RAI + ".htm?cont=uno"))
        return httpx.Response(503)

    async def prova():
        async with httpx.AsyncClient(transport=httpx.MockTransport(gestore)) as c:
            archivio = ArchivioFinto()
            elenco = await canali_tv.elenco(c, archivio, valore="si", paese="IT", solo_nazionali=True)
            assert canali_tv.leggi(elenco)[0]["url"] == "http://cerca:8000/canali.m3u?diretta=1"
            assert await canali_tv.diretta(c, archivio, 1, valore="si", paese="IT") == RAI + ".htm?cont=uno"

    asyncio.run(prova())


def test_il_rimando_non_esce_dai_server_video():
    for url in ("https://mediapolis.rai.it@127.0.0.1/a", "https://falso.rai.it.example/a", "http://cerca:8000/a",
                "https://localhost/a", "https://[::1]/a", "file:///etc/hosts", "https://.invalid\\.rai.it/a"):
        assert not canali_tv._ammesso(url, rimando=True)
    assert canali_tv._ammesso("https://n-5-2.eu.cdn-redge.media/a", rimando=True)
