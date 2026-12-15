"""Ricerca di fonti pubbliche e controlli sul testo HTML. Nessuno script eseguito."""

import asyncio
import re
import unicodedata
from datetime import datetime, timedelta
from html.parser import HTMLParser
from urllib.parse import parse_qs, urlsplit

import httpx

from . import fonti_ai, treni
from .rete import ErroreServizio

RICERCA = re.compile(r"\b(?:cerca(?:mi)? (?:su internet|in rete|nel web|online)|trova(?:mi)? (?:su internet|in rete|online)|"
                      r"sul web|su internet|in rete|cerca(?:mi)? (?:gli orari|i prezzi|le offerte)|"
                      r"ultime notizie|orari di apertura)\b")
DELEGA = re.compile(r"trov(?:a|i|are)|cerc(?:a|hi|are)|pensaci tu|fai tu|occupatene|vedi tu|scoprilo|arrangiati")
MONITOR = re.compile(r"avvis|notific|monitor|tienimi|controlla (?:ogni|quando|se (?:apron|sono apert))")
PAGINA = re.compile(r"iscrizion|registrazion|bigliett|sito web|pagina|prenotazion|disponib|in vendita|"
                    r"pubblicano|apron|annunciano|torna in stock|esce |compare |offert[ae]|bando")
URL = re.compile(r"https://[^\s<>\"«»]+")
PRIVATO = re.compile(r"password|segreto|credenzial|token|chiav[ei]|api.?key|@|sk-|[\w-]{30,}|\d{8,}|(?:\d+\.){3}\d+", re.I)
SCARTO = set("""avvisami quando monitorami monitora avvisassi vorrei voglio appena avvisa controlla controllami dammi
cerca cercami trova trovami online sito pagina web internet aggiorna tienimi dimmi puoi potresti notificami notifica
delle della degli nello nella sulla oggi domani ogni minuti tramite ntfy cosa quali perché come sapere puoi
che del per dei con sul alle alla dal una uno gli nel tra più anche sono dalla dalle solo questo questa""".split())


def intento(messaggio, lavoro):
    if lavoro and lavoro.get("pagina"):
        return True
    if lavoro and lavoro.get("domanda") and DELEGA.search(messaggio) and re.search(
            r"url|pagina|sito|link|fonte|indirizzo", lavoro["domanda"], re.I):
        return True
    return bool(MONITOR.search(messaggio) and PAGINA.search(messaggio)
                and not re.search(r"\b(?:api|json|treno|treni|disco|servizio|jellyfin|meteo|pioggia)\b", messaggio))


def normalizza(s):
    return "".join(c for c in unicodedata.normalize("NFKD", s.casefold()) if not unicodedata.combining(c))


class Estrattore(HTMLParser):
    def __init__(self):
        super().__init__()
        self.link = []
        self.righe = []
        self.nascosto = []

    def handle_starttag(self, tag, attrs):
        valori = dict(attrs)
        if tag in ("script", "style", "noscript", "svg", "template") or (
                tag in ("button", "a", "div", "span") and (
                    "hidden" in valori or "disabled" in valori or valori.get("aria-disabled") == "true"
                    or valori.get("aria-hidden") == "true")):
            self.nascosto.append(tag)
        elif self.nascosto:
            if tag == self.nascosto[-1]:
                self.nascosto.append(tag)
        elif tag == "a" and set((valori.get("class") or "").split()) & {"title", "result__a", "result-link"}:
            url = valori.get("href") or ""
            if url.startswith(("//duckduckgo.com/l/", "https://duckduckgo.com/l/")):
                url = parse_qs(urlsplit(url).query).get("uddg", [""])[0]
            self.link.append(url.split("#")[0])

    def handle_endtag(self, tag):
        if self.nascosto and self.nascosto[-1] == tag:
            self.nascosto.pop()

    def handle_data(self, data):
        if not self.nascosto and data.strip():
            self.righe.append(" ".join(data.split())[:600])


def analizza(dati):
    e = Estrattore()
    try:
        e.feed(dati.decode("utf-8", errors="replace"))
        e.close()
    except (ValueError, AssertionError, RecursionError):
        raise ErroreServizio("HTML non leggibile.") from None
    return e


async def pagina(url):
    righe = analizza(await fonti_ai.scarica(url, pagina=True)).righe
    if len(" ".join(righe)) < 60 or re.search(
            "captcha|just a moment|verify you are human|access denied|enable javascript", " ".join(righe[:5]), re.I):
        raise ErroreServizio("La pagina richiede JavaScript, accesso o una verifica interattiva.")
    return righe


async def cerca(client, parole):
    for motore in ("https://search.brave.com/search", "https://html.duckduckgo.com/html/"):
        try:
            async with client.stream("GET", motore, params={"q": parole}, timeout=7, follow_redirects=False,
                                     headers={"Accept-Encoding": "identity"}) as r:
                if r.status_code != 200 or r.headers.get("content-encoding", "identity") != "identity":
                    continue
                corpo = bytearray()
                async for parte in r.aiter_bytes():
                    if len(corpo) + len(parte) > 1024 * 1024:
                        break
                    corpo.extend(parte)
            link = []
            for url in analizza(corpo).link:
                try:
                    host = fonti_ai.indirizzo(url)
                except ErroreServizio:
                    continue
                if len(url) <= 550 and url not in link and host not in ("search.brave.com", "duckduckgo.com"):
                    link.append(url)
            if link:
                return link[:4]
        except (httpx.HTTPError, ErroreServizio, ValueError):
            continue
    raise ErroreServizio("Brave Search e DuckDuckGo non hanno restituito risultati leggibili.")


async def fonti(client, testo):
    diretti = [url.rstrip(".,)") for url in URL.findall(testo)]
    parole = [p for p in re.findall(r"[\w-]{3,}", URL.sub("", testo).casefold()) if p not in SCARTO][:14]
    if diretti:
        link = [diretti[-1]]
    elif not parole or PRIVATO.search(testo) or len(testo) > 500:
        raise ErroreServizio("Indica solo l’argomento pubblico da cercare, senza dati privati.")
    else:
        link = await cerca(client, " ".join(parole))
    nomi = {normalizza(p) for p in parole if len(p) > 3}
    letture = await asyncio.gather(*(pagina(url) for url in link), return_exceptions=True)
    fonti = []
    for url, righe in zip(link, letture, strict=True):
        if isinstance(righe, Exception):
            continue
        def peso(riga):
            s = normalizza(riga)
            return sum(p in s for p in nomi) + int(bool(re.search(
                r"regist|iscriv|iscrizion|closed|sold out|open|apert|disponib|acquista|prenota|bigliett", s)))
        selezione = sorted(dict.fromkeys(righe), key=peso, reverse=True)
        corpo = normalizza(" ".join(righe))
        if not diretti and nomi and not any(p in corpo for p in nomi):
            continue
        estratto = "\n".join([righe[0], *selezione[:14]])[:850]
        fonti.append((url, estratto, righe))
    if not fonti:
        dettaglio = next((e.cosa for e in letture if isinstance(e, ErroreServizio)), "")
        raise ErroreServizio("Nessuna pagina pubblica pertinente e leggibile. " + dettaglio)
    return fonti[:3]


def contesto(fonti):
    return "\n".join(f"Fonte {i} · {url[:180]}\n{estratto}" for i, (url, estratto, _) in enumerate(fonti, 1))


def scadenza(testo):
    giorni = re.findall(r"\b(oggi|domani)\b", testo.casefold())
    if not giorni or re.search(r"\bogni giorno\b|tutti i giorni", testo, re.I):
        return ""
    return (datetime.now(treni.ROMA).date() + timedelta(days=int(giorni[-1] == "domani"))).isoformat()


def verifica(r, righe):
    # La scomparsa di un testo, un errore HTTP o la presenza di un pulsante disabilitato
    # non sono mai una prova positiva. L'avviso riferisce il segnale letterale osservato.
    for riga in righe:
        valore = normalizza(riga)
        if re.search(r"\b(non|not|closed|chius[aeoi]|cancelled|soon|sold out|esaurit[aeoi]|opens? on|"
                     r"prossimamente|opening|waitlist|waiting list|coming soon)\b", valore):
            continue
        for segnale in r["segnali"]:
            if re.search(r"(?<!\w)" + re.escape(normalizza(segnale)) + r"(?!\w)", valore):
                return f"Ho trovato «{segnale}» sulla pagina {r['url']}", "Segnale trovato"
    return "", "Segnale assente"


async def controlla(r):
    return verifica(r, await pagina(r["url"]))
