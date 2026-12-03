"""La musica fuori catalogo dentro le app per telefono (Arpeggi, Amperfy, Symfonium…).

Le app parlano con Navidrome con l'API Subsonic. Caddy manda a Cerca solo alcune chiamate
(Caddyfile: /navidrome/rest/search3, getAlbum, star…); Cerca le gira a Navidrome e:

- nella ricerca aggiunge quello che su Deezer c'è e a casa no: brani, album e artisti con
  "⤓" davanti al nome;
- aprendo un album o un artista fuori catalogo mostra i brani e i dischi presi da Deezer;
- toccando play su un brano fuori catalogo si sente l'anteprima di 30 secondi;
- il tasto Download dell'app (per averlo offline) su un brano o un album fuori catalogo lo scarica
  a casa, come il cuore, e l'app non salva l'anteprima: quando arriva lo si scarica offline come gli altri;
- il cuore (preferito) su un brano o un album fuori catalogo lo SCARICA, come il tasto Scarica di
  Cerca (Soulseek, torrent, YouTube, SoundCloud). Il cuore su un artista lo segue con Lidarr.
  Quando arriva, il brano vero compare in Navidrome e nell'app, senza il "⤓".

Gli id fuori catalogo cominciano con "dz": dzt-<brano>, dza-<album>, dzr-<artista> (id di Deezer).
L'utente e la password sono quelli dell'app: prima di ogni azione fuori catalogo li controlla
Navidrome (ping), così nessuno scarica senza un account di casa.
"""

from __future__ import annotations

import base64
import hashlib
import logging
import time
import xml.etree.ElementTree as ET

import httpx
from starlette.background import BackgroundTask
from starlette.requests import Request
from starlette.responses import JSONResponse, Response, StreamingResponse

from .archive import normalizza
from .deezer import brano as brano_deezer
from .navidrome import BASE as BASE_NAVIDROME
from .rete import ErroreServizio

log = logging.getLogger("cerca")

SEGNO = "⤓ "  # davanti ai nomi di quello che non è ancora a casa
NAMESPACE = "http://subsonic.org/restapi"
PASSA = ("content-type", "content-length", "content-range", "accept-ranges", "content-disposition",
         "cache-control", "last-modified", "etag")
GIA_CHIESTO = 10 * 60  # l'app riprova il download più volte: a casa parte una volta sola
ACCESSO_VALIDO = 10 * 60  # un accesso controllato vale 10 minuti (le copertine sono tante)
DURATA_ANTEPRIMA = 30
# nella ricerca solo quello che c'entra davvero, e poco: il resto in "Altri risultati"
MASSIMO = {"artisti": 2, "album": 3, "brani": 5}
ALTRI_RISULTATI = 50


def e_fuori(id_: str) -> bool:
    return id_.startswith(("dzt-", "dza-", "dzr-", "dzq-"))


def id_altri(testo: str) -> str:
    """L'"album" con tutti gli altri risultati di una ricerca: la ricerca sta nell'id."""
    return "dzq-" + base64.urlsafe_b64encode(testo.encode()).decode().rstrip("=")


def testo_da_id(id_: str) -> str:
    coda = id_.removeprefix("dzq-")
    try:
        return base64.urlsafe_b64decode(coda + "=" * (-len(coda) % 4)).decode()[:200]
    except ValueError:
        return ""


def _parole(testo: str) -> list[str]:
    return normalizza(testo).split()


def contiene(cercate: list[str], *campi: str) -> bool:
    """Ogni parola cercata è all'inizio di una parola dei campi ("mia mart" va bene per Mia Martini):
    Deezer trova anche cose che hanno una parola sola in comune, o nessuna."""
    parole = _parole(" ".join(campi))
    return bool(cercate) and all(any(p.startswith(c) for p in parole) for c in cercate)


def pertinenti(testo: str, trovati: dict) -> tuple[dict, bool]:
    """I risultati di Deezer che c'entrano davvero con la ricerca, pochi per tipo.
    True se ne restano fuori altri (allora c'è la voce "Altri risultati")."""
    cercate = _parole(testo)
    artisti = [a for a in trovati.get("artisti") or []
               # l'artista vale anche se il suo nome è dentro la ricerca ("mia martini almeno tu")
               if contiene(cercate, a.get("nome", "")) or contiene(_parole(a.get("nome", "")), testo)]
    album = [a for a in trovati.get("album") or [] if contiene(cercate, a.get("artista", ""), a.get("titolo", ""))]
    brani = [b for b in trovati.get("brani") or []
             if contiene(cercate, b.get("artista", ""), b.get("titolo", ""), b.get("album", ""))]
    scelti = {"artisti": artisti[:MASSIMO["artisti"]], "album": album[:MASSIMO["album"]],
              "brani": brani[:MASSIMO["brani"]]}
    altri = len(scelti["brani"]) < len(trovati.get("brani") or [])
    return scelti, altri


def numero(id_: str) -> int | None:
    coda = id_.split("-", 1)[-1]
    return int(coda) if coda.isdigit() else None


# --- da Deezer a Subsonic -------------------------------------------------------------------
def song(b: dict, numero_brano: int = 0) -> dict:
    """Un brano di Deezer (deezer.brano) come "child" di Subsonic."""
    voce = {"id": f"dzt-{b['id']}", "parent": f"dza-{b.get('album_id')}", "isDir": False,
            "title": SEGNO + (b.get("titolo") or ""), "album": b.get("album") or "", "artist": b.get("artista") or "",
            "coverArt": f"dza-{b.get('album_id')}", "duration": DURATA_ANTEPRIMA, "suffix": "mp3",
            "contentType": "audio/mpeg", "bitRate": 128, "size": DURATA_ANTEPRIMA * 16000, "type": "music",
            "isVideo": False, "albumId": f"dza-{b.get('album_id')}", "artistId": f"dzr-{b.get('artista_id')}"}
    if numero_brano:
        voce["track"] = numero_brano
    return voce


def album_subsonic(a: dict, brani: int = 0) -> dict:
    """Un album di Deezer (deezer.album) come "album" di Subsonic (con anche i campi di search2)."""
    nome = SEGNO + (a.get("titolo") or "")
    voce = {"id": f"dza-{a['id']}", "name": nome, "title": nome, "album": a.get("titolo") or "", "isDir": True,
            "artist": a.get("artista") or "", "artistId": f"dzr-{a.get('artista_id')}", "coverArt": f"dza-{a['id']}",
            "songCount": brani, "duration": brani * DURATA_ANTEPRIMA,
            "created": f"{a.get('uscita') or '2000-01-01'}T00:00:00Z"}
    if (a.get("anno") or "").isdigit():
        voce["year"] = int(a["anno"])
    return voce


def artista_subsonic(a: dict, dischi: int = 0) -> dict:
    return {"id": f"dzr-{a['id']}", "name": SEGNO + (a.get("nome") or ""), "coverArt": f"dzr-{a['id']}",
            "albumCount": dischi}


def album_altri(testo: str, brani: list[dict]) -> dict:
    """La voce "⤓ Altri risultati per «…»" in fondo agli album: aprendola ci sono tutti i brani."""
    copertina = next((f"dza-{b['album_id']}" for b in brani if b.get("album_id")), "")
    nome = f"{SEGNO}Altri risultati per «{testo}»"
    voce = {"id": id_altri(testo), "name": nome, "title": nome, "album": nome, "isDir": True, "artist": "Deezer",
            "songCount": len(brani), "duration": len(brani) * DURATA_ANTEPRIMA, "created": "2000-01-01T00:00:00Z"}
    if copertina:
        voce["coverArt"] = copertina
    return voce


def aggiungi_fuori_catalogo(risultato: dict, trovati: dict, testo: str = "", altri: bool = False) -> dict:
    """Ai risultati di Navidrome aggiunge quelli di Deezer che a casa non ci sono."""
    canzoni = list(risultato.get("song") or [])
    dischi = list(risultato.get("album") or [])
    artisti = list(risultato.get("artist") or [])
    di_casa = {(normalizza(s.get("artist", "")), normalizza(s.get("title", ""))) for s in canzoni}
    album_di_casa = {(normalizza(a.get("artist", "")), normalizza(a.get("name") or a.get("title") or ""))
                     for a in dischi}
    artisti_di_casa = {normalizza(a.get("name", "")) for a in artisti}
    for a in trovati.get("artisti") or []:
        if normalizza(a.get("nome", "")) not in artisti_di_casa:
            artisti.append(artista_subsonic(a))
    for a in trovati.get("album") or []:
        if (normalizza(a.get("artista", "")), normalizza(a.get("titolo", ""))) not in album_di_casa:
            dischi.append(album_subsonic(a))
    for b in trovati.get("brani") or []:
        if (normalizza(b.get("artista", "")), normalizza(b.get("titolo", ""))) not in di_casa:
            canzoni.append(song(b))
    if altri and testo:
        dischi.append(album_altri(testo, trovati.get("brani") or []))
    return {**risultato, "artist": artisti, "album": dischi, "song": canzoni}


# --- risposte Subsonic in JSON o in XML -------------------------------------------------------
def _elemento(nome: str, valore: dict) -> ET.Element:
    el = ET.Element(nome)
    for chiave, v in valore.items():
        if isinstance(v, dict):
            el.append(_elemento(chiave, v))
        elif isinstance(v, list):
            for x in v:
                if isinstance(x, dict):
                    el.append(_elemento(chiave, x))
                else:
                    ET.SubElement(el, chiave).text = str(x)
        elif chiave == "value":
            el.text = str(v)
        elif isinstance(v, bool):
            el.set(chiave, "true" if v else "false")
        elif v is not None:
            el.set(chiave, str(v))
    return el


def rispondi(dati: dict, formato: str) -> Response:
    """`dati` è il contenuto di "subsonic-response"; l'app ha chiesto f=json oppure XML (di serie)."""
    if formato in ("json", "jsonp"):
        return JSONResponse({"subsonic-response": dati})
    radice = _elemento("subsonic-response", dati)
    radice.set("xmlns", NAMESPACE)
    return Response(ET.tostring(radice, encoding="utf-8", xml_declaration=True), media_type="application/xml")


def ok(base: dict, **contenuto) -> dict:
    return {"status": "ok", "version": base.get("version", "1.16.1"), **{k: v for k, v in base.items()
            if k in ("type", "serverVersion", "openSubsonic")}, **contenuto}


def errore(base: dict, codice: int, messaggio: str) -> dict:
    return {**ok(base), "status": "failed", "error": {"code": codice, "message": messaggio}}


class FuoriCatalogo:
    def __init__(self, config, client: httpx.AsyncClient, deezer, scarica_musica, musica) -> None:
        self.config = config
        self.client = client
        self.deezer = deezer
        self.scarica = scarica_musica
        self.musica = musica
        self._accessi: dict[str, float] = {}
        self._chiesti: dict[str, float] = {}  # id fuori catalogo → quando è partito il download

    @property
    def rest(self) -> str:
        return f"{self.config.navidrome_url}{BASE_NAVIDROME}/rest"

    # --- verso Navidrome ------------------------------------------------------------------
    async def _json(self, metodo: str, parametri: list[tuple[str, str]]) -> dict:
        """La risposta di Navidrome in JSON (anche se l'app vuole XML: la si riscrive dopo)."""
        senza_formato = [(k, v) for k, v in parametri if k not in ("f", "callback")] + [("f", "json")]
        r = await self.client.get(f"{self.rest}/{metodo}", params=senza_formato, timeout=30)
        return r.json().get("subsonic-response") or {}

    async def passa(self, request: Request, metodo: str, parametri: list[tuple[str, str]]) -> Response:
        """La chiamata così com'è a Navidrome (audio e copertine in streaming, con i salti)."""
        intestazioni = {k: v for k in ("range", "if-range", "if-none-match", "if-modified-since")
                        if (v := request.headers.get(k))}
        richiesta = self.client.build_request("GET", f"{self.rest}/{metodo}", params=parametri, headers=intestazioni,
                                              timeout=httpx.Timeout(30, read=None))
        r = await self.client.send(richiesta, stream=True)
        return StreamingResponse(r.aiter_raw(), status_code=r.status_code,
                                 headers={k: r.headers[k] for k in PASSA if k in r.headers},
                                 background=BackgroundTask(r.aclose))

    async def accesso_valido(self, parametri: list[tuple[str, str]]) -> dict | None:
        """None se l'utente dell'app è valido per Navidrome, altrimenti la risposta di errore."""
        chiave = hashlib.sha256(repr(sorted((k, v) for k, v in parametri
                                            if k in ("u", "p", "t", "s", "apiKey"))).encode()).hexdigest()
        adesso = time.monotonic()
        if adesso - self._accessi.get(chiave, -ACCESSO_VALIDO) < ACCESSO_VALIDO:
            return None
        risposta = await self._json("ping", parametri)
        if risposta.get("status") != "ok":
            return risposta or errore({}, 0, "Navidrome non risponde.")
        if len(self._accessi) > 500:
            self._accessi.clear()
        self._accessi[chiave] = adesso
        return None

    # --- le chiamate --------------------------------------------------------------------
    async def gestisci(self, request: Request, metodo: str) -> Response:
        parametri = list(request.query_params.multi_items())
        if request.method == "POST":  # alcune app mandano i parametri nel corpo
            parametri += [(k, v) for k, v in (await request.form()).multi_items() if isinstance(v, str)]
        nome = metodo.removesuffix(".view")
        formato = next((v for k, v in parametri if k == "f"), "xml")
        valori = {k: v for k, v in parametri}
        ids = [v for k, v in parametri if k in ("id", "albumId", "artistId")]
        try:
            if nome in ("search2", "search3"):
                return await self._cerca(nome, parametri, valori, formato)
            if not any(e_fuori(i) for i in ids):
                return await self.passa(request, metodo, parametri)
            if (rifiuto := await self.accesso_valido(parametri)) is not None:
                return rispondi(rifiuto, formato)
            base = {"version": valori.get("v", "1.16.1")}
            if nome in ("star", "unstar"):
                return await self._cuore(request, metodo, nome, parametri, base, formato)
            id_ = valori.get("id", "")
            if nome == "getAlbum" and id_.startswith("dzq-"):
                return rispondi(ok(base, album=await self._altri(testo_da_id(id_))), formato)
            n = numero(id_)
            if n is None:
                return rispondi(errore(base, 70, "Non trovato."), formato)
            if nome == "download":
                return await self._download_dall_app(id_, n, base, formato)
            if nome == "stream":
                return await self._anteprima(n)
            if nome == "getCoverArt":
                return await self._copertina(id_, n)
            if nome == "getAlbum" and id_.startswith("dza-"):
                return rispondi(ok(base, album=await self._album(n)), formato)
            if nome == "getSong" and id_.startswith("dzt-"):
                brano = brano_deezer(await self.deezer._get(f"track/{n}"))
                return rispondi(ok(base, song=song(brano)), formato)
            if nome == "getArtist" and id_.startswith("dzr-"):
                return rispondi(ok(base, artist=await self._artista(n)), formato)
            return rispondi(errore(base, 70, "Non trovato."), formato)
        except (httpx.HTTPError, ValueError) as exc:
            log.warning("Fuori catalogo, %s: Navidrome non risponde (%s)", nome, exc)
            return rispondi(errore({}, 0, "Navidrome non risponde."), formato)
        except ErroreServizio as exc:
            return rispondi(errore({}, 0, f"{exc.cosa} {exc.cosa_fare}".strip()), formato)

    async def _cerca(self, nome: str, parametri, valori: dict, formato: str) -> Response:
        risposta = await self._json(nome, parametri)
        testo = (valori.get("query") or "").strip().strip('"').strip()
        chiave = "searchResult3" if nome == "search3" else "searchResult2"
        # le app scaricano tutta la libreria con query vuota e a pagine: lì niente Deezer
        prima_pagina = all(valori.get(k, "0") in ("0", "") for k in ("songOffset", "albumOffset", "artistOffset"))
        if risposta.get("status") == "ok" and len(testo) >= 2 and prima_pagina:
            try:
                scelti, altri = pertinenti(testo, await self.deezer.cerca(testo))
                risposta[chiave] = aggiungi_fuori_catalogo(risposta.get(chiave) or {}, scelti, testo, altri)
            except ErroreServizio as exc:  # Deezer non risponde: restano i risultati di casa
                log.info("Fuori catalogo: %s", exc.cosa)
        return rispondi(risposta, formato)

    async def _altri(self, testo: str) -> dict:
        """Tutti i brani che Deezer trova per la ricerca, anche quelli meno precisi: prima i pertinenti."""
        if not testo:
            return album_altri("", [])
        brani = (await self.deezer.cerca(testo, ALTRI_RISULTATI)).get("brani") or []
        cercate = _parole(testo)
        brani.sort(key=lambda b: not contiene(cercate, b.get("artista", ""), b.get("titolo", ""), b.get("album", "")))
        return {**album_altri(testo, brani), "song": [song(b) for b in brani]}

    async def _album(self, n: int) -> dict:
        a = await self.deezer.pagina_album(n)
        brani = [song(b, b.get("numero", 0)) for b in a["brani"]]
        return {**album_subsonic(a, len(brani)), "song": brani}

    async def _artista(self, n: int) -> dict:
        a = await self.deezer.pagina_artista(n)
        dischi = [album_subsonic(x) for x in a["album"] + a["singoli"]]
        return {**artista_subsonic(a, len(dischi)), "album": dischi}

    async def _anteprima(self, n: int) -> Response:
        """Play su un brano fuori catalogo: i 30 secondi di anteprima di Deezer."""
        try:
            url = (await self.deezer.anteprima(n))["url"]
        except ErroreServizio:
            return Response(status_code=404)
        r = await self.client.send(self.client.build_request("GET", url, timeout=httpx.Timeout(20, read=None)),
                                   stream=True)
        return StreamingResponse(r.aiter_raw(), status_code=r.status_code, media_type="audio/mpeg",
                                 headers={k: r.headers[k] for k in ("content-length",) if k in r.headers},
                                 background=BackgroundTask(r.aclose))

    async def _copertina(self, id_: str, n: int) -> Response:
        if id_.startswith("dzr-"):
            dati = await self.deezer._get(f"artist/{n}", durata=7 * 24 * 3600)
            url = dati.get("picture_xl") or dati.get("picture_big") or ""
        else:
            if id_.startswith("dzt-"):
                n = ((await self.deezer._get(f"track/{n}")).get("album") or {}).get("id") or n
            dati = await self.deezer._get(f"album/{n}", durata=7 * 24 * 3600)
            url = dati.get("cover_xl") or dati.get("cover_big") or ""
        if not url:
            return Response(status_code=404)
        r = await self.client.get(url, timeout=20)
        return Response(r.content, status_code=r.status_code, media_type=r.headers.get("content-type", "image/jpeg"),
                        headers={"Cache-Control": "public, max-age=604800"})

    async def _cuore(self, request: Request, metodo: str, nome: str, parametri, base: dict, formato: str) -> Response:
        """Il cuore su quello che non è a casa = scaricalo. Gli id di casa vanno a Navidrome come sempre."""
        di_casa = [(k, v) for k, v in parametri if k not in ("id", "albumId", "artistId") or not e_fuori(v)]
        if nome == "star":
            for k, v in parametri:
                if k in ("id", "albumId", "artistId") and e_fuori(v) and (n := numero(v)) is not None:
                    try:
                        await self._scarica(v, n)
                    except ErroreServizio as exc:
                        return rispondi(errore(base, 0, f"{exc.cosa} {exc.cosa_fare}".strip()), formato)
        if any(k in ("id", "albumId", "artistId") for k, _ in di_casa):
            risposta = await self._json(metodo, di_casa)
            return rispondi(risposta, formato)
        return rispondi(ok(base), formato)

    async def _download_dall_app(self, id_: str, n: int, base: dict, formato: str) -> Response:
        """Download (offline) su un brano o un album fuori catalogo: parte il download vero a casa.
        All'app si risponde "non disponibile": così non salva sul telefono i 30 secondi di anteprima."""
        if id_.startswith(("dzt-", "dza-")):
            adesso = time.monotonic()
            if adesso - self._chiesti.get(id_, -GIA_CHIESTO) >= GIA_CHIESTO:
                if len(self._chiesti) > 500:
                    self._chiesti.clear()
                await self._scarica(id_, n)
                self._chiesti[id_] = adesso
        return rispondi(errore(base, 70, "Non è ancora a casa: lo sto scaricando in mediabox. Tra poco lo trovi "
                                         "senza ⤓ e potrai scaricarlo sul telefono."), formato)

    async def _scarica(self, id_: str, n: int) -> None:
        if id_.startswith("dzt-"):
            await self.scarica.brano(n)
        elif id_.startswith("dza-"):
            await self.scarica.album(n)
        else:  # un artista: lo segue Lidarr (tutti i suoi dischi), se è acceso
            dati = await self.deezer._get(f"artist/{n}", durata=7 * 24 * 3600)
            await self.musica.segui_per_nome(dati.get("name", ""))
        log.info("Fuori catalogo: scarico %s dall'app", id_)

