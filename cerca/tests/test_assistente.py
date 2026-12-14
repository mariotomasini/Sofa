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
