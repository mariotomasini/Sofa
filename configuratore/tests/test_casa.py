"""Test dei moduli "Casa": AdGuard Home, Home Assistant, evcc, n8n, Speedtest Tracker."""

import io
import json
import shutil
import sqlite3
import zipfile
from pathlib import Path

import httpx
import pytest
import yaml

from configuratore.genera import genera
from configuratore.impostazioni import Impostazioni, leggi_env
from configuratore.messaggi import ErroreMediabox
from configuratore.riepilogo import Esito
from configuratore.servizi import adguard, airplay, casa, homeassistant, speedtest

RADICE = Path(__file__).parents[2]
TUTTI = ("WITH_ADGUARD=si\nWITH_HOMEASSISTANT=si\nWITH_EVCC=si\nWITH_N8N=si\nWITH_SPEEDTEST=si\n"
         "NTFY_TOPIC=casa-prova\n")


@pytest.fixture
def cartella(tmp_path):
    (tmp_path / ".env.example").write_text((RADICE / ".env.example").read_text())
    (tmp_path / ".env").write_text(
        "TMDB_API_KEY=abc\nADMIN_PASSWORD=Pa$$word123\nRADARR_API_KEY=r\nPROWLARR_API_KEY=p\n"
        "SONARR_API_KEY=s\nMEDIA_DIR=/srv/media\nHOST_IP=192.168.1.10\n"
    )
    return tmp_path


def _genera(cartella, righe: str = ""):
    with open(cartella / ".env", "a") as f:
        f.write(righe)
    genera(Impostazioni.carica(cartella), cartella)
    g = cartella / "generato"
    return (yaml.safe_load((g / "docker-compose.yml").read_text()), (g / "Caddyfile").read_text(),
            (g / "homepage" / "services.yaml").read_text())


# --- Spenti di base: un PC già installato che si aggiorna non cambia niente ---------------------

def test_spenti_di_base(cartella):
    v = leggi_env(cartella / ".env.example")
    for chiave in ("WITH_ADGUARD", "WITH_N8N", "WITH_HOMEASSISTANT", "WITH_EVCC", "WITH_SPEEDTEST"):
        assert v[chiave] == "no"
    compose, caddy, servizi = _genera(cartella)
    for nome in ("adguard", "homeassistant", "evcc", "n8n", "speedtest"):
        assert nome not in compose["services"]
    for porta in (":3053", ":5678", ":7070", ":8099", "8123"):
        assert porta not in caddy
    # solo le casse Alexa in AirPlay sono accese di base
    assert "Casse Alexa" in servizi and "Home Assistant" not in servizi and "n8n" not in servizi
    # i volumi ci sono sempre e finiscono nel backup: spegnendo un modulo i dati restano
    volumi = compose["services"]["configuratore"]["volumes"]
    for volume in ("adguard_conf", "n8n_dati", "homeassistant_config", "evcc_dati", "speedtest_config"):
        assert volume in compose["volumes"]
        assert any(str(x).startswith(f"{volume}:/volumi/{volume}") for x in volumi)
    # niente porte DNS pubblicate da Docker
    assert all("53" not in str(p) for s in compose["services"].values() for p in s.get("ports", []))


def test_tutti_accesi(cartella):
    compose, caddy, servizi = _genera(cartella, TUTTI)
    s = compose["services"]
    # AdGuard: il DNS solo sul PC stesso (davanti c'è dnsmasq), l'interfaccia dietro Caddy
    assert sorted(s["adguard"]["ports"]) == ["127.0.0.1:5335:53/tcp", "127.0.0.1:5335:53/udp"]
    # Home Assistant: rete del PC (HomeKit, scoperta dei dispositivi), priorità normale
    ha = s["homeassistant"]
    assert ha["network_mode"] == "host" and "cpu_shares" not in ha and "ports" not in ha
    assert ha["environment"]["TZ"] == "Europe/Rome"
    assert "cpu_shares" not in s["evcc"]
    # in sottofondo: non rallentano Cerca, Jellyfin e il Pannello
    assert s["n8n"]["cpu_shares"] == 512 and s["speedtest"]["cpu_shares"] == 512
    n8n = s["n8n"]["environment"]
    assert n8n["N8N_SECURE_COOKIE"] == "false" and n8n["GENERIC_TIMEZONE"] == "Europe/Rome"
    assert n8n["WEBHOOK_URL"] == "http://mediabox.local:5678/" and n8n["NTFY_TOPIC"] == "casa-prova"
    st = s["speedtest"]["environment"]
    assert st["APP_KEY"].startswith("base64:") and st["DB_CONNECTION"] == "sqlite"
    # la chiave si crea una volta e resta nel .env (segreti solo lì)
    assert leggi_env(cartella / ".env")["SPEEDTEST_APP_KEY"] == st["APP_KEY"]
    # porte dedicate dietro Caddy, solo casa e Tailscale
    for porta, dietro in ((":3053", "adguard:3000"), (":5678", "n8n:5678"), (":7070", "evcc:7070"),
                          (":8099", "speedtest:80")):
        blocco = caddy.split(f"{porta} {{", 1)[1].split("\n}", 1)[0]
        assert f"reverse_proxy {dietro}" in blocco and "private_ranges 100.64.0.0/10" in blocco
        assert f'"{porta[1:]}:{porta[1:]}"' in str(s["caddy"]["ports"]) or f"{porta[1:]}:{porta[1:]}" in s["caddy"]["ports"]
    for percorso in ("/adguard", "/casa", "/evcc", "/n8n", "/speedtest"):
        assert f"redir {percorso} " in caddy
    assert "redir /casa http://{host}:8123/" in caddy
    # Pannello: gruppo Casa, widget AdGuard con le credenziali di mediabox
    for nome in ("Home Assistant", "evcc", "AdGuard", "n8n", "Speedtest"):
        assert nome in servizi
    assert "type: adguard" in servizi and "type: evcc" in servizi
    assert "type: homeassistant" not in servizi  # senza token niente widget (darebbe errore)
    assert s["homepage"]["environment"]["HOMEPAGE_VAR_ADGUARD"] == "Pa$$$$word123"


def test_widget_con_i_token(cartella):
    compose, _, servizi = _genera(cartella, TUTTI + "HA_TOKEN=abc.def\nSPEEDTEST_TOKEN=7|xyz\nADGUARD_PASSWORD=altra\n")
    env = compose["services"]["homepage"]["environment"]
    assistente = compose["services"]["assistente"]["environment"]
    assert assistente["HA_TOKEN"] == "abc.def" and assistente["HOME_ASSISTANT_URL"].endswith(":8123")
    assert env["HOMEPAGE_VAR_HA"] == "abc.def" and env["HOMEPAGE_VAR_SPEEDTEST"] == "7|xyz"
    assert env["HOMEPAGE_VAR_ADGUARD"] == "altra"
    assert "type: homeassistant" in servizi and "type: speedtest" in servizi
    assert "abc.def" not in servizi  # nel file solo il nome della variabile


def test_windows_niente_adguard_ne_home_assistant(cartella):
    compose, _, _ = _genera(cartella, TUTTI + "PIATTAFORMA=windows\n")
    assert "adguard" not in compose["services"] and "homeassistant" not in compose["services"]
    assert "evcc" in compose["services"] and "n8n" in compose["services"]


def test_seriale_di_evcc_solo_se_c_e(cartella):
    compose, _, _ = _genera(cartella, "WITH_EVCC=si\n")
    assert "devices" not in compose["services"]["evcc"]
    compose, _, _ = _genera(cartella, "SERIALE_RILEVATA=/dev/serial/by-id/usb-FTDI-if00\n")
    assert compose["services"]["evcc"]["devices"] == ["/dev/serial/by-id/usb-FTDI-if00:/dev/ttyUSB0"]
    compose, _, _ = _genera(cartella, "EVCC_SERIALE=no\n")
    assert "devices" not in compose["services"]["evcc"]
    compose, _, _ = _genera(cartella, "EVCC_SERIALE=rm -rf /\n")  # solo percorsi /dev/…
    assert "devices" not in compose["services"]["evcc"]


def test_memoria_e_modalita_leggera():
    from configuratore import leggero

    for chiave in ("WITH_HOMEASSISTANT", "WITH_N8N", "WITH_EVCC"):
        assert leggero.MEMORIA_MB[chiave] > 0
    assert "WITH_HOMEASSISTANT" in leggero.DA_SPEGNERE and "WITH_N8N" in leggero.DA_SPEGNERE


# --- Impostazioni dal telefono ---------------------------------------------------------------

@pytest.fixture
def web(tmp_path):
    shutil.copy(RADICE / ".env.example", tmp_path / ".env.example")
    shutil.copy(RADICE / ".env.example", tmp_path / ".env")
    with open(tmp_path / ".env", "a") as f:
        f.write("ADMIN_PASSWORD=unaPassword9\n")
    return tmp_path


def test_impostazioni_casa_dal_telefono(web):
    from configuratore.web import procedura as p

    scelte = p.scelte_attuali(leggi_env(web / ".env"))
    assert set(scelte["casa"]["moduli"]) == {"adguard", "homeassistant", "evcc", "n8n", "speedtest", "airplay"}
    casa_voci = {v["chiave"] for v in scelte["voci"] if v["gruppo"] == "casa"}
    assert casa_voci == {"WITH_ADGUARD", "WITH_HOMEASSISTANT", "WITH_EVCC", "WITH_N8N", "WITH_SPEEDTEST",
                         "WITH_AIRPLAY"}
    cosa = p.salva_impostazioni(web, {"voci": {"WITH_HOMEASSISTANT": True, "WITH_SPEEDTEST": True},
                                      "casa": {"ha_token": "eyJ.abc-def_1", "speedtest_soglia": "50",
                                               "speedtest_token": ""}})
    assert cosa and "Home Assistant" in cosa
    env = leggi_env(web / ".env")
    assert env["WITH_HOMEASSISTANT"] == "si" and env["HA_TOKEN"] == "eyJ.abc-def_1"
    assert env["SPEEDTEST_SOGLIA_MBPS"] == "50" and env.get("SPEEDTEST_TOKEN", "") == ""
    piano = (web / "generato" / "impostazioni.piano").read_text()
    assert "prepara=si" in piano and "homeassistant" in piano and "speedtest" in piano
    # il token non torna mai al browser
    scelte = p.scelte_attuali(leggi_env(web / ".env"))
    assert scelte["casa"]["ha_token_impostato"] and "eyJ" not in json.dumps(scelte)
    # token vuoto: resta quello di prima
    p.salva_impostazioni(web, {"casa": {"ha_token": "", "speedtest_soglia": "50"}})
    assert leggi_env(web / ".env")["HA_TOKEN"] == "eyJ.abc-def_1"
    with pytest.raises(p.DatiNonValidi):
        p.salva_impostazioni(web, {"casa": {"ha_token": "con spazi e \"virgolette\""}})
    with pytest.raises(p.DatiNonValidi):
        p.salva_impostazioni(web, {"casa": {"speedtest_soglia": "tanta"}})


def test_solo_il_token_non_riconfigura_niente():
    from configuratore.piano_impostazioni import piano

    assert piano({"HA_TOKEN"}).configura == [] and not piano({"HA_TOKEN"}).prepara
    assert piano({"SPEEDTEST_SOGLIA_MBPS"}).configura == ["speedtest"]
    assert piano({"WITH_N8N"}).configura == ["n8n"] and piano({"WITH_N8N"}).prepara


def test_pagina_ha_la_sezione_casa(web):
    from fastapi.testclient import TestClient

    from configuratore.web.app import crea_app

    client = TestClient(crea_app(web))
    assert client.post("/impostazioni/api/accedi", json={"password": "unaPassword9"}).status_code == 200
    pagina = client.get("/impostazioni/").text
    for codice in ("adguard", "homeassistant", "evcc", "n8n", "speedtest"):
        assert f'id="casa-{codice}"' in pagina
    for campo in ("ha-token", "speedtest-soglia", "speedtest-token"):
        assert f'id="{campo}"' in pagina


# --- Notifiche e primi passi -----------------------------------------------------------------

def test_primi_passi_e_annuncio_una_volta(tmp_path):
    v = {"WITH_ADGUARD": "si", "NTFY_TOPIC": "t", "TAILSCALE_IP": "100.1.2.3", "HOST_IP": "192.168.1.10"}
    passi = casa.primi_passi(v, "adguard")
    assert any("Override local DNS" in p and "100.1.2.3" in p for p in passi)
    for codice in casa.MODULI:
        assert casa.primi_passi({**v, casa.MODULI[codice].chiave: "si"}, codice)
    mandate = []
    client = httpx.Client(transport=httpx.MockTransport(lambda r: mandate.append(r) or httpx.Response(200)))
    (tmp_path / "generato").mkdir()
    assert casa.annuncia(v, tmp_path, "adguard", client)
    assert not casa.annuncia(v, tmp_path, "adguard", client)  # una volta sola
    assert len(mandate) == 1 and "mediabox.local:3053" in mandate[0].content.decode()
    # spento e riacceso: si annuncia di nuovo
    casa.dimentica_spenti({**v, "WITH_ADGUARD": "no"}, tmp_path)
    assert casa.annuncia(v, tmp_path, "adguard", client) and len(mandate) == 2


# --- AdGuard ---------------------------------------------------------------------------------

def _imp(cartella, righe=""):
    with open(cartella / ".env", "a") as f:
        f.write(righe)
    return Impostazioni.carica(cartella)


def test_configura_adguard_prima_volta(cartella, tmp_path):
    (cartella / "generato").mkdir()
    imp = _imp(cartella, "WITH_ADGUARD=si\n")
    chiamate: list[tuple[str, str, dict | None]] = []
    installato = []

    def gestore(r: httpx.Request) -> httpx.Response:
        corpo = json.loads(r.content) if r.content else None
        chiamate.append((r.method, r.url.path, corpo))
        if r.url.path == "/control/install/get_addresses":
            return httpx.Response(404 if installato else 200, json={})
        if r.url.path == "/control/install/configure":
            installato.append(True)
            return httpx.Response(200)
        assert r.headers["authorization"].startswith("Basic ")
        if r.url.path == "/control/dns_info":
            return httpx.Response(200, json={"ratelimit": 20})
        if r.url.path == "/control/filtering/status":
            return httpx.Response(200, json={"filters": [{"url": adguard.LISTE[0][1]}]})
        return httpx.Response(200)

    segno = tmp_path / "segno"
    client = httpx.Client(base_url="http://adguard:3000", transport=httpx.MockTransport(gestore))
    esito = Esito()
    adguard.configura(imp, esito, cartella, segno=segno, client=client, aspetta=False)
    installa = next(c for c in chiamate if c[1] == "/control/install/configure")[2]
    assert installa["username"] == imp.utente and installa["password"] == "Pa$$word123"
    assert installa["dns"]["port"] == 53 and installa["language"] == "it"
    dns = next(c for c in chiamate if c[1] == "/control/dns_config")[2]
    assert dns["ratelimit"] == 0 and dns["upstream_dns"] == adguard.DNS_CIFRATI
    aggiunte = [c[2]["url"] for c in chiamate if c[1] == "/control/filtering/add_url"]
    assert len(aggiunte) == len(adguard.LISTE) - 1  # la prima c'era già
    assert segno.exists()
    # la seconda volta non tocca le scelte fatte in AdGuard (solo il limite, se qualcuno lo rimette)
    chiamate.clear()
    adguard.configura(imp, Esito(), cartella, segno=segno, client=client, aspetta=False)
    assert [c[1] for c in chiamate if c[0] == "POST"] == ["/control/dns_config"]
    assert chiamate[-1][2] == {"ratelimit": 0}


def test_adguard_password_cambiata(cartella, tmp_path):
    imp = _imp(cartella, "WITH_ADGUARD=si\n")
    client = httpx.Client(base_url="http://adguard:3000", transport=httpx.MockTransport(
        lambda r: httpx.Response(404 if "install" in r.url.path else 401)))
    with pytest.raises(ErroreMediabox) as e:
        adguard.configura(imp, Esito(), cartella, segno=tmp_path / "s", client=client, aspetta=False)
    assert "ADGUARD_PASSWORD" in e.value.cosa_fare


# --- Home Assistant: integrazioni personalizzate ---------------------------------------------

def _zip(file: dict[str, str]) -> bytes:
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        for nome, testo in file.items():
            z.writestr(nome, testo)
    return b.getvalue()


def test_estrai_cartella():
    tag = _zip({"repo-1.0/README.md": "x", "repo-1.0/custom_components/meross_lan/manifest.json": "{}",
                "repo-1.0/custom_components/meross_lan/sub/a.py": "a",
                "repo-1.0/custom_components/meross_lan/../../evil": "no"})
    assert set(homeassistant.estrai_cartella(tag, "meross_lan")) == {"manifest.json", "sub/a.py"}
    allegato = _zip({"manifest.json": "{}", "__init__.py": ""})
    assert set(homeassistant.estrai_cartella(allegato, "hacs")) == {"manifest.json", "__init__.py"}
    with pytest.raises(ValueError):
        homeassistant.estrai_cartella(_zip({"x.txt": ""}), "hacs")


def test_integrazioni_si_aggiornano_senza_toccare_quelle_tue(tmp_path):
    config = tmp_path / "config"
    radice = config / "custom_components"
    (radice / "meross_lan").mkdir(parents=True)  # messa da HACS: senza il segno di mediabox
    (radice / "meross_lan" / "manifest.json").write_text("tuo")
    (config / "configuration.yaml").write_text("mio: si\n")
    scaricati = []

    def gestore(r: httpx.Request) -> httpx.Response:
        scaricati.append(str(r.url))
        dominio = next(i.dominio for i in homeassistant.INTEGRAZIONI if i.indirizzo() == str(r.url))
        if dominio == "midea_ac_lan":
            return httpx.Response(503)  # senza Internet: riprova la prossima volta
        return httpx.Response(200, content=_zip({f"x/custom_components/{dominio}/manifest.json": dominio}))

    client = httpx.Client(transport=httpx.MockTransport(gestore))
    cambiate = homeassistant.prepara(config, client)
    assert "Meross LAN" not in " ".join(cambiate) and len(cambiate) == 2
    assert (radice / "meross_lan" / "manifest.json").read_text() == "tuo"
    assert (config / "configuration.yaml").read_text() == "mio: si\n"  # la configurazione non si tocca
    assert not (radice / "midea_ac_lan").exists()
    hacs = next(i for i in homeassistant.INTEGRAZIONI if i.dominio == "hacs")
    assert (radice / "hacs" / homeassistant.SEGNO).read_text().strip() == hacs.versione
    # stessa versione: non si riscarica niente
    scaricati.clear()
    homeassistant.prepara(config, client)
    assert len(scaricati) == 1  # solo Midea, che mancava
    # nuova versione di mediabox: si aggiorna
    (radice / "hacs" / homeassistant.SEGNO).write_text("0.0.1\n")
    assert homeassistant.da_installare(radice / "hacs", hacs) == "aggiorna"


def test_integrazioni_previste():
    domini = {i.dominio for i in homeassistant.INTEGRAZIONI}
    assert domini == {"hacs", "midea_ac_lan", "meross_lan", "solarman"}
    for i in homeassistant.INTEGRAZIONI:
        assert i.versione and i.indirizzo().startswith("https://github.com/")


# --- Speedtest Tracker -----------------------------------------------------------------------

def test_avvisi_di_speedtest(cartella, tmp_path):
    db = tmp_path / "database.sqlite"
    con = sqlite3.connect(db)
    con.execute('CREATE TABLE settings ("group" TEXT, name TEXT, payload TEXT)')
    for gruppo, nome, valore in (("threshold", "absolute_enabled", False), ("threshold", "absolute_download", 0),
                                 ("notification", "ntfy_enabled", False),
                                 ("notification", "ntfy_on_threshold_failure", False),
                                 ("notification", "ntfy_webhooks", [])):
        con.execute("INSERT INTO settings VALUES (?, ?, ?)", (gruppo, nome, json.dumps(valore)))
    con.commit()
    con.close()
    assert not speedtest.scrivi_avvisi(_imp(cartella, "WITH_SPEEDTEST=si\n"), db)  # senza soglia: niente
    imp = _imp(cartella, "SPEEDTEST_SOGLIA_MBPS=50\nNTFY_TOPIC=casa\n")
    assert speedtest.scrivi_avvisi(imp, db)
    righe = dict(((g, n), json.loads(p)) for g, n, p in sqlite3.connect(db).execute("SELECT * FROM settings"))
    assert righe[("threshold", "absolute_download")] == 50 and righe[("notification", "ntfy_enabled")] is True
    assert righe[("notification", "ntfy_webhooks")][0]["topic"] == "casa"
    assert not speedtest.scrivi_avvisi(imp, db)  # già a posto
    assert not speedtest.scrivi_avvisi(imp, tmp_path / "manca.sqlite")


# --- .env: voci nuove aggiunte da sole -------------------------------------------------------

def test_aggiornamento_aggiunge_le_voci_nuove(tmp_path):
    from configuratore.aggiornamenti import aggiungi_voci_nuove

    vecchio = "WITH_SONARR=no\nIMG_X=a:1\n"
    (tmp_path / ".env.example").write_text(vecchio + "# AdGuard\nWITH_ADGUARD=no\nADGUARD_PORT=3053\nIMG_Y=b:2\n")
    (tmp_path / ".env").write_text("WITH_SONARR=si\nADGUARD_PORT=4000\n")
    aggiungi_voci_nuove(tmp_path, vecchio)
    env = leggi_env(tmp_path / ".env")
    assert env["WITH_ADGUARD"] == "no" and env["ADGUARD_PORT"] == "4000" and env["WITH_SONARR"] == "si"
    assert "IMG_Y" not in env  # le immagini le gestisce già aggiorna_versioni_immagini


def test_chat_opzionale(cartella):
    compose, _, pannello = _genera(cartella)
    assert "letta" not in compose["services"] and "ollama" not in compose["services"]
    assert "/assistente/" in pannello
    assert compose["services"]["assistente"]["environment"]["NOTIFICHE_ATTIVE"] == "no"
    compose, _, _ = _genera(cartella, "WITH_AI=si\nWITH_N8N=si\nNTFY_TOPIC=esempio-sofa-notifiche\n")
    assert compose["services"]["assistente"]["environment"]["NOTIFICHE_ATTIVE"] == "si"
    servizi = compose["services"]
    assert "N8N_TOKEN" not in servizi["cerca"]["environment"]
    chiave = servizi["assistente"]["environment"]["SOFA_LIBRERIA"]
    assert chiave and chiave == servizi["cerca"]["environment"]["SOFA_LIBRERIA"]
    assert chiave != servizi["assistente"]["environment"]["SOFA_INTERNO"]
    assert "SOFA_INTERNO" not in servizi["cerca"]["environment"]
    assert "../README.md:/guida/README.md:ro" in servizi["assistente"]["volumes"]
    assert "assistente_chiavi:/chiavi" in servizi["assistente"]["volumes"]
    assert servizi["assistente"]["environment"]["WITH_AI"] == "si"
    assert compose["networks"]["assistente"]["internal"]
    for nome in ("letta", "ollama"):
        assert not servizi[nome].get("ports")
        assert "/chiavi" not in str(servizi[nome])
    assert "letta_dati:/volumi/letta_dati" in servizi["configuratore"]["volumes"]
    assert not any("ollama" in v for v in servizi["configuratore"]["volumes"])


def test_home_e_voce(cartella):
    compose, caddy, servizi = _genera(cartella)
    voce = compose["services"]["dettatura"]
    assert not voce.get("ports") and voce["read_only"]
    assert voce["environment"]["SOFA_VOCE"] in caddy and "/dettatura/" in servizi
    assert "handle_path /dettatura/* {\n\t\timport pannello" in caddy
    assert "handle / {\n\t\timport pannello" in caddy and "/completo" in caddy
    percorso = cartella / "generato/pannello/index.html"
    html = percorso.read_text()
    assert "/dettatura/" in html and 'href="/n8n"' not in html
    assert "modello-n8n" not in compose["services"]
    compose, _, _ = _genera(cartella, TUTTI + "WITH_AI=si\n")
    html = percorso.read_text()
    for link in ("/assistente/", "/dettatura/", "/cerca/", "/completo", "/n8n", "/casa", "/speedtest"):
        assert f'href="{link}"' in html
    assert "Pa$$word" not in html and voce["environment"]["SOFA_VOCE"] not in html
    ponte = compose["services"]["modello-n8n"]
    assert "ports" not in ponte and "ollama.internal" in ponte["networks"]["n8n_ai"]["aliases"]
    assert compose["networks"]["n8n_ai"]["internal"]
    assert "n8n_ai" in compose["services"]["n8n"]["networks"]
    assert "modelli" not in compose["services"]["n8n"]["networks"]


def test_https_voce_privato(monkeypatch):
    import runpy
    import subprocess

    configura = runpy.run_path(str(RADICE / "lib/https_voce.py"))["configura"]
    stato = {}
    chiamate = []

    def tailscale(cmd, **kwargs):
        chiamate.append(cmd)
        if cmd[1] == "status":
            return json.dumps({"Self": {"DNSName": "pc.esempio.ts.net."}, "BackendState": "Running"})
        if cmd[2] == "status":
            return json.dumps(stato)
        if cmd[2:] == ["--https=8443", "off"]:
            stato.clear()
        else:
            assert cmd[2:] == ["--bg", "--https=8443", "http://127.0.0.1:8081"]
            stato.update(TCP={"8443": {"HTTPS": True}},
                         Web={"pc.esempio.ts.net:8443": {"Handlers": {"/": {"Proxy": cmd[-1]}}}})
        return ""

    monkeypatch.setattr(subprocess, "check_output", tailscale)
    assert configura("attiva", "8081", ["tailscale"]) == "https://pc.esempio.ts.net:8443/assistente/"
    assert configura("disattiva", "8081", ["tailscale"]) == "libero"
    stato["AllowFunnel"] = {"pc.esempio.ts.net:8443": True}
    chiamate.clear()
    assert configura("attiva", "8081", ["tailscale"]) == "occupato"
    assert len(chiamate) == 2


# --- Casse Alexa in AirPlay ------------------------------------------------------------------

TOKEN_TUNNEL = "eyJ" + "a1B2" * 20 + "=="


def test_airplay_acceso_di_base_e_si_spegne(cartella):
    assert leggi_env(cartella / ".env.example")["WITH_AIRPLAY"] == "si"
    compose, _, _ = _genera(cartella)
    assert "airplay" in compose["services"] and "airplay-tunnel" not in compose["services"]
    compose, caddy, _ = _genera(cartella, f"WITH_AIRPLAY=no\nAIRPLAY_TUNNEL_TOKEN={TOKEN_TUNNEL}\n")
    assert "airplay" not in compose["services"] and "airplay-tunnel" not in compose["services"]
    assert "/airplay" not in caddy and "airplay_dati" in compose["volumes"]
    assert "airplay_dati:/volumi/airplay_dati" in compose["services"]["configuratore"]["volumes"]


def test_airplay_acceso(cartella):
    compose, caddy, servizi = _genera(cartella, TUTTI + "WITH_AIRPLAY=si\n")
    a = compose["services"]["airplay"]
    assert a["network_mode"] == "host" and "hostname" not in a  # se no i due avahi litigano
    # versione precisa, non "l'ultima"
    commit = a["build"]["context"].split("#")[1]
    assert len(commit) == 40 and a["image"] == f"mediabox/alexa-airplay:{commit[:7]}"
    # l'audio ascolta solo sul PC e nessuna porta si scontra con gli altri programmi
    ambiente = a["environment"]
    assert ambiente["PUBLIC_BIND"] == "127.0.0.1"
    usate = {str(p).split(":")[0] for p in compose["services"]["caddy"]["ports"]}
    assert not {ambiente["UI_PORT"], ambiente["PUBLIC_PORT"]} & usate
    assert ambiente["UI_PORT"] != ambiente["PUBLIC_PORT"]
    assert "redir /airplay http://{host}:8098/" in caddy and "Casse Alexa" in servizi
    # senza token niente tunnel
    assert "airplay-tunnel" not in compose["services"]
    compose, _, _ = _genera(cartella, f"AIRPLAY_TUNNEL_TOKEN={TOKEN_TUNNEL}\n")
    tunnel = compose["services"]["airplay-tunnel"]
    assert tunnel["environment"]["TUNNEL_TOKEN"] == TOKEN_TUNNEL
    assert TOKEN_TUNNEL not in str(tunnel["command"])  # non si vede nell'elenco dei processi
    compose, _, _ = _genera(cartella, "PIATTAFORMA=windows\n")
    assert "airplay" not in compose["services"] and "airplay-tunnel" not in compose["services"]


def test_token_del_tunnel_dalla_pagina(web):
    from configuratore.web import procedura as p

    p.salva_impostazioni(web, {"casa": {"airplay_token": f"sudo cloudflared service install {TOKEN_TUNNEL}"}})
    env = leggi_env(web / ".env")
    assert env["AIRPLAY_TUNNEL_TOKEN"] == TOKEN_TUNNEL
    scelte = p.scelte_attuali(env)
    assert scelte["casa"]["airplay_token_impostato"] and TOKEN_TUNNEL not in json.dumps(scelte)
    with pytest.raises(p.DatiNonValidi):
        p.salva_impostazioni(web, {"casa": {"airplay_token": "sbagliato"}})


def test_configura_airplay(cartella, tmp_path, monkeypatch):
    chiamate = []
    monkeypatch.setattr(airplay, "attendi", lambda nome, url, timeout: chiamate.append(url))
    esito = Esito()
    airplay.configura(_imp(cartella, "WITH_AIRPLAY=si\n"), esito, tmp_path)
    assert chiamate == ["http://172.28.64.1:8098/api/health"]
    assert any("tunnel" in x for x in esito.cose_da_fare)
