"""Riassunti locali dei flussi. Non trasmettere nodi, URL o intestazioni al modello."""

import asyncio
import hashlib
import json
import re

import httpx

from .flussi_ai import descrizione

TIPI = {"scheduleTrigger": "avvio programmato", "manualTrigger": "avvio manuale",
        "webhook": "ricezione webhook", "httpRequest": "richiesta HTTP", "if": "verifica di una condizione",
        "code": "esecuzione di codice", "emailSend": "invio email", "telegram": "Telegram",
        "wait": "attesa", "switch": "scelta del percorso", "set": "preparazione dei dati"}
ORDINE = "primo secondo terzo quarto quinto sesto settimo ottavo nono decimo".split()


def intenzione(testo, precedente):
    oggetto = re.search(r"\b(fluss[io]|workflows?|automazion[ei]|n8n)\b", testo)
    dettagli = re.search(r"cosa (?:fa|fanno|servono)|come funzion|spieg|descriv|dettagli|a che serv|che fa", testo)
    elenco = re.search(r"elenc|mostra|quali|lista|quanti|attivi|inattivi", testo)
    riferimento = re.search(r"\b(" + "|".join(ORDINE) + r"|ultimo|quell[oi])\b|\d{1,2}:\d\d", testo)
    if oggetto and (elenco or dettagli or riferimento) and not re.search(
            r"come (?:si |posso |faccio )|come funziona n8n|come funziona un |cosa fa n8n", testo):
        return "dettagli" if dettagli or riferimento else "elenco"
    if precedente and (dettagli or riferimento or elenco) and not re.search(
            r"\b(pc|servizi|jellyfin|film|serie|download|ram|versione|moduli|backup)\b", testo):
        return "dettagli" if dettagli or riferimento else "elenco"
    return ""


def seleziona(flussi, testo, riferimenti):
    if riferimenti:
        indice = {str(f.get("id")): f for f in flussi}
        flussi = [indice[i] for i in riferimenti if i in indice]
    if "inattivi" in testo or "disattivati" in testo:
        flussi = [f for f in flussi if not f["active"]]
    elif re.search(r"\battivi\b", testo):
        flussi = [f for f in flussi if f["active"]]
    for i, parola in enumerate(ORDINE):
        if re.search(r"\b" + parola + r"\b", testo):
            return flussi[i:i+1]
    if "ultimo" in testo:
        return flussi[-1:]
    if ora := re.search(r"\b\d{1,2}:\d\d\b", testo):
        return [f for f in flussi if ora[0].zfill(5) in f["name"]]
    return flussi


def riassumi(db, nodi):
    regole, tipi = [], []
    for nodo in nodi:
        if nodo.get("disabled"):
            continue
        tipo = nodo["type"].split(".")[-1]
        tipi.append(TIPI.get(tipo, "altro nodo"))
        p = nodo.get("parameters") or {}
        if tipo != "httpRequest" or p.get("url") != "http://assistente:8000/evento":
            continue
        for h in p.get("headerParameters", {}).get("parameters", []):
            token = h.get("value", "")
            if h.get("name") != "X-Sofa-Evento" or not re.fullmatch(r"[a-f0-9]{64}", token):
                continue
            valore = db.stato_leggi("evento_" + hashlib.sha256(token.encode()).hexdigest())
            if valore:
                regole.append(json.loads(valore))
    if regole:
        righe = [descrizione(r, privato=True) for r in regole]
        if sum(r["tipo"] == "treno" for r in regole) > 1:
            righe.append("Ogni orario indica una partenza distinta. Il controllo si ripete per ciascuna corsa.")
        if any((n.get("parameters") or {}).get("url") == "={{ $env.NTFY_SERVER }}" and not n.get("disabled")
               for n in nodi):
            righe.append("Notifiche tramite ntfy.")
        return "\n".join(righe)
    if not nodi:
        return "Flusso vuoto, senza nodi."
    if not tipi:
        return "Tutti i nodi sono disabilitati."
    return "Nodi abilitati · " + ", ".join(dict.fromkeys(tipi)) + ". Per i parametri apri n8n."


async def spiega(s, base, headers, flussi):
    limite = asyncio.Semaphore(3)

    async def get(percorso):
        async with limite:
            r = await s.client.get(base + percorso, headers=headers, timeout=7, follow_redirects=False)
            r.raise_for_status()
            return r.json()

    async def singolo(f):
        try:
            ident = str(f.get("id", ""))
            if "nodes" not in f and re.fullmatch(r"[A-Za-z0-9_-]+", ident):
                f = await get("/" + ident + "?excludePinnedData=true")
            versione = f.get("activeVersionId") if f.get("active") else None
            dati = f
            if versione and versione != f.get("versionId"):
                dati = f.get("activeVersion") or {}
                if dati.get("versionId") != versione or "nodes" not in dati:
                    if not re.fullmatch(r"[A-Za-z0-9_-]+", ident) or not re.fullmatch(r"[A-Za-z0-9_-]+", versione):
                        raise ValueError()
                    dati = await get(f"/{ident}/versions/{versione}")
                    if dati.get("versionId") != versione:
                        raise ValueError()
            return riassumi(s.archivio, dati["nodes"])
        except (httpx.HTTPError, KeyError, TypeError, ValueError, AttributeError):
            return "Non ho potuto leggere i dettagli di questo flusso."

    return await asyncio.gather(*(singolo(f) for f in flussi))
