"""I canali gratuiti su Internet per la TV in diretta di Jellyfin, in ordine come sul televisore.

L'elenco pubblico di iptv-org (iptv-org.github.io) ha i canali italiani in chiaro trasmessi
anche su Internet, ma così com'è non va bene per la TV: nessun numero (Jellyfin li mette in
ordine alfabetico), doppioni ("Rai 1" e "Rai 1 HD"), nomi con "(1080p)" o "[Geo-blocked]".

Qui lo sistemiamo e Jellyfin legge il nostro (http://cerca:8000/canali.m3u):
- i nazionali con il loro numero del digitale terrestre (1 Rai 1, 5 Canale 5…);
- poi, dal 100, tutti gli altri canali (anche le locali), in ordine alfabetico;
- dal 700 le radio che trasmettono anche in video (RTL 102.5, Radio Zeta…);
- una sola voce per canale, con le sorgenti alternative dei nazionali italiani.
Jellyfin contatta Cerca al cambio di canale, poi legge il video direttamente dall'emittente.
Jellyfin non mostra i gruppi come cartelle: i blocchi di numeri fanno da gruppi.
"""

from __future__ import annotations

import asyncio
import logging
import re
import unicodedata
from urllib.parse import urljoin, urlsplit

import httpx

log = logging.getLogger("cerca.canali_tv")

FONTE = "https://iptv-org.github.io/iptv/countries/{paese}.m3u"
FONTE_VARIANTI = "https://iptv-org.github.io/iptv/raw/it.m3u"
FONTE_NAZIONALI = "https://nanobuo.github.io/iptv-italia/nazionali.m3u"
DURATA = 24 * 3600  # l'elenco si riscarica una volta al giorno
CHIAVE_CACHE = "canali_tv:"
CHIAVE_DIRETTE = CHIAVE_CACHE + "dirette:IT"

INIZIO_ALTRI = 100
INIZIO_RADIO = 700
GRUPPO_NAZIONALI, GRUPPO_ALTRI, GRUPPO_RADIO = "Nazionali", "Altri canali", "Radio in TV"

# Numeri del digitale terrestre italiano (LCN), per nome semplificato del canale
NUMERI_IT: dict[int, tuple[str, ...]] = {
    1: ("rai 1",), 2: ("rai 2",), 3: ("rai 3",), 4: ("rete 4", "rete4"), 5: ("canale 5", "canale5"),
    6: ("italia 1", "italia1"), 7: ("la7",), 8: ("tv8",), 9: ("nove",), 20: ("20", "20 mediaset"),
    21: ("rai 4",), 22: ("iris",), 23: ("rai 5",), 24: ("rai movie",), 25: ("rai premium",), 26: ("cielo",),
    27: ("27 twentyseven", "twentyseven", "27"), 28: ("tv2000", "tv 2000"), 29: ("la7d",), 30: ("la5", "la 5"),
    31: ("real time",), 32: ("qvc",), 33: ("food network",), 34: ("cine34",), 35: ("focus",),
    36: ("rtl 102 5", "rtl 102 5 tv"), 37: ("warner tv",), 38: ("giallo",), 39: ("top crime",),
    40: ("boing",), 41: ("k2",), 42: ("rai gulp",), 43: ("rai yoyo",), 44: ("frisbee",), 46: ("cartoonito",),
    47: ("super",), 48: ("rai news 24", "rainews24"), 49: ("italia 2",), 50: ("sky tg24", "skytg24"),
    51: ("tgcom24", "tgcom 24"), 52: ("dmax",), 54: ("rai storia",), 55: ("mediaset extra",), 56: ("hgtv",),
    57: ("rai scuola",), 58: ("rai sport", "rai sport hd"), 59: ("motor trend",),
}
NUMERO_DA_NOME = {nome: numero for numero, nomi in NUMERI_IT.items() for nome in nomi}

RE_ATTRIBUTO = re.compile(r'([\w-]+)="([^"]*)"')
RE_RISOLUZIONE = re.compile(r"\((\d{3,4})p\)", re.I)
RE_PARENTESI = re.compile(r"\s*[\(\[][^\)\]]*[\)\]]")
RE_HD = re.compile(r"\s+(full\s*hd|fhd|uhd|hd|sd|4k)$", re.I)
RE_RADIO = re.compile(r"\bradio|\brtl 102", re.I)


def semplice(nome: str) -> str:
    """Il nome per i confronti: "Canale 5 HD (1080p) [Geo-blocked]" → "canale 5"."""
    t = unicodedata.normalize("NFKD", pulisci(nome))
    t = "".join(c for c in t if not unicodedata.combining(c)).casefold()
    return " ".join(re.sub(r"[^a-z0-9]+", " ", t).split())


def pulisci(nome: str) -> str:
    """Il nome da mostrare: senza risoluzione, note tra parentesi, "(Italy)" e "HD"."""
    t = RE_PARENTESI.sub("", nome or "").strip()
    t = RE_HD.sub("", t).strip()
    return " ".join(t.split())


def dividi_extinf(riga: str) -> tuple[str, str]:
    """"#EXTINF:-1 a="x, y",Nome" → (attributi, nome): la virgola giusta è la prima fuori dalle
    virgolette (negli attributi ci sono anche virgole, es. nello user-agent)."""
    tra_virgolette = False
    for i, c in enumerate(riga):
        if c == '"':
            tra_virgolette = not tra_virgolette
        elif c == "," and not tra_virgolette:
            return riga[:i], riga[i + 1:].strip()
    return riga, ""


def leggi(m3u: str) -> list[dict]:
    """Le voci dell'elenco: {"nome", "attributi", "opzioni" (righe #EXTVLCOPT), "url"}."""
    voci: list[dict] = []
    corrente: dict | None = None
    for riga in (m3u or "").splitlines():
        riga = riga.strip()
        if riga.startswith("#EXTINF"):
            testa, nome = dividi_extinf(riga)
            corrente = {"nome": nome.strip(), "attributi": dict(RE_ATTRIBUTO.findall(testa)), "opzioni": []}
        elif corrente is not None and riga.startswith("#EXTVLCOPT"):
            corrente["opzioni"].append(riga)
        elif corrente is not None and riga and not riga.startswith("#"):
            corrente["url"] = riga
            voci.append(corrente)
            corrente = None
    return voci


def qualita(voce: dict) -> tuple:
    """Più alto = migliore: trasmette sempre, risoluzione più alta, senza note."""
    nome = voce["nome"]
    risoluzione = RE_RISOLUZIONE.search(nome)
    return ("not 24/7" not in nome.casefold(), int(risoluzione.group(1)) if risoluzione else 0,
            bool(re.search(r"\bhd\b", nome, re.I)), -len(nome))


def numero_nazionale(voce: dict, paese: str = "IT") -> int | None:
    if paese.upper() != "IT":
        return None
    chiave = semplice(voce["nome"])
    return NUMERO_DA_NOME.get(chiave) or NUMERO_DA_NOME.get(chiave.removesuffix(" italy").strip())


def ordina(m3u: str, *, paese: str = "IT", solo_nazionali: bool = False) -> list[dict]:
    """I canali in ordine come sul televisore: [{"numero", "nome", "gruppo", "attributi", "opzioni", "url"}]."""
    migliori: dict[str, dict] = {}
    for voce in leggi(m3u):
        chiave = semplice(voce["nome"])
        if chiave and (chiave not in migliori or qualita(voce) > qualita(migliori[chiave])):
            migliori[chiave] = voce

    nazionali: dict[int, dict] = {}
    altri, radio = [], []
    for chiave, voce in migliori.items():
        numero = numero_nazionale(voce, paese)
        if numero is not None:
            if numero not in nazionali or qualita(voce) > qualita(nazionali[numero]):
                nazionali[numero] = voce
        elif RE_RADIO.search(chiave):
            radio.append(voce)
        else:
            altri.append(voce)

    canali = [{**v, "numero": n, "gruppo": GRUPPO_NAZIONALI} for n, v in sorted(nazionali.items())]
    if not solo_nazionali:
        for inizio, gruppo, elenco in ((INIZIO_ALTRI, GRUPPO_ALTRI, altri), (INIZIO_RADIO, GRUPPO_RADIO, radio)):
            elenco.sort(key=lambda v: semplice(v["nome"]))
            canali += [{**v, "numero": inizio + i, "gruppo": gruppo} for i, v in enumerate(elenco)]
    for c in canali:
        c["nome"] = pulisci(c["nome"]) or c["nome"]
    return canali


def scrivi(canali: list[dict]) -> str:
    """L'elenco M3U per Jellyfin, con il numero (tvg-chno) e il gruppo di ogni canale."""
    righe = ["#EXTM3U"]
    for c in canali:
        attributi = {k: v for k, v in c["attributi"].items() if k in ("tvg-id", "tvg-logo") and v}
        attributi.update({"tvg-chno": str(c["numero"]), "tvg-name": c["nome"], "group-title": c["gruppo"]})
        testa = " ".join(f'{k}="{v.replace(chr(34), "")}"' for k, v in attributi.items())
        righe += [f"#EXTINF:-1 {testa},{c['nome']}", *c["opzioni"], c["url"]]
    return "\n".join(righe) + "\n"


def fonte(valore: str, paese: str) -> str:
    """Da dove prendere i canali (TV_INTERNET): l'elenco del paese, oppure un indirizzo scritto a mano."""
    valore = (valore or "").strip()
    if valore.lower().startswith(("http://", "https://")):
        return valore
    return FONTE.format(paese=(paese or "IT").strip().lower() or "it")


async def _scarica(client, archivio, indirizzo: str) -> str:
    """Ogni elenco ha la sua copia di riserva, anche se il sito risponde 200 con una pagina di errore."""
    chiave = CHIAVE_CACHE + indirizzo
    testo = archivio.cache_leggi(chiave)
    if testo is not None:
        return testo
    try:
        limite = 6 if indirizzo in {FONTE_NAZIONALI, FONTE_VARIANTI} else 30
        async with asyncio.timeout(limite):
            r = await client.get(indirizzo, timeout=limite, follow_redirects=True)
            r.raise_for_status()
        testo = r.text
        if not leggi(testo):
            raise ValueError("elenco vuoto o non valido")
        archivio.cache_scrivi(chiave, testo, DURATA)
        return testo
    except (TimeoutError, httpx.HTTPError, httpx.InvalidURL, ValueError) as exc:
        log.info("Elenco dei canali non scaricato (%s), uso quello salvato", type(exc).__name__)
        return archivio.cache_leggi(chiave, scadute=True) or ""


# Solo le dirette di questi fornitori. Non apriamo URL scelti da chi chiama l'API
# né seguiamo automaticamente un reindirizzamento verso un altro server.
ORIGINI_IT = {
    "mediapolis.rai.it", "mediapolisevent.rai.it", "live02-seg.msf.cdn.mediaset.net",
    "hlslive-web-gcdn-skycdn-it.akamaized.net", "streaming.aurora.enhanced.live",
    "d3k8wzt41aflvx.cloudfront.net", "hls-live-tv2000.akamaized.net", "qrg.akamaized.net",
}
CDN_IT = ORIGINI_IT | {"boing.akamaized.net", "rainews1-live.akamaized.net"}


def _ammesso(url: str, *, origine: bool = False, rimando: bool = False) -> bool:
    try:
        u = urlsplit(url)
        if u.scheme != "https" or u.netloc != u.hostname or not re.fullmatch(r"[a-z0-9.-]+", u.netloc):
            return False
        if origine:
            return u.netloc in ORIGINI_IT
        if rimando and u.netloc.endswith((".rai.it", ".akamaized.net")):
            return True
        return u.netloc in CDN_IT or u.netloc.endswith(".eu.cdn-redge.media")
    except ValueError:
        return False


def _italiani(elenco: str, nazionali: str, varianti: str, solo_nazionali: bool) -> tuple[list[dict], dict[str, list[str]]]:
    """Stessi numeri, id della guida e loghi. Conserva anche le varianti scartate per la risoluzione."""
    canali = ordina(elenco or varianti, solo_nazionali=solo_nazionali)
    per_numero = {c["numero"]: c for c in canali if c["gruppo"] == GRUPPO_NAZIONALI}
    dirette: dict[int, list[str]] = {}
    for c in ordina(nazionali, solo_nazionali=True):
        n = c["numero"]
        if c["attributi"].get("tvg-chno") == str(n) and _ammesso(c["url"], origine=True):
            per_numero.setdefault(n, c)
            dirette[n] = [c["url"]]
    for v in sorted(leggi(elenco) + leggi(varianti), key=qualita, reverse=True):
        n = numero_nazionale(v)
        if n not in per_numero or not _ammesso(v["url"]):
            continue
        urls = dirette.setdefault(n, [])
        # Le versioni del relinker Rai con opzioni diverse si appoggiano allo stesso servizio.
        if urls and urls[0].startswith("https://mediapolis.rai.it/") and "relinkerServlet.htm" in v["url"]:
            continue
        urls.append(v["url"])

    scelte = {}
    for n, urls in dirette.items():
        # Solo come ultima risorsa, l'indirizzo HTTP del vecchio elenco. Cerca non lo contatta.
        vecchio = per_numero[n]["url"]
        if vecchio.startswith("http://edge02.cdn.omxx.net/live/it/it/unit/") and len(set(urls)) == 1:
            urls.append(vecchio)
        scelte[str(n)] = list(dict.fromkeys(urls))[:3]  # al massimo due prove e il rimando finale a Jellyfin
    altri = [c for c in canali if c["gruppo"] != GRUPPO_NAZIONALI]
    return [per_numero[n] for n in sorted(per_numero)] + altri, scelte


def _automatica_it(valore: str, paese: str) -> bool:
    return paese.strip().upper() == "IT" and valore.strip().casefold() in {"si", "sì", "nazionali", "1", "true", "yes", "on"}


async def _liste_it(client, archivio, solo_nazionali: bool) -> tuple[list[dict], dict[str, list[str]]]:
    testi = await asyncio.gather(*(_scarica(client, archivio, url)
                                   for url in (fonte("si", "IT"), FONTE_NAZIONALI, FONTE_VARIANTI)))
    canali, dirette = _italiani(*testi, solo_nazionali)
    if dirette:
        archivio.cache_scrivi(CHIAVE_DIRETTE, dirette, DURATA)
    return canali, dirette


async def elenco(client, archivio, *, valore: str, paese: str, solo_nazionali: bool, interno: bool = True) -> str:
    """Jellyfin legge la guida senza aprire contemporaneamente decine di dirette."""
    if not _automatica_it(valore, paese):
        testo = await _scarica(client, archivio, fonte(valore, paese))
        return scrivi(ordina(testo, paese=paese, solo_nazionali=solo_nazionali))

    canali, dirette = await _liste_it(client, archivio, solo_nazionali)
    for c in canali:
        n = c["numero"]
        urls = dirette.get(str(n), [])
        # Anche un relinker .htm deve arrivare a Jellyfin come playlist, non come un file video.
        if interno and urls and (len(urls) > 1 or urlsplit(urls[0]).path.endswith(".htm")):
            c["url"] = f"http://cerca:8000/canali.m3u?diretta={n}"
            c["opzioni"] = []
        elif urls and urls[0] != c["url"]:
            c["url"] = urls[0]
            c["opzioni"] = []
    return scrivi(canali)


async def _manifesto(client, url: str) -> tuple[str, str]:
    """Legge solo la playlist HLS. Limita la dimensione e controlla ogni destinazione."""
    for _ in range(4):
        if not _ammesso(url, rimando=True):
            raise ValueError("destinazione non prevista")
        async with client.stream("GET", url, follow_redirects=False, timeout=3) as r:
            if r.has_redirect_location:
                url = urljoin(url, r.headers["location"])
                continue
            r.raise_for_status()
            dati = bytearray()
            async for parte in r.aiter_bytes(8192):
                dati.extend(parte)
                if len(dati) > 128 * 1024:
                    raise ValueError("playlist troppo grande")
            testo = dati.decode("utf-8-sig").strip()
            if not testo.startswith("#EXTM3U"):
                raise ValueError("risposta diversa da HLS")
            return url, testo
    raise ValueError("troppi rimandi")


async def _verifica(client, url: str) -> None:
    """Il solo stato 200 della playlist principale non garantisce che ci siano segmenti."""
    base, testo = await _manifesto(client, url)
    if "#EXT-X-STREAM-INF:" in testo:
        variante = next((r.strip() for r in testo.splitlines() if r.strip() and not r.strip().startswith("#")), "")
        if not variante:
            raise ValueError("nessuna variante")
        _, testo = await _manifesto(client, urljoin(base, variante))
    if "#EXT-X-TARGETDURATION:" not in testo or "#EXTINF:" not in testo:
        raise ValueError("playlist video non valida")
    if not any(r.strip() and not r.strip().startswith("#") for r in testo.splitlines()):
        raise ValueError("nessun segmento")


async def diretta(client, archivio, numero: int, *, valore: str, paese: str) -> str | None:
    """Sceglie al cambio di canale. L'URL temporaneo del CDN non finisce nella guida di Jellyfin."""
    if not _automatica_it(valore, paese) or numero not in NUMERI_IT:
        return None
    # Durante lo zapping non dipendiamo dai siti degli elenchi, anche dopo un riavvio.
    dirette = archivio.cache_leggi(CHIAVE_DIRETTE) or archivio.cache_leggi(CHIAVE_DIRETTE, scadute=True)
    if dirette is None:
        _, dirette = await _liste_it(client, archivio, True)
    urls = dirette.get(str(numero), [])
    if not urls:
        return None
    # Jellyfin apre la stessa diretta prima con ffprobe e subito dopo con ffmpeg.
    # Per pochi secondi le due richieste devono usare la stessa sorgente.
    chiave = f"{CHIAVE_DIRETTE}:{numero}"
    scelta = archivio.cache_leggi(chiave)
    if scelta in urls:
        return scelta
    scelta = urls[-1]
    for url in urls[:-1]:
        try:
            async with asyncio.timeout(3):
                await _verifica(client, url)
            scelta = url
            break
        except (ValueError, httpx.HTTPError, httpx.InvalidURL, TimeoutError) as exc:
            motivo = exc.response.status_code if isinstance(exc, httpx.HTTPStatusError) else type(exc).__name__
            log.info("TV canale %s, %s non disponibile (%s), provo la riserva", numero, urlsplit(url).hostname, motivo)
    archivio.cache_scrivi(chiave, scelta, 12)
    return scelta
