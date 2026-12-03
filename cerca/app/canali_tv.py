"""I canali gratuiti su Internet per la TV in diretta di Jellyfin, in ordine come sul televisore.

L'elenco pubblico di iptv-org (iptv-org.github.io) ha i canali italiani in chiaro trasmessi
anche su Internet, ma così com'è non va bene per la TV: nessun numero (Jellyfin li mette in
ordine alfabetico), doppioni ("Rai 1" e "Rai 1 HD"), nomi con "(1080p)" o "[Geo-blocked]".

Qui lo sistemiamo e Jellyfin legge il nostro (http://cerca:8000/canali.m3u):
- i nazionali con il loro numero del digitale terrestre (1 Rai 1, 5 Canale 5…);
- poi, dal 100, tutti gli altri canali (anche le locali), in ordine alfabetico;
- dal 700 le radio che trasmettono anche in video (RTL 102.5, Radio Zeta…);
- un solo canale per nome, nella versione migliore, con il nome pulito.
Jellyfin non mostra i gruppi come cartelle: i blocchi di numeri fanno da gruppi.
"""

from __future__ import annotations

import logging
import re
import unicodedata

log = logging.getLogger("cerca.canali_tv")

FONTE = "https://iptv-org.github.io/iptv/countries/{paese}.m3u"
DURATA = 24 * 3600  # l'elenco si riscarica una volta al giorno
CHIAVE_CACHE = "canali_tv:"

INIZIO_ALTRI = 100
INIZIO_RADIO = 700
GRUPPO_NAZIONALI, GRUPPO_ALTRI, GRUPPO_RADIO = "Nazionali", "Altri canali", "Radio in TV"

# Numeri del digitale terrestre italiano (LCN), per nome semplificato del canale
NUMERI_IT: dict[int, tuple[str, ...]] = {
    1: ("rai 1",), 2: ("rai 2",), 3: ("rai 3",), 4: ("rete 4", "rete4"), 5: ("canale 5", "canale5"),
    6: ("italia 1", "italia1"), 7: ("la7",), 8: ("tv8",), 9: ("nove",), 20: ("20", "20 mediaset"),
    21: ("rai 4",), 22: ("iris",), 23: ("rai 5",), 24: ("rai movie",), 25: ("rai premium",), 26: ("cielo",),
    27: ("27 twentyseven", "twentyseven", "27"), 28: ("tv2000", "tv 2000"), 29: ("la7d",), 30: ("la5",),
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


async def elenco(client, archivio, *, valore: str, paese: str, solo_nazionali: bool) -> str:
    """L'elenco ordinato. Se la fonte non risponde, quello dell'ultima volta."""
    indirizzo = fonte(valore, paese)
    chiave = CHIAVE_CACHE + indirizzo
    testo = archivio.cache_leggi(chiave)
    if testo is None:
        try:
            r = await client.get(indirizzo, timeout=30, follow_redirects=True)
            r.raise_for_status()
            testo = r.text
            archivio.cache_scrivi(chiave, testo, DURATA)
        except Exception as exc:  # noqa: BLE001 — qualsiasi errore di rete: si usa l'elenco di ieri
            log.info("Elenco dei canali non scaricato (%s): uso quello salvato", exc)
            testo = archivio.cache_leggi(chiave, scadute=True) or ""
    return scrivi(ordina(testo, paese=paese, solo_nazionali=solo_nazionali))
