"""Test del configuratore: generazione dei file, qBittorrent, Radarr, HDHomeRun."""

import json
import re
import zlib
from pathlib import Path

import bcrypt
import pytest

from configuratore.genera import genera, normalizza_percorso
from configuratore.hdhomerun import e_risposta, pacchetto_richiesta
from configuratore.impostazioni import Impostazioni, leggi_env
from configuratore.messaggi import ErroreMediabox
from configuratore.prepara import (
    hash_qbittorrent,
    impostazioni_qbittorrent,
    leggi_ini,
    prepara_jellyfin,
    verifica_hash_qbittorrent,
)
from configuratore.servizi.formati import costruisci_profilo
from configuratore.servizi.radarr import qualita_ammessa

RADICE = Path(__file__).parents[2]
FIXTURE = Path(__file__).parent / "fixtures"


@pytest.fixture
def cartella(tmp_path):
    """Una cartella mediabox finta con .env.example vero e un .env di prova."""
    (tmp_path / ".env.example").write_text((RADICE / ".env.example").read_text())
    (tmp_path / ".env").write_text(
        "TMDB_API_KEY=abc\nADMIN_PASSWORD=Pa$$word123\nRADARR_API_KEY=r\nPROWLARR_API_KEY=p\n"
        "SONARR_API_KEY=s\nMEDIA_DIR=D:\\Mediabox\\\nHOST_IP=192.168.1.10\n"
    )
    return tmp_path


def test_leggi_env_con_virgolette_e_commenti(tmp_path):
    f = tmp_path / ".env"
    f.write_text('# commento\nA="uno"\nB=due=tre\n\nC=\n')
    assert leggi_env(f) == {"A": "uno", "B": "due=tre", "C": ""}


def test_env_mancante_da_errore_chiaro(tmp_path):
    with pytest.raises(ErroreMediabox) as e:
        Impostazioni.carica(tmp_path)
    assert "installer" in e.value.cosa_fare


def test_percorsi_windows():
    assert normalizza_percorso("D:\\Mediabox\\") == "D:/Mediabox"
    assert normalizza_percorso("/srv/mediabox/dati/") == "/srv/mediabox/dati"


def test_genera_base(cartella):
    imp = Impostazioni.carica(cartella)
    cambiati = genera(imp, cartella)
    assert "docker-compose.yml" in cambiati and "Caddyfile" in cambiati
    compose = (cartella / "generato" / "docker-compose.yml").read_text()
    # il "$" della password va raddoppiato per Docker Compose
    assert 'ADMIN_PASSWORD: "Pa$$$$word123"' in compose
    assert 'source: "D:/Mediabox"\n        target: /data\n        bind:\n          create_host_path: false' in compose
    assert "sonarr:" not in compose and "tvheadend:" not in compose
    assert "/dev/dri" not in compose
    caddy = (cartella / "generato" / "Caddyfile").read_text()
    assert "handle /sonarr*" not in caddy
    hash_pw = re.search(r"admin (\$2[aby]\$\S+)", caddy).group(1)
    assert bcrypt.checkpw(b"Pa$$word123", hash_pw.encode())
    # seconda esecuzione: niente cambia (niente riavvii inutili)
    assert genera(imp, cartella) == []
    assert (cartella / "generato" / ".da-riavviare").read_text().split() == ["caddy"]


def test_genera_con_opzioni(cartella):
    with open(cartella / ".env", "a") as f:
        f.write("WITH_SONARR=si\nDVB=si\nVAAPI=si\nRENDER_GID=993\n")
    genera(Impostazioni.carica(cartella), cartella)
    compose = (cartella / "generato" / "docker-compose.yml").read_text()
    assert "sonarr:" in compose and "tvheadend:" in compose
    assert '- "993"' in compose and "/dev/dri:/dev/dri" in compose
    assert "TVHeadend" in (cartella / "generato" / "homepage" / "services.yaml").read_text()


def test_vaapi_senza_gruppo_da_errore(cartella):
    with open(cartella / ".env", "a") as f:
        f.write("VAAPI=si\n")
    with pytest.raises(ErroreMediabox):
        genera(Impostazioni.carica(cartella), cartella)


def test_password_con_virgolette_rifiutata(cartella):
    with open(cartella / ".env", "a") as f:
        f.write('ADMIN_PASSWORD=ab"cdefgh\n')
    with pytest.raises(ErroreMediabox):
        genera(Impostazioni.carica(cartella), cartella)


def test_hash_qbittorrent():
    valore = hash_qbittorrent("segreta")
    assert valore.startswith("@ByteArray(") and valore.endswith(")")
    assert verifica_hash_qbittorrent("segreta", f'"{valore}"')
    assert not verifica_hash_qbittorrent("altra", valore)
    assert not verifica_hash_qbittorrent("segreta", "spazzatura")


def test_impostazioni_qbittorrent_unisce_senza_perdere_nulla(cartella):
    imp = Impostazioni.carica(cartella)
    esistente = "[BitTorrent]\nSession\\Port=6881\n\n[Preferences]\nWebUI\\Port=8080\nAltro\\Valore=1\n"
    testo = impostazioni_qbittorrent(imp, esistente)
    ini = leggi_ini(testo)
    assert ini["BitTorrent"]["Session\\Port"] == "6881"
    assert ini["Preferences"]["Altro\\Valore"] == "1"
    assert ini["Preferences"]["WebUI\\AuthSubnetWhitelist"] == "172.28.64.0/24"
    assert ini["Preferences"]["WebUI\\HostHeaderValidation"] == "false"
    assert ini["LegalNotice"]["Accepted"] == "true"
    # la password resta la stessa alla seconda passata
    assert impostazioni_qbittorrent(imp, testo) == testo


def test_base_url_jellyfin(cartella, tmp_path):
    imp = Impostazioni.carica(cartella)
    volumi = tmp_path / "volumi"
    (volumi / "jellyfin_config").mkdir(parents=True)
    assert prepara_jellyfin(imp, volumi) is False  # primo avvio: file nuovo, niente riavvio
    rete = volumi / "jellyfin_config" / "config" / "network.xml"
    assert "<BaseUrl>/jellyfin</BaseUrl>" in rete.read_text()
    rete.write_text(rete.read_text().replace("/jellyfin", ""))
    assert prepara_jellyfin(imp, volumi) is True  # cambiato: va riavviato
    assert "<BaseUrl>/jellyfin</BaseUrl>" in rete.read_text()


def test_profilo_qualita_radarr():
    schema = json.loads((FIXTURE / "radarr_qualityprofile_schema.json").read_text())
    ids = {"Lingua · Italiano": 1, "Lingua · Spagnolo": 4, "Lingua · Inglese": 5, "Lingua · Tedesco": 6,
           "Qualità · 1080p": 2, "Formato dell'utente": 3}
    profilo = costruisci_profilo(schema, qualita_ammessa, ids, ["it", "es", "en"], {"id": -1, "name": "Any"})
    gruppo = profilo["items"][-1]
    assert gruppo["allowed"] and profilo["cutoff"] == gruppo["id"] >= 1000
    ammessi = {i["quality"]["name"] for i in gruppo["items"]}
    assert {"Bluray-1080p", "WEBDL-1080p", "HDTV-720p", "DVD", "SDTV"} <= ammessi
    assert not ammessi & {"Remux-1080p", "Bluray-2160p", "CAM", "BR-DISK", "WEBDL-2160p"}
    assert not any(e.get("allowed") for e in profilo["items"][:-1])
    punti = {f["name"]: f["score"] for f in profilo["formatItems"]}
    assert punti == {"Lingua · Italiano": 64000, "Lingua · Spagnolo": 32000, "Lingua · Inglese": 16000,
                     "Lingua · Tedesco": 0, "Qualità · 1080p": 200, "Formato dell'utente": 0}
    assert profilo["minFormatScore"] == 0 and profilo["cutoffFormatScore"] == 64200
    assert profilo["name"] == "Migliore disponibile" and profilo["upgradeAllowed"]
    assert profilo["language"]["id"] == -1


@pytest.mark.parametrize("nome, ita, sub", [
    ("Dune.Parte.Due.2024.iTALiAN.ENG.AC3.1080p.WEB-DL.x264", True, False),
    ("Oppenheimer 2023 ITA-ENG 1080p BluRay", True, False),
    ("Film.2023.AC3.ITA.ENG.Sub.Ita.Eng.1080p", True, True),
    ("Film.2023.1080p.WEB-DL.ENG.Sub.ITA", False, True),
    ("Film.2023.1080p.SUBITA", False, True),
    ("Capitalism.2023.1080p.WEB-DL.ENG", False, False),
    # solo sottotitoli italiani, scritti in tanti modi: non è audio italiano
    ("Serie.S01E02.1080p.WEB.ENG.ITA.SUB", False, True),
    ("Serie S01E02 [Sub ENG-ITA] 1080p", False, True),
    ("Serie.S01E02.Subs.ENG.SPA.ITA.1080p", False, True),
    ("Serie.S01E02.iTALiAN.SUBBED.720p", False, True),
    ("Serie.S01E01.ENG.HardSub.ITA", False, True),
    ("Serie.S01E01.1080p.ITA.Softsub", False, True),
    # audio italiano vero, anche con i sottotitoli
    ("Serie S01E03 ITA ENG 1080p WEB-DL", True, False),
    ("Serie.S02E01.ITA.ENG.AC3.Subs.ENG.1080p", True, False),
])
def test_regex_italiano(nome, ita, sub):
    from configuratore.servizi.formati import RE_AUDIO_ITA, RE_SUB_ITA
    assert bool(re.search(RE_AUDIO_ITA.removeprefix("(?i)"), nome, re.I)) is ita
    assert bool(re.search(RE_SUB_ITA.removeprefix("(?i)"), nome, re.I)) is sub


def test_leggi_indexer_e_torznab():
    from configuratore.servizi.prowlarr import leggi_indexer, leggi_torznab
    assert leggi_indexer("1337x, Il Corsaro Blu|apikey=abc ,\n") == [("1337x", {}), ("Il Corsaro Blu", {"apikey": "abc"})]
    assert leggi_torznab("Indexarr|http://indexarr:8080/torznab/api|k1; Altro|https://x.y/z") == [
        ("Indexarr", "http://indexarr:8080/torznab", "/api", "k1"),
        ("Altro", "https://x.y/z", "/api", ""),
    ]


def test_prepara_indexer_usa_il_primo_indirizzo():
    from configuratore.servizi.prowlarr import prepara_indexer, trova_schema
    schemi = [{"definitionName": "torrentgalaxy", "name": "TorrentGalaxy", "indexerUrls": ["https://tg.example/"],
               "fields": [{"name": "baseUrl", "value": None}, {"name": "apikey", "value": ""}]}]
    schema = trova_schema(schemi, "Torrent Galaxy")
    dati = prepara_indexer(schema, "TorrentGalaxy", {"apikey": "x"}, 1, 25, [7])
    campi = {c["name"]: c["value"] for c in dati["fields"]}
    assert campi == {"baseUrl": "https://tg.example/", "apikey": "x"}
    assert dati["appProfileId"] == 1 and dati["tags"] == [7] and dati["enable"]


def test_qualita_ammessa():
    assert qualita_ammessa({"resolution": 1080, "source": "bluray", "modifier": "none"})
    assert not qualita_ammessa({"resolution": 2160, "source": "webdl", "modifier": "none"})
    assert not qualita_ammessa({"resolution": 0, "source": "cam", "modifier": "none"})


def test_pacchetto_hdhomerun():
    p = pacchetto_richiesta()
    assert p[:4] == bytes([0, 2, 0, 12])
    corpo = bytes([0, 3, 0, 0])
    risposta = corpo + zlib.crc32(corpo).to_bytes(4, "little")
    assert e_risposta(risposta)
    assert not e_risposta(risposta[:-1] + b"\x00")


def test_genera_musica_anime_sottotitoli(cartella):
    with open(cartella / ".env", "a") as f:
        f.write("WITH_ANIME=si\nWITH_LIDARR=si\nLIDARR_API_KEY=l\nWITH_FLARESOLVERR=no\n")
    genera(Impostazioni.carica(cartella), cartella)
    compose = (cartella / "generato" / "docker-compose.yml").read_text()
    # gli anime accendono Sonarr anche senza WITH_SONARR
    assert "  sonarr:" in compose and "  lidarr:" in compose and "  bazarr:" in compose
    assert "flaresolverr:" not in compose
    caddy = (cartella / "generato" / "Caddyfile").read_text()
    assert "handle /lidarr*" in caddy and "handle /bazarr*" in caddy
    servizi = (cartella / "generato" / "homepage" / "services.yaml").read_text()
    assert "Lidarr" in servizi and "Bazarr" in servizi and "anime" in servizi


def test_lidarr_senza_chiave_da_errore(cartella):
    with open(cartella / ".env", "a") as f:
        f.write("WITH_LIDARR=si\n")
    with pytest.raises(ErroreMediabox):
        genera(Impostazioni.carica(cartella), cartella)


def test_librerie_jellyfin():
    from configuratore.servizi.jellyfin import librerie

    class Finta:
        anime = False

    nomi = [n for n, _, _ in librerie(Finta())]
    assert nomi == ["Film", "Serie", "Musica", "Registrazioni"]
    Finta.anime = True
    assert ("Anime", "tvshows", "/data/anime") in librerie(Finta())


def test_chiave_bazarr():
    from configuratore.servizi.bazarr import leggi_chiave, profilo_lingue

    testo = (
        "general:\n  apikey: ''\nauth:\n  type: null\n"
        "  apikey: 0123456789abcdef0123456789abcdef\nsonarr:\n  apikey: ''\n"
    )
    assert leggi_chiave(testo) == "0123456789abcdef0123456789abcdef"
    assert leggi_chiave("auth:\n  apikey: ''\n") == ""
    voci = profilo_lingue(["it", "en"])[0]["items"]
    assert [v["language"] for v in voci] == ["it", "en"]
    assert all("audio_only_include" in v for v in voci)  # senza, Bazarr va in errore


def test_menu_impostazioni(cartella, monkeypatch, capsys):
    from configuratore.menu import menu

    risposte = iter(["2", "l", "it,en,ja", "n", "casa rossi!", "c", "/mnt/grande/mediabox/", "s"])
    monkeypatch.setattr("builtins.input", lambda *_: next(risposte))
    assert menu(cartella) == 0
    valori = leggi_env(cartella / ".env")
    assert valori["WITH_ANIME"] == "si"
    assert valori["LINGUE_SOTTOTITOLI"] == "it,en,ja"
    assert valori["NTFY_TOPIC"] == "casarossi"
    assert valori["MEDIA_DIR"] == "/mnt/grande/mediabox"
    assert valori["SONARR_API_KEY"] == "s"  # chiave già presente: non cambia
    # le altre righe del file restano com'erano
    assert valori["TMDB_API_KEY"] == "abc"


def test_menu_cartella_scelta_dal_numero_del_disco(cartella, monkeypatch, capsys):
    import json

    from configuratore.menu import menu

    (cartella / "dischi.json").write_text(json.dumps([
        {"percorso": "/srv/mediabox/dati", "nome": "Disco del sistema", "libero_gb": 80, "totale_gb": 240},
        {"percorso": "/media/io/Chiavetta/mediabox", "nome": "Disco Chiavetta (USB)", "libero_gb": 57, "totale_gb": 58},
    ]))
    risposte = iter(["c", "2", "s"])
    monkeypatch.setattr("builtins.input", lambda *_: next(risposte))
    assert menu(cartella) == 0
    assert leggi_env(cartella / ".env")["MEDIA_DIR"] == "/media/io/Chiavetta/mediabox"
    assert "57 GB liberi su 58 GB" in capsys.readouterr().out


def test_menu_esci_senza_modifiche(cartella, monkeypatch):
    from configuratore.menu import NESSUNA_MODIFICA, menu

    prima = (cartella / ".env").read_text()
    monkeypatch.setattr("builtins.input", lambda *_: "q")
    assert menu(cartella) == NESSUNA_MODIFICA
    assert (cartella / ".env").read_text() == prima


def test_menu_crea_chiave_lidarr(cartella, monkeypatch):
    from configuratore.menu import menu

    risposte = iter(["3", "s"])
    monkeypatch.setattr("builtins.input", lambda *_: next(risposte))
    menu(cartella)
    valori = leggi_env(cartella / ".env")
    assert valori["WITH_LIDARR"] == "si" and len(valori["LIDARR_API_KEY"]) == 32


def test_percorso_valido():
    from configuratore.menu import percorso_valido

    assert percorso_valido("/mnt/disco/", False) == "/mnt/disco"
    assert percorso_valido("relativo/x", False) is None
    assert percorso_valido("D:\\Mediabox\\", True) == "D:/Mediabox"
    assert percorso_valido('"E:\\Film"', True) == "E:/Film"
    assert percorso_valido("D:", True) is None
    assert percorso_valido("/linux", True) is None


def test_avviso_di_attesa(monkeypatch, capsys):
    from configuratore import rete

    orologio = iter([0, 0, 5, 21, 30, 45])
    monkeypatch.setattr(rete.time, "monotonic", lambda: next(orologio))
    attesa = rete.AvvisoAttesa("Radarr", 600)
    for _ in range(5):
        attesa.ogni_tanto()
    righe = capsys.readouterr().out.splitlines()
    assert righe == [
        "  · Attendo che Radarr sia pronto… (la prima accensione può richiedere qualche minuto)",
        "  · Attendo che Radarr sia pronto… 0:21 (al massimo 10:00)",
        "  · Attendo che Radarr sia pronto… 0:45 (al massimo 10:00)",
    ]


def test_un_servizio_che_non_risponde_non_ferma_gli_altri():
    import httpx

    from configuratore.__main__ import errore_imprevisto

    lento = errore_imprevisto("Lidarr", httpx.ReadTimeout("timed out"))
    assert lento.cosa == "Lidarr risponde troppo lentamente." and "mediabox configura" in lento.cosa_fare
    assert "ConnectError" in errore_imprevisto("Radarr", httpx.ConnectError("no")).cosa
    assert "KeyError" in errore_imprevisto("Jellyfin", KeyError("Id")).cosa


def test_genera_con_tgarr(cartella):
    from configuratore.impostazioni import Impostazioni as I

    env = cartella / ".env"
    env.write_text(env.read_text() + "\nWITH_TGARR=si\nTG_PHONE=+390000000\n")
    imp = I.carica(cartella)
    genera(imp, cartella)
    compose = (cartella / "generato" / "docker-compose.yml").read_text()
    assert "tgarr-crawler:" in compose and "tgarr-db:" in compose
    chiavi = leggi_env(env)
    assert all(len(chiavi[k]) == 48 for k in ("TGARR_API_KEY", "TGARR_DB_PASSWORD", "TGARR_MEILI_KEY"))
    assert chiavi["TGARR_API_KEY"] in compose
    # la seconda volta le chiavi restano le stesse
    genera(I.carica(cartella), cartella)
    assert leggi_env(env)["TGARR_API_KEY"] == chiavi["TGARR_API_KEY"]


def test_indexer_scartati_si_riprovano_dopo_una_settimana(tmp_path):
    import time as t

    from configuratore.servizi.prowlarr import leggi_scartati, salva_scartati

    f = tmp_path / "s.json"
    salva_scartati({"vecchio": t.time() - 8 * 24 * 3600, "recente": t.time()}, f)
    assert list(leggi_scartati(f)) == ["recente"]
    assert leggi_scartati(tmp_path / "manca.json") == {}


def test_indexer_pubblici_aperti():
    from configuratore.servizi.prowlarr import e_pubblico_aperto, priorita_pubblico

    video = {"capabilities": {"categories": [{"id": 2000, "subCategories": [{"id": 2040}]}]}}
    aperto = {"privacy": "public", "protocol": "torrent", "fields": [{"name": "baseUrl"}], "language": "it-IT", **video}
    assert e_pubblico_aperto(aperto) and priorita_pubblico(aperto) == 10
    assert not e_pubblico_aperto({**aperto, "privacy": "private"})
    assert not e_pubblico_aperto({**aperto, "fields": [{"name": "username"}]})
    assert not e_pubblico_aperto({**aperto, "capabilities": {"categories": [{"id": 3000}]}})
    assert priorita_pubblico({**aperto, "language": "en-US"}) == 25


def test_limiti_dimensione():
    from configuratore.servizi.formati import limiti_dimensione

    massimo, preferito = limiti_dimensione({"resolution": 1080}, 10)
    assert round(massimo * 120 / 1024, 1) == 10.0 and preferito == round(massimo / 2, 1)
    assert limiti_dimensione({"resolution": 720}, 10)[0] < massimo
    assert limiti_dimensione({"resolution": 480}, 10)[0] < limiti_dimensione({"resolution": 720}, 10)[0]
    assert limiti_dimensione({"resolution": 2160}, 10) is None


def test_dimensione_max_gb():
    assert Impostazioni({"DIMENSIONE_MAX_GB": "8,5"}).dimensione_max_gb == 8.5
    assert Impostazioni({}).dimensione_max_gb == 10.0
    assert Impostazioni({"DIMENSIONE_MAX_GB": "boh"}).dimensione_max_gb == 10.0


@pytest.mark.parametrize("nome, lingua", [
    ("Film.2023.iTALiAN.1080p.WEB-DL", "it"),
    ("Film.2023.SPANISH.1080p.WEB-DL", "es"),
    ("Film 2023 Castellano 1080p", "es"),
    ("Film.2023.1080p.WEB-DL.x264", "en"),
    ("Film.2023.1080p.ENG.Sub.ITA", "en"),
    ("Film.2023.1080p.ENG.SPA", "es"),
])
def test_lingue_release(nome, lingua):
    from configuratore.servizi.formati import formati, nome_lingua

    trovate = set()
    for codice in ("it", "es", "en"):
        _, condizioni = formati(["it", "es", "en"])[nome_lingua(codice)]
        esiti = []
        for _, valore, negata, _ in condizioni:
            presente = bool(re.search(valore.removeprefix("(?i)"), nome, re.I))
            esiti.append(presente != negata)
        if all(esiti):
            trovate.add(codice)
    assert lingua in trovate
    if lingua != "en":
        assert "en" not in trovate


def test_lingue_audio():
    assert Impostazioni({}).lingue_audio == ["it", "es", "en"]
    assert Impostazioni({"LINGUE_AUDIO": "es, it ,xx,es"}).lingue_audio == ["es", "it"]
    assert Impostazioni({"LINGUE_AUDIO": "zz"}).lingue_audio == ["it", "es", "en"]


def test_tgarr_entra_in_prowlarr_anche_senza_risultati(monkeypatch):
    """Prowlarr rifiuta (400) un indexer acceso che alla prova non trova niente: tgarr appena installato."""
    from configuratore.impostazioni import Impostazioni
    from configuratore.riepilogo import Esito
    from configuratore.servizi import tgarr

    class ProwlarrFinto:
        def __init__(self):
            self.indexer = []
            self.chiamate = []

        def attendi(self):
            pass

        def get(self, percorso, *a, **kw):
            if percorso == "indexer":
                return self.indexer
            if percorso == "indexer/schema":
                return [{"name": "Generic Newznab", "implementation": "Newznab",
                         "fields": [{"name": "baseUrl"}, {"name": "apiPath"}, {"name": "apiKey"}]}]
            if percorso == "appprofile":
                return [{"id": 1}]
            raise AssertionError(percorso)

        def post(self, percorso, dati, cosa="", params=None, **kw):
            self.chiamate.append(("POST", dati["enable"], params))
            if dati["enable"]:  # Prowlarr fa la prova anche con forceSave
                raise ErroreMediabox("Prowlarr non accetta", "no results were returned")
            self.indexer.append({**dati, "id": 7})
            return self.indexer[-1]

        def put(self, percorso, dati, cosa="", params=None, **kw):
            assert percorso == "indexer/7" and params == {"forceSave": "true"}  # alla modifica niente prova
            self.chiamate.append(("PUT", dati["enable"], params))
            self.indexer[0] = dati
            return dati

    finto = ProwlarrFinto()
    monkeypatch.setattr(tgarr, "attendi", lambda *a, **kw: None)
    monkeypatch.setattr(tgarr, "collega_arr", lambda *a, **kw: None)
    monkeypatch.setattr(tgarr, "radarr", lambda imp: None)
    monkeypatch.setattr(tgarr, "prowlarr", lambda imp: finto)
    imp = Impostazioni({"TGARR_API_KEY": "chiave", "WITH_SONARR": "no"})
    tgarr.configura(imp, Esito())
    assert [c[:2] for c in finto.chiamate] == [("POST", False), ("PUT", True)]
    assert finto.indexer[0]["enable"] and finto.indexer[0]["name"] == "Telegram (tgarr)"
    campi = {f["name"]: f.get("value") for f in finto.indexer[0]["fields"]}
    assert campi == {"baseUrl": "http://tgarr:8088/newznab", "apiPath": "/api", "apiKey": "chiave"}

    # di nuovo (mediabox configura): c'è già ed è acceso, non si tocca
    finto.chiamate.clear()
    tgarr.configura(imp, Esito())
    assert finto.chiamate == []


@pytest.mark.parametrize("nome, multi", [
    ("Serie.S01E02.MULTi.1080p.WEB", True),
    ("Film.2023.DUAL.1080p", True),
    ("Serie.S01E02.MULTi-SUB.1080p", False),
    ("Serie.S01E02.1080p.Multi.Subs", False),
])
def test_regex_multi_non_conta_i_sottotitoli(nome, multi):
    from configuratore.servizi.formati import RE_MULTI
    assert bool(re.search(RE_MULTI.removeprefix("(?i)"), nome, re.I)) is multi


def _punti(nome, lingue=("it", "es", "en"), risoluzione=1080):
    """Il punteggio che darebbero Radarr e Sonarr a una release con questo nome."""
    from configuratore.servizi.formati import formati
    totale = 0
    for _, (p, condizioni) in formati(list(lingue)).items():
        esiti = []
        for tipo, valore, negata, _ in condizioni:
            if tipo == "titolo":
                vero = bool(re.search(valore.removeprefix("(?i)"), nome, re.I))
            elif tipo == "gruppo":  # il gruppo è dopo l'ultimo "-", come lo legge Radarr
                vero = "-" in nome and bool(re.search(valore.removeprefix("(?i)"), nome.rsplit("-", 1)[1], re.I))
            else:
                vero = valore == risoluzione
            esiti.append(vero != negata)
        if all(esiti):
            totale += p
    return totale


def test_solo_sottotitoli_non_raggiunge_il_limite():
    """Una puntata con l'italiano solo nei sottotitoli resta sotto il limite: si cerca ancora l'audio italiano."""
    from configuratore.servizi.formati import PUNTI_1080P, PUNTI_LINGUA
    limite = PUNTI_LINGUA[0] + PUNTI_1080P
    assert _punti("Serie.S01E02.1080p.WEB.ENG.ITA.SUB") < limite
    assert _punti("Serie.S01E02.1080p.WEB.ITA.ENG") >= limite
    assert _punti("Serie.S01E02.1080p.WEB.MULTi") < limite  # si cerca ancora una versione con ITA scritto


@pytest.mark.parametrize("migliore, peggiore", [
    # la prima lingua dell'audio vince sempre, anche contro MULTI, multi-sub e sottotitoli
    ("Serie.S01E01.720p.ITA", "Serie.S01E01.1080p.MULTi.Audio.SPA.Multi.Sub.Sub.ITA"),
    ("Serie.S01E01.720p.SPA", "Serie.S01E01.1080p.MULTi.GER.Multi.Subs.ENG.Sub.ITA"),
    # stesso audio: prima i sottotitoli nella prima lingua, poi i multi-sub
    ("Serie.S01E01.1080p.ITA.ENG.Sub.ITA", "Serie.S01E01.1080p.ITA.ENG"),
    ("Serie.S01E01.1080p.ENG.Sub.ITA", "Serie.S01E01.1080p.ENG.Sub.SPA"),
    ("Serie.S01E01.1080p.ENG.Sub.SPA", "Serie.S01E01.1080p.ENG.Multi.Sub"),
    ("Serie.S01E01.1080p.ENG.Multi.Sub", "Serie.S01E01.1080p.ENG"),
    # stessa lingua: multi audio prima del solo audio
    ("Serie.S01E01.1080p.ITA.MULTi.Audio", "Serie.S01E01.1080p.ITA"),
    # "MULTi" senza lingue può avere la prima: tra la prima e la seconda lingua
    ("Serie.S01E01.720p.ITA", "Serie.S01E01.1080p.MULTi.Multi.Sub.Sub.ITA"),
    ("Serie.S01E01.720p.MULTi", "Serie.S01E01.1080p.SPA.Sub.ITA"),
    ("Serie.S01E01.1080p.MULTi", "Serie.S01E01.1080p.ENG"),
    # "MULTi" con le lingue scritte vale per quelle
    ("Serie.S01E01.1080p.MULTi", "Serie.S01E01.1080p.MULTi.SPA.ENG"),
])
def test_prima_l_audio_poi_i_sottotitoli(migliore, peggiore):
    assert _punti(migliore) > _punti(peggiore)


@pytest.mark.parametrize("migliore, peggiore", [
    # stessa lingua: vince la versione vera, non quella ingrandita o di un gruppo scarso
    ("Film.2023.ITA.1080p.WEB-DL-FHC", "Film.2023.ITA.1080p.Upscaled.WEB-DL-FHC"),
    ("Film.2023.ITA.1080p.WEB-DL-FHC", "Film.2023.ITA.1080p.AI.Enhanced-FHC"),
    ("Film.2023.ENG.1080p.BluRay-SPARKS", "Film.2023.ENG.1080p.BluRay-aXXo"),
    # ma la prima lingua resta davanti a tutto
    ("Film.2023.ITA.1080p.Upscaled-aXXo", "Film.2023.SPA.1080p.BluRay-SPARKS"),
])
def test_scarti_di_qualita(migliore, peggiore):
    assert _punti(migliore) > _punti(peggiore)


def test_scarti_non_toccano_i_nomi_normali():
    from configuratore.servizi.formati import RE_GRUPPI_SCARSI, RE_UPSCALE
    for nome in ("Scalextric.2023.1080p", "Regret.2023.ITA.1080p", "Gradevole.2020.ITA"):
        assert not re.search(RE_UPSCALE.removeprefix("(?i)"), nome, re.I)
    assert not re.search(RE_GRUPPI_SCARSI.removeprefix("(?i)"), "mHDx", re.I)
    assert re.search(RE_GRUPPI_SCARSI.removeprefix("(?i)"), "axxo", re.I)


def test_prima_lingua_dalle_impostazioni():
    """Con LINGUE_AUDIO=es,it a vincere è lo spagnolo, anche nei sottotitoli."""
    assert _punti("Serie.S01E01.720p.SPA", ("es", "it")) > _punti("Serie.S01E01.1080p.ITA.Sub.ITA", ("es", "it"))
    assert _punti("Serie.S01E01.ENG.Sub.SPA", ("es", "it")) > _punti("Serie.S01E01.ENG.Sub.ITA", ("es", "it"))


def test_i_bonus_non_superano_mai_una_lingua():
    from configuratore.servizi.formati import PUNTI_1080P, PUNTI_LINGUA, PUNTI_MULTI, PUNTI_MULTI_SUB, PUNTI_SUB
    bonus = PUNTI_MULTI + PUNTI_MULTI_SUB + sum(PUNTI_SUB) + PUNTI_1080P
    assert all(a - b > bonus for a, b in zip(PUNTI_LINGUA, [*PUNTI_LINGUA[1:], 0], strict=True))


def test_minimo_di_fonti_in_prowlarr():
    from configuratore.impostazioni import Impostazioni
    from configuratore.servizi.prowlarr import imposta_min_fonti, min_fonti

    assert min_fonti(Impostazioni({})) == 3
    assert min_fonti(Impostazioni({"MIN_FONTI": "5"})) == 5
    assert min_fonti(Impostazioni({"MIN_FONTI": "tanti"})) == 3 and min_fonti(Impostazioni({"MIN_FONTI": "0"})) == 1

    class ProwlarrFinto:
        def __init__(self):
            self.profili = [{"id": 1, "name": "Standard", "minimumSeeders": 1}]
            self.salvati = []

        def get(self, percorso, *a, **kw):
            return self.profili

        def put(self, percorso, dati, *a, **kw):
            self.salvati.append((percorso, dati["minimumSeeders"]))

    p = ProwlarrFinto()
    imposta_min_fonti(p, 3)
    assert p.salvati == [("appprofile/1", 3)]
    p.profili[0]["minimumSeeders"] = 3
    p.salvati.clear()
    imposta_min_fonti(p, 3)
    assert p.salvati == []  # già giusto: niente da salvare


def test_tailscale_come_servizio_solo_su_linux_e_se_non_c_e_gia(cartella):
    import yaml

    genera(Impostazioni.carica(cartella), cartella)
    compose = yaml.safe_load((cartella / "generato" / "docker-compose.yml").read_text())
    ts = compose["services"]["tailscale"]
    assert ts["network_mode"] == "host" and "/dev/net/tun:/dev/net/tun" in ts["devices"]
    assert ts["image"].startswith("ghcr.io/tailscale/tailscale:v")
    assert "tailscale_stato" in compose["volumes"]
    assert "/var/run/tailscale:/var/run/tailscale" in compose["services"]["impostazioni"]["volumes"]
    # niente containerboot: aspetta l'accesso solo 60 secondi e poi riparte con un link nuovo
    avvio = ts["command"][0]
    assert ts["entrypoint"] == ["/bin/sh", "-c"] and "TS_AUTH_ONCE" not in (ts.get("environment") or {})
    assert "exec tailscaled --statedir=/var/lib/tailscale --socket=/var/run/tailscale/tailscaled.sock" in avvio
    assert "until tailscale --socket=/var/run/tailscale/tailscaled.sock up" in avvio and "--hostname=mediabox" in avvio
    assert ts["init"] is True
    # già installato sul PC (vecchio "mediabox remote"): niente doppione, ma la pagina lo vede
    with open(cartella / ".env", "a") as f:
        f.write("TAILSCALE_HOST=si\n")
    genera(Impostazioni.carica(cartella), cartella)
    compose = yaml.safe_load((cartella / "generato" / "docker-compose.yml").read_text())
    assert "tailscale" not in compose["services"]
    assert "/var/run/tailscale:/var/run/tailscale" in compose["services"]["impostazioni"]["volumes"]
    # Windows: Tailscale si installa con "mediabox remote" (rete dell'host non disponibile)
    with open(cartella / ".env", "a") as f:
        f.write("TAILSCALE_HOST=no\nPIATTAFORMA=windows\n")
    genera(Impostazioni.carica(cartella), cartella)
    compose = yaml.safe_load((cartella / "generato" / "docker-compose.yml").read_text())
    assert "tailscale" not in compose["services"]
    assert not any("tailscale" in v for v in compose["services"]["impostazioni"]["volumes"])


def test_piano_delle_impostazioni(tmp_path):
    from configuratore.piano_impostazioni import Piano, leggi, piano, scrivi

    # la chiave TMDB: solo Cerca va ricreato (lo fa Docker), nessun programma da riconfigurare
    assert piano({"TMDB_API_KEY"}) == Piano(prepara=False, configura=[])
    assert piano({"LINGUE_AUDIO"}).configura == ["radarr", "sonarr"]
    assert piano({"LINGUE_SOTTOTITOLI"}).configura == ["bazarr"]
    serie = piano({"WITH_SONARR", "SONARR_API_KEY"})
    assert serie.prepara and serie.configura == ["sonarr", "prowlarr", "bazarr", "jellyfin"]
    assert piano({"MEDIA_DIR"}) == Piano(prepara=True, configura=[])
    # una voce sconosciuta: si rifà tutto, meglio lento che sbagliato
    assert piano({"VOCE_NUOVA"}) == Piano(prepara=True, configura=None)
    # due salvataggi prima che il PC applichi il primo: si sommano
    scrivi(tmp_path, piano({"LINGUE_AUDIO"}))
    assert scrivi(tmp_path, piano({"LINGUE_SOTTOTITOLI"})).configura == ["radarr", "sonarr", "bazarr"]
    assert (tmp_path / "generato" / "impostazioni.piano").read_text() == "prepara=no\nconfigura=radarr,sonarr,bazarr\n"
    scrivi(tmp_path, piano({"VOCE_NUOVA"}))
    assert leggi(tmp_path) == Piano(prepara=True, configura=None)
    assert "Radarr" in piano({"LINGUE_AUDIO"}).descrizione() and "non si toccano" in piano({"LINGUE_AUDIO"}).descrizione()


def test_configura_solo_alcuni_servizi(monkeypatch, cartella):
    from configuratore import __main__ as principale
    from configuratore.servizi import bazarr, jellyfin, prowlarr, qbittorrent, radarr, sonarr

    fatti = []
    for modulo in (qbittorrent, radarr, sonarr, prowlarr, bazarr, jellyfin):
        monkeypatch.setattr(modulo, "configura", lambda imp, esito, m=modulo.__name__: fatti.append(m.rsplit(".", 1)[-1]))
    monkeypatch.setattr(principale, "CARTELLA_MEDIABOX", cartella)
    (cartella / "generato").mkdir(exist_ok=True)
    with open(cartella / ".env", "a") as f:
        f.write("WITH_SONARR=si\n")
    assert principale._configura(Impostazioni.carica(cartella), {"radarr", "sonarr"}) == 0
    assert fatti == ["radarr", "sonarr"]


def test_pagina_iniziale_con_i_numeri_dei_download(cartella):
    import yaml

    with open(cartella / ".env", "a") as f:
        f.write("WITH_SONARR=si\n")
    genera(Impostazioni.carica(cartella), cartella)
    testo = (cartella / "generato" / "homepage" / "services.yaml").read_text()
    gruppi = {nome: voci for g in yaml.safe_load(testo) for nome, voci in g.items()}
    # in cima al Pannello il ritorno a Cerca, che è la pagina principale
    assert list(gruppi) == ["Cerca", "Guarda", "Download", "Casa", "Manutenzione"]
    torna = {n: v for voce in gruppi["Cerca"] for n, v in voce.items()}
    assert torna["Torna a Cerca"]["href"] == "/cerca/"
    download = {n: v for voce in gruppi["Download"] for n, v in voce.items()}
    assert download["Radarr"]["widget"]["key"] == "{{HOMEPAGE_VAR_RADARR}}"
    assert download["Sonarr"]["widget"]["url"] == "http://sonarr:8989/sonarr"
    # le chiavi vere stanno nel compose, non nella pagina
    compose = (cartella / "generato" / "docker-compose.yml").read_text()
    assert "HOMEPAGE_VAR_RADARR:" in compose
    assert "Lidarr" not in download


def test_cerca_e_la_pagina_principale_e_il_pannello_ha_la_sua_porta(cartella):
    genera(Impostazioni.carica(cartella), cartella)
    caddy = (cartella / "generato" / "Caddyfile").read_text()
    principale, pannello = caddy.split(":8081 {")
    # tutto quello che non è un servizio va a Cerca; i vecchi indirizzi /cerca/... tornano alla radice
    assert "reverse_proxy cerca:8000" in principale.split("# --- Cerca: la pagina principale")[1]
    assert "homepage:3000" not in principale
    assert "redir /cerca " not in principale  # /cerca?q=... sono i risultati di ricerca di Cerca
    assert "redir {re.vecchia_cerca.1}?{query} 301" in principale
    # i servizi restano dove sono, prima della radice
    assert principale.index("handle /jellyfin/*") < principale.index("# --- Cerca: la pagina principale")
    # il Pannello: Homepage, e i link ai servizi tornano all'indirizzo principale (porta 80: senza porta)
    assert "reverse_proxy homepage:3000" in pannello
    # il Pannello è solo per l'amministratore: chiede la sua password
    assert "import pannello" in pannello.split("reverse_proxy homepage:3000")[0]
    assert "redir http://{host}{uri} 302" in pannello
    compose = (cartella / "generato" / "docker-compose.yml").read_text()
    assert '"8081:8081"' in compose
    assert 'PANNELLO_PORT: "8081"' in compose


def test_pannello_con_un_altra_porta_principale(cartella):
    with open(cartella / ".env", "a") as f:
        f.write("HTTP_PORT=8080\nPANNELLO_PORT=9090\n")
    genera(Impostazioni.carica(cartella), cartella)
    caddy = (cartella / "generato" / "Caddyfile").read_text()
    assert "redir http://{host}:8080{uri} 302" in caddy
    compose = (cartella / "generato" / "docker-compose.yml").read_text()
    assert '"9090:8081"' in compose
    assert 'INDIRIZZO_PUBBLICO: "http://mediabox.local:8080"' in compose


# --- utenti di casa ------------------------------------------------------------------
class JellyfinFinto:
    """Risponde come Jellyfin a /Users, /Users/New e /Users/{id}/Policy."""

    def __init__(self, utenti):
        self.utenti = utenti
        self.politiche = {}
        self.password_tolte = []

    def get(self, percorso, cosa, **kw):
        from types import SimpleNamespace
        return SimpleNamespace(json=lambda: [dict(u, Policy=dict(u["Policy"])) for u in self.utenti])

    def post(self, percorso, cosa, **kw):
        from types import SimpleNamespace
        if percorso == "/Users/New":
            nuovo = {"Id": f"id-{kw['json']['Name']}", "Name": kw["json"]["Name"],
                     "Policy": {"IsAdministrator": False, "IsHidden": True, "EnableAllFolders": True}}
            self.utenti.append(nuovo)
            return SimpleNamespace(json=lambda: dict(nuovo, Policy=dict(nuovo["Policy"])))
        id_utente = percorso.split("/")[2]
        if percorso.endswith("/Password"):
            self.password_tolte.append(id_utente)
            return SimpleNamespace(json=lambda: {})
        self.politiche[id_utente] = kw["json"]
        return SimpleNamespace(json=lambda: {})


def test_utenti_di_casa_jellyfin():
    from configuratore.servizi.jellyfin import utenti_di_casa

    jf = JellyfinFinto([
        {"Id": "a1", "Name": "admin", "Policy": {"IsAdministrator": True, "IsHidden": False}},
        {"Id": "m1", "Name": "mario", "HasPassword": True, "Policy": {"IsAdministrator": False, "IsHidden": True}},
    ])
    imp = Impostazioni({"UTENTI_CASA": "Mario, Anna,anna, admin ,"})
    assert imp.utenti_casa == ["Mario", "Anna"]
    utenti_di_casa(jf, imp)
    # Anna creata, visibile sulla TV, non amministratrice; Mario (già c'era) reso visibile
    assert jf.politiche["id-Anna"]["IsHidden"] is False and jf.politiche["id-Anna"]["IsAdministrator"] is False
    assert jf.politiche["m1"]["IsHidden"] is False
    # Mario aveva una password: tolta, gli utenti di casa entrano senza
    assert jf.password_tolte == ["m1"]
    # l'amministratore sparisce dalla schermata della TV
    assert jf.politiche["a1"]["IsHidden"] is True and jf.politiche["a1"]["IsAdministrator"] is True
    # la seconda volta non cambia niente
    jf.utenti = [dict(u, HasPassword=False, Policy={**u["Policy"], **jf.politiche.get(u["Id"], {})}) for u in jf.utenti]
    jf.politiche = {}
    utenti_di_casa(jf, imp)
    assert jf.politiche == {}


def test_senza_utenti_di_casa_jellyfin_non_si_tocca():
    from configuratore.servizi.jellyfin import utenti_di_casa

    jf = JellyfinFinto([{"Id": "a1", "Name": "admin", "Policy": {"IsAdministrator": True, "IsHidden": False}}])
    utenti_di_casa(jf, Impostazioni({}))
    assert jf.politiche == {}


def test_utenti_casa_dalla_pagina():
    from configuratore.piano_impostazioni import piano
    from configuratore.web.procedura import DatiNonValidi, utenti_validi

    assert utenti_validi(" Mario , Anna,mario, Nonna Pina ") == "Mario,Anna,Nonna Pina"
    assert utenti_validi("") == ""
    for sbagliato in ("admin", "Mario<script>", "x" * 31, ",".join(f"u{i}" for i in range(13))):
        with pytest.raises(DatiNonValidi):
            utenti_validi(sbagliato)
    assert piano(["UTENTI_CASA"]).configura == ["jellyfin", "navidrome", "immich"]


def test_navidrome_acceso_di_base(cartella):
    genera(Impostazioni.carica(cartella), cartella)
    compose = (cartella / "generato" / "docker-compose.yml").read_text()
    assert "  navidrome:" in compose
    assert 'source: "D:/Mediabox/media/musica"\n        target: /music\n        read_only: true' in compose
    assert "navidrome_dati:/volumi/navidrome_dati" in compose  # nel backup
    assert 'NAVIDROME_URL: "http://navidrome:4533"' in compose
    caddy = (cartella / "generato" / "Caddyfile").read_text()
    blocco = caddy.split("handle /navidrome/* {", 1)[1].split("\n\t}\n", 1)[0]
    # le app (Amperfy, Symfonium) non sanno passare la password di Caddy: Navidrome ha il suo accesso
    assert "reverse_proxy navidrome:4533" in blocco and "pannello" not in blocco
    # ricerca, album, cuore e play passano da Cerca: anche quello che a casa non c'è (fuori_catalogo.py)
    assert "rewrite * /subsonic/rest/{re.fuori_catalogo.1}?{query}" in blocco and "reverse_proxy cerca:8000" in blocco
    assert "Navidrome" in (cartella / "generato" / "homepage" / "services.yaml").read_text()


def test_navidrome_spento(cartella):
    with open(cartella / ".env", "a") as f:
        f.write("WITH_NAVIDROME=no\n")
    genera(Impostazioni.carica(cartella), cartella)
    compose = (cartella / "generato" / "docker-compose.yml").read_text()
    assert "navidrome" not in compose.replace('NAVIDROME_URL: ""', "")
    assert "handle /navidrome" not in (cartella / "generato" / "Caddyfile").read_text()


def test_piano_utenti_casa_rifa_navidrome():
    from configuratore.piano_impostazioni import piano

    assert piano({"UTENTI_CASA"}).configura == ["jellyfin", "navidrome", "immich"]
    assert piano({"WITH_NAVIDROME"}).configura == ["navidrome"]


def test_configura_navidrome(cartella, monkeypatch):
    import httpx

    from configuratore.riepilogo import Esito
    from configuratore.servizi import navidrome

    with open(cartella / ".env", "a") as f:
        f.write("UTENTI_CASA=Anna,admin,Luca\n")
    imp = Impostazioni.carica(cartella)
    richieste = []

    def gestore(r: httpx.Request) -> httpx.Response:
        richieste.append(r)
        percorso = r.url.path
        if percorso == "/navidrome/auth/createAdmin":
            return httpx.Response(403, json={"error": "Cannot create another first admin"})
        if percorso == "/navidrome/auth/login":
            assert json.loads(r.content) == {"username": "admin", "password": "Pa$$word123"}
            return httpx.Response(200, json={"token": "tok"})
        if percorso == "/navidrome/api/user" and r.method == "GET":
            assert r.headers["x-nd-authorization"] == "Bearer tok"
            return httpx.Response(200, json=[{"userName": "admin"}, {"userName": "anna"}])
        if percorso == "/navidrome/api/user":
            return httpx.Response(200, json={"id": "x"})
        if percorso == "/navidrome/rest/startScan.view":
            return httpx.Response(200, json={"subsonic-response": {"status": "ok"}})
        if percorso == "/navidrome/rest/getInternetRadioStations.view":  # le radio ci sono già
            return httpx.Response(200, json={"subsonic-response": {"internetRadioStations": {
                "internetRadioStation": [{"name": "Rai Radio 1", "streamUrl": "http://rai/1.mp3"}]}}})
        raise AssertionError(percorso)

    vero = httpx.Client
    monkeypatch.setattr(navidrome.httpx, "Client", lambda **kw: vero(transport=httpx.MockTransport(gestore), **kw))
    monkeypatch.setattr(navidrome, "attendi", lambda *a, **kw: None)
    esito = Esito()
    navidrome.configura(imp, esito)

    creati = [json.loads(r.content) for r in richieste if r.url.path.endswith("/api/user") and r.method == "POST"]
    # Anna c'è già (il nome non conta maiuscole), admin è l'amministratore: si crea solo Luca
    assert creati == [{"userName": "Luca", "name": "Luca", "password": "luca", "isAdmin": False}]
    scansione = next(r for r in richieste if r.url.path.endswith("startScan.view"))
    assert "p=" not in str(scansione.url) and scansione.url.params["u"] == "admin"  # mai la password in chiaro
    assert any("Amperfy" in n and "mediabox.local/navidrome" in n for n in esito.note)


def test_navidrome_password_sbagliata(cartella, monkeypatch):
    import httpx

    from configuratore.servizi import navidrome

    risposte = {"/navidrome/auth/createAdmin": 403, "/navidrome/auth/login": 401}
    vero = httpx.Client
    monkeypatch.setattr(navidrome.httpx, "Client", lambda **kw: vero(
        transport=httpx.MockTransport(lambda r: httpx.Response(risposte[r.url.path], json={})), **kw))
    monkeypatch.setattr(navidrome, "attendi", lambda *a, **kw: None)
    with pytest.raises(ErroreMediabox) as e:
        navidrome.configura(Impostazioni.carica(cartella), None)
    assert "ADMIN_PASSWORD" in e.value.cosa_fare


def test_immich_spento_di_base(cartella):
    genera(Impostazioni.carica(cartella), cartella)
    compose = (cartella / "generato" / "docker-compose.yml").read_text()
    assert "immich-server" not in compose and "/copia-foto" not in compose
    assert ":2283" not in (cartella / "generato" / "Caddyfile").read_text()


def test_immich_acceso(cartella):
    with open(cartella / ".env", "a") as f:
        f.write("WITH_IMMICH=si\nFOTO_COPIA_DIR=E:\\Copie\\Foto\\\n")
    genera(Impostazioni.carica(cartella), cartella)
    compose = (cartella / "generato" / "docker-compose.yml").read_text()
    for servizio in ("immich-server:", "immich-machine-learning:", "immich-redis:", "immich-db:"):
        assert f"  {servizio}" in compose
    assert 'source: "D:/Mediabox/foto"\n        target: /data' in compose  # le foto nella cartella dei media
    assert "immich_db:/var/lib/postgresql/data" in compose  # il database in un volume di Docker
    assert '"2283:2283"' in compose and 'IMMICH_URL: "http://immich-server:2283"' in compose
    assert '"E:/Copie/Foto:/copia-foto"' in compose and 'FOTO_COPIA: "si"' in compose
    # la password del database si crea da sola e resta nel .env
    password = Impostazioni.carica(cartella).get("IMMICH_DB_PASSWORD")
    assert len(password) == 48 and compose.count(password) == 2
    caddy = (cartella / "generato" / "Caddyfile").read_text()
    blocco = caddy.split(":2283 {", 1)[1]
    assert "reverse_proxy immich-server:2283" in blocco and "pannello" not in blocco  # l'app non sa la password di Caddy
    assert "private_ranges 100.64.0.0/10" in blocco  # solo casa e Tailscale
    assert "redir /foto http://{host}:2283/" in caddy
    assert "Foto" in (cartella / "generato" / "homepage" / "services.yaml").read_text()


def test_persone_delle_foto(cartella):
    with open(cartella / ".env", "a") as f:
        f.write("UTENTI_CASA=Mario,Anna,Bimbi\n")
    assert Impostazioni.carica(cartella).persone_foto == ["Mario", "Anna", "Bimbi"]
    with open(cartella / ".env", "a") as f:
        f.write("FOTO_PERSONE=Mario, anna ,Anna\n")
    assert Impostazioni.carica(cartella).persone_foto == ["Mario", "anna"]


def test_nomi_e_password_delle_foto():
    from configuratore.servizi import immich

    assert immich.email("Anna Maria") == "anna.maria@mediabox.local"
    assert immich.nome_breve("Nicolò") == "nicolo"
    p = immich.password_iniziale()
    assert len(p) == 14 and p.count("-") == 2 and p != immich.password_iniziale()


def test_configura_immich(cartella, monkeypatch):
    import httpx

    from configuratore.riepilogo import Esito
    from configuratore.servizi import immich

    with open(cartella / ".env", "a") as f:
        f.write("WITH_IMMICH=si\nUTENTI_CASA=Mario,Anna\n")
    imp = Impostazioni.carica(cartella)
    richieste = []
    salvata = {}

    def gestore(r: httpx.Request) -> httpx.Response:
        richieste.append(r)
        percorso = r.url.path
        if percorso == "/api/server/config":
            return httpx.Response(200, json={"isInitialized": False})
        if percorso == "/api/auth/admin-sign-up":
            return httpx.Response(201, json={})
        if percorso == "/api/auth/login":
            return httpx.Response(201, json={"accessToken": "tok"})
        assert r.headers["authorization"] == "Bearer tok"
        if percorso == "/api/system-config" and r.method == "GET":
            return httpx.Response(200, json={"storageTemplate": {"enabled": False, "template": "x"},
                                             "newVersionCheck": {"enabled": True}, "server": {}})
        if percorso == "/api/system-config":
            salvata.update(json.loads(r.content))
            return httpx.Response(200, json={})
        if percorso == "/api/admin/users" and r.method == "GET":
            return httpx.Response(200, json=[{"email": "admin@mediabox.local"}, {"email": "anna@mediabox.local"}])
        if percorso == "/api/admin/users":
            return httpx.Response(201, json={})
        raise AssertionError(percorso)

    vero = httpx.Client
    monkeypatch.setattr(immich.httpx, "Client", lambda **kw: vero(transport=httpx.MockTransport(gestore), **kw))
    monkeypatch.setattr(immich, "attendi", lambda *a, **kw: None)
    esito = Esito()
    immich.configura(imp, esito)

    amministratore = json.loads(next(r for r in richieste if r.url.path.endswith("admin-sign-up")).content)
    # l'amministratore è un account a parte, con la password di mediabox: non è il profilo di nessuno
    assert amministratore == {"email": "admin@mediabox.local", "name": "Amministratore", "password": "Pa$$word123"}
    creati = [json.loads(r.content) for r in richieste if r.url.path == "/api/admin/users" and r.method == "POST"]
    assert len(creati) == 1  # Anna c'è già: si crea solo Mario
    mario = creati[0]
    assert mario["email"] == "mario@mediabox.local" and mario["storageLabel"] == "mario"
    assert mario["shouldChangePassword"] is True and mario["isAdmin"] is False
    assert mario["password"] not in ("mario", "Pa$$word123")  # mai una password che gli altri conoscono
    assert salvata["storageTemplate"] == {"enabled": True, "template": immich.MODELLO_CARTELLE}
    assert salvata["newVersionCheck"]["enabled"] is False
    assert any(mario["password"] in d and "http://192.168.1.10:2283" in d for d in esito.cose_da_fare)


def test_immich_password_sbagliata(cartella, monkeypatch):
    import httpx

    from configuratore.servizi import immich

    risposte = {"/api/server/config": (200, {"isInitialized": True}), "/api/auth/login": (401, {})}
    vero = httpx.Client
    monkeypatch.setattr(immich.httpx, "Client", lambda **kw: vero(transport=httpx.MockTransport(
        lambda r: httpx.Response(risposte[r.url.path][0], json=risposte[r.url.path][1])), **kw))
    monkeypatch.setattr(immich, "attendi", lambda *a, **kw: None)
    with pytest.raises(ErroreMediabox) as e:
        immich.configura(Impostazioni.carica(cartella), None)
    assert "ADMIN_PASSWORD" in e.value.cosa_fare
def test_sistema_volumi_anche_quello_di_navidrome(tmp_path, monkeypatch):
    # Navidrome gira come PUID:PGID: il suo volume, creato di root da Docker, va dato a quell'utente
    from configuratore import prepara as modulo

    for nome in ("navidrome_dati", "cerca_dati", "radarr_config"):
        (tmp_path / nome).mkdir()
    cambiati = []
    monkeypatch.setattr(modulo, "_chown", lambda percorso, uid, gid, ricorsivo=False: cambiati.append(percorso.name))
    modulo.sistema_volumi(Impostazioni({"PUID": "4321", "PGID": "4321"}), tmp_path)
    assert "navidrome_dati" in cambiati and "cerca_dati" in cambiati and "radarr_config" not in cambiati


def test_l_aggiornamento_prepara_le_cartelle_prima_di_avviare():
    for script, prepara, avvio in (("lib/aggiorna.sh", "configuratore prepara", "compose up -d"),
                                   ("lib/aggiorna.ps1", "configuratore prepara", "Invoca-Compose up -d")):
        testo = (RADICE / script).read_text(encoding="utf-8")
        parte = testo[testo.index("aggiorna_servizi" if script.endswith(".sh") else "function Aggiorna-Servizi"):]
        assert parte.index(prepara) < parte.index(avvio), script


def test_disco_scollegato_docker_non_ricrea_la_cartella(cartella):
    """Se il disco dei media manca, Docker non deve creare la cartella vuota sul disco di sistema."""
    import yaml

    genera(Impostazioni.carica(cartella), cartella)
    servizi = yaml.safe_load((cartella / "generato" / "docker-compose.yml").read_text())["services"]
    montaggi = [v for s in servizi.values() for v in s.get("volumes", [])
                if isinstance(v, dict) and str(v.get("source", "")).startswith("D:/Mediabox")]
    assert montaggi and all(v["bind"]["create_host_path"] is False for v in montaggi)
    brevi = [v for s in servizi.values() for v in s.get("volumes", []) if isinstance(v, str)]
    assert not any(v.startswith("D:/Mediabox") for v in brevi)
    assert next(v for v in servizi["homepage"]["volumes"] if isinstance(v, dict))["read_only"] is True


def test_prepara_scrive_il_segno_del_disco(cartella, tmp_path):
    from configuratore.prepara import SEGNO_DISCO, crea_cartelle

    dati = tmp_path / "dati"
    crea_cartelle(Impostazioni.carica(cartella), dati)
    assert (dati / SEGNO_DISCO).exists()
    assert (dati / "media" / "registrazioni" / "tvheadend").is_dir()  # montata da tvheadend


def test_pagina_vede_i_dischi_del_pc_solo_su_linux(cartella):
    import yaml

    genera(Impostazioni.carica(cartella), cartella)  # D:\\Mediabox: Windows? dipende da PIATTAFORMA
    imp = Impostazioni.carica(cartella)
    servizio = yaml.safe_load((cartella / "generato" / "docker-compose.yml").read_text())["services"]["impostazioni"]
    host = [v for v in servizio["volumes"] if isinstance(v, dict) and v["target"] == "/host"]
    if imp.windows:
        assert not host
    else:
        assert host[0]["source"] == "/" and host[0]["read_only"] and host[0]["bind"]["propagation"] == "rslave"


def test_soulseek_spento(cartella):
    with open(cartella / ".env", "a") as f:
        f.write("WITH_SOULSEEK=no\n")
    genera(Impostazioni.carica(cartella), cartella)
    compose = (cartella / "generato" / "docker-compose.yml").read_text()
    assert "slskd" not in compose and 'SOULSEEK_URL: ""' in compose
    assert "handle /soulseek" not in (cartella / "generato" / "Caddyfile").read_text()
    assert not leggi_env(cartella / ".env").get("SOULSEEK_UTENTE")  # nessun account finché è spento


def test_soulseek_acceso_di_base(cartella):
    genera(Impostazioni.carica(cartella), cartella)
    compose = (cartella / "generato" / "docker-compose.yml").read_text()
    chiavi = leggi_env(cartella / ".env")
    # l'account si inventa da solo, una volta sola
    assert chiavi["SOULSEEK_UTENTE"].startswith("mediabox-") and len(chiavi["SOULSEEK_PASSWORD"]) == 24
    assert f'SLSKD_SLSK_USERNAME: "{chiavi["SOULSEEK_UTENTE"]}"' in compose
    assert "  slskd:" in compose and 'SOULSEEK_URL: "http://slskd:5030/soulseek"' in compose
    # la musica si condivide in sola lettura; i download stanno nella loro cartella
    assert 'source: "D:/Mediabox/media/musica"\n        target: /musica\n        read_only: true' in compose
    assert 'source: "D:/Mediabox/downloads/soulseek"\n        target: /data/downloads/soulseek' in compose
    # slskd non parte senza la cartella dei file a metà, né se prova l'IPv6 dove non c'è
    assert 'target: /data/downloads/soulseek-incompleti' in compose
    assert "SLSKD_INCOMPLETE_DIR: /data/downloads/soulseek-incompleti" in compose
    assert "SLSKD_HTTP_IP_ADDRESS: 0.0.0.0" in compose and 'SLSKD_NO_HTTPS: "true"' in compose
    from configuratore.prepara import CARTELLE_DATI
    assert "downloads/soulseek-incompleti" in CARTELLE_DATI
    assert '"50300:50300"' in compose and "slskd_dati:/volumi/slskd_dati" in compose
    caddy = (cartella / "generato" / "Caddyfile").read_text()
    blocco = caddy.split("handle /soulseek/* {", 1)[1].split("}", 1)[0]
    assert "import pannello" in blocco and "reverse_proxy slskd:5030" in blocco
    assert "Soulseek" in (cartella / "generato" / "homepage" / "services.yaml").read_text()
    genera(Impostazioni.carica(cartella), cartella)
    assert leggi_env(cartella / ".env")["SOULSEEK_PASSWORD"] == chiavi["SOULSEEK_PASSWORD"]


def test_piano_soulseek_non_riconfigura_niente():
    from configuratore.piano_impostazioni import piano

    p = piano({"WITH_SOULSEEK"})
    assert p.configura == [] and p.prepara


def test_cartella_delle_richieste_di_riavvio(cartella):
    genera(Impostazioni.carica(cartella), cartella)
    # la crea genera, con l'utente di mediabox: creata da Docker sarebbe di root e Cerca non ci scriverebbe
    assert (cartella / "richieste").is_dir()
    assert "      - ../richieste:/richieste\n" in (cartella / "generato" / "docker-compose.yml").read_text()


def test_sonos_cartella_condivisa(cartella):
    genera(Impostazioni.carica(cartella), cartella)
    assert "samba:" not in (cartella / "generato" / "docker-compose.yml").read_text()  # spenta di base

    with open(cartella / ".env", "a") as f:
        f.write("WITH_SONOS=si\n")
    genera(Impostazioni.carica(cartella), cartella)
    compose = (cartella / "generato" / "docker-compose.yml").read_text()
    blocco = compose.split("  samba:", 1)[1].split("\n\n", 1)[0]
    password = leggi_env(cartella / ".env")["SONOS_PASSWORD"]
    # la password si crea da sola, resta nel .env e non cambia alla volta dopo
    assert len(password) == 10 and password.isalnum() and f'PASS: "{password}"' in blocco
    genera(Impostazioni.carica(cartella), cartella)
    assert leggi_env(cartella / ".env")["SONOS_PASSWORD"] == password
    assert 'RW: "false"' in blocco and '"445:445"' in blocco and 'USER: "sonos"' in blocco
    assert 'source: "D:/Mediabox/media/musica"' in blocco and "read_only: true" in blocco and "target: /shared" in blocco


def test_sonos_non_su_windows(cartella):
    from configuratore.web.procedura import scelte_attuali

    with open(cartella / ".env", "a") as f:
        f.write("WITH_SONOS=si\nPIATTAFORMA=windows\n")
    genera(Impostazioni.carica(cartella), cartella)
    assert "samba:" not in (cartella / "generato" / "docker-compose.yml").read_text()
    valori = leggi_env(cartella / ".env")
    assert "WITH_SONOS" not in [v["chiave"] for v in scelte_attuali(valori)["voci"]]
    valori["PIATTAFORMA"] = "linux"
    s = scelte_attuali(valori)
    assert "WITH_SONOS" in [v["chiave"] for v in s["voci"]]
    # Sonos spesso non conosce mediabox.local: nell'app va l'indirizzo IP
    assert s["sonos"]["percorso"] == "//192.168.1.10/musica" and s["sonos"]["utente"] == "sonos"


def test_piano_sonos_basta_ricreare():
    from configuratore.piano_impostazioni import piano

    p = piano({"WITH_SONOS", "SONOS_PASSWORD"})
    assert p.configura == [] and p.prepara


def _compose(cartella, righe: str = "") -> dict:
    import yaml

    with open(cartella / ".env", "a") as f:
        f.write(righe)
    genera(Impostazioni.carica(cartella), cartella)
    return yaml.safe_load((cartella / "generato" / "docker-compose.yml").read_text())


def test_unpackerr_acceso_di_base_con_i_servizi_attivi(cartella):
    servizi = _compose(cartella, "WITH_LIDARR=si\nLIDARR_API_KEY=l\n")["services"]
    env = servizi["unpackerr"]["environment"]
    assert env["UN_RADARR_0_URL"] == "http://radarr:7878/radarr" and env["UN_RADARR_0_API_KEY"] == "r"
    assert env["UN_LIDARR_0_PATHS_0"] == "/data/downloads"
    assert "UN_SONARR_0_URL" not in env  # Sonarr è spento
    assert servizi["unpackerr"]["image"].startswith("docker.io/golift/unpackerr:")


def test_unpackerr_si_spegne(cartella):
    assert "unpackerr" not in _compose(cartella, "WITH_UNPACKERR=no\n")["services"]


def test_senza_vpn_qbittorrent_ha_le_sue_porte(cartella):
    servizi = _compose(cartella)["services"]
    assert "gluetun" not in servizi
    assert "network_mode" not in servizi["qbittorrent"] and servizi["qbittorrent"]["ports"]


def test_vpn_wireguard_qbittorrent_esce_solo_dalla_vpn(cartella):
    servizi = _compose(cartella, "WITH_VPN=si\nVPN_FORNITORE=mullvad\nVPN_WIREGUARD_CHIAVE=k$y\n"
                                 "VPN_WIREGUARD_INDIRIZZI=10.0.0.2/32\nVPN_PAESI=Switzerland\n")["services"]
    qb, vpn = servizi["qbittorrent"], servizi["gluetun"]
    assert qb["network_mode"] == "service:gluetun" and "ports" not in qb
    assert qb["depends_on"]["gluetun"]["condition"] == "service_healthy"
    # gli altri servizi continuano a chiamarlo "qbittorrent"
    assert vpn["networks"]["default"]["aliases"] == ["qbittorrent"]
    assert vpn["environment"]["VPN_TYPE"] == "wireguard"
    assert vpn["environment"]["WIREGUARD_PRIVATE_KEY"] == "k$$y"  # "$" raddoppiato per Docker Compose
    assert vpn["environment"]["SERVER_COUNTRIES"] == "Switzerland"
    assert "OPENVPN_USER" not in vpn["environment"]


def test_vpn_openvpn(cartella):
    vpn = _compose(cartella, "WITH_VPN=si\nVPN_FORNITORE=nordvpn\nVPN_TIPO=OpenVPN\n"
                             "VPN_UTENTE=u\nVPN_PASSWORD=p\n")["services"]["gluetun"]["environment"]
    assert vpn["VPN_TYPE"] == "openvpn" and vpn["OPENVPN_USER"] == "u" and "WIREGUARD_PRIVATE_KEY" not in vpn
    assert "SERVER_COUNTRIES" not in vpn


@pytest.mark.parametrize("righe, manca", [
    ("WITH_VPN=si\n", "VPN_FORNITORE"),
    ("WITH_VPN=si\nVPN_FORNITORE=mullvad\nVPN_WIREGUARD_CHIAVE=k\n", "VPN_WIREGUARD_INDIRIZZI"),
    ("WITH_VPN=si\nVPN_FORNITORE=nordvpn\nVPN_TIPO=openvpn\nVPN_UTENTE=u\n", "VPN_PASSWORD"),
])
def test_vpn_senza_credenziali_da_errore(cartella, righe, manca):
    with pytest.raises(ErroreMediabox) as e:
        _compose(cartella, righe)
    assert manca in e.value.cosa


def test_piano_vpn_non_riconfigura_tutto():
    from configuratore.piano_impostazioni import piano

    p = piano({"WITH_VPN", "VPN_FORNITORE", "VPN_WIREGUARD_CHIAVE", "WITH_UNPACKERR"})
    assert p.configura == [] and p.prepara


def test_plugin_jellyfin_scelti():
    from configuratore.servizi.jellyfin import plugin_scelti

    assert plugin_scelti(Impostazioni({})) == ["Trakt", "Fanart"]
    assert plugin_scelti(Impostazioni({"WITH_ANIME": "si"})) == ["Trakt", "Fanart", "AniList"]
    assert plugin_scelti(Impostazioni({"JELLYFIN_PLUGIN": " fanart , Fanart,", "WITH_ANIME": "no"})) == ["Fanart"]
    assert plugin_scelti(Impostazioni({"JELLYFIN_PLUGIN": "anilist", "WITH_ANIME": "si"})) == ["AniList"]


def test_installa_solo_i_plugin_che_mancano():
    from configuratore.servizi.jellyfin import installa_plugin

    class Risposta:
        def __init__(self, dati):
            self.dati = dati

        def json(self):
            return self.dati

    class JellyfinFinto:
        def __init__(self):
            self.installati = []

        def get(self, percorso, cosa, **kw):
            if percorso == "/Plugins":
                return Risposta([{"Name": "Fanart"}])
            return Risposta([{"name": "Trakt", "guid": "g-trakt"}, {"name": "Fanart", "guid": "g-fanart"}])

        def post(self, percorso, cosa, **kw):
            self.installati.append((percorso, kw["params"]["assemblyGuid"]))

    jf = JellyfinFinto()
    assert installa_plugin(jf, ["trakt", "Fanart", "Inesistente"]) == ["Trakt"]
    assert jf.installati == [("/Packages/Installed/Trakt", "g-trakt")]
    assert installa_plugin(jf, []) == []


def test_tv_internet():
    from configuratore.servizi.jellyfin import indirizzo_tv_internet

    assert indirizzo_tv_internet(Impostazioni({})) == "http://cerca:8000/canali.m3u"
    assert indirizzo_tv_internet(Impostazioni({"TV_INTERNET": "Nazionali"})) == "http://cerca:8000/canali.m3u?solo=nazionali"
    assert indirizzo_tv_internet(Impostazioni({"TV_INTERNET": "no"})) == ""
    assert indirizzo_tv_internet(Impostazioni({"TV_INTERNET": "https://x/lista.m3u"})) == "https://x/lista.m3u"


def test_radio_scelte_senza_doppioni():
    from configuratore.servizi.navidrome import scegli_radio

    stazioni = [
        {"name": "Rai Radio 1", "url_resolved": "http://rai/1.mp3", "homepage": "http://rai", "lastcheckok": 1},
        {"name": "rai  radio 1", "url_resolved": "http://altro/1.mp3"},  # stesso nome
        {"name": "Copia", "url_resolved": "http://rai/1.mp3"},  # stesso flusso
        {"name": "Rotta", "url_resolved": "http://rotta", "lastcheckok": 0},
        {"name": "Senza indirizzo", "url_resolved": "", "url": "ftp://x"},
        {"name": "Radio 105", "url": "https://105/radio.mp3"},
        {"name": "Terza", "url_resolved": "http://terza"},
    ]
    scelte = scegli_radio(stazioni, 2)
    assert scelte == [{"nome": "Rai Radio 1", "url": "http://rai/1.mp3", "sito": "http://rai"},
                      {"nome": "Radio 105", "url": "https://105/radio.mp3", "sito": ""}]


def test_numero_radio():
    from configuratore.servizi.navidrome import numero_radio

    assert numero_radio(Impostazioni({})) == 40
    assert numero_radio(Impostazioni({"RADIO_INTERNET": "0"})) == 0
    assert numero_radio(Impostazioni({"RADIO_INTERNET": "no"})) == 0
    assert numero_radio(Impostazioni({"RADIO_INTERNET": "1000"})) == 200
    assert numero_radio(Impostazioni({"RADIO_INTERNET": "boh"})) == 40


def test_radio_solo_la_prima_volta(monkeypatch):
    from configuratore.servizi import navidrome

    class NavidromeFinto:
        def __init__(self, presenti):
            self.presenti, self.aggiunte = presenti, []

        def radio(self, imp):
            return self.presenti

        def aggiungi_radio(self, imp, stazione):
            self.aggiunte.append(stazione["nome"])

    monkeypatch.setattr(navidrome, "radio_piu_ascoltate", lambda paese, quante: [{"nome": paese, "url": "u"}])
    nuovo = NavidromeFinto([])
    assert navidrome.aggiungi_radio(nuovo, Impostazioni({"PAESE": "IT"})) == 1 and nuovo.aggiunte == ["IT"]
    gia = NavidromeFinto([{"name": "Mia"}])
    assert navidrome.aggiungi_radio(gia, Impostazioni({})) == 0 and gia.aggiunte == []


def test_navidrome_last_fm_solo_con_la_chiave(cartella):
    env = _compose(cartella)["services"]["navidrome"]["environment"]
    assert env["ND_LISTENBRAINZ_ENABLED"] == "true" and "ND_LASTFM_APIKEY" not in env
    env = _compose(cartella, "LASTFM_API_KEY=abc\nLASTFM_SEGRETO=def\n")["services"]["navidrome"]["environment"]
    assert env["ND_LASTFM_APIKEY"] == "abc" and env["ND_LASTFM_SECRET"] == "def"


def test_tv_internet_toglie_il_vecchio_elenco(monkeypatch):
    from configuratore.riepilogo import Esito
    from configuratore.servizi import jellyfin

    class Risposta:
        def __init__(self, dati):
            self.dati = dati

        def json(self):
            return self.dati

    class JellyfinFinto:
        def __init__(self):
            self.chiamate = []

        def get(self, percorso, cosa, **kw):
            if percorso == "/System/Configuration/livetv":
                return Risposta({"TunerHosts": [
                    {"Id": "vecchio", "Url": "https://iptv-org.github.io/iptv/countries/it.m3u"},
                    {"Id": "mio", "Url": "http://altro/lista.m3u"}]})
            return Risposta([{"Key": "RefreshGuide", "Id": "g"}])

        def post(self, percorso, cosa, **kw):
            self.chiamate.append(("POST", percorso, (kw.get("json") or {}).get("Url")))

        def richiesta(self, metodo, percorso, cosa, **kw):
            self.chiamate.append((metodo, percorso, kw["params"]["id"]))

    jf = JellyfinFinto()
    jellyfin.imposta_tv(jf, Impostazioni({}), Esito())
    assert ("DELETE", "/LiveTv/TunerHosts", "vecchio") in jf.chiamate
    assert ("POST", "/LiveTv/TunerHosts", "http://cerca:8000/canali.m3u") in jf.chiamate
    assert ("POST", "/ScheduledTasks/Running/g", None) in jf.chiamate
    assert not any(c[0] == "DELETE" and c[2] == "mio" for c in jf.chiamate)  # gli elenchi tuoi restano


def test_lidarr_profilo_solo_i_suoi_dischi_e_cartella_aggiornata():
    from configuratore.servizi import lidarr as modulo

    class ArrFinto:
        def __init__(self):
            self.salvati = []
            tipo = lambda chiave, nomi: [{chiave: {"name": n}, "allowed": True} for n in nomi]  # noqa: E731
            self.profili = [{"id": 1, "name": "Standard",
                             "primaryAlbumTypes": tipo("albumType", ("Album", "EP", "Single")),
                             "secondaryAlbumTypes": tipo("albumType", ("Studio", "Compilation", "Soundtrack")),
                             "releaseStatuses": tipo("releaseStatus", ("Official", "Bootleg"))}]

        def get(self, percorso, *a, **kw):
            if percorso == "metadataprofile":
                return self.profili
            return [{"id": 3, "path": modulo.CARTELLA_MUSICA, "defaultMetadataProfileId": 1,
                     "defaultMonitorOption": "latest", "defaultNewItemMonitorOption": "all"}]

        def post(self, percorso, dati, *a, **kw):
            self.salvati.append(("POST", percorso, dati))
            return {**dati, "id": 9}

        def put(self, percorso, dati, *a, **kw):
            self.salvati.append(("PUT", percorso, dati))
            return dati

    arr = ArrFinto()
    id_profilo = modulo.assicura_profilo_metadati(arr)
    assert id_profilo == 9
    _, _, profilo = arr.salvati[0]
    assert profilo["name"] == modulo.PROFILO_METADATI and "id" not in profilo
    assert {t["albumType"]["name"] for t in profilo["primaryAlbumTypes"] if t["allowed"]} == {"Album", "EP"}
    assert {t["albumType"]["name"] for t in profilo["secondaryAlbumTypes"] if t["allowed"]} == {"Studio"}
    modulo.assicura_root_folder(arr, id_profilo)
    metodo, percorso, cartella = arr.salvati[-1]
    assert (metodo, percorso) == ("PUT", "rootfolder/3")
    assert cartella["defaultMetadataProfileId"] == 9 and cartella["defaultMonitorOption"] == "all"
