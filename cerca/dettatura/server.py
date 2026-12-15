"""Trascrizione italiana locale. Un solo lavoro per volta e nessun archivio audio."""

import asyncio
import hashlib
import os
import re
import secrets
import subprocess
import sys
import tempfile
import urllib.request
from contextlib import asynccontextmanager, suppress
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse, Response

QUI = Path(__file__).parent
MODELLI = Path("/modelli")
MODELLO = "ggml-small-q5_1.bin"
VOCE = "it_IT-paola-medium.onnx"
PIPER = "https://huggingface.co/rhasspy/piper-voices/resolve/main/it/it_IT/paola/medium/"
FILE = {
    MODELLO: ("https://huggingface.co/ggerganov/whisper.cpp/resolve/main/",
              "ae85e4a935d7a567bd102fe55afc16bb595bdb618e11b2fc7591bc08120411bb"),
    VOCE: (PIPER, "f9b8658aa8c01f8280aa88488f6e7643a639b6225a81514c40440a01f6364a20"),
    VOCE + ".json": (PIPER, "10e46e8534dd2d4051f1534ba6542f189f854454acea44a6d45ff464a83260fa"),
}
LIMITE = 24 * 1024 * 1024
OCCUPATO = asyncio.Lock()


def prepara(nome):
    base, impronta = FILE[nome]
    percorso = MODELLI / nome

    def valido(file):
        with file.open("rb") as f:
            return hashlib.file_digest(f, "sha256").hexdigest() == impronta

    if percorso.is_file() and valido(percorso):
        return
    parziale = MODELLI / (nome + ".part")
    with urllib.request.urlopen(base + nome, timeout=60) as r, parziale.open("wb") as file:
        while parte := r.read(1024 * 1024):
            if file.tell() + len(parte) > 200_000_000:
                raise ValueError()
            file.write(parte)
    if not valido(parziale):
        raise ValueError()
    parziale.replace(percorso)


async def avvio(app, funzione, nomi):
    while True:
        try:
            for nome in nomi:
                await asyncio.to_thread(prepara, nome)
            setattr(app.state, funzione, True)
            return
        except (OSError, ValueError, TimeoutError):
            print("Download del modello non completato. Riprovo tra un minuto.")
            await asyncio.sleep(60)


@asynccontextmanager
async def ciclo(app):
    app.state.pronto = app.state.piper = False
    tasks = [asyncio.create_task(avvio(app, "pronto", [MODELLO])),
             asyncio.create_task(avvio(app, "piper", [VOCE, VOCE + ".json"]))]
    try:
        yield
    finally:
        for task in tasks:
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task


app = FastAPI(lifespan=ciclo, openapi_url=None)


def errore(messaggio, stato):
    return JSONResponse({"errore": messaggio}, status_code=stato)


@app.middleware("http")
async def accesso(request: Request, call_next):
    segreto = os.getenv("SOFA_VOCE", "")
    if not segreto or not secrets.compare_digest(segreto.encode(), request.headers.get("X-Sofa-Voce", "").encode()):
        return errore("Accedi dal Pannello.", 403)
    if request.method == "POST" and request.headers.get("X-Sofa-Audio") != "1":
        return errore("Invio non valido.", 403)
    return await call_next(request)


@app.get("/")
async def pagina():
    return FileResponse(QUI / "index.html")


@app.get("/voce.js")
async def script():
    return FileResponse(QUI / "voce.js", media_type="text/javascript")


@app.get("/stato")
async def stato():
    return {"pronto": app.state.pronto, "piper": app.state.piper, "occupato": OCCUPATO.locked()}


def converti(percorso):
    # Il processo termina dopo ogni dettatura e libera anche la RAM del modello.
    return subprocess.run([sys.executable, str(QUI / "trascrivi.py"), percorso, str(MODELLI / MODELLO)],
                          stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=240, text=True)


@app.post("/trascrivi")
async def trascrivi(request: Request):
    if not app.state.pronto:
        return errore("Whisper si sta preparando. Riprova fra poco.", 503)
    if OCCUPATO.locked():
        return errore("Whisper sta trascrivendo un altro audio.", 429)
    async with OCCUPATO:
        with tempfile.NamedTemporaryFile() as f:
            try:
                async with asyncio.timeout(90):
                    async for parte in request.stream():
                        if f.tell() + len(parte) > LIMITE:
                            return errore("L’audio supera 24 MiB.", 413)
                        f.write(parte)
                if not f.tell():
                    return errore("Registrazione vuota.", 400)
                f.flush()
                risultato = await asyncio.to_thread(converti, f.name)
            except (subprocess.TimeoutExpired, TimeoutError):
                return errore("Tempo esaurito. Prova con un audio più breve.", 408)
    if risultato.returncode == 2:
        return errore("Usa una registrazione di massimo cinque minuti.", 413)
    if risultato.returncode:
        return errore("Non riesco a leggere l’audio. Prova M4A, MP3, WAV o WebM.", 422)
    if not risultato.stdout.strip():
        return errore("Nessuna voce riconosciuta. Avvicinati al microfono e riprova.", 422)
    return {"testo": risultato.stdout.strip()}


def parla(testo):
    return subprocess.run([sys.executable, str(QUI / "parla.py"), str(MODELLI / VOCE)], input=testo.encode(),
                          stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=90)


@app.post("/parla")
async def sintesi(request: Request):
    if not app.state.piper:
        return errore("La voce italiana si sta preparando.", 503)
    if OCCUPATO.locked():
        return errore("Servizio vocale occupato. Riprova fra poco.", 429)
    async with OCCUPATO:
        corpo = bytearray()
        try:
            async with asyncio.timeout(15):
                async for parte in request.stream():
                    if len(corpo) + len(parte) > 4800:
                        return errore("Testo troppo lungo.", 413)
                    corpo.extend(parte)
            testo = corpo.decode("utf-8").strip()
            if not testo or len(testo) > 1200:
                return errore("Invia un testo da 1 a 1.200 caratteri.", 400)
            testo = re.sub(r"https?://\S+", "link in chat", testo)
            risultato = await asyncio.to_thread(parla, testo)
        except (subprocess.TimeoutExpired, TimeoutError, ValueError):
            return errore("Sintesi vocale non disponibile.", 422)
        if risultato.returncode or not risultato.stdout.startswith(b"RIFF"):
            return errore("Piper non ha generato la voce.", 422)
        return Response(risultato.stdout, media_type="audio/wav")
