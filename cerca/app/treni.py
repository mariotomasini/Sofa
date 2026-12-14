"""Orari e andamento da ViaggiaTreno. Ogni corsa si identifica per fermate, data e ora locale."""

from __future__ import annotations

import asyncio
import re
from datetime import datetime
from urllib.parse import quote
from zoneinfo import ZoneInfo

import httpx

from . import rfi
from .rete import ErroreServizio

ROMA = ZoneInfo("Europe/Rome")
BASE = "https://www.viaggiatreno.it/infomobilita/resteasy/viaggiatreno/"
GIORNI = "Mon Tue Wed Thu Fri Sat Sun".split()
MESI = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()


async def leggi(client, percorso):
    # ViaggiaTreno rimanda alcune letture pubbliche a HTTP. Non seguire altri host,
    # percorsi o redirect e non trasmettere mai chiavi o argomenti ntfy al sito.
    url = BASE + percorso
    r = await client.get(url, timeout=9, follow_redirects=False)
    if r.is_redirect and r.headers.get("location") == url.replace("https://", "http://", 1):
        r = await client.get(r.headers["location"], timeout=9, follow_redirects=False)
    r.raise_for_status()
    return r


async def cerca_stazione(client, nome):
    # Un solo nuovo tentativo per una lettura interrotta o un guasto temporaneo.
    for tentativo in range(2):
        try:
            return await leggi(client, "autocompletaStazione/" + quote(nome))
        except httpx.HTTPStatusError as exc:
            stato = exc.response.status_code
            if stato == 403:
                return None
            if stato not in (502, 503, 504) or tentativo:
                raise ErroreServizio(f"ViaggiaTreno ha risposto HTTP {stato} cercando {nome}. Riprova più tardi.") from None
        except httpx.RequestError as exc:
            if tentativo:
                motivo = "Tempo scaduto" if isinstance(exc, httpx.TimeoutException) else "Connessione non riuscita"
                raise ErroreServizio(f"{motivo} con ViaggiaTreno cercando {nome}. Controlla la rete del PC.") from None
        await asyncio.sleep(0.5)


async def stazione(client, nome, archivio=None):
    nome = " ".join(nome.upper().split())
    if not re.fullmatch(r"[\wÀ-Ü .’'-]{2,65}", nome) or ".." in nome:
        raise ErroreServizio("Indica il nome della stazione come sul tabellone.")
    chiave = "stazione_" + nome
    if archivio is not None:
        salvata = archivio.cache_leggi(chiave)
        if salvata:
            return tuple(salvata)
    if archivio and archivio.cache_leggi("preferisci_rfi"):
        return await rfi.stazione(client, nome, archivio)
    r = await cerca_stazione(client, nome)
    if r is None:
        if archivio:
            archivio.cache_scrivi("preferisci_rfi", True, 86400)
        return await rfi.stazione(client, nome, archivio)
    scelte = {}
    for riga in r.text.splitlines():
        etichetta, _, codice = riga.partition("|")
        if re.fullmatch(r"S\d{5}", codice.strip()):
            scelte[etichetta.strip().upper()] = codice.strip()
    candidata = next((n for n in (nome, nome + " CENTRALE") if n in scelte), None)
    if not scelte:
        raise ErroreServizio(f"Stazione {nome} non trovata su ViaggiaTreno. Controlla il nome.")
    if not candidata and len(scelte) > 1:
        raise ErroreServizio("Quale stazione intendi? Specifica " + " o ".join(list(scelte)[:5]) + ".")
    etichetta = candidata or next(iter(scelte))
    risultato = (etichetta, scelte[etichetta])
    if archivio is not None:
        # Solo nome e codice per le prossime richieste, mai gli orari o i ritardi.
        archivio.cache_scrivi(chiave, risultato, 7 * 86400)
    return risultato


async def partenze(client, codice, quando):
    # Il tabellone usa il formato di Date.toString(), con nomi inglesi anche sui server italiani.
    data = f"{GIORNI[quando.weekday()]} {MESI[quando.month - 1]} {quando:%d %Y %H:%M:00 GMT%z}"
    r = await leggi(client, "partenze/" + codice + "/" + quote(data, safe=":+"))
    return r.json() if r.content.strip() else []


async def dettagli(client, riga):
    origine, numero = riga["codOrigine"], str(riga["numeroTreno"])
    giorno = str(riga["dataPartenzaTreno"])
    if not re.fullmatch(r"S\d{5}/\d{1,6}/\d{13}", f"{origine}/{numero}/{giorno}"):
        raise ValueError("Identificativo treno non valido")
    r = await leggi(client, f"andamentoTreno/{origine}/{numero}/{giorno}")
    return r.json() if r.content.strip() else {}


def avviso(riga, corsa, partenza, soglia):
    """Una risposta mancante non equivale a soppressione o puntualità."""
    if corsa.get("tipoTreno") == "ST" or riga.get("tipoTreno") == "ST":
        return ["treno soppresso"]
    if partenza.get("actualFermataType") == 3:
        return ["fermata di partenza soppressa"]
    eventi = []
    ritardo = partenza.get("ritardoPartenza") if partenza.get("partenzaReale") else riga.get("ritardo")
    if ritardo is None:
        ritardo = corsa.get("ritardo")
    if isinstance(ritardo, (int, float)) and ritardo >= soglia:
        eventi.append(f"ritardo di {ritardo} min")
    prima, adesso = (riga.get(k) or partenza.get(k) for k in (
        "binarioProgrammatoPartenzaDescrizione", "binarioEffettivoPartenzaDescrizione"))
    if prima and adesso and prima != adesso:
        eventi.append(f"binario cambiato da {prima} a {adesso}")
    return eventi


async def controlla(client, regola, quando, archivio=None):
    if (regola["origine"].startswith("RFI:") or regola["destinazione"].startswith("RFI:")
            or (archivio and archivio.cache_leggi("preferisci_rfi"))):
        return await rfi.controlla(client, regola, quando, archivio)
    try:
        return await viaggiatreno(client, regola, quando)
    except httpx.HTTPStatusError as exc:
        if exc.response.status_code != 403:
            raise
        if archivio:
            archivio.cache_scrivi("preferisci_rfi", True, 86400)
        return await rfi.controlla(client, regola, quando, archivio)


async def viaggiatreno(client, regola, quando):
    righe = await partenze(client, regola["origine"], quando)
    for riga in righe:
        if riga.get("compOrarioPartenza") != regola["ora"] or not riga.get("orarioPartenza"):
            continue
        if datetime.fromtimestamp(riga["orarioPartenza"] / 1000, ROMA).date() != quando.date():
            continue
        # Anche un treno con un capolinea diverso può servire la tratta.
        diretta = riga.get("destinazione", "").upper() == regola["a"]
        try:
            corsa = await dettagli(client, riga)
        except (httpx.HTTPError, ValueError) as exc:
            if not diretta or (isinstance(exc, httpx.HTTPStatusError) and exc.response.status_code == 403):
                raise
            corsa = {}
        fermate = corsa.get("fermate") or []
        partenza = next((f for f in fermate if f.get("id") == regola["origine"]), {})
        arrivo = next((f for f in fermate if f.get("id") == regola["destinazione"]), {})
        if not diretta and (not arrivo or not partenza or fermate.index(arrivo) <= fermate.index(partenza)):
            continue
        eventi = avviso(riga, corsa, partenza, regola["soglia"])
        if arrivo.get("actualFermataType") == 3:
            eventi.append("fermata di arrivo soppressa")
        titolo = f"{riga['numeroTreno']} · {regola['da']} → {regola['a']} delle {regola['ora']}"
        return titolo, ", ".join(eventi)
    return "", ""
