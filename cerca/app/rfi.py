"""Lettura del monitor pubblico delle partenze RFI, indipendente da ViaggiaTreno."""

import re
from datetime import datetime
from html.parser import HTMLParser

import httpx

from .rete import ErroreServizio

BASE = "https://iechub.rfi.it/ArriviPartenze/"


def normale(testo):
    return " ".join(testo.upper().split()).replace("C.LE", "CENTRALE")


class Tabellone(HTMLParser):
    def __init__(self):
        super().__init__()
        self.stazioni = {}
        self.treni = []
        self.campo = self.codice = self.aggiornato = ""

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "option" and re.fullmatch(r"[0-9]{1,6}", a.get("value") or ""):
            self.codice = a["value"]
        if tag == "label" and a.get("id") == "UltimoaggiData":
            self.campo = "data"
        if tag == "tr" and a.get("name") == "treno":
            self.treni.append({})
        if tag == "td" and self.treni:
            self.campo = a.get("id") or ""
        if tag == "img" and self.campo in ("RVettore", "RRitardo", "RBinario"):
            self.handle_data(a.get("alt") or "")

    def handle_data(self, data):
        if self.codice and data.strip():
            self.stazioni[normale(data)] = self.codice
        if self.campo == "data":
            self.aggiornato += data + " "
        elif self.campo and self.treni:
            r = self.treni[-1]
            r[self.campo] = r.get(self.campo, "") + " " + data

    def handle_endtag(self, tag):
        if tag == "option":
            self.codice = ""
        if tag in ("td", "label", "tr"):
            self.campo = ""


async def pagina(client, percorso=""):
    r = await client.get(BASE + percorso, timeout=8, follow_redirects=False)
    r.raise_for_status()
    pagina = Tabellone()
    pagina.feed(r.text)
    pagina.close()
    return pagina


async def stazione(client, nome, db):
    elenco = db.cache_leggi("rfi_catalogo") if db else None
    if not elenco:
        try:
            elenco = (await pagina(client)).stazioni
        except httpx.HTTPError:
            elenco = {}
        if not elenco:
            raise ErroreServizio("ViaggiaTreno ha negato l’accesso e l’elenco delle stazioni RFI non è disponibile.")
        if db:
            db.cache_scrivi("rfi_catalogo", elenco, 86400)
    nome = normale(nome.replace("-", " "))
    candidate = [n for n in elenco if normale(n.replace("-", " ")) == nome or n.startswith(nome + " ")]
    for esatta in (nome, nome + " CENTRALE"):
        if esatta in elenco:
            candidate = [esatta]
            break
    if len(candidate) != 1:
        raise ErroreServizio("Specifica il nome completo della stazione come sul tabellone RFI.")
    return candidate[0], "RFI:" + elenco[candidate[0]]


def serve(riga, destinazione, elenco):
    nome = normale(destinazione)
    if normale(riga.get("RStazione", "")) == nome:
        return True
    # Il monitor può abbreviare la fermata intermedia. Accetta solo prefissi univoci.
    info = normale(riga.get("RDettagli", "")).partition("FERMA A:")[2]
    for fermata in re.findall(r"(?:^| - )\s*([^()]+?)\s*\(\d\d:\d\d\)", info):
        if fermata == nome:
            return True
        if nome.startswith(fermata + " ") and elenco:
            if [s for s in elenco if s == fermata or s.startswith(fermata + " ")] == [nome]:
                return True
    return False


async def controlla(client, regola, quando, db):
    origine = regola["origine"]
    if not origine.startswith("RFI:") or (db and not db.cache_leggi("rfi_catalogo")):
        _, origine = await stazione(client, regola["da"], db)
    codice = origine.removeprefix("RFI:")
    if not re.fullmatch(r"\d{1,6}", codice):
        raise ValueError()
    tabella = await pagina(client, f"ArrivalsDepartures/Monitor?PlaceId={codice}&Arrivals=False")
    data = re.search(r"(\d\d/\d\d/\d{4}).*?(\d\d:\d\d:\d\d)", normale(tabella.aggiornato))
    if not data:
        raise ErroreServizio("Il tabellone RFI non riporta la data di aggiornamento.")
    lettura = datetime.strptime(" ".join(data.groups()), "%d/%m/%Y %H:%M:%S").replace(tzinfo=quando.tzinfo)
    if abs((lettura - quando).total_seconds()) > 45 * 60:
        raise ErroreServizio("Tabellone RFI fuori dalla finestra di controllo.")
    elenco = db.cache_leggi("rfi_catalogo") if db else None
    for riga in tabella.treni:
        if riga.get("ROrario", "").strip() != regola["ora"] or not serve(riga, regola["a"], elenco):
            continue
        if "TRENITALIA" not in normale(riga.get("RVettore", "TRENITALIA")):
            continue
        numero = normale(riga.get("RTreno", ""))
        titolo = f"{numero} · {regola['da']} → {regola['a']} delle {regola['ora']} (RFI)"
        ritardo = normale(riga.get("RRitardo", ""))
        if re.search(r"\b(CANCELLATO|SOPPRESSO|CANC|SOPP)\b", ritardo + " " + normale(riga.get("RDettagli", ""))):
            return titolo, "treno soppresso"
        eventi = []
        minuti = re.search(r"\b(\d{1,3})\b", ritardo)
        if minuti and int(minuti[1]) >= regola["soglia"]:
            eventi.append(f"ritardo di {minuti[1]} min")
        binario = normale(riga.get("RBinario", ""))
        if db and re.fullmatch(r"\d{1,3}(?: [A-Z]{1,5})?", binario):
            chiave = f"binario_{codice}_{numero}_{quando.date()}"
            prima = db.cache_leggi(chiave)
            if not prima:
                db.cache_scrivi(chiave, binario, 86400)
            elif prima != binario:
                eventi.append(f"binario cambiato da {prima} a {binario}")
        return titolo, ", ".join(eventi)
    return "", ""
