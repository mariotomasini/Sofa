"""Generazione dei file di mediabox (compose, Caddyfile, Homepage).

I file generati vanno in <cartella mediabox>/generato e si possono rifare in
qualsiasi momento: i dati veri stanno nei volumi Docker e in MEDIA_DIR.
"""

from __future__ import annotations

import hashlib
import re
import secrets
from pathlib import Path

import bcrypt
from jinja2 import Environment, PackageLoader, StrictUndefined

from .impostazioni import Impostazioni
from .messaggi import ErroreMediabox, ok

FILE_DA_GENERARE = {
    "docker-compose.yml.j2": "docker-compose.yml",
    "Caddyfile.j2": "Caddyfile",
    "pannello.html.j2": "pannello/index.html",
    "homepage/services.yaml.j2": "homepage/services.yaml",
    "homepage/settings.yaml.j2": "homepage/settings.yaml",
    "homepage/widgets.yaml.j2": "homepage/widgets.yaml",
    "homepage/bookmarks.yaml.j2": "homepage/bookmarks.yaml",
    "homepage/custom.css.j2": "homepage/custom.css",
}


def _ambiente_jinja() -> Environment:
    return Environment(
        loader=PackageLoader("configuratore", "templates"),
        undefined=StrictUndefined,
        keep_trailing_newline=True,
    )


def _hash_password(password: str, caddyfile_esistente: Path) -> str:
    """Hash bcrypt per Caddy. Riusa quello vecchio se la password non è cambiata,
    così il Caddyfile non cambia a ogni esecuzione."""
    if caddyfile_esistente.exists():
        trovato = re.search(r"\$2[aby]\$\d\d\$[./A-Za-z0-9]{53}", caddyfile_esistente.read_text())
        if trovato and bcrypt.checkpw(password.encode(), trovato.group(0).encode()):
            return trovato.group(0)
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt(rounds=12)).decode()


def gateway(subnet: str) -> str:
    """Primo indirizzo della rete interna: da lì i container raggiungono il PC."""
    import ipaddress

    return str(next(ipaddress.ip_network(subnet, strict=False).hosts()))


def normalizza_percorso(percorso: str) -> str:
    """Percorso adatto a Docker: barre "/" anche su Windows, niente barra finale."""
    percorso = percorso.strip().replace("\\", "/")
    return percorso.rstrip("/") if len(percorso) > 1 else percorso


SEGRETI_TGARR = ("TGARR_API_KEY", "TGARR_DB_PASSWORD", "TGARR_MEILI_KEY")
SEGRETI_IMMICH = ("IMMICH_DB_PASSWORD",)
CARTELLA_RICHIESTE = "richieste"


def password_leggibile(lunghezza: int = 10) -> str:
    """Facile da scrivere sul telefono: minuscole e numeri, senza 0/o, 1/l."""
    lettere = "abcdefghijkmnpqrstuvwxyz23456789"
    return "".join(secrets.choice(lettere) for _ in range(lunghezza))


def assicura_password_sonos(imp: Impostazioni, file_env: Path) -> None:
    """La password della cartella per Sonos si crea la prima volta e resta nel file .env."""
    if imp.get("SONOS_PASSWORD"):
        return
    nuova = {"SONOS_PASSWORD": password_leggibile()}
    from .menu import aggiorna_env

    if file_env.exists():
        aggiorna_env(file_env, nuova)
    imp.valori.update(nuova)


def assicura_account_soulseek(imp: Impostazioni, file_env: Path) -> None:
    """L'account Soulseek si inventa la prima volta (il server lo crea al primo accesso) e resta
    nel file .env: cambiarlo vorrebbe dire ricominciare da un account nuovo."""
    mancanti = {}
    if not imp.get("SOULSEEK_UTENTE"):
        mancanti["SOULSEEK_UTENTE"] = f"mediabox-{secrets.token_hex(4)}"
    if not imp.get("SOULSEEK_PASSWORD"):
        mancanti["SOULSEEK_PASSWORD"] = secrets.token_hex(12)
    if not mancanti:
        return
    from .menu import aggiorna_env

    if file_env.exists():
        aggiorna_env(file_env, mancanti)
    imp.valori.update(mancanti)


def assicura_segreti_tgarr(imp: Impostazioni, file_env: Path, chiavi: tuple[str, ...] = SEGRETI_TGARR) -> None:
    """Le chiavi interne (tgarr, database di Immich) si creano da sole la prima volta e
    restano nel file .env: cambiarle dopo renderebbe illeggibili i database."""
    mancanti = {k: secrets.token_hex(24) for k in chiavi if not imp.get(k)}
    if not mancanti:
        return
    from .menu import aggiorna_env

    if file_env.exists():
        aggiorna_env(file_env, mancanti)
    imp.valori.update(mancanti)


def assicura_chiave_speedtest(imp: Impostazioni, file_env: Path) -> None:
    """Speedtest Tracker cifra i suoi dati con APP_KEY (formato di Laravel): si crea la prima
    volta e resta nel file .env, come le password dei database."""
    if imp.get("SPEEDTEST_APP_KEY"):
        return
    import base64

    nuova = {"SPEEDTEST_APP_KEY": "base64:" + base64.b64encode(secrets.token_bytes(32)).decode()}
    from .menu import aggiorna_env

    if file_env.exists():
        aggiorna_env(file_env, nuova)
    imp.valori.update(nuova)


def seriale_evcc(imp: Impostazioni) -> str:
    """L'adattatore USB-RS485 per evcc: quello scritto in EVCC_SERIALE, se no quello trovato dallo
    script sul PC (SERIALE_RILEVATA). "no" = nessuno. Solo percorsi di /dev."""
    scritto = imp.get("EVCC_SERIALE").strip()
    if scritto.lower() == "no":
        return ""
    percorso = scritto or imp.get("SERIALE_RILEVATA").strip()
    return percorso if re.fullmatch(r"/dev/[A-Za-z0-9_./:+-]+", percorso) and ".." not in percorso else ""


def contesto(imp: Impostazioni, cartella_generato: Path) -> dict:
    if imp.tgarr:
        assicura_segreti_tgarr(imp, cartella_generato.parent / ".env")
    if imp.immich:
        assicura_segreti_tgarr(imp, cartella_generato.parent / ".env", SEGRETI_IMMICH)
    if imp.soulseek:
        assicura_account_soulseek(imp, cartella_generato.parent / ".env")
    if imp.sonos:
        assicura_password_sonos(imp, cartella_generato.parent / ".env")
    if imp.speedtest:
        assicura_chiave_speedtest(imp, cartella_generato.parent / ".env")
    from .servizi import casa

    # un modulo spento, se si riaccende, manda di nuovo la notifica con l'indirizzo
    casa.dimentica_spenti(imp.valori, cartella_generato.parent)
    valori = dict(imp.valori)
    # la chiave TMDB è facoltativa: senza, Cerca usa fonti gratuite
    for chiave in ("ADMIN_PASSWORD", "RADARR_API_KEY", "PROWLARR_API_KEY"):
        imp.obbligatorio(chiave)
    if imp.sonarr:
        imp.obbligatorio("SONARR_API_KEY")
    if imp.lidarr:
        imp.obbligatorio("LIDARR_API_KEY")
    if imp.vaapi and not imp.get("RENDER_GID"):
        raise ErroreMediabox(
            "La transcodifica hardware è attiva ma manca RENDER_GID nel file .env.",
            "Esegui di nuovo l'installer, che lo rileva da solo.",
        )
    if '"' in imp.password or "\\" in imp.password:
        raise ErroreMediabox(
            "La password di amministrazione contiene virgolette doppie o la barra \\.",
            "Scegli una password senza questi due caratteri e rilancia l'installer.",
        )
    if imp.vpn:
        controlla_vpn(imp)
    valori["MEDIA_DIR"] = normalizza_percorso(imp.obbligatorio("MEDIA_DIR"))
    valori.update(
        vaapi=imp.vaapi,
        dvb=imp.dvb,
        sonarr=imp.sonarr,
        anime=imp.anime,
        lidarr=imp.lidarr,
        navidrome=imp.navidrome,
        soulseek=imp.soulseek,
        sonos=imp.sonos,
        immich=imp.immich,
        foto_porta=imp.get("FOTO_PORT", "2283") or "2283",
        foto_copia=normalizza_percorso(imp.foto_copia) if imp.foto_copia else "",
        bazarr=imp.bazarr,
        flaresolverr=imp.flaresolverr,
        unpackerr=imp.unpackerr,
        vpn=imp.vpn,
        vpn_tipo=imp.vpn_tipo,
        beszel=imp.beszel,
        tgarr=imp.tgarr,
        tailscale=imp.tailscale_docker,
        # Casa
        adguard=imp.adguard,
        adguard_porta=imp.porta("ADGUARD_PORT", "3053"),
        ai=imp.ai,
        n8n=imp.n8n,
        n8n_porta=imp.porta("N8N_PORT", "5678"),
        homeassistant=imp.homeassistant,
        ha_token=imp.get("HA_TOKEN").strip(),
        evcc=imp.evcc,
        evcc_porta=imp.porta("EVCC_PORT", "7070"),
        evcc_seriale=seriale_evcc(imp) if imp.evcc else "",
        speedtest=imp.speedtest,
        speedtest_porta=imp.porta("SPEEDTEST_PORT", "8099"),
        speedtest_token=imp.get("SPEEDTEST_TOKEN").strip(),
        speedtest_soglia=f"{casa.soglia_speedtest(imp.valori):g}",
        airplay=imp.airplay,
        airplay_porta=imp.porta("AIRPLAY_PORT", "8098"),
        airplay_audio_porta=imp.porta("AIRPLAY_AUDIO_PORT", "8095"),
        airplay_tunnel=imp.get("AIRPLAY_TUNNEL_TOKEN").strip(),
        casa=imp.adguard or imp.n8n or imp.homeassistant or imp.evcc or imp.speedtest or imp.airplay,
        tailscale_socket=not imp.windows,
        gateway=gateway(imp.get("SUBNET", "172.28.64.0/24")),
        tv=imp.dvb or bool(imp.hdhomerun),
        hash_password=_hash_password(imp.password, cartella_generato / "Caddyfile"),
        # ":8080" se il sito non è sulla porta 80: serve ai link che dal Pannello tornano a Cerca
        porta_principale=porta_nell_indirizzo(imp.get("HTTP_PORT", "80")),
    )
    moduli = ("sonarr", "lidarr", "navidrome", "soulseek", "sonos", "immich", "bazarr", "flaresolverr", "unpackerr",
              "vpn", "beszel", "tgarr", "adguard", "homeassistant", "evcc", "speedtest", "airplay", "tv")
    valori["moduli_assistente"] = ", ".join(nome for nome in moduli if valori[nome])
    valori["chiave_libreria"] = hashlib.sha256(("libreria:" + valori["hash_password"]).encode()).hexdigest()
    valori["chiave_voce"] = hashlib.sha256(("voce:" + valori["hash_password"]).encode()).hexdigest()
    valori["chiave_assistente"] = hashlib.sha256(("sofa:" + valori["hash_password"]).encode()).hexdigest()
    return valori


def controlla_vpn(imp: Impostazioni) -> None:
    """Con WITH_VPN=si servono il fornitore e le credenziali: senza, qBittorrent resterebbe senza rete."""
    if not imp.get("VPN_FORNITORE"):
        raise ErroreMediabox(
            "La VPN per i torrent è accesa (WITH_VPN=si) ma manca VPN_FORNITORE nel file .env.",
            "Scrivi il nome del tuo fornitore (es. mullvad, protonvpn, airvpn, nordvpn, surfshark) "
            "oppure metti WITH_VPN=no.",
        )
    if imp.vpn_tipo == "wireguard":
        mancanti = [k for k in ("VPN_WIREGUARD_CHIAVE", "VPN_WIREGUARD_INDIRIZZI") if not imp.get(k)]
        dove = "nel file di configurazione WireGuard del tuo fornitore (PrivateKey e Address)"
    else:
        mancanti = [k for k in ("VPN_UTENTE", "VPN_PASSWORD") if not imp.get(k)]
        dove = "nella pagina del tuo account del fornitore (credenziali OpenVPN)"
    if mancanti:
        raise ErroreMediabox(
            "Per la VPN dei torrent manca " + " e ".join(mancanti) + " nel file .env.",
            f"Li trovi {dove}. Oppure metti WITH_VPN=no.",
        )


def porta_nell_indirizzo(porta: str) -> str:
    """La porta da scrivere negli indirizzi: niente per la 80, ":8080" per le altre."""
    porta = str(porta or "80").strip()
    return "" if porta == "80" else f":{porta}"


def genera(imp: Impostazioni, cartella_mediabox: Path) -> list[str]:
    """Scrive i file generati. Restituisce l'elenco dei file cambiati."""
    cartella = cartella_mediabox / "generato"
    # "Riavvia" nella pagina Controllo servizi: Cerca lascia qui le richieste, il PC le esegue.
    # La crea genera (che gira con il tuo utente): creata da Docker sarebbe di root, e Cerca non ci scrive
    (cartella_mediabox / CARTELLA_RICHIESTE).mkdir(exist_ok=True)
    ctx = contesto(imp, cartella)
    env = _ambiente_jinja()
    cambiati = []
    for modello, destinazione in FILE_DA_GENERARE.items():
        valori = ctx
        if destinazione == "docker-compose.yml":
            # Docker Compose interpreta "$": va raddoppiato (es. password con "$")
            valori = {k: v.replace("$", "$$") if isinstance(v, str) else v for k, v in ctx.items()}
        testo = env.get_template(modello).render(**valori)
        percorso = cartella / destinazione
        percorso.parent.mkdir(parents=True, exist_ok=True)
        if not percorso.exists() or percorso.read_text(encoding="utf-8") != testo:
            percorso.write_text(testo, encoding="utf-8", newline="\n")
            cambiati.append(destinazione)
    if "Caddyfile" in cambiati:
        from .prepara import segna_da_riavviare

        segna_da_riavviare(cartella_mediabox, "caddy")
    if cambiati:
        ok("File generati: " + ", ".join(cambiati))
    else:
        ok("File generati già aggiornati")
    return cambiati
