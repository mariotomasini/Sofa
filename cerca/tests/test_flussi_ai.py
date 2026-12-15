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


def test_meteo_fascia_domani(ambiente):
    c, dati, s = ambiente
    regola = {"tipo": "pioggia", "comune": "Alfa", "ora": "20:00", "previsione": "06:00", "fra": 1,
              "testo": "Porta un ombrello", "giorni": [1, 2, 3, 4, 5, 6, 7]}
    dati.piano = {"regole": [regola]}
    originale = s.client
    quantita = [0]

    async def gestore(r):
        if r.url.host == "geocoding-api.open-meteo.com":
            return httpx.Response(200, json={"results": [{"name": "Alfa", "latitude": 45, "longitude": 11,
                                                          "country_code": "IT", "timezone": "Europe/Rome"}]})
        if r.url.host == "api.open-meteo.com":
            assert "X-N8N-API-KEY" not in r.headers
            return httpx.Response(200, json={"hourly": {"time": ["2026-12-15T06:00", "2026-12-15T07:00"],
                                                           "rain": [8, 0], "showers": [1, quantita[0]]}})
        return await originale.send(r)

    s.client = httpx.AsyncClient(transport=httpx.MockTransport(gestore))
    piano = c.post("/api", json={"testo": "Ogni sera controlla il meteo ad Alfa e avvisami se domani piove"}).json()
    assert "Open-Meteo" in piano["testo"] and "06:00" in piano["testo"] and not dati.n8n
    assert c.post("/api", json={"conferma": piano["conferma"], "attiva": True}).is_success
    nodi = json.loads(dati.n8n[0].content)["nodes"]
    assert nodi[0]["parameters"]["rule"]["interval"][0]["expression"].startswith("0 0 20 ")
    firma = nodi[1]["parameters"]["headerParameters"]["parameters"][0]["value"]
    ora = GIORNO.replace(hour=20, minute=0)
    assert not asyncio.run(flussi_ai.evento(s, firma, {}, GIORNO))["avviso"]
    assert not asyncio.run(flussi_ai.evento(s, firma, {}, ora))["avviso"]
    r = {**regola, "coordinate": [45, 11]}
    quantita[0] = 0.4
    assert "Porta un ombrello" in asyncio.run(flussi_ai.valuta(s, r, ora, {}))[0]
    quantita[0] = None
    with pytest.raises(ErroreServizio):
        asyncio.run(flussi_ai.valuta(s, r, ora, {}))


def test_api_dopo_conferma(ambiente, monkeypatch):
    from app import fonti_ai

    c, dati, s = ambiente
    url = "https://esempio.org/dati"
    regola = {"tipo": "api", "url": url, "ogni": 30, "campo": "posti.0.liberi", "operatore": "<",
              "valore": 3, "testo": "Solo {valore} posti", "giorni": [1]}
    dati.piano = {"regole": [regola]}
    chiamate = []

    async def valore(url):
        chiamate.append(url)
        return {"posti": [{"liberi": 2}]}

    monkeypatch.setattr(fonti_ai, "leggi_api", valore)
    piano = proposta(c).json()
    assert url in piano["testo"] and "posti.0.liberi" in piano["testo"] and not dati.n8n and not chiamate
    assert c.post("/api", json={"conferma": piano["conferma"], "attiva": True}).is_success
    assert chiamate == [url] and len(dati.n8n) == 2
    assert asyncio.run(flussi_ai.valuta(s, regola, GIORNO, {}))[0] == "Solo 2 posti"
    dati.piano = {"regole": [{**regola, "campo": "assente"}]}
    token = proposta(c).json()["conferma"]
    assert c.post("/api", json={"conferma": token, "attiva": True}).is_error
    assert len(dati.n8n) == 2


@pytest.mark.parametrize("url", ["http://esempio.org", "https://127.0.0.1/", "https://interno.local/",
                                 "https://esempio.org:8443/", "https://nome:segreto@esempio.org/",
                                 "https://esempio.org/?api_key=segreto", "https://host/"])
def test_rifiuta_fonti(url):
    from app import fonti_ai

    with pytest.raises(ErroreServizio):
        fonti_ai.indirizzo(url)


def test_api_dns_privato(monkeypatch):
    from app import fonti_ai

    async def risolvi():
        async def indirizzi(*args, **kwargs):
            return [(None, None, None, None, (ip, 443)) for ip in ("8.8.8.8", "192.168.10.1")]

        monkeypatch.setattr(asyncio.get_running_loop(), "getaddrinfo", indirizzi)
        await fonti_ai.ip_pubblico("esempio.org")

    with pytest.raises(ErroreServizio):
        asyncio.run(risolvi())


def test_tabellone_rfi_dopo_403(ambiente):
    c, dati, s = ambiente
    tentativi = []
    originale = s.client

    async def gestore(r):
        if r.url.host == "www.viaggiatreno.it":
            tentativi.append(r)
            return httpx.Response(403)
        if r.url.host != "iechub.rfi.it":
            return await originale.send(r)
        if not r.url.params:
            return httpx.Response(200, text='<option value="12">ALFA</option><option value="13">BETA CENTRALE</option>')
        assert r.url.params["PlaceId"] == "12"
        return httpx.Response(200, text=f"""
          <label id="UltimoaggiData">14/12/2026 alle ore 08:04:30</label>
          <tr name="treno"><td id="RTreno">123</td><td id="RStazione">ALTRO</td><td id="ROrario">08:15</td>
          <td id="RRitardo">{dati.ritardo}</td><td id="RBinario">{dati.binario}</td>
          <td id="RDettagli">FERMA A: BETA C.LE (09:00) - ALTRO (10:00)</td></tr>""")

    s.client = httpx.AsyncClient(transport=httpx.MockTransport(gestore))
    piano = proposta(c).json()
    assert "RFI" in piano["testo"] and "BETA CENTRALE" in piano["testo"] and not dati.n8n
    regola = asyncio.run(flussi_ai.valida(s.client, R, {}, s.archivio))
    assert "7 min" in asyncio.run(flussi_ai.valuta(s, regola, GIORNO, {}))[0]
    dati.binario = 5
    assert "binario cambiato da 3 a 5" in asyncio.run(flussi_ai.valuta(s, regola, GIORNO, {}))[0]
    dati.ritardo = "CANCELLATO"
    assert "soppresso" in asyncio.run(flussi_ai.valuta(s, regola, GIORNO, {}))[0]
    with pytest.raises(ErroreServizio):
        asyncio.run(flussi_ai.valuta(s, regola, GIORNO.replace(day=15), {}))
    assert len(tentativi) == 1


def test_risposta_chiarimento_persistente_e_conferma_per_chat(ambiente, tmp_path):
    c, _, s = ambiente
    chiamate = []
    piano = {"regole": [PIANO["regole"][1]]}

    def gestore(r):
        assert r.url.host == "letta"
        if r.method == "GET":
            return httpx.Response(200, json={"pronto": True, "occupato": False})
        chiamate.append(json.loads(r.content))
        risposta = {"domanda": "Con quale frequenza?"} if len(chiamate) == 1 else piano
        return httpx.Response(200, json={"testo": json.dumps(risposta)})

    s.client = httpx.AsyncClient(transport=httpx.MockTransport(gestore))
    prima = c.post("/api", json={"testo": "Avvisami se Jellyfin non risponde"}).json()
    assert prima["chiarimento"] and "conferma" not in prima
    s.archivio = Archivio(tmp_path / "chat.db")
    assert c.get("/api").json()["in_corso"]["domanda"] == "Con quale frequenza?"
    altra = c.post("/conversazioni", json={}).json()["chat"]
    assert "in_corso" not in c.get("/api", params={"chat": altra}).json()
    bozza = c.post("/api", json={"testo": "Ogni dieci minuti"}).json()
    assert bozza["progetto"] and chiamate[0]["id"] == chiamate[1]["id"]
    assert all(t in chiamate[1]["testo"] for t in ("Avvisami se Jellyfin", "Con quale frequenza?", "Ogni dieci minuti"))
    assert c.post("/api", json={"chat": altra, "conferma": bozza["conferma"]}).is_error
    piano["regole"] = [{**PIANO["regole"][1], "ogni": 15}]
    corretta = c.post("/api", json={"testo": "No, ogni 15 minuti"}).json()
    assert "15 min" in corretta["testo"] and '"ogni":10' in chiamate[-1]["testo"]
    assert c.post("/api", json={"conferma": bozza["conferma"]}).is_error
    assert c.post("/api", json={"testo": "Sì"}).json()["conferma"] != corretta["conferma"]
    assert len(chiamate) == 3
    assert "in_corso" not in c.post("/api", json={"testo": "Annulla"}).json()
    assert "in_corso" not in c.get("/api").json()


def test_servizio_immediato_o_periodico_e_intenzione_libera(ambiente):
    c, _, s = ambiente
    richieste = []
    regole = [{"tipo": "servizio", "servizio": "cerca", "ogni": 10, "giorni": [1]}]

    def gestore(r):
        if r.url.host == "cerca":
            assert r.url.path == "/salute"
            return httpx.Response(200)
        assert r.url.host == "letta"
        dati = json.loads(r.content)
        richieste.append(dati)
        if dati["codice"]:
            risposta = {"regole": regole}
        elif "tienimi" in dati["testo"]:
            risposta = {"consulta": "progetta"}
        else:
            risposta = {"consulta": "servizio", "nome": "cerca"}
        return httpx.Response(200, json={"testo": json.dumps(risposta)})

    s.client = httpx.AsyncClient(transport=httpx.MockTransport(gestore))
    assert "HTTP 200" in c.post("/api", json={"testo": "Puoi verificare se Cerca funziona?"}).json()["testo"]
    assert not richieste
    assert "HTTP 200" in c.post("/api", json={"testo": "Cerca è in salute?"}).json()["testo"]
    assert c.post("/api", json={"testo": "Avvisami se smette di rispondere"}).json()["progetto"]
    assert "Servizio appena consultato" in richieste[-1]["testo"]
    c.post("/api", json={"testo": "Annulla"})
    assert c.post("/api", json={"testo": "Da lunedì tienimi aggiornato sui guasti di Cerca"}).json()["conferma"]
    assert [r["codice"] for r in richieste] == [False, True, False, True]


def test_n8n_dettagli_ordine_versione_e_segreti(ambiente):
    c, _, s = ambiente
    flusso, permessi = flussi_ai.compila([PIANO["regole"][1]])
    for digest, regola in permessi.items():
        s.archivio.stato_scrivi("evento_" + digest, json.dumps(regola))
    elenco = [{"id": "a", "name": "Vuoto", "active": False, "nodes": []},
              {"id": "b", "name": "Salute", "active": True, "activeVersionId": "v1", "versionId": "v2",
               "nodes": [{"type": "segreto", "parameters": {"password": "da-omettere"}}]}]

    def gestore(r):
        assert r.url.host == "n8n" and r.method == "GET"
        if r.url.path.endswith("/b/versions/v1"):
            return httpx.Response(200, json={**flusso, "versionId": "v1"})
        return httpx.Response(200, json={"data": elenco})

    s.client = httpx.AsyncClient(transport=httpx.MockTransport(gestore))

    def chiedi(t):
        return c.post("/api", json={"testo": t, "provider": "Groq", "solo_locale": True}).json()["testo"]

    assert "jellyfin non disponibile" in chiedi("Elenca flussi n8n e cosa fanno")
    assert "Vuoto" in chiedi("Elenca flussi n8n")
    elenco.reverse()
    seguito = chiedi("Cosa fanno?")
    assert "2. Salute" in seguito and "ogni 10 min" in seguito and "ntfy" in seguito
    assert all(t not in seguito for t in ("da-omettere", "privata-n8n", "X-Sofa", "http://"))
    secondo = chiedi("E il secondo?")
    assert "Vuoto" not in secondo and "2. Salute" in secondo
    assert "Vuoto" in chiedi("E il primo?")


def test_pagina_da_richiesta_libera_locale_e_scadenza(ambiente, monkeypatch):
    from app import fonti_ai, pagine_ai

    c, _, s = ambiente
    url = "https://esempio.org/corsa"
    richieste, letture = [], []
    html = ["<title>Corsa di esempio</title><p>Le iscrizioni alla corsa sono attualmente chiuse.</p>"
            "<script>Iscriviti ora</script><button disabled>Iscriviti ora</button>"]

    async def pagina(link, pagina):
        assert link == url and pagina
        letture.append(link)
        return html[0].encode()

    def gestore(r):
        richieste.append(r.url.host)
        assert b"privata-n8n" not in r.content
        if r.url.host == "search.brave.com":
            return httpx.Response(429)
        if r.url.host == "html.duckduckgo.com":
            assert "corsa" in r.url.params["q"]
            return httpx.Response(200, html=f'<a class="result__a" href="{url}">Corsa</a>')
        assert r.url.host == "ollama"
        assert b"Iscriviti ora" not in r.content
        return httpx.Response(200, json={"message": {"content": '{"fonte":1,"segnali":["Iscriviti ora"]}'}})

    monkeypatch.setattr(fonti_ai, "scarica", pagina)
    s.client = httpx.AsyncClient(transport=httpx.MockTransport(gestore))
    richiesta = "Vorrei che oggi tu mi avvisassi appena aprono le iscrizioni della corsa di esempio"
    r = c.post("/api", json={"provider": "Groq", "testo": richiesta}).json()
    assert url in r["testo"] and "assente" in r["testo"] and "5 min" in r["testo"] and r["conferma"]
    assert richieste == ["search.brave.com", "html.duckduckgo.com", "ollama"]
    regola = json.loads(next(iter(s.archivio.stato_con_prefisso("piano_").values())))["regole"][0]
    assert regola["data"] == pagine_ai.scadenza("oggi")
    assert flussi_ai.finestra(regola, datetime(2031, 1, 1, tzinfo=treni.ROMA)) is None
    html[0] += "<button>Iscriviti ora</button>"
    assert "Iscriviti ora" in asyncio.run(pagine_ai.controlla(regola))[0]
    assert not pagine_ai.verifica(regola, ["Non puoi ancora iscriviti ora"])[0]


def test_delega_su_vecchio_piano_senza_ripetere_domanda(ambiente, monkeypatch):
    from app import assistente, dialoghi_ai, pagine_ai
    from app.pannello_ai import ADMIN

    c, _, s = ambiente
    d = dialoghi_ai.Dialogo(s.archivio, assistente.profilo(ADMIN))
    d.salva_piano({"provider": "Groq", "id": "a"*64, "domanda": "Quale URL devo verificare?",
                   "scambi": [["Avvisami quando aprono le iscrizioni al festival", "Quale URL devo verificare?"]]})

    async def assente(client, argomento):
        assert "festival" in argomento
        raise ErroreServizio("Ricerca non disponibile.")

    monkeypatch.setattr(pagine_ai, "fonti", assente)
    r = c.post("/api", json={"testo": "Trovatela", "provider": "locale"}).json()
    assert "Ricerca non disponibile" in r["testo"] and "conferma" not in r
    assert c.post("/api", json={"testo": "Scrivimi una mail", "provider": "Groq", "solo_locale": True}).json() == {
        "richiede_provider": True}
