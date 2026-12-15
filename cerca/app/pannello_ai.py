"""Servizio Assistente. Caddy autentica l'amministratore del Pannello."""

from __future__ import annotations

import asyncio
import os
import secrets
from contextlib import asynccontextmanager
from pathlib import Path
from types import SimpleNamespace

import httpx
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel

from . import assistente, dialoghi_ai, flussi_ai
from . import collegamenti_ai as api
from .db import Archivio
from .rete import ErroreServizio

QUI = Path(__file__).parent
ADMIN = {"id": "pannello"}


@asynccontextmanager
async def ciclo(app):
    config = SimpleNamespace(moduli=os.getenv("SOFA_MODULI", ""),
                             ha_url=os.getenv("HOME_ASSISTANT_URL", ""), ha_token=os.getenv("HA_TOKEN", ""),
                             ntfy=os.getenv("NOTIFICHE_ATTIVE") == "si",
                             ai=os.getenv("WITH_AI") == "si", n8n=os.getenv("WITH_N8N") == "si",
                             cartella_dati=Path("/dati"), cartella_richieste=Path("/richieste"))
    async with httpx.AsyncClient(follow_redirects=False, trust_env=False) as client:
        app.state.servizi = SimpleNamespace(config=config, interno=os.getenv("SOFA_INTERNO", ""), proposta=None,
                                            archivio=Archivio(config.cartella_dati / "chat.db"), client=client)
        yield


app = FastAPI(lifespan=ciclo, openapi_url=None)


@app.middleware("http")
async def accesso(request: Request, call_next):
    if request.url.path == "/evento" and request.method == "POST" and "X-Sofa-Interno" not in request.headers:
        # Solo callback interni di n8n. Il proxy del Pannello aggiunge sempre X-Sofa-Interno.
        s = app.state.servizi
        try:
            esito = await flussi_ai.evento(s, request.headers.get("X-Sofa-Evento", ""), assistente.indirizzi(s.config))
        except ErroreServizio as exc:
            return JSONResponse({"errore": exc.cosa}, status_code=503)
        if esito is None:
            return JSONResponse({}, status_code=403)
        return JSONResponse(esito)
    segreto = app.state.servizi.interno
    if not segreto or not secrets.compare_digest(request.headers.get("X-Sofa-Interno", "").encode(), segreto.encode()):
        return JSONResponse({"errore": "Accedi dal Pannello."}, status_code=403)
    if request.method != "GET" and request.headers.get("X-Sofa-Chat") != "1":
        return JSONResponse({"errore": "Richiesta non valida."}, status_code=403)
    try:
        return await call_next(request)
    except ErroreServizio as exc:
        return JSONResponse({"errore": exc.cosa}, status_code=400)
    except (httpx.HTTPError, ValueError, TypeError, IndexError, KeyError, OSError):
        return JSONResponse({"errore": "Operazione non confermata. Verifica il servizio prima di riprovare."},
                            status_code=502)


@app.exception_handler(RequestValidationError)
async def non_valido(request, exc):
    return JSONResponse({"errore": "Controlla i campi e la lunghezza del testo."}, status_code=422)


@app.get("/")
async def pagina():
    return FileResponse(QUI / "templates/assistente.html")


@app.get("/static/{nome:path}")
async def statico(nome: str):
    if nome not in {"assistente.css", "assistente.js", "fonts/inter-latin-variabile.woff2", "logo.svg"}:
        return JSONResponse({}, status_code=404)
    return FileResponse(QUI / "static" / nome)


@app.get("/api")
async def stato(chat: str = dialoghi_ai.PRIMA):
    s = app.state.servizi
    return {**await assistente.stato(s, ADMIN, chat), "collegamenti": api.pubblici(), "n8n": s.config.n8n,
            "servizi": list(assistente.indirizzi(s.config))}


@app.post("/api")
async def chat(dati: assistente.Messaggio):
    s = app.state.servizi
    if not hasattr(s, "occupate"):
        s.occupate = set()
    if dati.chat in s.occupate:
        raise ErroreServizio("C’è una risposta in corso in questa chat. Attendi prima di riprovare.")
    s.occupate.add(dati.chat)
    try:
        return await assistente.rispondi(s, ADMIN, dati)
    finally:
        s.occupate.discard(dati.chat)


class Conversazione(BaseModel):
    chat: str = ""
    titolo: str = ""


@app.post("/conversazioni")
async def conversazioni(dati: Conversazione):
    db = app.state.servizi.archivio
    utente = assistente.profilo(ADMIN)
    if dati.chat:
        dialogo = dialoghi_ai.Dialogo(db, utente, dati.chat)
        dialogo.rinomina(dati.titolo)
        return dialogo.situazione()
    ident = dialoghi_ai.nuova(db, utente)
    return {"chat": ident, "conversazioni": dialoghi_ai.elenco(db, utente)}


@app.get("/cronologia")
async def cronologia(chat: str, prima: int):
    d = dialoghi_ai.Dialogo(app.state.servizi.archivio, assistente.profilo(ADMIN), chat)
    return {"cronologia": d.leggi(prima)}


@app.post("/chiavi")
async def chiavi(dati: api.Collegamento):
    api.salva(dati)
    app.state.servizi.proposta = None
    return api.pubblici()


@app.post("/leggi")
async def leggi(dati: api.FileGit):
    return await api.leggi_file(app.state.servizi.client, dati)


@app.post("/suggerisci")
async def suggerisci(dati: api.FileGit):
    return await api.suggerisci(app.state.servizi, dati)


@app.post("/confronta")
async def confronta(dati: api.FileGit):
    return await api.confronto(app.state.servizi, dati)


class Conferma(BaseModel):
    conferma: str


@app.post("/pubblica")
async def pubblica(dati: Conferma):
    return await api.pubblica(app.state.servizi, dati.conferma)


@app.get("/pannello")
async def riepilogo():
    s = app.state.servizi
    urls = assistente.indirizzi(s.config)

    async def verifica(nome, url):
        try:
            r = await s.client.get(url, timeout=3)
            return r.status_code < 400
        except httpx.HTTPError:
            return False

    async def dati_media():
        try:
            r = await s.client.post("http://cerca:8000/interno/pannello", timeout=3,
                                    headers={"X-Sofa-Libreria": os.getenv("SOFA_LIBRERIA", "")})
            r.raise_for_status()
            d = r.json()
            return {k: d[k] for k in ("download", "errori", "percentuale", "liberi", "pieno") if k in d}
        except (httpx.HTTPError, ValueError, TypeError, KeyError):
            return {}

    async def flussi():
        try:
            chiave = s.config.n8n and api.credenziali("n8n")
            if chiave:
                r = await s.client.get(assistente.N8N, params={"active": "true", "excludePinnedData": "true"},
                                       headers={"X-N8N-API-KEY": chiave["chiave"]}, timeout=4)
                r.raise_for_status()
                dati = r.json()
                if not dati.get("nextCursor"):
                    return sum(f["active"] is True for f in dati["data"])
        except (httpx.HTTPError, ValueError, TypeError, KeyError, OSError, ErroreServizio):
            return None

    media, attivi, *stati = await asyncio.gather(dati_media(), flussi(), *(verifica(k, v) for k, v in urls.items()))
    return dict(media, flussi=attivi, online=sum(stati), totale=len(urls),
                problemi=[k for k, ok in zip(urls, stati, strict=True) if not ok])
