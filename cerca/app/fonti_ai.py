"""Letture HTTPS pubbliche per i flussi n8n. Nessun codice, cookie o header scelto dal modello."""

import asyncio
import ipaddress
import json
import math
import operator
import re
import socket
from datetime import timedelta
from urllib.parse import parse_qsl, urlsplit

import httpx

from .rete import ErroreServizio

CONFRONTI = {"=": operator.eq, "!=": operator.ne, ">": operator.gt, "<": operator.lt,
             ">=": operator.ge, "<=": operator.le, "contiene": lambda v, atteso: atteso in v}
LIMITE = 512 * 1024
NON_VALIDA = "Indica un’API JSON pubblica HTTPS senza credenziali, chiavi o porte personalizzate."


def indirizzo(url):
    if not url.isascii() or not re.fullmatch(r"https://[A-Za-z0-9.-]+(?:/[^\s#\\]*)?", url):
        raise ErroreServizio(NON_VALIDA)
    parti = urlsplit(url)
    host = parti.hostname or ""
    if (not re.fullmatch(r"(?:[a-z0-9][a-z0-9-]{0,62}\.)+[a-z]{2,63}", host)
            or host.endswith((".local", ".internal", ".localhost", ".lan", ".home", ".ts.net"))
            or re.search(r"%0[ad]", url, re.I)):
        raise ErroreServizio(NON_VALIDA)
    for k, _ in parse_qsl(parti.query, keep_blank_values=True):
        if re.search(r"token|key|auth|secret|password|signature|credential", k, re.I):
            raise ErroreServizio(NON_VALIDA)
    return host


def valida_api(r):
    indirizzo(r["url"])
    if not re.fullmatch(r"[a-zA-Z0-9_-]+(?:\.[a-zA-Z0-9_-]+){0,11}", r["campo"]):
        raise ErroreServizio("Indica il campo JSON usando i punti, per esempio dati.0.prezzo.")
    op, valore = r["operatore"], r["valore"]
    if op not in CONFRONTI or not scalare(valore):
        raise ErroreServizio("Indica un operatore e un valore di confronto validi.")
    if (op == "contiene" and not isinstance(valore, str)) or (op not in ("=", "!=", "contiene") and not numero(valore)):
        raise ErroreServizio("Usa una soglia numerica per gli intervalli e una stringa per «contiene».")


def numero(v):
    return type(v) in (float, int) and abs(v) < 1e100 and math.isfinite(v)


def scalare(v):
    return numero(v) or type(v) is bool or (isinstance(v, str) and 0 < len(v) <= 250 and v.isprintable())


async def ip_pubblico(host):
    # Risolvi a ogni esecuzione e usa proprio l'IP verificato per la connessione TLS.
    risposte = await asyncio.get_running_loop().getaddrinfo(host, 443, family=socket.AF_INET, type=socket.SOCK_STREAM)
    indirizzi = [ipaddress.ip_address(r[4][0]) for r in risposte]
    if not indirizzi or any(not ip.is_global or ip.is_multicast or ip.is_reserved for ip in indirizzi):
        raise ErroreServizio("La fonte deve avere un indirizzo IPv4 pubblico.")
    return str(indirizzi[0])


async def scarica(url, pagina=False):
    """GET senza cookie, hostname e IP convalidati ad ogni richiesta. Nessun redirect implicito."""
    host = indirizzo(url)
    accetta = "text/html, application/xhtml+xml" if pagina else "application/json"
    limite = 2 * 1024 * 1024 if pagina else LIMITE
    try:
        async with asyncio.timeout(14):
            ip = await ip_pubblico(host)
            destinazione = httpx.URL(url).copy_with(host=ip)
            intestazioni = {"Host": host, "Accept": accetta, "Accept-Encoding": "identity"}
            async with httpx.AsyncClient(trust_env=False, follow_redirects=False, timeout=9) as client:
                async with client.stream("GET", destinazione, headers=intestazioni,
                                         extensions={"sni_hostname": host}) as r:
                    r.raise_for_status()
                    if r.headers.get("content-encoding", "identity") != "identity":
                        raise ErroreServizio("La fonte richiede compressione.")
                    if pagina and r.headers.get("content-type", "").split(";")[0].strip().lower() not in (
                            "text/html", "application/xhtml+xml"):
                        raise ErroreServizio("La fonte non è una pagina HTML.")
                    dati = bytearray()
                    async for parte in r.aiter_raw():
                        if len(dati) + len(parte) > limite:
                            raise ErroreServizio(f"La risposta supera {limite // 1024} KiB.")
                        dati.extend(parte)
                    return dati
    except httpx.HTTPStatusError as exc:
        raise ErroreServizio(f"La fonte ha risposto HTTP {exc.response.status_code}. Verifica l’URL diretto.") from None
    except (TimeoutError, httpx.HTTPError, OSError, ValueError):
        raise ErroreServizio("Impossibile raggiungere la fonte pubblica. Controlla l’indirizzo e la rete.") from None


async def leggi_api(url):
    try:
        return json.loads(await scarica(url))
    except (ValueError, RecursionError):
        raise ErroreServizio("Impossibile leggere il JSON pubblico. Controlla l’indirizzo e la rete.") from None


async def controlla_api(r):
    valore = await leggi_api(r["url"])
    for campo in r["campo"].split("."):
        if isinstance(valore, dict) and campo in valore:
            valore = valore[campo]
        elif isinstance(valore, list) and campo.isdigit() and int(campo) < len(valore):
            valore = valore[int(campo)]
        else:
            raise ErroreServizio("Il campo non è presente nella risposta JSON. Controlla il percorso.")
    atteso = r["valore"]
    if not scalare(valore) or not (type(valore) is type(atteso) or (numero(valore) and numero(atteso))):
        raise ErroreServizio("Il tipo del campo JSON non corrisponde al valore di confronto.")
    invia = CONFRONTI[r["operatore"]](valore, atteso)
    messaggio = r["testo"].replace("{valore}", str(valore))
    return messaggio if invia else "", f"{r['campo']} = {valore}"


async def localita(client, comune):
    if not re.fullmatch(r"[\w .’'-]{2,80}", comune):
        raise ErroreServizio("Indica il nome del comune italiano per il meteo.")
    try:
        r = await client.get("https://geocoding-api.open-meteo.com/v1/search", timeout=9, follow_redirects=False,
                             params={"name": comune, "count": 10, "language": "it", "countryCode": "IT"})
        r.raise_for_status()
        posti = [p for p in r.json().get("results", []) if p["name"].casefold() == comune.casefold()
                 and p["country_code"] == "IT" and p["timezone"] == "Europe/Rome"]
        if len(posti) != 1:
            raise ErroreServizio("Località assente o ambigua su Open-Meteo. Indica il nome esatto del comune italiano.")
        p = posti[0]
        if not (35 < p["latitude"] < 48 and 6 < p["longitude"] < 19):
            raise ValueError()
        return [p["latitude"], p["longitude"]]
    except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError):
        raise ErroreServizio("Open-Meteo non ha restituito le coordinate del comune. Riprova più tardi.") from None


async def pioggia(client, r, quando):
    # rain e showers sono gli accumuli nell'ora che termina al timestamp indicato.
    data = quando.date() + timedelta(days=r["fra"])
    ora = int(r["previsione"][:2])
    if ora == 23:
        data += timedelta(days=1)
    fine = f"{data}T{(ora+1) % 24:02d}:00"
    lat, lon = r["coordinate"]
    try:
        risposta = await client.get("https://api.open-meteo.com/v1/forecast", timeout=10, follow_redirects=False,
                                    params={"latitude": lat, "longitude": lon, "hourly": "rain,showers",
                                            "timezone": "Europe/Rome", "forecast_days": 3})
        risposta.raise_for_status()
        dati = risposta.json()["hourly"]
        i = dati["time"].index(fine)
        quantita = [dati[k][i] for k in ("rain", "showers")]
        if not all(numero(v) and v >= 0 for v in quantita):
            raise ValueError()
        mm = sum(quantita)
    except (httpx.HTTPError, IndexError, KeyError, TypeError, ValueError, AttributeError):
        raise ErroreServizio("Previsione Open-Meteo non disponibile per l’ora richiesta.") from None
    stato = f"{r['comune']} · {r['previsione']} · {mm:g} mm previsti (Open-Meteo)"
    return (r["testo"] + " · " + stato if mm > 0 else ""), stato
