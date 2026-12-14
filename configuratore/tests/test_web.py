"""Test della configurazione dal browser."""

import json
import shutil
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from configuratore.impostazioni import leggi_env
from configuratore.web import procedura as p
from configuratore.web.app import crea_app

RADICE = Path(__file__).resolve().parents[2]


@pytest.fixture
def cartella(tmp_path):
    shutil.copy(RADICE / ".env.example", tmp_path / ".env.example")
    shutil.copy(RADICE / ".env.example", tmp_path / ".env")
    (tmp_path / "dischi.json").write_text(json.dumps([
        {"percorso": "/srv/mediabox/dati", "nome": "Disco del sistema", "libero_gb": 80, "totale_gb": 240},
        {"percorso": "/mnt/grande/mediabox", "nome": "Disco /mnt/grande", "libero_gb": 1800, "totale_gb": 2000,
         "consigliato": True},
    ]))
    return tmp_path


def dati_validi(**altri):
    return {"tmdb": "chiave-corta-123", "password": "unaPassword9", "password2": "unaPassword9",
            "voci": {"WITH_SONARR": False, "WITH_ANIME": True, "WITH_BAZARR": True}, "lingue": "it, en,ja",
            "ntfy": "mediabox-casa!7f", "cartella": "/mnt/grande/mediabox", **altri}


def test_prima_installazione_scrive_env_e_segnale(cartella):
    p.salva_installazione(cartella, dati_validi())
    env = leggi_env(cartella / ".env")
    assert env["TMDB_API_KEY"] == "chiave-corta-123"
    assert env["ADMIN_PASSWORD"] == "unaPassword9"
    assert env["WITH_ANIME"] == "si" and env["WITH_SONARR"] == "si"  # gli anime accendono Sonarr
    assert env["SONARR_API_KEY"]  # chiave generata
    assert env["LINGUE_SOTTOTITOLI"] == "it,en,ja"
    assert env["NTFY_TOPIC"] == "mediabox-casa7f"
    assert env["MEDIA_DIR"] == "/mnt/grande/mediabox"
    assert len(env["IMPOSTAZIONI_SEGRETO"]) == 64
    assert (cartella / p.FLAG_PRONTA).exists()
    assert oct((cartella / ".env").stat().st_mode)[-3:] == "600"
    # i commenti del file restano
    assert "# Chiave API di TMDB" in (cartella / ".env").read_text()
    with pytest.raises(p.DatiNonValidi):
        p.salva_installazione(cartella, dati_validi())  # già configurato


@pytest.mark.parametrize(("modifica", "campo"), [
    ({"password": "corta", "password2": "corta"}, "password"),
    ({"password2": "diversa123"}, "password2"),
    ({"password": 'con"virgolette', "password2": 'con"virgolette'}, "password"),
    ({"cartella": "relativa/film"}, "cartella"),
    ({"lingue": "italiano"}, "lingue"),
])
def test_dati_sbagliati(cartella, modifica, campo):
    with pytest.raises(p.DatiNonValidi) as exc:
        p.salva_installazione(cartella, dati_validi(**modifica))
    assert exc.value.campo == campo
    assert not (cartella / p.FLAG_PRONTA).exists()


def test_dischi_e_consigliato(cartella):
    d = p.dischi(cartella, p.valori(cartella))
    assert [x["percorso"] for x in d] == ["/srv/mediabox/dati", "/mnt/grande/mediabox"]
    assert [x["consigliato"] for x in d] == [False, True]
    (cartella / "dischi.json").write_text("rotto")
    assert p.dischi(cartella, p.valori(cartella))[0]["consigliato"]


LOG = """
== Scarico i programmi (la prima volta può richiedere diversi minuti) ==
  · Scarico jellyfin:12.4 (3 di 12)
== Avvio i servizi ==
Container mediabox-beszel-1 Removed
\x1b[32m  ✔ Servizi avviati\x1b[0m

== Configuro qBittorrent ==
  ✔ Upload limitato
== Configuro Bazarr ==
  ✘ Bazarr non risponde.
    Cosa fare: Aspetta un minuto e riprova.
== Configuro Jellyfin ==
  · Creo le librerie
== Indirizzi di mediabox ==
  Apri http://mediabox.local
"""


def test_lettura_del_registro():
    a = p.leggi_log(LOG)
    assert [x["testo"] for x in a.passi] == [
        "Scarico i programmi", "Avvio i servizi", "Configuro qBittorrent", "Configuro Bazarr", "Configuro Jellyfin"]
    assert [x["stato"] for x in a.passi] == ["fatto", "fatto", "fatto", "errore", "in_corso"]
    assert a.scarico is None  # i download sono finiti
    assert p.leggi_log("== Scarico i programmi ==\n  · Scarico jellyfin:12.4 (3 di 12)\n").scarico == {
        "nome": "jellyfin:12.4", "n": 3, "di": 12}
    assert a.problemi == [
        {"nome": "Configuro Bazarr", "cosa": "Bazarr non risponde.", "cosa_fare": "Aspetta un minuto e riprova."}]
    assert a.ultima_riga == "Creo le librerie"


def test_avanzamento_della_configurazione():
    a = p.leggi_log(
        "== Scarico i programmi ==\n  · Scarico radarr:7 (12 di 12)\n== Avvio i servizi ==\n"
        "== Configuro qBittorrent (1 di 9) ==\n  √ Pronto\n== Configuro Radarr (2 di 9) ==\n"
        "  · Attendo che Radarr sia pronto… 1:40 (al massimo 10:00)\n"
    )
    assert a.configurazione == {"nome": "Radarr", "n": 2, "di": 9}
    assert a.scarico is None
    assert [x["testo"] for x in a.passi][-1] == "Configuro Radarr"
    assert a.ultima_riga == "Attendo che Radarr sia pronto… 1:40 (al massimo 10:00)"


def test_registro_di_windows():
    a = p.leggi_log("== Configuro Bazarr ==\n  √ Pronto\n== Configuro Jellyfin ==\n  × Jellyfin non risponde.\n")
    assert [x["stato"] for x in a.passi] == ["fatto", "errore"]
    assert a.problemi[0]["cosa"] == "Jellyfin non risponde."


def test_avanzamento_finito_legge_esito(cartella):
    (cartella / p.LOG).write_text(LOG)
    (cartella / p.STATO).write_text("fatto\n")
    (cartella / "generato").mkdir()
    (cartella / p.ESITO).write_text(json.dumps({"falliti": [], "da_fare": ["Aggiungi gli indexer"], "note": []}))
    a = p.avanzamento(cartella)
    assert a.stato == "fatto"
    assert all(x["stato"] in ("fatto", "errore") for x in a.passi)
    assert a.problemi == [] and a.da_fare == ["Aggiungi gli indexer"]


def test_pagina_api_e_accesso(cartella):
    client = TestClient(crea_app(cartella))
    r = client.get("/impostazioni/")
    assert r.status_code == 200 and "Configuriamo mediabox" in r.text
    stato = client.get("/impostazioni/api/stato").json()
    assert not stato["configurato"] and stato["scelte"]["voci"] and stato["dischi"]
    assert stato["ntfy_suggerito"].startswith("mediabox-")

    r = client.post("/impostazioni/api/installa", json=dati_validi(password2="altra"))
    assert r.status_code == 400 and r.json()["campo"] == "password2"
    r = client.post("/impostazioni/api/installa", json=dati_validi())
    assert r.status_code == 200
    stato = client.get("/impostazioni/api/stato").json()
    assert stato["configurato"] and stato["connesso"]
    assert stato["applicazione"]["stato"] == "attesa"
    assert "TMDB" not in json.dumps(stato.get("scelte", {})).upper().replace("TMDB_IMPOSTATA", "")

    # un altro browser: deve accedere con la password
    altro = TestClient(crea_app(cartella))
    assert not altro.get("/impostazioni/api/stato").json()["connesso"]
    assert altro.post("/impostazioni/api/impostazioni", json={}).status_code == 401
    assert altro.post("/impostazioni/api/accedi", json={"password": "sbagliata"}).status_code == 401
    assert altro.post("/impostazioni/api/accedi", json={"password": "unaPassword9"}).status_code == 200
    assert altro.get("/impostazioni/api/stato").json()["connesso"]

    # salvataggio dopo l'installazione: segnale per lo script, con la cartella di prima
    (cartella / p.FLAG_PRONTA).unlink()
    r = altro.post("/impostazioni/api/impostazioni", json={"voci": {"WITH_LIDARR": True}, "cartella": "/mnt/altro"})
    assert r.json()["cambiato"]
    assert (cartella / p.FLAG_APPLICA).read_text() == "/mnt/grande/mediabox"
    env = leggi_env(cartella / ".env")
    assert env["WITH_LIDARR"] == "si" and env["LIDARR_API_KEY"] and env["MEDIA_DIR"] == "/mnt/altro"
    assert env["WITH_ANIME"] == "si"  # le voci non mandate restano come sono
    (cartella / p.FLAG_APPLICA).unlink()
    assert not altro.post("/impostazioni/api/impostazioni", json={"voci": {"WITH_LIDARR": True}}).json()["cambiato"]

    # cambiando la password il vecchio accesso non vale più
    p.aggiorna_env(cartella / ".env", {"ADMIN_PASSWORD": "nuovaPassword1"})
    assert not altro.get("/impostazioni/api/stato").json()["connesso"]


def test_verifica_tmdb_senza_rete(cartella, monkeypatch):
    monkeypatch.setattr("configuratore.web.app.TMDB_API", "http://127.0.0.1:9")
    client = TestClient(crea_app(cartella))
    r = client.post("/impostazioni/api/verifica-tmdb", json={"chiave": "abc"}).json()
    assert not r["ok"] and r["sconosciuto"]



def test_chiave_tmdb_facoltativa(cartella):
    # la procedura non la chiede e mediabox è configurato lo stesso
    p.salva_installazione(cartella, dati_validi(tmdb=""))
    assert leggi_env(cartella / ".env")["TMDB_API_KEY"] == ""
    assert p.configurato(cartella)
    (cartella / p.FLAG_PRONTA).unlink()
    # dalle impostazioni si aggiunge e si toglie
    assert p.salva_impostazioni(cartella, {"tmdb": " la-mia-chiave "})
    assert leggi_env(cartella / ".env")["TMDB_API_KEY"] == "la-mia-chiave"
    assert p.salva_impostazioni(cartella, {"tmdb_togli": True})
    assert leggi_env(cartella / ".env")["TMDB_API_KEY"] == ""


def test_modalita_leggera(cartella):
    from configuratore import leggero

    p.aggiorna_env(cartella / ".env", {"MEMORIA_GB": "3.9", "WITH_LIDARR": "si", "WITH_SONARR": "si"})
    spenti = leggero.applica(cartella)
    env = leggi_env(cartella / ".env")
    assert spenti == ["Aiuto per i siti protetti (FlareSolverr)", "Musica da scaricare (Lidarr)",
                      "Musica da Soulseek (slskd)", "Sottotitoli automatici (Bazarr)", "Telegram come fonte (tgarr)"]
    assert env["WITH_FLARESOLVERR"] == env["WITH_LIDARR"] == env["WITH_BAZARR"] == env["WITH_BESZEL"] == "no"
    assert env["WITH_TGARR"] == env["WITH_SOULSEEK"] == "no"
    assert env["WITH_SONARR"] == "si"  # le serie restano come le hai scelte
    assert env["MODALITA_LEGGERA"] == "si"
    # una volta sola: se poi riaccendi qualcosa, resta acceso
    p.aggiorna_env(cartella / ".env", {"WITH_BAZARR": "si"})
    assert leggero.applica(cartella) == []
    assert leggi_env(cartella / ".env")["WITH_BAZARR"] == "si"
    # la pagina lo sa e mostra quanta memoria usa ogni programma
    s = p.scelte_attuali(p.valori(cartella))
    assert s["poca_memoria"] and s["memoria_gb"] == 3.9
    assert {v["chiave"]: v["memoria_mb"] for v in s["voci"]}["WITH_FLARESOLVERR"] == 400
    pagina = TestClient(crea_app(cartella)).get("/impostazioni/").text
    assert "Questo PC ha 3,9 GB di memoria" in pagina and "circa 400 MB" in pagina


def test_con_tanta_memoria_non_cambia_niente(cartella):
    from configuratore import leggero

    p.aggiorna_env(cartella / ".env", {"MEMORIA_GB": "16", "WITH_BAZARR": "si"})
    assert leggero.applica(cartella) == []
    assert leggi_env(cartella / ".env")["WITH_BAZARR"] == "si"
    assert not p.scelte_attuali(p.valori(cartella))["poca_memoria"]


def test_aggiornamenti_dalla_pagina(cartella, monkeypatch):
    from configuratore import aggiornamenti

    (cartella / "VERSION").write_text("1.3.0\n")
    client = TestClient(crea_app(cartella))
    assert client.post("/impostazioni/api/installa", json=dati_validi()).status_code == 200
    (cartella / ".da-applicare").unlink(missing_ok=True)
    (cartella / p.STATO).write_text("fatto")

    senza = TestClient(crea_app(cartella))
    assert senza.get("/impostazioni/api/aggiornamento").status_code == 401
    assert senza.post("/impostazioni/api/aggiornamento/installa", json={}).status_code == 401

    d = client.get("/impostazioni/api/aggiornamento").json()
    assert d["attuale"]["versione"] == "1.3.0" and not d["in_corso"] and d["automatici"]

    monkeypatch.setattr(aggiornamenti, "controlla", lambda c: {"disponibile": True, "ultima": {"fonte": "main"}})
    assert client.post("/impostazioni/api/aggiornamento/controlla", json={}).json()["disponibile"]

    assert client.post("/impostazioni/api/aggiornamento/installa", json={}).json()["ok"]
    assert (cartella / ".da-aggiornare").exists() and (cartella / ".da-applicare").exists()
    d = client.get("/impostazioni/api/aggiornamento").json()
    assert d["in_corso"] and d["stato"]["fase"] == "in_attesa"
    r = client.post("/impostazioni/api/aggiornamento/installa", json={}).json()
    assert "già in corso" in r["messaggio"]

    # il registro mostra solo l'ultimo aggiornamento
    (cartella / "aggiornamenti.log").write_text("== 19/11 ==\nvecchio\n\n== 20/11 ==\n  · Scarico cerca\n")
    assert client.get("/impostazioni/api/aggiornamento").json()["registro"] == ["== 20/11 ==", "  · Scarico cerca"]
    pagina = client.get("/impostazioni/").text
    assert 'id="agg-verifica"' in pagina and 'id="agg-installa"' in pagina


def test_cache_del_browser(cartella):
    client = TestClient(crea_app(cartella))
    pagina = client.get("/impostazioni/")
    assert pagina.headers["cache-control"] == "no-cache"
    import re

    v = re.search(r"procedura\.js\?v=(\w+)", pagina.text).group(1)
    assert f"stile.css?v={v}" in pagina.text
    statico = client.get(f"/impostazioni/static/procedura.js?v={v}")
    assert statico.status_code == 200 and "immutable" in statico.headers["cache-control"]
    assert client.get("/impostazioni/static/logo.svg").headers["cache-control"] == "public, max-age=604800"


def test_impostazioni_download_e_telegram(cartella):
    assert p.salva_impostazioni(cartella, {
        "lingue_audio": "es, it", "dimensione_max_gb": "8,5",
        "telegram": {"api_id": "12345", "api_hash": "A" * 32, "telefono": "+39 333 123 4567"},
    })
    env = leggi_env(cartella / ".env")
    assert env["LINGUE_AUDIO"] == "es,it" and env["DIMENSIONE_MAX_GB"] == "8.5"
    assert env["TG_API_ID"] == "12345" and env["TG_API_HASH"] == "a" * 32 and env["TG_PHONE"] == "+393331234567"
    # hash vuoto: resta quello di prima
    p.salva_impostazioni(cartella, {"telegram": {"api_id": "12345", "api_hash": "", "telefono": ""}})
    assert leggi_env(cartella / ".env")["TG_API_HASH"] == "a" * 32
    with pytest.raises(p.DatiNonValidi):
        p.salva_impostazioni(cartella, {"lingue_audio": "klingon"})
    with pytest.raises(p.DatiNonValidi):
        p.salva_impostazioni(cartella, {"dimensione_max_gb": "500"})
    with pytest.raises(p.DatiNonValidi):
        p.salva_impostazioni(cartella, {"telegram": {"api_id": "abc"}})
    scelte = p.scelte_attuali(leggi_env(cartella / ".env"))
    assert scelte["telegram"]["hash_impostato"] and "api_hash" not in scelte["telegram"]


def test_senza_modifiche_non_salva_e_con_modifiche_rifa_solo_il_necessario(cartella):
    p.salva_installazione(cartella, dati_validi())
    (cartella / p.FLAG_PRONTA).unlink()
    prima = (cartella / ".env").read_text()
    # stesse scelte di adesso: niente salvataggio, niente segnale per il PC
    attuali = leggi_env(cartella / ".env").get("LINGUE_AUDIO", "it,es,en")
    assert p.salva_impostazioni(cartella, {"lingue_audio": attuali}) is None
    assert (cartella / ".env").read_text() == prima and not (cartella / p.FLAG_APPLICA).exists()
    cosa = p.salva_impostazioni(cartella, {"lingue_audio": "es,it"})
    assert "Radarr" in cosa and (cartella / p.FLAG_APPLICA).exists()
    assert (cartella / "generato" / "impostazioni.piano").read_text() == "prepara=no\nconfigura=radarr,sonarr\n"


def test_stato_tailscale(tmp_path):
    import httpx

    socket = tmp_path / "tailscaled.sock"
    assert p.stato_tailscale({}, socket)["stato"] == "spento"
    assert p.stato_tailscale({"PIATTAFORMA": "windows"}, socket)["stato"] == "windows"
    socket.write_text("")

    def con(risposta):
        return httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(200, json=risposta)))

    da_collegare = p.stato_tailscale({}, socket, con({"BackendState": "NeedsLogin", "AuthURL": "https://login.tailscale.com/a/x"}))
    assert da_collegare == {"stato": "da_collegare", "link": "https://login.tailscale.com/a/x"}
    collegato = p.stato_tailscale({"HTTP_PORT": "80"}, socket, con({
        "BackendState": "Running", "Self": {"TailscaleIPs": ["100.101.1.2", "fd7a::1"], "DNSName": "mediabox.tail1.ts.net.",
                                            "KeyExpiry": "2027-05-20T10:00:00Z"},
        "User": {"1": {"LoginName": "io@example.com"}}}))
    assert collegato == {"stato": "collegato", "ip": "100.101.1.2", "indirizzo": "http://100.101.1.2",
                         "nome": "mediabox.tail1.ts.net", "account": "io@example.com", "scade": "2027-05-20",
                         "id": "", "nome_locale": "mediabox.local", "indirizzo_locale": "http://mediabox.local",
                         "dns": False}


STATO_COLLEGATO = {"BackendState": "Running", "Self": {"ID": "nAbc123CNTRL", "TailscaleIPs": ["100.101.1.2"],
                                                        "KeyExpiry": "2027-05-20T10:00:00Z"}}


def _tailscale_locale(tmp_path):
    import httpx

    socket = tmp_path / "tailscaled.sock"
    socket.write_text("")
    return socket, httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(200, json=STATO_COLLEGATO)))


def test_configura_tailscale_sistema_mediabox_local_e_la_scadenza(cartella, tmp_path):
    import httpx

    socket, locale = _tailscale_locale(tmp_path)
    chiamate = []

    def api_tailscale(r):
        chiamate.append((r.method, str(r.url), r.headers["Authorization"], json.loads(r.content)))
        return httpx.Response(200, json={})

    esito = p.configura_tailscale(cartella, " tskey-api-abc ", socket, locale,
                                  httpx.Client(transport=httpx.MockTransport(api_tailscale)))
    assert esito["ok"]
    assert chiamate == [
        ("PATCH", "https://api.tailscale.com/api/v2/tailnet/-/dns/split-dns", "Bearer tskey-api-abc",
         {"mediabox.local": ["100.101.1.2"]}),
        ("POST", "https://api.tailscale.com/api/v2/device/nAbc123CNTRL/key", "Bearer tskey-api-abc",
         {"keyExpiryDisabled": True}),
    ]
    # la chiave non si salva; si ricorda solo che per questo indirizzo è fatto
    env = (cartella / ".env").read_text()
    assert "tskey" not in env
    assert "TAILSCALE_DNS=100.101.1.2" in env
    assert p.stato_tailscale(p.valori(cartella), socket, locale)["dns"] is True


def test_configura_tailscale_chiave_sbagliata(cartella, tmp_path):
    import httpx

    socket, locale = _tailscale_locale(tmp_path)
    with pytest.raises(p.DatiNonValidi, match="tskey-api-"):
        p.configura_tailscale(cartella, "abc", socket, locale)
    rifiuta = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(401, json={})))
    with pytest.raises(p.DatiNonValidi, match="rifiuta la chiave"):
        p.configura_tailscale(cartella, "tskey-api-x", socket, locale, rifiuta)
    assert "TAILSCALE_DNS" not in (cartella / ".env").read_text()


def test_api_tailscale_dns_solo_con_accesso(cartella):
    client = TestClient(crea_app(cartella))
    r = client.post("/impostazioni/api/tailscale/dns", json={"chiave": "tskey-api-x"})
    assert r.status_code == 401


def test_rileggi_dischi_chiavetta_attaccata_dopo(cartella):
    """La pagina chiede al PC di rileggere i dischi: una chiavetta attaccata dopo compare subito."""
    import threading
    import time

    client = TestClient(crea_app(cartella))

    def pc_che_risponde():
        richiesta = cartella / p.RICHIESTA_DISCHI
        for _ in range(100):
            if richiesta.exists():
                time.sleep(0.05)
                elenco = json.loads((cartella / "dischi.json").read_text())
                elenco.append({"percorso": "/media/io/Chiavetta/mediabox", "nome": "Disco Chiavetta (USB)",
                               "libero_gb": 57, "totale_gb": 58})
                (cartella / "dischi.json").write_text(json.dumps(elenco))
                richiesta.unlink()
                return
            time.sleep(0.05)

    pc = threading.Thread(target=pc_che_risponde)
    pc.start()
    r = client.post("/impostazioni/api/dischi", json={})
    pc.join()
    assert r.status_code == 200 and r.json()["riletti"]
    assert "/media/io/Chiavetta/mediabox" in [d["percorso"] for d in r.json()["dischi"]]


def test_rileggi_dischi_pc_che_non_risponde(cartella, monkeypatch):
    import asyncio

    async def subito(_):
        return None

    monkeypatch.setattr(asyncio, "sleep", subito)
    r = TestClient(crea_app(cartella)).post("/impostazioni/api/dischi", json={})
    assert r.status_code == 200 and not r.json()["riletti"] and len(r.json()["dischi"]) == 2


def test_rileggi_dischi_dopo_installazione_serve_accesso(cartella):
    p.salva_installazione(cartella, dati_validi())
    r = TestClient(crea_app(cartella)).post("/impostazioni/api/dischi", json={})
    assert r.status_code == 401
    assert not (cartella / p.RICHIESTA_DISCHI).exists()


def test_avviso_disco_scollegato(cartella):
    client = TestClient(crea_app(cartella))
    assert "non è collegato" not in client.get("/impostazioni/").text
    (cartella / p.DISCO_SCOLLEGATO).write_text("2026-11-28T21:05:00")
    pagina = client.get("/impostazioni/").text
    assert "Il disco di film e musica non è collegato" in pagina and "28/11 alle 21:05" in pagina


def test_dischi_dal_vivo_vede_la_chiavetta(tmp_path):
    """La pagina legge i dischi montati sul PC (anche una chiavetta attaccata dopo), con lo spazio."""
    host = tmp_path / "host"
    chiavetta = host / "media" / "mario" / "Chiavetta Rossa"
    for d in (chiavetta, host / "boot" / "efi"):
        d.mkdir(parents=True)
    h = str(host).replace(" ", "\\040")
    k = str(chiavetta).replace(" ", "\\040")
    mountinfo = tmp_path / "mountinfo"
    mountinfo.write_text(
        f"1 0 8:2 / {h} ro,relatime - ext4 /dev/sda2 ro\n"
        f"2 1 8:1 / {h}/boot/efi ro - vfat /dev/sda1 ro\n"
        f"3 1 8:17 / {k} ro - exfat /dev/sdb1 ro\n"
        f"4 1 8:17 / {k} ro - exfat /dev/sdb1 ro\n"  # stesso disco due volte
        f"5 1 0:5 / {h}/run/user/1000 rw - tmpfs tmpfs rw\n"
        "6 0 0:9 / /mediabox rw - ext4 /dev/sda2 rw\n"
    )
    d = p.dischi_dal_vivo(host, mountinfo)
    assert [x["percorso"] for x in d] == ["/srv/mediabox/dati", "/media/mario/Chiavetta Rossa/mediabox"]
    assert d[1]["nome"] == "Disco Chiavetta Rossa (USB)" and d[1]["totale_gb"] > 0
    assert p.dischi_dal_vivo(tmp_path / "manca", tmp_path / "manca") == []


def test_cerca_dischi_risponde_subito_se_la_pagina_vede_il_pc(cartella, monkeypatch):
    vivi = [{"percorso": "/srv/mediabox/dati", "nome": "Disco del sistema", "libero_gb": 74, "totale_gb": 91},
            {"percorso": "/media/io/Chiavetta/mediabox", "nome": "Disco Chiavetta (USB)", "libero_gb": 57,
             "totale_gb": 58, "consigliato": False}]
    monkeypatch.setattr(p, "dischi_dal_vivo", lambda *a: vivi)
    r = TestClient(crea_app(cartella)).post("/impostazioni/api/dischi", json={})
    assert r.json()["riletti"] and "/media/io/Chiavetta/mediabox" in [x["percorso"] for x in r.json()["dischi"]]
    assert not (cartella / p.RICHIESTA_DISCHI).exists()  # niente da chiedere al PC


def test_assistente_puo_cambiare_solo_i_moduli_previsti(cartella, monkeypatch):
    p.salva_installazione(cartella, dati_validi())
    monkeypatch.setenv("SOFA_INTERNO", "interno")
    client = TestClient(crea_app(cartella))
    assert client.post("/modulo/letta/si").status_code == 401
    client.headers.update({"X-Sofa-Interno": "interno"})
    assert client.post("/modulo/tailscale/no").is_error
    assert client.post("/modulo/letta/si").json()["modificato"]
    assert leggi_env(cartella / ".env")["WITH_AI"] == "si"
    assert (cartella / p.FLAG_APPLICA).exists()
    assert client.post("/modulo/n8n/si").status_code == 409
