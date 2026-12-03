"""Configurazione di Navidrome (musica da ascoltare, solo con WITH_NAVIDROME=si).

Navidrome legge la cartella media/musica (la stessa di Jellyfin e Lidarr) e parla
l'API Subsonic: con lui funzionano le app musicali migliori (Amperfy e play:Sub su
iPhone, Symfonium su Android, Feishin sul computer).

Tutto via API: l'amministratore (utente e password di mediabox), un utente per ogni
persona di casa e una prima scansione della musica che c'è già. Non sta dietro la
password di Caddy: le app non saprebbero passarla, e Navidrome ha già il suo accesso.
"""

from __future__ import annotations

import hashlib
import secrets

import httpx

from ..impostazioni import Impostazioni
from ..messaggi import ErroreMediabox, avviso, ok
from ..rete import attendi, controlla

INDIRIZZO = "http://navidrome:4533"
# Radio Browser: l'archivio libero e gratuito delle radio su Internet (radio-browser.info)
RADIO_BROWSER = "https://all.api.radio-browser.info/json/stations/search"
RADIO_PREDEFINITE = 40
BASE = "/navidrome"
CLIENTE = "mediabox"


def password_casa(nome: str) -> str:
    """Gli utenti di casa in Jellyfin non hanno password; le app di Navidrome invece la
    chiedono sempre. Usiamo il nome in minuscolo: facile da ricordare, e mediabox si
    raggiunge solo da casa o da Tailscale. Si può cambiare da Navidrome."""
    return nome.strip().lower()


class Navidrome:
    def __init__(self) -> None:
        self.client = httpx.Client(base_url=INDIRIZZO + BASE, timeout=30)

    def crea_amministratore(self, imp: Impostazioni) -> bool:
        """Solo alla prima accensione. Restituisce True se l'ha creato adesso."""
        r = self.client.post("/auth/createAdmin", json={"username": imp.utente, "password": imp.password})
        if r.status_code == 403:  # c'è già: va bene
            return False
        controlla(r, "creare l'amministratore di Navidrome")
        return True

    def accedi(self, imp: Impostazioni) -> None:
        r = self.client.post("/auth/login", json={"username": imp.utente, "password": imp.password})
        if r.status_code == 401:
            raise ErroreMediabox(
                "Navidrome non accetta l'utente e la password di mediabox.",
                f"Se li hai cambiati da Navidrome, rimetti la password di ADMIN_PASSWORD all'utente "
                f"\"{imp.utente}\" (in Navidrome: Impostazioni → Utenti).",
            )
        token = controlla(r, "accedere a Navidrome").json()["token"]
        self.client.headers["x-nd-authorization"] = f"Bearer {token}"

    def utenti(self) -> list[dict]:
        return controlla(self.client.get("/api/user"), "leggere gli utenti di Navidrome").json()

    def crea_utente(self, nome: str) -> None:
        dati = {"userName": nome, "name": nome, "password": password_casa(nome), "isAdmin": False}
        controlla(self.client.post("/api/user", json=dati), f"creare l'utente \"{nome}\" in Navidrome")

    @staticmethod
    def _subsonic(imp: Impostazioni) -> dict[str, str]:
        sale = secrets.token_hex(6)
        token = hashlib.md5((imp.password + sale).encode()).hexdigest()  # noqa: S324 — lo chiede l'API Subsonic
        return {"u": imp.utente, "t": token, "s": sale, "v": "1.16.1", "c": CLIENTE, "f": "json"}

    def scansiona(self, imp: Impostazioni) -> None:
        """Cerca subito la musica nuova (quella già scaricata compare senza aspettare)."""
        controlla(self.client.get("/rest/startScan.view", params=self._subsonic(imp)),
                  "avviare la scansione della musica")

    def radio(self, imp: Impostazioni) -> list[dict]:
        r = controlla(self.client.get("/rest/getInternetRadioStations.view", params=self._subsonic(imp)),
                      "leggere le radio di Navidrome")
        risposta = r.json().get("subsonic-response", {})
        return (risposta.get("internetRadioStations") or {}).get("internetRadioStation") or []

    def aggiungi_radio(self, imp: Impostazioni, stazione: dict) -> None:
        parametri = {**self._subsonic(imp), "name": stazione["nome"], "streamUrl": stazione["url"]}
        if stazione.get("sito"):
            parametri["homepageUrl"] = stazione["sito"]
        controlla(self.client.get("/rest/createInternetRadioStation.view", params=parametri),
                  f"aggiungere la radio {stazione['nome']}")


def numero_radio(imp: Impostazioni) -> int:
    """Quante radio aggiungere (RADIO_INTERNET, 0 = nessuna)."""
    valore = imp.get("RADIO_INTERNET", str(RADIO_PREDEFINITE)).strip().lower()
    if valore in {"no", "off", "false"}:
        return 0
    if valore in {"si", "sì", "yes", "on", "true"}:
        return RADIO_PREDEFINITE
    try:
        return max(0, min(200, int(valore)))
    except ValueError:
        return RADIO_PREDEFINITE


def scegli_radio(stazioni: list[dict], quante: int) -> list[dict]:
    """Dalle stazioni di Radio Browser: funzionanti, senza doppioni (stesso nome o stesso flusso),
    nell'ordine in cui arrivano (le più votate prima)."""
    scelte: list[dict] = []
    nomi: set[str] = set()
    flussi: set[str] = set()
    for s in stazioni:
        nome = " ".join(str(s.get("name") or "").split())
        url = str(s.get("url_resolved") or s.get("url") or "").strip()
        if not nome or not url.startswith(("http://", "https://")) or not s.get("lastcheckok", 1):
            continue
        if nome.casefold() in nomi or url in flussi:
            continue
        nomi.add(nome.casefold())
        flussi.add(url)
        scelte.append({"nome": nome[:80], "url": url, "sito": str(s.get("homepage") or "").strip()})
        if len(scelte) >= quante:
            break
    return scelte


def radio_piu_ascoltate(paese: str, quante: int) -> list[dict]:
    parametri = {"countrycode": paese.upper(), "order": "votes", "reverse": "true", "hidebroken": "true",
                 "limit": str(quante * 2)}
    r = httpx.get(RADIO_BROWSER, params=parametri, headers={"User-Agent": "mediabox/1.0"},
                  timeout=30, follow_redirects=True)
    return scegli_radio(controlla(r, "leggere le radio da Radio Browser").json(), quante)


def aggiungi_radio(nd: Navidrome, imp: Impostazioni) -> int:
    """Le radio più ascoltate del paese, nelle app della musica. Solo la prima volta (quando
    Navidrome non ha ancora radio): quelle che togli o aggiungi tu dopo restano come le lasci."""
    quante = numero_radio(imp)
    if not quante or nd.radio(imp):
        return 0
    nuove = radio_piu_ascoltate(imp.get("PAESE", "IT"), quante)
    for stazione in nuove:
        nd.aggiungi_radio(imp, stazione)
    return len(nuove)


def indirizzo_app(imp: Impostazioni) -> str:
    porta = imp.get("HTTP_PORT", "80")
    return f"http://{imp.get('NOME_HOST', 'mediabox.local')}{'' if porta == '80' else ':' + porta}{BASE}"


def configura(imp: Impostazioni, esito) -> None:
    attendi("Navidrome", f"{INDIRIZZO}/ping", timeout=300)
    nd = Navidrome()
    if nd.crea_amministratore(imp):
        ok(f"Amministratore di Navidrome creato (utente \"{imp.utente}\", password di mediabox)")
    nd.accedi(imp)

    presenti = {u.get("userName", "").lower() for u in nd.utenti()}
    for nome in imp.utenti_casa:
        if nome.lower() not in presenti:
            nd.crea_utente(nome)
            ok(f"Utente di casa \"{nome}\" creato (password: \"{password_casa(nome)}\")")

    nd.scansiona(imp)
    ok("Scansione della musica avviata: gli album in media/musica compaiono in pochi minuti")
    try:
        aggiunte = aggiungi_radio(nd, imp)
        if aggiunte:
            ok(f"{aggiunte} radio aggiunte (le più ascoltate, da Radio Browser): sono in \"Radio\" nelle app")
    except (ErroreMediabox, httpx.HTTPError) as exc:
        avviso(f"Radio non aggiunte: {getattr(exc, 'cosa', exc)}. Riprovo al prossimo \"mediabox configura\".")
    esito.nota(
        f"Musica sul telefono: installa Amperfy (iPhone) o Symfonium (Android) e scrivi come server "
        f"{indirizzo_app(imp)}, con il tuo utente e la tua password."
    )
