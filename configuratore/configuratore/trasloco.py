"""Trasloco su un altro PC: la configurazione viaggia con il disco di film e musica.

Sul PC di adesso ogni backup ("mediabox backup", quello prima di ogni aggiornamento e quello di
ogni notte) lascia una copia nella cartella dei media, in configurazione-mediabox/. Sul PC nuovo
l'installer trova quella cartella sul disco collegato e riprende tutto da lì: password, scelte,
chiavi, utenti di Jellyfin, cronologia, indexer di Prowlarr… Solo quello che dipende dal PC
(utente, indirizzo, scheda grafica, tuner, memoria) si rileva di nuovo.

    python -m configuratore trasloco copia                     # l'ultimo backup sul disco dei media
    python -m configuratore trasloco riprendi <backup> <MEDIA_DIR>   # sul PC nuovo: scrive il .env
"""

from __future__ import annotations

import datetime as dt
import json
import os
import shutil
from pathlib import Path

from .backup import CHIAVI_DEL_PC, ESEMPIO_NEL_BACKUP, apri_backup, leggi_testo
from .impostazioni import Impostazioni, analizza_env, leggi_env, scrivi_atomico
from .messaggi import ErroreMediabox, avviso, info, ok

CARTELLA = "configurazione-mediabox"  # dentro la cartella dei media (MEDIA_DIR)
INFO = "trasloco.json"
LEGGIMI = "LEGGIMI.txt"
QUANTI = 3  # le copie che restano sul disco: le più vecchie si tolgono
SEGNO_DISCO = ".mediabox-disco"  # come in prepara.py: c'è solo nella cartella dei media vera
RADICE_DATI = Path("/data")  # la cartella dei media, dentro il configuratore

# Sul PC nuovo si rilevano di nuovo; in più: l'indirizzo Tailscale (il PC nuovo ne avrà un altro)
# e la cartella dei media (è dove l'installer ha trovato il disco).
DA_RILEVARE = (*CHIAVI_DEL_PC, "MEDIA_DIR")

TESTO_LEGGIMI = """\
Configurazione di mediabox
==========================

Qui mediabox tiene una copia delle sue impostazioni (password, scelte, utenti di Jellyfin,
indexer, cronologia di Cerca…). Si aggiorna da sola ogni notte e prima di ogni aggiornamento.

Per spostare mediabox su un altro PC:

  1. sul PC di adesso scrivi:  mediabox trasloco
     (fa una copia fresca qui e spegne mediabox; poi spegni il PC e stacca il disco)
  2. collega questo disco al PC nuovo
  3. installa mediabox sul PC nuovo come la prima volta (./install.sh o installa.cmd):
     l'installer trova questa cartella e riprende tutto da solo, senza la procedura guidata.

Non cancellare questa cartella. I file .tar.gz contengono anche la password di mediabox:
non condividerli.
"""


def cartella_trasloco(radice: Path) -> Path:
    return radice / CARTELLA


def copie(cartella: Path) -> list[Path]:
    """I backup sul disco, dal più nuovo."""
    return sorted(cartella.glob("mediabox-backup-*.tar.gz"), reverse=True)


def copia_sul_disco(imp: Impostazioni, cartella_mediabox: Path, radice: Path | None = None,
                    file: Path | None = None) -> Path | None:
    """Mette l'ultimo backup (o `file`) nella cartella dei media. None se il disco non c'è."""
    radice = radice or RADICE_DATI
    if not (radice / SEGNO_DISCO).exists():
        # disco scollegato (o cartella mai preparata): mai una copia sul disco di sistema al suo posto
        avviso("Il disco di film e musica non è collegato: la copia per il trasloco non è aggiornata.")
        return None
    if file is None:
        presenti = sorted((cartella_mediabox / "backup").glob("mediabox-backup-*.tar.gz"))
        if not presenti:
            return None
        file = presenti[-1]
    destinazione = cartella_trasloco(radice)
    try:
        destinazione.mkdir(exist_ok=True)
        finale = destinazione / file.name
        # prima una copia accanto, poi la si mette al suo posto: un disco staccato a metà
        # non lascia mai un backup troncato con il nome giusto
        temporaneo = destinazione / f".{file.name}.parziale"
        shutil.copyfile(file, temporaneo)
        os.replace(temporaneo, finale)
        try:
            os.chmod(finale, 0o600)
            os.chown(finale, int(imp.get("PUID", "1000")), int(imp.get("PGID", "1000")))
        except (OSError, ValueError):
            pass  # su Windows (NTFS) e sui dischi FAT/exFAT i permessi non esistono
        for vecchia in copie(destinazione)[QUANTI:]:
            vecchia.unlink(missing_ok=True)
        dati = {
            "file": finale.name,
            "data": dt.datetime.now().isoformat(timespec="seconds"),
            "versione": _versione(cartella_mediabox),
            "piattaforma": imp.get("PIATTAFORMA", "linux"),
            "indirizzo": imp.get("HOST_IP", ""),
            "cartella_media": imp.get("MEDIA_DIR", ""),
        }
        scrivi_atomico(destinazione / INFO, json.dumps(dati, indent=2, ensure_ascii=False) + "\n", 0o644)
        if not (destinazione / LEGGIMI).exists():
            (destinazione / LEGGIMI).write_text(TESTO_LEGGIMI, encoding="utf-8")
    except OSError as exc:
        avviso(f"Non riesco a copiare il backup sul disco dei media ({exc.strerror or exc}).")
        return None
    ok(f"Copia per il trasloco sul disco dei media: {CARTELLA}/{finale.name}")
    return finale


def _versione(cartella_mediabox: Path) -> str:
    try:
        return (cartella_mediabox / "VERSION").read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def unisci_env(vecchi: dict[str, str], vecchio_esempio: dict[str, str] | None,
               nuovo_esempio: dict[str, str]) -> dict[str, str]:
    """Le impostazioni da riprendere: tutte quelle del PC di prima, tranne quelle del PC.

    Le versioni dei programmi (IMG_*) seguono quelle della versione installata adesso, salvo quelle
    cambiate a mano (diverse dall'.env.example di allora). Senza l'esempio di allora (backup fatti
    prima di questa versione) si prendono tutte quelle nuove: è come un aggiornamento.
    """
    scelte = {}
    for chiave, valore in vecchi.items():
        if chiave in DA_RILEVARE or chiave == "TAILSCALE_IP":
            continue
        if chiave.startswith("IMG_"):
            if vecchio_esempio is None or valore == vecchio_esempio.get(chiave) \
                    or valore == nuovo_esempio.get(chiave):
                continue
        scelte[chiave] = valore
    return scelte


def riprendi(cartella_mediabox: Path, file: str, cartella_media: str) -> int:
    """Sul PC nuovo: scrive il .env di mediabox da un backup trovato sul disco dei media.

    Il file .env diventa quello nuovo (.env.example di questa versione) con dentro tutte le scelte
    di prima. I volumi dei programmi si rimettono dopo, con "ripristina --senza-env", quando il
    docker-compose con i servizi giusti c'è già.
    """
    from .menu import aggiorna_env

    tar, _ = apri_backup(Path(file))
    with tar:
        testo = leggi_testo(tar, ".env") or ""
        esempio_allora = leggi_testo(tar, ESEMPIO_NEL_BACKUP)
    vecchi = analizza_env(testo)
    if not vecchi.get("ADMIN_PASSWORD"):
        raise ErroreMediabox(
            "Il backup sul disco non contiene una configurazione completa (manca la password).",
            "Installa normalmente con: ./install.sh --nuova",
        )
    esempio = cartella_mediabox / ".env.example"
    nuovo_esempio = leggi_env(esempio)
    scelte = unisci_env(vecchi, analizza_env(esempio_allora) if esempio_allora is not None else None,
                        nuovo_esempio)
    scelte["MEDIA_DIR"] = cartella_media
    env = cartella_mediabox / ".env"
    # se l'installer aveva già scritto qualcosa (chiavi, PUID…) si tiene: le scelte di prima vincono
    base = env.read_text(encoding="utf-8") if env.exists() else esempio.read_text(encoding="utf-8")
    scrivi_atomico(env, base if base.endswith("\n") else base + "\n", 0o600)
    aggiorna_env(env, scelte)
    os.chmod(env, 0o600)
    ok("Impostazioni riprese: password, scelte, chiavi e avvisi come sul PC di prima")
    info(f"Film, musica e download restano dove sono: {cartella_media}")
    return 0


def main(cartella_mediabox: Path, azione: str, argomenti: list[str]) -> int:
    try:
        if azione == "copia":
            imp = Impostazioni.carica(cartella_mediabox)
            return 0 if copia_sul_disco(imp, cartella_mediabox) else 1
        if azione == "riprendi":
            if len(argomenti) != 2:
                raise ErroreMediabox("Uso: trasloco riprendi <file di backup> <cartella dei media>")
            return riprendi(cartella_mediabox, argomenti[0], argomenti[1])
    except ErroreMediabox as exc:
        exc.mostra()
        return 1
    raise SystemExit(f"azione sconosciuta: {azione}")
