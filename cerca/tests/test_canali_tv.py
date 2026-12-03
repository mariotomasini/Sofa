"""Test dei canali TV su Internet: ordine come sul televisore, niente doppioni, nomi puliti."""

import asyncio

import httpx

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
    assert len(chiamate) == 1  # la seconda volta dalla cache

    rotto = ArchivioFinto()
    rotto.scaduti[canali_tv.CHIAVE_CACHE + canali_tv.fonte("si", "IT")] = ELENCO
    testo = asyncio.run(prova(lambda r: httpx.Response(503), rotto))
    assert "Rai Yoyo" in testo  # l'elenco di ieri


def test_jellyfin_legge_l_elenco_senza_cookie():
    from app.accesso import percorso_libero

    assert percorso_libero("/canali.m3u")
    assert not percorso_libero("/canali.m3u.bak")
