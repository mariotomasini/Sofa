"""I moduli "Casa": AdGuard Home, Home Assistant, evcc, n8n, Speedtest Tracker
e le casse Alexa in AirPlay.

Qui c'è quello che serve a tutti: gli indirizzi, i "primi passi" (gli stessi nella pagina
delle impostazioni, nella notifica sul telefono e nel riepilogo) e la notifica ntfy che
arriva quando un modulo si accende.

Funziona sia con le Impostazioni del configuratore sia con il dizionario dei valori del
file .env (la pagina web): per questo le funzioni prendono un dict.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

import httpx

ANNUNCIATI = "generato/moduli-annunciati.json"


@dataclass(frozen=True)
class Modulo:
    codice: str
    chiave: str          # WITH_…
    nome: str
    porta_chiave: str    # "" = porta fissa
    porta: str
    percorso: str        # /adguard… sull'indirizzo principale: rimanda alla porta
    solo_linux: bool = False


MODULI: dict[str, Modulo] = {
    "adguard": Modulo("adguard", "WITH_ADGUARD", "AdGuard Home", "ADGUARD_PORT", "3053", "/adguard", True),
    "homeassistant": Modulo("homeassistant", "WITH_HOMEASSISTANT", "Home Assistant", "", "8123", "/casa", True),
    "evcc": Modulo("evcc", "WITH_EVCC", "evcc", "EVCC_PORT", "7070", "/evcc"),
    "n8n": Modulo("n8n", "WITH_N8N", "n8n", "N8N_PORT", "5678", "/n8n"),
    "speedtest": Modulo("speedtest", "WITH_SPEEDTEST", "Speedtest Tracker", "SPEEDTEST_PORT", "8099", "/speedtest"),
    "airplay": Modulo("airplay", "WITH_AIRPLAY", "Casse Alexa in AirPlay", "AIRPLAY_PORT", "8098", "/airplay", True),
}


def _si(valore: str) -> bool:
    return (valore or "").strip().lower() in {"si", "sì", "yes", "true", "1", "on"}


def windows(v: dict[str, str]) -> bool:
    return (v.get("PIATTAFORMA") or "linux").lower() == "windows"


def attivo(v: dict[str, str], codice: str) -> bool:
    m = MODULI[codice]
    return _si(v.get(m.chiave, "no")) and not (m.solo_linux and windows(v))


def porta(v: dict[str, str], codice: str) -> str:
    m = MODULI[codice]
    valore = (v.get(m.porta_chiave) or "").strip() if m.porta_chiave else ""
    return valore if valore.isdigit() and 0 < int(valore) < 65536 else m.porta


def indirizzo(v: dict[str, str], codice: str) -> str:
    """Per il browser: il nome di mediabox."""
    return f"http://{v.get('NOME_HOST') or 'mediabox.local'}:{porta(v, codice)}"


def indirizzo_ip(v: dict[str, str], codice: str) -> str:
    """Con l'indirizzo numerico, che il telefono trova sempre (anche senza mediabox.local)."""
    host = v.get("HOST_IP") or v.get("NOME_HOST") or "mediabox.local"
    return f"http://{host}:{porta(v, codice)}"


def gateway(v: dict[str, str]) -> str:
    """Da dentro i contenitori il PC (e Home Assistant, che usa la rete del PC) è qui."""
    import ipaddress

    try:
        return str(next(ipaddress.ip_network(v.get("SUBNET") or "172.28.64.0/24", strict=False).hosts()))
    except ValueError:
        return "172.28.64.1"


def soglia_speedtest(v: dict[str, str]) -> float:
    try:
        return max(0.0, float((v.get("SPEEDTEST_SOGLIA_MBPS") or "0").replace(",", ".")))
    except ValueError:
        return 0.0


def primi_passi(v: dict[str, str], codice: str) -> list[str]:
    """I passi da fare dal telefono, in ordine, in parole semplici."""
    utente = v.get("ADMIN_USER") or "admin"
    ts = v.get("TAILSCALE_IP") or "l'indirizzo 100.x di mediabox (lo vedi qui sotto, in Fuori casa)"
    casa = v.get("HOST_IP") or "l'indirizzo del PC nella rete di casa"
    if codice == "adguard":
        return [
            f"Apri {indirizzo(v, codice)} ed entra con utente {utente} e la password di mediabox: "
            "liste di blocco e DNS cifrati (Cloudflare e Quad9) sono già pronti.",
            "Fuori casa, con Tailscale: dal telefono apri login.tailscale.com → DNS → Nameservers → "
            f"Global nameservers → Add nameserver → Custom, scrivi {ts} e attiva \"Override local DNS\". "
            "Da lì tutti i dispositivi con Tailscale acceso usano AdGuard (e mediabox.local funziona).",
            f"In casa, per tutta la rete (facoltativo): nelle impostazioni del router metti come DNS "
            f"{casa} e lascia vuoto il secondo DNS (se no la pubblicità passa da lì). Prima, sempre nel "
            "router, dai al PC un indirizzo fisso (\"prenotazione DHCP\").",
            "Se AdGuard si ferma, mediabox risponde lo stesso con un DNS normale (senza filtro) e ti avvisa: "
            "Internet e mediabox.local continuano a funzionare.",
        ]
    if codice == "homeassistant":
        return [
            f"Apri {indirizzo_ip(v, codice)} e crea il tuo account (il primo è l'amministratore), "
            "poi nome della casa, posizione e fuso orario.",
            "Impostazioni → Dispositivi e servizi → Aggiungi integrazione: sono già installate HACS, "
            "Midea AC LAN (condizionatori NetHome Plus), Meross LAN e Solarman (inverter ZCS Azzurro: "
            "scegli sofar_hybrid.yaml se è monofase, sofar_g3hyd.yaml se è trifase).",
            "Le integrazioni ufficiali le aggiungi dallo stesso pulsante: Blink, Teslemetry, Tesla Fleet, "
            "HomeKit Bridge. HACS chiede di collegare il tuo account GitHub con un codice.",
            "HomeKit Bridge: l'abbinamento con l'app Casa va fatto con il telefono sulla Wi-Fi di casa "
            "(non da fuori con Tailscale). Il codice da inquadrare compare nelle notifiche di Home Assistant.",
            "Per i numeri nel Pannello: il tuo profilo (in basso a sinistra) → Sicurezza → Token di accesso "
            "a lungo termine → Crea token; copialo e incollalo qui in \"Token di Home Assistant\".",
        ]
    if codice == "evcc":
        gw = gateway(v)
        return [
            f"Apri {indirizzo(v, codice)}: la prima volta chiede di scegliere la password di amministrazione.",
            "Menu → Configurazione: aggiungi l'impianto (\"ZCS Azzurro Hybrid Inverter\" o \"Sofar Solar\": "
            "Modbus TCP con l'indirizzo dell'adattatore, oppure RS485 con /dev/ttyUSB0 se colleghi un "
            "adattatore USB-RS485 al PC), poi il veicolo Tesla e la tua wallbox. Tutto dal browser, "
            "niente file da scrivere.",
            "Se l'inverter lo legge già Home Assistant, in evcc puoi usare \"Home Assistant\" come fonte: "
            f"indirizzo http://{gw}:8123 e un token di Home Assistant.",
            "In Home Assistant: HACS → cerca \"evcc\" → installa, poi aggiungi l'integrazione con "
            f"l'indirizzo http://127.0.0.1:{porta(v, codice)}.",
        ]
    if codice == "n8n":
        return [
            f"Apri {indirizzo(v, codice)} e crea l'utente proprietario (email e password a tua scelta): "
            "chi si registra per primo comanda n8n.",
            "Per mandarti una notifica sul telefono: nodo HTTP Request, metodo POST, indirizzo "
            "{{ $env.NTFY_SERVER }}/{{ $env.NTFY_TOPIC }} e il testo nel corpo (sono già impostati).",
            f"Home Assistant da n8n: http://{gateway(v)}:8123 con un token di Home Assistant.",
        ]
    if codice == "speedtest":
        soglia = soglia_speedtest(v)
        avviso = (f"Se il download scende sotto {soglia:g} Mbps ti arriva una notifica ntfy."
                  if soglia else "Per una notifica quando Internet va piano, scrivi qui la soglia in Mbps.")
        return [
            f"Apri {indirizzo(v, codice)} ed entra con admin@mediabox.local e la password di mediabox.",
            f"Un test ogni ora, da solo. {avviso}",
            "Per i numeri nel Pannello: in Speedtest Tracker profilo → API Tokens → crea un token "
            "(permesso \"read\") e incollalo qui in \"Token di Speedtest Tracker\".",
            "Quando non ti serve più, spegnilo da qui: i risultati restano nel backup.",
        ]
    if codice == "airplay":
        return [
            "Su dash.cloudflare.com → Zero Trust → Networks → Tunnels crea un tunnel (tipo Cloudflared), copia il "
            "token e incollalo qui sotto in \"Token del tunnel Cloudflare\", poi Salva e applica.",
            "Nello stesso tunnel aggiungi un Public hostname, es. airplay.iltuodominio.it (un solo livello), tipo "
            f"HTTP, indirizzo 127.0.0.1:{porta_audio(v)}. Non aprirlo nel browser prima di averlo creato.",
            f"Apri {indirizzo(v, codice)} e segui i quattro passi: indirizzo pubblico, accesso ad Amazon "
            "(scegli Amazon.it), skill privata da incollare nella console Alexa, scelta degli Echo.",
            "L'avviso su un altro \"mDNS responder\" in Diagnostics è normale: è quello di mediabox.local. "
            "Conta solo se gli Echo non compaiono sull'iPhone.",
            "Sull'iPhone, con la Wi-Fi di casa: Centro di Controllo → AirPlay → scegli l'Echo. "
            "L'audio arriva con 1-4 secondi di ritardo: va bene per la musica, non per i video.",
        ]
    return []


def porta_audio(v: dict[str, str]) -> str:
    """La porta dell'audio per le casse Alexa: ci arriva solo il tunnel, da questo PC."""
    valore = (v.get("AIRPLAY_AUDIO_PORT") or "").strip()
    return valore if valore.isdigit() and 0 < int(valore) < 65536 else "8095"


def descrizioni(v: dict[str, str]) -> dict[str, dict]:
    """Per la pagina delle impostazioni: indirizzo e primi passi di ogni modulo."""
    return {c: {"nome": m.nome, "indirizzo": indirizzo(v, c), "passi": primi_passi(v, c)}
            for c, m in MODULI.items() if not (m.solo_linux and windows(v))}


# --- notifiche ---------------------------------------------------------------------------------

def notifica(v: dict[str, str], titolo: str, testo: str, client: httpx.Client | None = None) -> bool:
    """Manda una notifica ntfy (se è impostata). Vero se è partita."""
    topic = (v.get("NTFY_TOPIC") or "").strip()
    if not topic:
        return False
    server = (v.get("NTFY_SERVER") or "https://ntfy.sh").rstrip("/")
    try:
        c = client or httpx.Client(timeout=15)
        r = c.post(f"{server}/{topic}", content=testo.encode(),
                   headers={"Title": titolo.encode("utf-8").decode("latin-1", "ignore"), "Tags": "house"})
        return r.status_code < 400
    except httpx.HTTPError:
        return False


def _leggi_annunciati(cartella: Path) -> list[str]:
    try:
        dati = json.loads((cartella / ANNUNCIATI).read_text(encoding="utf-8"))
        return [x for x in dati if isinstance(x, str)] if isinstance(dati, list) else []
    except (OSError, ValueError):
        return []


def _scrivi_annunciati(cartella: Path, codici: list[str]) -> None:
    try:
        (cartella / ANNUNCIATI).parent.mkdir(parents=True, exist_ok=True)
        (cartella / ANNUNCIATI).write_text(json.dumps(sorted(set(codici))), encoding="utf-8")
    except OSError:
        pass


def dimentica_spenti(v: dict[str, str], cartella: Path) -> None:
    """Un modulo spento torna da annunciare: alla prossima accensione arriva di nuovo la notifica."""
    prima = _leggi_annunciati(cartella)
    dopo = [c for c in prima if c in MODULI and attivo(v, c)]
    if dopo != prima:
        _scrivi_annunciati(cartella, dopo)


def annuncia(v: dict[str, str], cartella: Path, codice: str, client: httpx.Client | None = None) -> bool:
    """La prima volta che un modulo funziona: notifica con l'indirizzo e il primo passo.
    Vero se la notifica è partita adesso."""
    gia = _leggi_annunciati(cartella)
    if codice in gia:
        return False
    m = MODULI[codice]
    passi = primi_passi(v, codice)
    testo = f"{m.nome} è acceso: {indirizzo(v, codice)}\nPrimo passo: {passi[0] if passi else ''}\n" \
            "Gli altri passi sono nelle impostazioni di mediabox (/impostazioni → Casa)."
    partita = notifica(v, f"mediabox: {m.nome} acceso", testo, client)
    # senza ntfy non c'è niente da ripetere: lo segniamo comunque
    _scrivi_annunciati(cartella, [*gia, codice])
    return partita
