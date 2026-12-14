"""Richiesta libera → piano → approvazione → n8n, con fonti simulate."""

import asyncio
import json
from datetime import datetime
from types import SimpleNamespace

import httpx
import pytest
from fastapi.testclient import TestClient

from app import collegamenti_ai, flussi_ai, treni
from app.db import Archivio
from app.pannello_ai import app
from app.rete import ErroreServizio

GIORNO = datetime(2026, 12, 14, 8, 15, tzinfo=treni.ROMA)
R = {"tipo": "treno", "da": "Alfa", "a": "Beta", "giorni": [1, 2, 3], "ora": "08:15", "soglia": 6}
PIANO = {"regole": [R, {"tipo": "servizio", "servizio": "jellyfin", "ogni": 10, "giorni": [1, 2, 3]}]}
HEAD = {"X-Sofa-Chat": "1", "X-Sofa-Interno": "accesso"}


@pytest.fixture
def ambiente(tmp_path, monkeypatch):
    dati = SimpleNamespace(piano=PIANO, versione="v1", n8n=[], ritardo=7, binario="3", tipo="PG",
                           destinazione="S00002", partenze=True)
    monkeypatch.setattr(collegamenti_ai, "CHIAVI", tmp_path)
    collegamenti_ai.salva(collegamenti_ai.Collegamento(nome="n8n", chiave="privata-n8n"))

    def rispondi(r):
        if r.url.host == "letta":
            assert b"privata-n8n" not in r.content and b"Alfa" in r.content
            return httpx.Response(200, json={"testo": json.dumps(dati.piano)})
        if r.url.host == "n8n":
            assert r.headers["X-N8N-API-KEY"] == "privata-n8n"
            dati.n8n.append(r)
            if r.url.path.endswith("/publish"):
                assert json.loads(r.content) == {"versionId": "v1"}
                return httpx.Response(200, json={"activeVersionId": "v1"})
            return httpx.Response(201, json={"id": "nuovo", "versionId": dati.versione})
        if r.url.host == "jellyfin":
            return httpx.Response(503)
        assert r.url.host == "www.viaggiatreno.it"
        assert "X-N8N-API-KEY" not in r.headers
        if "/autocompletaStazione/" in r.url.path:
            return httpx.Response(200, text="ALFA|S00001" if r.url.path.endswith("ALFA") else "BETA CENTRALE|S00002")
        if "/partenze/" in r.url.path:
            return httpx.Response(200, json=[{
                "numeroTreno": 123, "codOrigine": "S00001", "destinazione": "GAMMA", "dataPartenzaTreno": 1797202800000,
                "compOrarioPartenza": "08:15", "orarioPartenza": int(GIORNO.timestamp()*1000), "ritardo": dati.ritardo,
                "binarioProgrammatoPartenzaDescrizione": "3", "binarioEffettivoPartenzaDescrizione": dati.binario,
            }] if dati.partenze else [])
        assert "/andamentoTreno/" in r.url.path
        return httpx.Response(200, json={"tipoTreno": dati.tipo,
                                         "fermate": [{"id": "S00001"}, {"id": dati.destinazione}, {"id": "S00003"}]})

    s = SimpleNamespace(archivio=Archivio(tmp_path / "chat.db"), interno="accesso",
                        config=SimpleNamespace(ai=True, n8n=True, ntfy=True, cartella_dati=tmp_path),
                        client=httpx.AsyncClient(transport=httpx.MockTransport(rispondi)))
    monkeypatch.setattr(app.state, "servizi", s, raising=False)
    return TestClient(app, headers=HEAD), dati, s


def proposta(c):
    return c.post("/api", json={"testo": "Crea un flusso n8n per il treno da Alfa a Beta e monitora Jellyfin"})


@pytest.mark.parametrize("attiva", [False, True])
def test_approvazione(ambiente, attiva):
    c, dati, _ = ambiente
    piano = proposta(c).json()
    assert "BETA CENTRALE" in piano["testo"] and "jellyfin" in piano["testo"]
    assert piano["attivabile"] and not dati.n8n
    conferma = {"conferma": piano["conferma"], "attiva": attiva}
    assert c.post("/api", json=conferma).is_success
    assert c.post("/api", json=conferma).is_error
    assert len(dati.n8n) == (2 if attiva else 1)
    if attiva:
        assert dati.n8n[1].url.path == "/api/v1/workflows/nuovo/publish"
    flusso = json.loads(dati.n8n[0].content)
    assert len(flusso["nodes"]) == 8 and len(flusso["connections"]) == 6
    assert b"privata-n8n" not in dati.n8n[0].content
    assert flusso["settings"]["timezone"] == "Europe/Rome"
    token = flusso["nodes"][5]["parameters"]["headerParameters"]["parameters"][0]["value"]
    interno = TestClient(app)
    assert interno.post("/evento", headers={"X-Sofa-Evento": "f"*64}).status_code == 403
    assert interno.post("/api", headers={"X-Sofa-Evento": token}).status_code == 403


def test_manca_versione(ambiente):
    c, dati, _ = ambiente
    dati.versione = None
    token = proposta(c).json()["conferma"]
    risposta = c.post("/api", json={"conferma": token, "attiva": True})
    assert "attivazione saltata" in risposta.json()["testo"]
    assert len(dati.n8n) == 1


def test_solo_anteprima_senza_n8n(ambiente):
    c, dati, s = ambiente
    s.config.n8n = False
    piano = proposta(c).json()
    assert "Anteprima" in piano["testo"] and "conferma" not in piano
    assert not dati.n8n


def test_piano_non_fidato_e_ntfy(ambiente):
    c, dati, s = ambiente
    dati.piano = {"regole": [{**R, "url": "https://example.org"}]}
    assert proposta(c).is_error
    dati.piano = {"regole": [{"tipo": "shell", "comando": "ls"}]}
    assert proposta(c).is_error
    dati.piano = PIANO
    s.config.ntfy = False
    piano = proposta(c).json()
    assert not piano["attivabile"]
    assert c.post("/api", json={"conferma": piano["conferma"], "attiva": True}).is_error
    assert not dati.n8n


def test_controllo_treno(ambiente, monkeypatch):
    c, dati, s = ambiente
    token = proposta(c).json()["conferma"]
    c.post("/api", json={"conferma": token})
    nodo = json.loads(dati.n8n[0].content)["nodes"][1]
    firma = nodo["parameters"]["headerParameters"]["parameters"][0]["value"]
    orologio = iter(range(100, 2000, 120))
    monkeypatch.setattr(flussi_ai, "time", SimpleNamespace(time=lambda: next(orologio)))

    def esegui():
        return asyncio.run(flussi_ai.evento(s, firma, {}, GIORNO))["avviso"]

    assert "7 min" in esegui()
    assert not esegui()
    dati.ritardo = 5
    assert not esegui()
    dati.binario = "7"
    assert "binario cambiato da 3 a 7" in esegui()
    dati.tipo = "ST"
    assert "soppresso" in esegui()
    dati.destinazione = "S00009"
    assert not esegui()
    dati.partenze = False
    assert not esegui()


def test_mezzanotte():
    regola = {**R, "ora": "00:12", "giorni": [1]}
    prima = datetime(2026, 12, 13, 23, 45, tzinfo=treni.ROMA)
    assert flussi_ai.finestra(regola, prima).day == 14
    assert not flussi_ai.finestra(regola, GIORNO)
    assert "0,23" in flussi_ai.orario(regola)


def test_redirect_esterno_bloccato():
    def gestore(r):
        assert r.url.host == "www.viaggiatreno.it"
        return httpx.Response(301, headers={"Location": "https://example.org/"})

    with pytest.raises(httpx.HTTPStatusError):
        asyncio.run(treni.leggi(httpx.AsyncClient(transport=httpx.MockTransport(gestore)), "autocompletaStazione/ALFA"))


def test_manca_stazione():
    with pytest.raises(ErroreServizio):
        asyncio.run(flussi_ai.valida(None, {**R, "da": "../"}, {}))


def test_promemoria_e_disco(ambiente):
    c, dati, s = ambiente
    dati.piano = {"regole": [
        {"tipo": "promemoria", "ora": "08:15", "testo": "Prepara lo zaino", "giorni": [1, 7]},
        {"tipo": "disco", "soglia": 10, "ogni": 60, "giorni": [1, 2]},
    ]}
    piano = c.post("/api", json={"testo": "Alfa", "progetta": True}).json()
    assert "Prepara lo zaino" in piano["testo"] and "10 GiB" in piano["testo"]
    assert c.post("/api", json={"conferma": piano["conferma"]}).is_success
    nodi = json.loads(dati.n8n[0].content)["nodes"]
    assert nodi[0]["parameters"]["rule"]["interval"][0]["expression"] == "0 15 8 * * 1,0"
    assert nodi[4]["parameters"]["rule"]["interval"][0]["expression"] == "0 0 * * * 1,2"
    firma = nodi[1]["parameters"]["headerParameters"]["parameters"][0]["value"]
    assert asyncio.run(flussi_ai.evento(s, firma, {}, GIORNO))["avviso"] == "Prepara lo zaino"


def test_connessione_letta_interrotta(ambiente):
    c, dati, s = ambiente
    tentativi = []

    def gestore(r):
        tentativi.append(r.url.host)
        if r.url.host == "letta":
            raise httpx.RemoteProtocolError("risposta interrotta")
        assert r.url.host == "ollama" and r.url.path == "/api/chat"
        assert b"privata-n8n" not in r.content and "authorization" not in r.headers
        assert json.loads(r.content)["format"] == "json"
        return httpx.Response(200, json={"message": {"content": json.dumps({"regole": [PIANO["regole"][1]]})}})

    s.client = httpx.AsyncClient(transport=httpx.MockTransport(gestore))
    piano = c.post("/api", json={"testo": "Crea un flusso n8n per Jellyfin ogni 10 minuti"}).json()
    assert "Qwen locale" in piano["ai"] and "conferma" in piano and "jellyfin" in piano["testo"]
    assert tentativi == ["letta", "ollama"] and not dati.n8n
    chat = c.post("/api", json={"testo": "Ciao"})
    assert "Letta" in chat.json()["errore"] and tentativi == ["letta", "ollama", "letta"]


def test_letta_occupata(ambiente):
    c, dati, s = ambiente

    def occupato(r):
        assert r.url.host == "letta"
        return httpx.Response(503)

    s.client = httpx.AsyncClient(transport=httpx.MockTransport(occupato))
    errore = proposta(c).json()["errore"]
    assert "Letta è occupata" in errore and "Nessun flusso" in errore and not dati.n8n


@pytest.mark.parametrize("guasto", ["timeout", "503", "ripresa"])
def test_viaggiatreno_non_disponibile(ambiente, guasto):
    c, dati, s = ambiente
    ricerche = []
    piano = {"regole": [R, {**R, "da": "Beta", "a": "Alfa", "ora": "18:10"}]}

    def gestore(r):
        if r.url.host == "letta":
            return httpx.Response(200, json={"testo": json.dumps(piano)})
        assert r.url.host == "www.viaggiatreno.it"
        ricerche.append(r.url.path.split("/")[-1])
        if guasto == "timeout":
            raise httpx.ReadTimeout("privato")
        if guasto == "503" or len(ricerche) == 1:
            return httpx.Response(503, text="privato")
        return httpx.Response(200, text="ALFA|S00001" if ricerche[-1] == "ALFA" else "BETA|S00002")

    s.client = httpx.AsyncClient(transport=httpx.MockTransport(gestore))
    risposta = c.post("/api", json={"testo": "Controlla i treni Trenitalia da Alfa a Beta e il ritorno"}).json()
    assert not dati.n8n
    if guasto == "ripresa":
        assert ricerche == ["ALFA", "ALFA", "BETA"] and "conferma" in risposta
        assert risposta["testo"].count("ViaggiaTreno") == 2
    else:
        errore = risposta["errore"]
        assert len(ricerche) == 2 and "ViaggiaTreno" in errore and "Nessun flusso" in errore
        assert "privato" not in errore and "conferma" not in risposta
