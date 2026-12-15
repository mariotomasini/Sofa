"""Risposte di sola lettura preparate in Cerca, senza inviare la libreria al modello."""

import asyncio
import re
import time
from collections import Counter

import httpx

from .rete import ErroreServizio

STATI = {"ricerca": "in ricerca", "in_corso": "in corso", "completato": "scaricato, da importare",
         "importazione": "in importazione", "importato": "importato in passato", "errore": "in errore",
         "da_associare": "da associare"}


def pulito(nome):
    return " ".join(str(nome).split())[:110]


def coincide(titolo, nome):
    parole = re.findall(r"\w+", nome.casefold().replace("_", " "))
    return all(p in parole for p in re.findall(r"\w+", titolo.casefold().replace("_", " ")))


async def libreria(jellyfin, titolo, tipo, stagione):
    percorso = f"/Users/{await jellyfin._id_utente()}/Items"
    parametri = {"Recursive": "true", "IncludeItemTypes": tipo, "Limit": 6, "IsMissing": "false",
                 "SortBy": "DateCreated", "SortOrder": "Descending"}
    if titolo:
        parametri["SearchTerm"] = titolo
    risultati = (await jellyfin._get(percorso, parametri))["Items"]
    righe = []
    for voce in risultati[:5]:
        if voce.get("LocationType") == "Virtual" or voce.get("IsMissing"):
            continue
        nome = pulito(voce["Name"])
        if voce.get("ProductionYear"):
            nome += f" ({voce['ProductionYear']})"
        if voce["Type"] == "Movie":
            righe.append(nome + " · film in libreria")
        elif voce["Type"] == "Series":
            if not titolo:
                righe.append(nome + " · serie")
                continue
            episodi = (await jellyfin._get(percorso, {
                "ParentId": voce["Id"], "Recursive": "true", "IncludeItemTypes": "Episode",
                "IsMissing": "false", "IsVirtualItem": "false", "Limit": 5000,
            }))["Items"]
            conteggi = Counter(e.get("ParentIndexNumber") for e in episodi if not e.get("IsMissing")
                               and e.get("LocationType") != "Virtual" and
                               (stagione is None or e.get("ParentIndexNumber") == stagione))
            elenco = [f"S{k} · {v} ep." if k is not None else f"{v} ep." for k, v in conteggi.items()]
            righe.append(nome + " · " + (", ".join(elenco[:15]) or "nessun episodio trovato per la richiesta"))
    return righe


async def sonarr(serie, titolo, stagione):
    righe = []
    for elemento in await serie._api("GET", "series"):
        if not coincide(titolo, elemento["title"]):
            continue
        dati = elemento.get("statistics") or {}
        if stagione is not None:
            dati = next((s.get("statistics") or {} for s in elemento.get("seasons", [])
                         if s.get("seasonNumber") == stagione), {})
        n = dati.get("episodeFileCount")
        totale = dati.get("totalEpisodeCount")
        nota = f"{n} file" if n is not None else "conteggio non disponibile"
        if totale:
            nota += f" su {totale} episodi censiti"
        righe.append(pulito(elemento["title"]) + " · " + nota)
    return righe[:5]


async def coda(qbit, titolo):
    righe = []
    for voce in await qbit.tutti():
        if not coincide(titolo, voce["name"]):
            continue
        stato = voce.get("state", "")
        progresso = float(voce.get("progress", 0))
        if stato in ("error", "missingFiles"):
            esito = "in errore"
        elif progresso >= 1:
            if not titolo:
                continue
            esito = "scaricato"
        elif stato.startswith(("paused", "stopped")):
            esito = "in pausa"
        elif stato.startswith("queued"):
            esito = "in coda"
        else:
            esito = "incompleto"
        righe.append(f"{pulito(voce['name'])} · {esito} ({progresso:.1%})")
    return righe[:6]


async def verifica(s, richiesta):
    titolo, tipo, stagione = richiesta["titolo"], richiesta["tipo"], richiesta["stagione"]
    fonti = {}
    if tipo != "download":
        fonti["Jellyfin"] = libreria(s.jellyfin, titolo, tipo, stagione)
        if titolo and "Series" in tipo and s.serie.attivo:
            fonti["Sonarr"] = sonarr(s.serie, titolo, stagione)
    if titolo or tipo == "download":
        fonti["qBittorrent"] = coda(s.qbit, titolo)

    async def esegui(lettura):
        try:
            return await asyncio.wait_for(lettura, timeout=10)
        except (ErroreServizio, httpx.HTTPError, TimeoutError, ValueError, TypeError, KeyError, AttributeError):
            return None

    risultati = dict(zip(fonti, await asyncio.gather(*(esegui(f) for f in fonti.values())), strict=True))
    if titolo or tipo == "download":
        risultati["Cerca"] = [
            pulito(d["titolo"]) + " · " + STATI.get(d["stato"], "stato incerto")
            for d in s.archivio.elenco_download(500)
            if coincide(titolo, d["titolo"])
            and (titolo or d["stato"] in ("ricerca", "in_corso", "importazione", "completato"))
        ][:5]
    esito = []
    for fonte, righe in risultati.items():
        if righe is None:
            esito.append(f"{fonte} non disponibile, verifica incompleta.")
        elif righe:
            esito.append(f"{fonte}\n• " + "\n• ".join(righe))
        elif fonte == "Jellyfin":
            esito.append("Nessuna corrispondenza in Jellyfin.")
    if not any(risultati.values()) and (titolo or tipo == "download"):
        esito.append("Nessun riscontro nelle fonti raggiungibili per i download.")
    if titolo:
        esito.insert(0, f"Risultati per «{titolo}»" + (f" · stagione {stagione}" if stagione is not None else ""))
    return "\n".join(esito)


def riepilogo(s):
    """Solo contatori per la pagina iniziale del Pannello."""
    attivi = s.archivio.download_per_stato("in_corso", "ricerca", "importazione", "completato")
    totale = sum(v["totale"] or 0 for v in attivi)
    dati = {"download": len(attivi), "errori": sum(v["aggiornato"] >= time.time() - 86400
                                                  for v in s.archivio.download_per_stato("errore"))}
    if attivi and all(v["totale"] and v["totale"] > 0 for v in attivi):
        dati["percentuale"] = min(100, round(sum(v["scaricati"] or 0 for v in attivi) * 100 / totale))
    disco = s.disco.stato()
    if disco.get("disponibile"):
        dati.update(liberi=round(disco["libero"] / 1024**3, 1), pieno=disco["quasi_pieno"])
    return dati
