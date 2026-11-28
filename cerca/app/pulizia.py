"""Pulizia automatica quando il disco dei media sta per riempirsi.

Si tolgono solo i file abbandonati nei download: residui di download falliti o
annullati, che nessun torrent e nessun download di Cerca usa più, fermi da
almeno GIORNI_ABBANDONO giorni.

Film, episodi e tutto quello che è nella libreria (visto o no) non si cancellano
mai da soli: si eliminano a mano dalla pagina Spazio (vedi libreria.py).
"""

from __future__ import annotations

import asyncio
import logging
import os
import shutil
import time
from pathlib import Path

from .config import Config
from .db import Archivio
from .foto_protette import controlla as mai_le_foto
from .rete import ErroreServizio
from .stato import spazio

log = logging.getLogger("cerca.pulizia")

GIORNI_ABBANDONO = 14


# --- funzioni pure (testate) ---------------------------------------------------------

def dimensione(percorso: Path) -> int:
    if percorso.is_file():
        return percorso.stat().st_size
    totale = 0
    for radice, _, file in os.walk(percorso):
        for f in file:
            try:
                totale += os.path.getsize(os.path.join(radice, f))
            except OSError:
                pass
    return totale


def ultima_modifica(percorso: Path) -> float:
    if percorso.is_file():
        return percorso.stat().st_mtime
    ultima = percorso.stat().st_mtime
    for radice, cartelle, file in os.walk(percorso):
        for nome in cartelle + file:
            try:
                ultima = max(ultima, os.path.getmtime(os.path.join(radice, nome)))
            except OSError:
                pass
    return ultima


def _cancella(percorso: Path) -> None:
    mai_le_foto(percorso)  # foto e video di Immich: mai, qualunque cosa succeda
    # un collegamento si toglie da solo: is_dir() lo segue e rmtree() rifiuta i collegamenti,
    # così un collegamento a una cartella restava per sempre tra gli "abbandonati"
    if percorso.is_dir() and not percorso.is_symlink():
        shutil.rmtree(percorso)
    else:
        percorso.unlink()


def protetto(percorso: Path, in_uso: set[str]) -> bool:
    """Vero se il percorso (o qualcosa al suo interno) è usato da un download."""
    p = str(percorso).rstrip("/")
    return any(u == p or u.startswith(p + "/") or p.startswith(u + "/") for u in in_uso)


def trova_abbandonati(
    cartella_download: Path, in_uso: set[str], adesso: float, giorni: int = GIORNI_ABBANDONO
) -> list[dict]:
    risultato = []
    if not cartella_download.exists():
        return risultato
    for categoria in sorted(cartella_download.iterdir()):
        elementi = sorted(categoria.iterdir()) if categoria.is_dir() else [categoria]
        for elemento in elementi:
            if protetto(elemento, in_uso):
                continue
            try:
                eta = adesso - ultima_modifica(elemento)
            except OSError:
                continue
            if eta < giorni * 86400:
                continue
            risultato.append({
                "tipo": "abbandonato",
                "percorso": str(elemento),
                "nome": elemento.name,
                "dimensione": dimensione(elemento),
                "giorni": int(eta // 86400),
            })
    return risultato


# --- gestore ---------------------------------------------------------------------------

class Pulizia:
    def __init__(self, config: Config, archivio: Archivio, qbit, avvisami) -> None:
        self.config = config
        self.archivio = archivio
        self.qbit = qbit
        self.avvisami = avvisami

    # --- cosa si può togliere ----------------------------------------------------------
    async def _in_uso(self) -> set[str]:
        in_uso: set[str] = set()
        try:
            torrent = await self.qbit.tutti()
        except ErroreServizio:
            # qBittorrent spento: per sicurezza non si cancella nessun download
            raise ErroreServizio("qBittorrent non risponde: per sicurezza non pulisco i download.") from None
        for t in torrent:
            if t.get("content_path"):
                in_uso.add(t["content_path"].rstrip("/"))
        for d in self.archivio.elenco_download(500):
            if d["stato"] != "importato" and d.get("percorso"):
                in_uso.add(d["percorso"].rstrip("/"))
                in_uso.add(d["percorso"] + ".part")
        return in_uso

    async def abbandonati(self) -> list[dict]:
        # leggere le cartelle sul disco dei film può essere lento (su Windows molto): in un thread a parte
        in_uso = await self._in_uso()
        return await asyncio.to_thread(trova_abbandonati, self.config.cartella_download, in_uso, time.time())

    async def anteprima(self) -> dict:
        abbandonati = await self.abbandonati()
        return {
            "abbandonati": abbandonati,
            "totale": sum(x["dimensione"] for x in abbandonati),
            "registro": self.archivio.pulizie(30),
        }

    # --- cancellazione ---------------------------------------------------------------------
    async def _libero_percento(self) -> float:
        return (await asyncio.to_thread(spazio, self.config.cartella_download.parent))["libero_percento"]

    async def libera(self, motivo: str) -> dict:
        """Toglie i download abbandonati. Restituisce cosa è stato tolto."""
        tolti: list[dict] = []
        for a in await self.abbandonati():
            percorso = Path(a["percorso"])
            try:
                await asyncio.to_thread(_cancella, percorso)
            except OSError as exc:
                log.warning("Non riesco a cancellare %s: %s", percorso, exc)
                continue
            tolti.append(a)
            self.archivio.registra_pulizia(f"Download abbandonato: {a['nome']}", a["dimensione"], motivo)
        liberati = sum(t["dimensione"] for t in tolti)
        if tolti:
            await self.avvisami.notifica(
                "Pulizia del disco",
                f"Ho liberato {liberati / 1024**3:.1f} GB togliendo {len(tolti)} elementi "
                f"(il dettaglio è nella pagina Spazio di Cerca).",
                f"{self.config.indirizzo_pubblico}{self.config.root_path}/spazio",
            )
        return {"tolti": len(tolti), "liberati": liberati, "libero_percento": await self._libero_percento()}
