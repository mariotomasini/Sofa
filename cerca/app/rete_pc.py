"""Lettura della rete del PC, rilevata dal timer di Ubuntu e mai dal container."""

import os
import re
import time
from ipaddress import IPv4Address, IPv4Interface, IPv4Network

PRIVATE = tuple(map(IPv4Network, ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")))
TAILSCALE = IPv4Network("100.64.0.0/10")


def richiesta(testo, seguito):
    if re.match(r"^(ricorda |cerca nelle chat )", testo):
        return False
    if re.search(r"cos['’]è|cosa significa|differenza", testo):
        return False
    if seguito and re.fullmatch(r"(?:e )?(?:quello |il |la |di |su )*(?:casa|lan|tailscale|mac|gateway|router|"
                                r"fisso|statico|sei sicuro|sicuro|puoi farlo tu|senza tailscale)", testo):
        return True
    if re.search(r"\b(ip(?:v4)?|dhcp|indirizzo (?:di rete|mac)|mac address|gateway|ip addr|hostname -i)\b", testo):
        return not re.search(r"\b(cos['’]è|significa|differenza|pubblico|stampante|televisore|telecamera)\b", testo)
    return testo in ("rete", "rete pc", "rete del pc", "indirizzi", "stato rete", "dati di rete", "rete di casa")


def leggi(cartella, testo):
    attesa = ("Non ho dati recenti della rete di Ubuntu. Riprova con «Rete PC» fra un minuto. "
              "Se il problema continua, verifica il timer mediabox-disco. Nessuna modifica alla rete.")
    try:
        with (cartella / "rete-pc").open() as f:
            if not 0 <= time.time() - os.fstat(f.fileno()).st_mtime <= 180:
                return attesa
            scheda, indirizzo, mac, gateway, ts = f.read(512).splitlines()
    except (OSError, ValueError):
        return attesa
    righe = []
    try:
        lan = IPv4Interface(indirizzo)
        if ("/" not in indirizzo or not any(lan.ip in rete for rete in PRIVATE)
                or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,14}", scheda)
                or scheda.startswith(("tailscale", "docker", "veth", "tun", "wg", "br-"))):
            raise ValueError()
        righe.append(f"IP attuale sulla rete di casa · {lan.ip} (/{lan.network.prefixlen})")
        if re.fullmatch(r"(?:[a-fA-F0-9]{2}:){5}[a-fA-F0-9]{2}", mac) and mac != "00:00:00:00:00:00":
            righe.append(f"MAC di {scheda} · {mac.upper()}")
        try:
            if IPv4Address(gateway) in lan.network:
                righe.append(f"Gateway · {gateway}")
        except ValueError:
            pass
    except ValueError:
        righe.append("Non ho identificato la scheda della rete di casa.")
    try:
        if IPv4Address(ts) in TAILSCALE:
            righe.append(f"IP Tailscale · {ts} (solo con Tailscale)")
    except ValueError:
        pass
    if re.search(r"fiss|unic|static|assegn|prenota|riserv|dhcp|senza tailscale|farlo tu", testo):
        righe.append("\nPer mantenere l’IP di casa anche senza Tailscale, riserva nel DHCP del router "
                     "l’IP attuale al MAC della scheda del PC. Posso leggere i dati della rete. "
                     "Non ho accesso alle prenotazioni del router e non ho modificato Ubuntu.")
    return "\n".join(righe)


def https(cartella):
    if any((cartella / ("https-voce-" + azione)).exists() for azione in ("attiva", "disattiva")):
        return "Richiesta in attesa del timer di Ubuntu. Riprova con «Esito HTTPS voce» tra un minuto."
    try:
        with (cartella / "https-voce.log").open() as f:
            stato = f.read(256).strip()
    except (OSError, UnicodeError):
        stato = ""
    if re.fullmatch(r"https://[a-z0-9-]+\.[a-z0-9-]+\.ts\.net:8443/assistente/", stato):
        return "Ultimo collegamento privato verificato da Tailscale Serve. Aprilo con Tailscale connesso.\n" + stato
    return {
        "accesso": "Verifica che Tailscale sia connesso e MagicDNS attivo, poi riprova.",
        "occupato": "Tailscale Serve ha una configurazione diversa. Non la sostituisco.",
        "porta": "Porta del Pannello non valida. Controlla Impostazioni.",
        "permessi": ("Verifica in Tailscale → DNS che MagicDNS e HTTPS Certificates siano attivi. "
                     "Servono anche i permessi di gestione di Serve sul PC. Poi riprova."),
        "libero": "HTTPS voce disattivato. Puoi usare il normale indirizzo del Pannello.",
    }.get(stato, "Scrivi «Attiva HTTPS voce» per configurare il collegamento privato su Ubuntu.")
