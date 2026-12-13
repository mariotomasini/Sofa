"""Backup e ripristino di mediabox.

Il backup contiene il file .env, le configurazioni dei servizi e il database
di Cerca. NON contiene film, serie e registrazioni (sono troppo grandi: per
quelli usa un disco esterno).

I servizi vanno fermati prima (lo fa il comando "mediabox backup").
"""

from __future__ import annotations

import datetime as dt
import os
import shutil
import tarfile
from pathlib import Path

from .impostazioni import Impostazioni, analizza_env
from .messaggi import ErroreMediabox, info, ok

RADICE_VOLUMI = Path("/volumi")
# Le impostazioni che dipendono dal PC (utente, rete, hardware): ripristinando un backup fatto su
# un altro PC restano quelle di questo, se no i programmi partirebbero con l'utente o la scheda
# grafica sbagliati.
CHIAVI_DEL_PC = (
    "PIATTAFORMA", "PUID", "PGID", "HOST_IP", "NOME_HOST", "TAILSCALE_IP", "TAILSCALE_HOST",
    "VAAPI", "RENDER_GID", "DVB", "MEMORIA_GB",
)
# Col ripristino a mano ("mediabox restore") restano di questo PC anche cartelle e porta: un
# backup da Windows (MEDIA_DIR=D:\Mediabox) non vale su Linux. Il trasloco le rileva da sé.
CHIAVI_DEL_PC_RIPRISTINO = (*CHIAVI_DEL_PC, "MEDIA_DIR", "HTTP_PORT", "FOTO_COPIA_DIR")
# Nel backup anche l'.env.example di quella versione: così, riprendendolo con una versione più
# nuova, si capisce quali versioni dei programmi (IMG_*) erano state cambiate a mano.
ESEMPIO_NEL_BACKUP = "env.example"
# I backup che restano nella cartella backup/: con quello di ogni notte, senza un limite
# riempirebbero il disco di sistema
TENUTI = 7
# La cache di Jellyfin (immagini ridimensionate, transcodifiche) non serve.
ESCLUSI = ("jellyfin_config/cache", "jellyfin_config/log", "jellyfin_config/transcodes",
           # Home Assistant: registri e voci già pronunciate si rifanno da soli
           "homeassistant_config/home-assistant.log", "homeassistant_config/tts",
           # AdGuard: l'elenco delle singole richieste (può pesare centinaia di MB); le statistiche restano
           "adguard_lavoro/data/querylog.json")


def _filtro(info_tar: tarfile.TarInfo) -> tarfile.TarInfo | None:
    nome = info_tar.name.removeprefix("./")
    if any(nome.startswith(f"volumi/{e}") for e in ESCLUSI):
        return None
    # Il file -wal di SQLite contiene le ultime modifiche non ancora trascritte nel database
    # (es. un indexer appena aggiunto in Prowlarr): va copiato, se no si perdono. Il -shm invece
    # è solo un indice in memoria e SQLite lo rifà da sé.
    if nome.endswith((".pid", "-shm")) and "cerca" not in nome:
        return None
    return info_tar


def nomi_pericolosi(nomi: list[str]) -> list[str]:
    """I nomi che uscirebbero dalla cartella di destinazione: assoluti, con "..", o un volume
    vuoto. Con "volumi/../x" il ripristino svuotava la cartella sopra /volumi."""
    strani = []
    for nome in nomi:
        parti = nome.replace("\\", "/").split("/")
        if nome.startswith(("/", "\\")) or ".." in parti or (len(nome) > 1 and nome[1] == ":"):
            strani.append(nome)
        elif parti[0] == "volumi" and len(parti) > 1 and parti[1] in ("", "."):
            strani.append(nome)
    return strani


def backup(imp: Impostazioni, cartella_mediabox: Path) -> Path:
    cartella = cartella_mediabox / "backup"
    cartella.mkdir(exist_ok=True)
    nome = f"mediabox-backup-{dt.datetime.now():%Y-%m-%d_%H%M}.tar.gz"
    destinazione = cartella / nome
    info("Creo il backup (può richiedere qualche minuto)…")
    with tarfile.open(destinazione, "w:gz") as tar:
        tar.add(cartella_mediabox / ".env", arcname=".env")
        if (cartella_mediabox / ".env.example").exists():
            tar.add(cartella_mediabox / ".env.example", arcname=ESEMPIO_NEL_BACKUP)
        for volume in sorted(RADICE_VOLUMI.iterdir()):
            if volume.name == "caddy_data":
                continue
            tar.add(volume, arcname=f"volumi/{volume.name}", filter=_filtro)
    # Il backup contiene la password: lo legge solo il proprietario
    os.chmod(destinazione, 0o600)
    try:
        os.chown(destinazione, int(imp.get("PUID", "1000")), int(imp.get("PGID", "1000")))
    except OSError:
        pass
    for vecchio in sorted(cartella.glob("mediabox-backup-*.tar.gz"), reverse=True)[TENUTI:]:
        vecchio.unlink(missing_ok=True)
    dimensione = destinazione.stat().st_size / 1024 / 1024
    ok(f"Backup creato: backup/{nome} ({dimensione:.0f} MB)")
    from .trasloco import copia_sul_disco

    # una copia anche sul disco di film e musica: se cambi PC, l'installer la ritrova da solo
    if copia_sul_disco(imp, cartella_mediabox, file=destinazione) is None:
        info("Copialo su una chiavetta o su un altro computer per tenerlo al sicuro.")
    return destinazione


def apri_backup(percorso: Path) -> tuple[tarfile.TarFile, list[str]]:
    """Apre e controlla un backup senza toccare niente: intero, di mediabox, senza percorsi strani."""
    if not percorso.exists():
        raise ErroreMediabox(
            f"Non trovo il file di backup {percorso}.",
            "Copia il file nella cartella \"backup\" di mediabox e indica il suo nome, "
            "es. mediabox restore backup/mediabox-backup-2025-01-31_2100.tar.gz",
        )
    try:
        tar = tarfile.open(percorso, "r:gz")
        # getnames() legge tutto l'archivio: un file troncato o rovinato si scopre qui,
        # prima di aver cancellato qualcosa
        nomi = tar.getnames()
    except (tarfile.TarError, OSError, EOFError) as exc:
        raise ErroreMediabox(
            "Il file di backup è rovinato o incompleto: non ho toccato niente.",
            "Ricopialo dalla chiavetta o usa un altro backup.",
        ) from exc
    if ".env" not in nomi:
        tar.close()
        raise ErroreMediabox(
            "Questo file non sembra un backup di mediabox.",
            "Usa un file creato con \"mediabox backup\".",
        )
    if strani := nomi_pericolosi(nomi):
        tar.close()
        raise ErroreMediabox(
            f"Il backup contiene percorsi non validi ({strani[0]}): non ho toccato niente.",
            "Usa un file creato con \"mediabox backup\".",
        )
    return tar, nomi


def leggi_testo(tar: tarfile.TarFile, nome: str) -> str | None:
    try:
        f = tar.extractfile(nome)
    except KeyError:
        return None
    return f.read().decode("utf-8-sig") if f else None


def _riassegna_proprietari(radice: Path, vecchi: tuple[int, int], nuovi: tuple[int, int]) -> None:
    """Backup fatto su un altro PC, dove l'utente aveva un altro numero (es. 1000 → 1001): i file
    di quell'utente passano a quello di questo PC, se no Jellyfin e Cerca non li possono scrivere."""
    if vecchi == nuovi:
        return
    for cartella, sottocartelle, file in os.walk(radice):
        for nome in [*sottocartelle, *file]:
            percorso = os.path.join(cartella, nome)
            try:
                st = os.lstat(percorso)
                uid = nuovi[0] if st.st_uid == vecchi[0] else -1
                gid = nuovi[1] if st.st_gid == vecchi[1] else -1
                if uid != -1 or gid != -1:
                    os.lchown(percorso, uid, gid)
            except OSError:
                pass  # su Windows (o senza permessi) i proprietari non contano


def ripristina(imp: Impostazioni, cartella_mediabox: Path, file: str, con_env: bool = True,
               solo_env: bool = False) -> None:
    """Rimette impostazioni e configurazioni dei programmi. Con con_env=False solo i programmi
    (il .env l'ha già ripreso l'installer, con "trasloco riprendi"). Con solo_env=True solo il
    .env: "mediabox restore" poi rigenera docker-compose.yml, così esistono i volumi di tutti i
    programmi del backup, anche quelli che su questo PC non erano accesi, e li rimette."""
    percorso = Path(file)
    if not percorso.is_absolute():
        # il comando mediabox passa il percorso relativo alla cartella di mediabox
        percorso = cartella_mediabox / file
    tar, nomi = apri_backup(percorso)
    with tar:
        vecchi = analizza_env(leggi_testo(tar, ".env") or "")
        volumi = {n.split("/")[1] for n in nomi if n.startswith("volumi/") and n.count("/") >= 1}
        volumi.discard("")
        if solo_env:
            volumi = set()
        for volume in volumi:
            destinazione = RADICE_VOLUMI / volume
            if not destinazione.exists():
                info(f"Salto {volume}: il servizio non è attivo in questa installazione")
                continue
            for elemento in destinazione.iterdir():
                if elemento.is_dir() and not elemento.is_symlink():
                    shutil.rmtree(elemento)
                else:
                    elemento.unlink()
        membri = []
        for m in tar.getmembers():
            if m.name == ".env" and con_env:
                membri.append(m)
            elif m.name.startswith("volumi/") and m.name.split("/")[1] in volumi \
                    and (RADICE_VOLUMI / m.name.split("/")[1]).exists():
                membri.append(m)
        # le impostazioni del PC di adesso (utente, rete, scheda grafica), prima di sovrascrivere il .env
        attuali = analizza_env((cartella_mediabox / ".env").read_text(encoding="utf-8-sig")) \
            if (cartella_mediabox / ".env").exists() else {}
        del_pc = {k: attuali[k] for k in CHIAVI_DEL_PC_RIPRISTINO if attuali.get(k) and attuali[k] != vecchi.get(k)}
        # .env torna nella cartella di mediabox, i volumi in /volumi
        for m in membri:
            if m.name == ".env":
                tar.extract(m, cartella_mediabox, filter="data")
            else:
                m.name = m.name.removeprefix("volumi/")
                tar.extract(m, RADICE_VOLUMI, filter="fully_trusted")
    if con_env and del_pc:
        from .menu import aggiorna_env

        aggiorna_env(cartella_mediabox / ".env", del_pc)
        os.chmod(cartella_mediabox / ".env", 0o600)
        info("Utente, rete, scheda grafica e cartella dei media restano quelli di questo PC")
    nuovi = attuali if con_env else imp.valori
    try:
        da = (int(vecchi.get("PUID") or 1000), int(vecchi.get("PGID") or 1000))
        a = (int(nuovi.get("PUID") or imp.get("PUID", "1000")), int(nuovi.get("PGID") or imp.get("PGID", "1000")))
    except ValueError:
        da = a = (0, 0)
    for volume in volumi:
        if (RADICE_VOLUMI / volume).exists():
            _riassegna_proprietari(RADICE_VOLUMI / volume, da, a)
    ok("Ripristino completato")
