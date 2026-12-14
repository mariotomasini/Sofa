"""Servizio Assistente. Caddy autentica l'amministratore del Pannello."""

from __future__ import annotations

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

from . import assistente
from . import collegamenti_ai as api
from .db import Archivio
from .rete import ErroreServizio

QUI = Path(__file__).parent
ADMIN = {"id": "pannello"}


@asynccontextmanager
async def ciclo(app):
    config = SimpleNamespace(ai=os.getenv("WITH_AI") == "si", n8n=os.getenv("WITH_N8N") == "si",
                             cartella_dati=Path("/dati"), cartella_richieste=Path("/richieste"))
    async with httpx.AsyncClient(follow_redirects=False, trust_env=False) as client:
        app.state.servizi = SimpleNamespace(config=config, interno=os.getenv("SOFA_INTERNO", ""), proposta=None,
                                            archivio=Archivio(config.cartella_dati / "chat.db"), client=client)
        yield


app = FastAPI(lifespan=ciclo, openapi_url=None)


@app.middleware("http")
async def accesso(request: Request, call_next):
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
async def stato():
    s = app.state.servizi
    return {**await assistente.stato(s, ADMIN), "collegamenti": api.pubblici(), "n8n": s.config.n8n,
            "servizi": list(assistente.indirizzi(s.config))}


@app.post("/api")
async def chat(dati: assistente.Messaggio):
    return await assistente.rispondi(app.state.servizi, ADMIN, dati)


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
