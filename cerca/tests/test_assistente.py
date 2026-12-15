"""Servizio del Pannello con GitHub, n8n e Ollama simulati."""

import base64
import json
from types import SimpleNamespace

import httpx
import pytest
from fastapi.testclient import TestClient

from app import collegamenti_ai as api
from app.db import Archivio
from app.pannello_ai import app

HEAD = {"X-Sofa-Chat": "1", "X-Sofa-Interno": "accesso"}
FILE = {"repo": "sofa/test", "percorso": "src/a.py", "contenuto": "print(2)\n", "versione": "abc"}


@pytest.fixture
def chat(tmp_path, monkeypatch):
    richieste = []
    monkeypatch.setattr(api, "CHIAVI", tmp_path)

    def gestore(r):
        richieste.append(r)
        if r.url.host == "letta":
            assert "X-N8N-API-KEY" not in r.headers and b"chiave-privata" not in r.content
            return httpx.Response(200, json={"pronto": True, "occupato": False, "testo": "Riavvia Jellyfin"})
        if r.url.host == "api.github.com":
            assert r.headers["authorization"] == "Bearer chiave-privata"
            return httpx.Response(200, json={"default_branch": "main", "commit": {"sha": "abc"}, "sha": "blob",
                                             "type": "file", "content": base64.b64encode(b"print(1)\n").decode(),
                                             "number": 17})
        if r.url.host == "api.deepseek.com":
            assert b"thriller" not in r.content
            return httpx.Response(200, json={"choices": [{"message": {"content": "Ciao"}}]})
        if r.url.host == "impostazioni":
            assert r.headers["X-Sofa-Interno"] == "accesso"
            return httpx.Response(200, json={"modificato": True})
        assert r.url.host == "n8n" and r.headers["X-N8N-API-KEY"] == "chiave-privata"
        return httpx.Response(200, json={"id": "42", "data": [{"name": "Esempio", "active": True}]})

    s = SimpleNamespace(archivio=Archivio(tmp_path / "chat.db"), interno="accesso", proposta=None,
                        config=SimpleNamespace(ai=True, n8n=True, cartella_richieste=tmp_path, cartella_dati=tmp_path),
                        client=httpx.AsyncClient(transport=httpx.MockTransport(gestore)))
    monkeypatch.setattr(app.state, "servizi", s, raising=False)
    c = TestClient(app, headers=HEAD)
    for nome in ("n8n", "GitHub", "DeepSeek"):
        d = {"nome": nome, "chiave": "chiave-privata", "modello": "deepseek-v4-flash" if nome == "DeepSeek" else ""}
        assert c.post("/chiavi", json=d).is_success
    return c, richieste


def test_accesso(chat):
    c, _ = chat
    assert "Assistente" in c.get("/").text
    assert "chiave-privata" not in c.get("/api").text
    assert c.post("/chiavi", json={"nome": "../file", "chiave": "12345678"}).is_error
    assert c.post("/api", json={"testo": "Stato"}, headers={"X-Sofa-Chat": "0"}).status_code == 403
    c.headers.clear()
    assert c.get("/").status_code == c.get("/api").status_code == 403
    assert c.post("/pubblica", json={"conferma": "x"}).status_code == 403


def test_flusso_e_conferma_unica(chat):
    c, richieste = chat
    assert "Esempio" in c.post("/api", json={"testo": "flussi n8n"}).text
    token = c.post("/api", json={"testo": "Crea in n8n un controllo Jellyfin ogni 15 minuti"}).json()["conferma"]
    assert len(richieste) == 1
    assert c.post("/api", json={"conferma": "errato"}).is_error
    assert "42" in c.post("/api", json={"conferma": token}).text
    assert c.post("/api", json={"conferma": token}).is_error
    assert len(richieste) == 2 and richieste[-1].method == "POST"
    flusso = json.loads(richieste[-1].content)
    assert "active" not in flusso
    assert flusso["nodes"][1]["parameters"]["url"] == "http://jellyfin:8096/jellyfin/health"


def test_memoria_e_riavvio(chat, tmp_path):
    c, richieste = chat
    c.post("/api", json={"testo": "Ricorda che preferisco i thriller"})
    app.state.servizi.archivio = Archivio(tmp_path / "chat.db")
    assert "thriller" in c.get("/api").text
    assert c.post("/api", json={"testo": "Consigliami un film"}).json()["ai"]
    assert "thriller" in json.loads(richieste[-1].content)["memoria"]
    assert not (tmp_path / "riavvia-jellyfin").exists()
    assert "conferma" not in c.post("/api", json={"testo": "riavvia tailscale"}).json()
    token = c.post("/api", json={"testo": "riavvia jellyfin"}).json()["conferma"]
    assert not (tmp_path / "riavvia-jellyfin").exists()
    assert c.post("/api", json={"conferma": token}).is_success
    assert (tmp_path / "riavvia-jellyfin").exists()
    assert c.post("/api", json={"provider": "DeepSeek", "testo": "Ciao!"}).json()["testo"] == "Ciao"


def test_comandi(chat, tmp_path):
    c, richieste = chat
    assert c.post("/api", json={"testo": "Terminale"}).is_success
    assert (tmp_path / "diagnosi-pc").exists()
    token = c.post("/api", json={"testo": "Attiva Letta"}).json()["conferma"]
    assert not richieste
    assert c.post("/api", json={"conferma": token}).is_success
    assert richieste[-1].url.path == "/modulo/letta/si"


def test_coding(chat):
    c, richieste = chat
    assert c.post("/leggi", json={**FILE, "percorso": "../segreti.py"}).is_error
    assert not richieste
    assert c.post("/confronta", json={**FILE, "versione": "vecchia"}).is_error
    anteprima = c.post("/confronta", json=FILE).json()
    assert "+print(2)" in anteprima["diff"]
    assert all(r.method == "GET" for r in richieste)
    dati = {"conferma": anteprima["conferma"]}
    assert c.post("/pubblica", json=dati).json()["url"].endswith("/pull/17")
    assert c.post("/pubblica", json=dati).is_error
    assert [r.method for r in richieste[-3:]] == ["POST", "PUT", "POST"]
    assert json.loads(richieste[-2].content)["branch"].startswith("sofa/")
    assert json.loads(richieste[-1].content)["draft"] is True


def test_domanda_locale_con_provider_e_seguito(chat, monkeypatch):
    c, _ = chat
    interrogazioni = []
    monkeypatch.setenv("SOFA_LIBRERIA", "chiave-interna")

    def gestore(r):
        assert r.url.host == "cerca" and r.headers["X-Sofa-Libreria"] == "chiave-interna"
        interrogazioni.append(json.loads(r.content))
        return httpx.Response(200, json={"testo": "Jellyfin · Esempio · S1 · 4 ep."})

    app.state.servizi.client = httpx.AsyncClient(transport=httpx.MockTransport(gestore))
    for t in ("Abbiamo già scaricato la nuova serie di Esempio?", "E la stagione 2?", "Cosa stiamo scaricando?"):
        risultato = c.post("/api", json={"testo": t, "provider": "Groq", "solo_locale": True})
        assert "Jellyfin" in risultato.json()["testo"]
    assert interrogazioni[0] == {"titolo": "esempio", "tipo": "Series", "stagione": None}
    assert interrogazioni[1]["stagione"] == 2 and interrogazioni[1]["titolo"] == "esempio"
    assert interrogazioni[2]["tipo"] == "download"


def test_guida_e_consultazione_senza_effetti(chat, monkeypatch, tmp_path):
    from app import guida_ai

    c, _ = chat
    monkeypatch.setattr(guida_ai, "GUIDA", tmp_path)
    (tmp_path / "README.md").write_text("## Notifiche sul telefono\n\nGuida per collegare ntfy al telefono.")
    (tmp_path / "VERSION").write_text("1.2.3")
    assert "1.2.3" in c.post("/api", json={"testo": "Moduli"}).json()["testo"]
    assert "Terminale" in c.post("/api", json={"testo": "Aiuto"}).json()["testo"]
    chiamate = []

    def gestore(r):
        assert r.url.host == "api.deepseek.com"
        corpo = json.loads(r.content)
        assert "Guida per collegare ntfy" in corpo["messages"][0]["content"]
        assert "privato" not in str(corpo)
        chiamate.append(r)
        risposta = '{"consulta":"pc"}' if len(chiamate) == 1 else '{"consulta":"riavvia","servizio":"jellyfin"}'
        return httpx.Response(200, json={"choices": [{"message": {"content": risposta}}]})

    app.state.servizi.client = httpx.AsyncClient(transport=httpx.MockTransport(gestore))
    c.post("/api", json={"testo": "Ricorda che preferisco il canale privato"})
    domanda = {"testo": "Come configuro le notifiche su ntfy?", "provider": "DeepSeek"}
    assert c.post("/api", json={**domanda, "solo_locale": True}).json() == {"richiede_provider": True}
    assert not chiamate
    assert "Disco" in c.post("/api", json=domanda).json()["testo"]
    r = c.post("/api", json=domanda).json()
    assert "Non posso" in r["testo"] and "conferma" not in r and len(chiamate) == 2
    assert not (tmp_path / "riavvia-jellyfin").exists()


def test_storia_chat_migrazione_e_memoria(chat, tmp_path):
    from app.assistente import profilo
    from app.pannello_ai import ADMIN

    c, richieste = chat
    storia = [{"domanda": "Prima", "testo": "Risposta storica", "ai": False}]
    app.state.servizi.archivio.stato_scrivi("chat_" + profilo(ADMIN), json.dumps(storia))
    assert c.get("/api").json()["cronologia"][0]["domanda"] == "Prima"
    c.post("/api", json={"testo": "Ricorda che preferisco i thriller"})
    c.post("/api", json={"testo": "Parliamo di cinema"})
    primo = json.loads(richieste[-1].content)
    ident = c.post("/conversazioni", json={}).json()["chat"]
    assert c.post("/api", json={"chat": "inesistente", "testo": "Ciao"}).is_error
    assert c.get("/api", params={"chat": ident}).json()["cronologia"] == []
    c.post("/api", json={"chat": ident, "testo": "Come si usa il backup?"})
    nuovo = json.loads(richieste[-1].content)
    assert nuovo["turni"] == [] and "thriller" in nuovo["memoria"] and nuovo["id"] != primo["id"]
    c.post("/conversazioni", json={"chat": ident, "titolo": "Copie"})
    app.state.servizi.archivio = Archivio(tmp_path / "chat.db")
    assert "Copie" in c.get("/api").text
    c.post("/api", json={"testo": "E poi?"})
    ritorno = json.loads(richieste[-1].content)
    assert ritorno["id"] == primo["id"] and ritorno["turni"] == [
        {"role": "user", "content": "Parliamo di cinema"}, {"role": "assistant", "content": "Riavvia Jellyfin"}]
    assert len(c.get("/api").json()["cronologia"]) == 4
    for _ in range(38):
        c.post("/api", json={"testo": "Aiuto"})
    righe = c.get("/api").json()["cronologia"]
    assert len(righe) == 40
    inizio = c.get("/cronologia", params={"chat": "principale", "prima": righe[0]["id"]}).json()["cronologia"]
    assert len(inizio) == 2 and inizio[0]["domanda"] == "Prima"
    assert "Copie" in c.post("/api", json={"testo": "Cerca nelle chat usa il backup"}).json()["testo"]


def test_contesto_provider_e_riservatezza(chat):
    c, richieste = chat
    c.post("/api", json={"testo": "Ricorda che uso il canale riservato"})
    c.post("/api", json={"testo": "Domanda privata locale"})
    c.post("/api", json={"testo": "Parliamo di backup", "provider": "DeepSeek"})
    stato = c.post("/api", json={"testo": "Stato del PC"}).json()
    c.post("/api", json={"testo": "E come lo ripristino?", "provider": "DeepSeek"})
    messaggi = json.loads(richieste[-1].content)["messages"]
    assert messaggi[1:3] == [{"role": "user", "content": "Parliamo di backup"}, {"role": "assistant", "content": "Ciao"}]
    assert messaggi[-1]["content"] == "E come lo ripristino?"
    assert all(t not in str(messaggi) for t in ("privata locale", "GiB", "riservato", "chiave-privata"))
    c.post("/api", json={"testo": "Quale canale?", "provider": "DeepSeek", "condividi_appunti": True,
                         "condividi_risultato": stato["ultimo_risultato"]})
    assert b"GiB" not in richieste[-1].content
    stato = c.post("/api", json={"testo": "Stato del PC"}).json()
    c.post("/api", json={"testo": "Quanto ne rimane?", "provider": "DeepSeek", "condividi_appunti": True,
                         "condividi_risultato": stato["ultimo_risultato"]})
    assert b"GiB" in richieste[-1].content
    assert "canale riservato" in str(json.loads(richieste[-1].content)["messages"][0])
    altra = c.post("/conversazioni", json={}).json()["chat"]
    c.post("/api", json={"chat": altra, "testo": "Ricominciamo", "provider": "DeepSeek"})
    assert len(json.loads(richieste[-1].content)["messages"]) == 2


def test_rete_privata_e_dati_scaduti(chat, tmp_path):
    import os

    c, richieste = chat
    rete = tmp_path / "rete-pc"
    rete.write_text("enp2s0\n192.168.10.28/24\n02:ab:cd:ef:12:34\n192.168.10.1\n100.78.40.2\n")
    for domanda in ("Un ip unico", "L’IP della rete di casa", "Un IP fisso senza Tailscale"):
        r = c.post("/api", json={"testo": domanda, "provider": "DeepSeek"}).json()
        assert "192.168.10.28" in r["testo"] and "02:AB:CD:EF:12:34" in r["testo"]
        assert "100.78.40.2" in r["testo"]
    assert "DHCP" in r["testo"] and not richieste
    c.post("/api", json={"testo": "Ciao!", "provider": "DeepSeek"})
    assert b"192.168.10.28" not in richieste[-1].content
    os.utime(rete, (1, 1))
    assert "Non ho dati recenti" in c.post("/api", json={"testo": "Rete PC"}).json()["testo"]


def test_memoria_automatica_condivisa_solo_locale(chat, tmp_path):
    c, richieste = chat
    for testo in ("Preferisco risposte dettagliate", "In realtà preferisco risposte brevi", "Uso Ubuntu",
                  "Di solito prendo il treno alle 8", "Uso la password superprivata", "Mi piace il cinema?"):
        c.post("/api", json={"provider": "DeepSeek", "testo": testo})
    ident = c.post("/conversazioni", json={}).json()["chat"]

    def chiedi(t):
        return c.post("/api", json={"chat": ident, "testo": t}).json()["testo"]

    app.state.servizi.archivio = Archivio(tmp_path / "chat.db")
    mostra = chiedi("Cosa hai imparato?")
    assert "treno" in mostra and "Ubuntu" in mostra and "brevi" in mostra
    assert all(t not in mostra for t in ("superprivata", "dettagliate", "cinema", "Ciao"))
    chiedi("Come aggiorno il PC?")
    assert "Ubuntu" in json.loads(richieste[-1].content)["memoria"]
    c.post("/api", json={"chat": ident, "provider": "DeepSeek", "testo": "Aiutami a studiare", "condividi_appunti": True})
    assert b"Uso Ubuntu" not in richieste[-1].content and b"risposte brevi" not in richieste[-1].content
    chiedi("Dimentica ricordo 1")
    assert "treno" not in chiedi("Cosa ricordi?")
    chiedi("Disattiva memoria automatica")
    chiedi("Uso un altro computer")
    chiedi("Attiva memoria automatica")
    assert "altro computer" not in chiedi("Cosa ricordi?")
    chiedi("Svuota memoria automatica")
    app.state.servizi.archivio = Archivio(tmp_path / "chat.db")
    assert "Ubuntu" not in chiedi("Cosa ricordi?")


def test_piu_letture_e_proposte(chat):
    c, _ = chat
    risultati = iter(['{"passi":[{"consulta":"pc"},{"consulta":"moduli"}]}', "Analisi locale",
                      '{"proponi":"riavvia","nome":"jellyfin"}',
                      '{"passi":[{"consulta":"riavvia","nome":"cerca"}]}'])
    chiamate = []

    def gestore(r):
        assert r.url.host == "letta"
        chiamate.append(json.loads(r.content))
        return httpx.Response(200, json={"testo": next(risultati)})

    app.state.servizi.client = httpx.AsyncClient(transport=httpx.MockTransport(gestore))
    r = c.post("/api", json={"testo": "Confronta risorse e configurazione e dammi un consiglio"}).json()
    assert "Analisi locale" in r["testo"] and "Disco" in chiamate[1]["guida"] and "configurato" in chiamate[1]["guida"]
    r = c.post("/api", json={"testo": "Mi fai ripartire Jellyfin?"}).json()
    assert "conferma" in r and "jellyfin" in r["testo"]
    assert "conferma" not in c.post("/api", json={"testo": "Continua"}).json()


def test_casa_stati_ambiguita_e_conferma(chat):
    c, _ = chat
    s = app.state.servizi
    s.config.ha_url, s.config.ha_token = "http://casa:8123", "solo-locale"
    voci = [{"entity_id": "light." + nome, "state": "on", "attributes": {"friendly_name": "Luce " + nome,
              "segreto": "escludi"}} for nome in ("studio", "cucina")]
    voci.append({"entity_id": "lock.porta", "state": "locked"})
    modifiche = []

    def gestore(r):
        assert r.url.host == "casa" and r.headers["authorization"] == "Bearer solo-locale"
        if r.method == "POST":
            modifiche.append(r.url.path)
            assert json.loads(r.content) == {"entity_id": "light.cucina"}
            voci[1]["state"] = "off"
            return httpx.Response(200, json=[])
        if r.url.path == "/api/states":
            return httpx.Response(200, json=voci)
        assert r.url.path == "/api/states/light.cucina"
        return httpx.Response(200, json=voci[1])

    s.client = httpx.AsyncClient(transport=httpx.MockTransport(gestore))
    def chiedi(t):
        return c.post("/api", json={"provider": "Groq", "testo": t}).json()

    r = chiedi("Quali luci sono accese?")
    assert "cucina" in r["testo"] and all(t not in str(r) for t in ("escludi", "solo-locale", "lock.porta"))
    assert "conferma" not in chiedi("Spegni la luce")
    proposta = chiedi("La seconda")
    assert not modifiche and "cucina" in proposta["testo"]
    conferma = {"conferma": proposta["conferma"]}
    assert "off" in c.post("/api", json=conferma).json()["testo"]
    assert c.post("/api", json=conferma).is_error
    assert modifiche == ["/api/services/light/turn_off"]
    assert "conferma" not in chiedi("Non spegnere la luce in cucina")


def test_https_voce_conferma_unica(chat, tmp_path):
    c, _ = chat
    for azione in ("Attiva", "Disattiva"):
        token = c.post("/api", json={"testo": azione + " HTTPS voce"}).json()["conferma"]
        file = tmp_path / ("https-voce-" + azione.lower())
        assert not file.exists()
        assert c.post("/api", json={"conferma": token}).is_success and file.exists()
        assert c.post("/api", json={"conferma": token}).is_error
        file.unlink()
    log = tmp_path / "https-voce.log"
    log.write_text("https://pc.esempio.ts.net:8443/assistente/")
    assert "pc.esempio" in c.post("/api", json={"testo": "Esito HTTPS voce"}).text
    log.write_text("https://pc.esempio.ts.net.altro:8443/assistente/")
    assert "pc.esempio" not in c.post("/api", json={"testo": "Esito HTTPS voce"}).text


def test_riepilogo_pannello(chat, monkeypatch):
    c, _ = chat

    def leggi(r):
        if r.url.path == "/interno/pannello":
            assert r.headers["X-Sofa-Libreria"] == "lettura"
            return httpx.Response(200, json=dict(download=3, liberi=10, titolo="omesso"))
        if r.url.path == "/api/v1/workflows":
            return httpx.Response(200, json=dict(data=[dict(active=True, name="omesso")]))
        return httpx.Response(503 if r.url.host == "jellyfin" else 200)

    monkeypatch.setenv("SOFA_LIBRERIA", "lettura")
    app.state.servizi.client = httpx.AsyncClient(transport=httpx.MockTransport(leggi))
    assert c.get("/pannello", headers={"X-Sofa-Interno": ""}).status_code == 403
    r = c.get("/pannello")
    assert "omesso" not in r.text and r.json()["flussi"] == 1 and r.json()["download"] == 3
    assert r.json()["problemi"] == ["jellyfin"]
