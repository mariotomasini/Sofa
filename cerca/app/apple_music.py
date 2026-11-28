"""Leggere una playlist di Apple Music dal suo link di condivisione.

In Apple Music: ··· → Condividi → Copia link. La pagina pubblica di quel link contiene
titolo, artista e album di ogni brano (anche delle playlist con centinaia di brani):
non serve esportare niente né passare da TuneMyMusic o Soundiiz.
"""

from __future__ import annotations

import json
import re

import httpx

from .rete import ErroreServizio

RE_LINK = re.compile(r"^https?://(?:embed\.)?music\.apple\.com/([a-z]{2})/playlist/(?:[^/?#]+/)?(pl\.[A-Za-z0-9._-]+)")
RE_DATI = re.compile(r'<script type="application/json" id="serialized-server-data">(.*?)</script>', re.S)
# le playlist automatiche di Apple, con il nome che si vede nell'app in italiano
NOMI_APPLE = {"favorite songs": "Brani preferiti", "favourite songs": "Brani preferiti"}
BROWSER = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 14_0) AppleWebKit/605.1.15 (KHTML, like Gecko) "
           "Version/17.0 Safari/605.1.15")


def id_link(link: str) -> tuple[str, str]:
    """(paese, id della playlist) da un link di Apple Music."""
    trovato = RE_LINK.match((link or "").strip())
    if not trovato:
        raise ErroreServizio(
            "Questo non sembra il link di una playlist di Apple Music.",
            "In Apple Music apri la playlist, tocca ··· → Condividi → Copia link, e incollalo qui. "
            "Inizia con https://music.apple.com/…/playlist/…")
    return trovato.group(1), trovato.group(2)


def _sezioni(o, tipo: str):
    if isinstance(o, dict):
        if o.get("itemKind") == tipo:
            yield o
        for v in o.values():
            yield from _sezioni(v, tipo)
    elif isinstance(o, list):
        for v in o:
            yield from _sezioni(v, tipo)


def _primo_titolo(link: list | None) -> str:
    return next((x.get("title", "") for x in link or [] if isinstance(x, dict) and x.get("title")), "")


def leggi_pagina(testo_html: str) -> dict:
    """{"nome", "totale", "brani": [{"titolo", "artista", "album"}]} dalla pagina della playlist."""
    trovato = RE_DATI.search(testo_html or "")
    try:
        dati = json.loads(trovato.group(1)) if trovato else None
    except ValueError:
        dati = None
    if dati is None:
        raise ErroreServizio(
            "Apple Music non mostra i brani di questa playlist.",
            "Controlla che sia condivisa (in Apple Music: ··· → Condividi playlist) e riprova. "
            "Se non funziona, usa il file CSV qui sotto.")
    testa = next(iter(_sezioni(dati, "containerDetailHeaderLockup")), {})
    elementi = (testa.get("items") or [{}])[0]
    nome = (elementi.get("title") or "Playlist da Apple Music").strip()
    brani = []
    for sezione in _sezioni(dati, "trackLockup"):
        for b in sezione.get("items") or []:
            titolo = (b.get("title") or "").strip()
            artista = (b.get("artistName") or _primo_titolo(b.get("subtitleLinks"))).strip()
            if titolo and artista:
                brani.append({"titolo": titolo, "artista": artista, "album": _primo_titolo(b.get("tertiaryLinks"))})
    if not brani:
        raise ErroreServizio("In questa playlist di Apple Music non vedo brani.",
                             "Controlla di aver copiato il link giusto.")
    return {"nome": NOMI_APPLE.get(nome.lower(), nome), "totale": elementi.get("trackCount") or len(brani),
            "brani": brani}


async def leggi_playlist(client: httpx.AsyncClient, link: str) -> dict:
    paese, id_playlist = id_link(link)
    try:
        r = await client.get(f"https://music.apple.com/{paese}/playlist/{id_playlist}", follow_redirects=True,
                             timeout=30, headers={"User-Agent": BROWSER, "Accept-Language": "it-IT,it;q=0.9"})
    except httpx.HTTPError as exc:
        raise ErroreServizio("Apple Music non risponde.", "Controlla la connessione a Internet e riprova.") from exc
    if r.status_code == 404:
        raise ErroreServizio("Apple Music dice che questa playlist non esiste.",
                             "Forse non è più condivisa: condividila di nuovo e copia il link nuovo.")
    if r.status_code >= 400:
        raise ErroreServizio(f"Apple Music ha risposto con un errore ({r.status_code}).", "Riprova tra poco.")
    return {**leggi_pagina(r.text), "id": id_playlist}
