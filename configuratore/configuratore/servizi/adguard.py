"""Configurazione di AdGuard Home (blocco di pubblicità e tracker via DNS, solo con WITH_ADGUARD=si).

Niente procedura iniziale di AdGuard: la fa mediabox con l'API ufficiale (la stessa che usa
la pagina di AdGuard), così funziona con le versioni nuove senza scrivere a mano il suo file.

- utente ADMIN_USER con la password di mediabox (o ADGUARD_PASSWORD, se c'è);
- DNS cifrati (DNS-over-HTTPS di Cloudflare e Quad9) e alcune liste di blocco comuni:
  solo la prima volta, poi le scelte fatte nella pagina di AdGuard restano;
- nessun limite di richieste per dispositivo: le richieste arrivano tutte dal DNS del PC
  (lib/tailscale-dns.sh), che risponde a mediabox.local e passa il resto ad AdGuard.

AdGuard ascolta il DNS solo sul PC (127.0.0.1:5335): davanti c'è sempre il DNS di mediabox,
che, se AdGuard non risponde, passa da solo a un DNS normale. Così il PC e mediabox.local
funzionano anche con AdGuard fermo.
"""

from __future__ import annotations

from pathlib import Path

import httpx

from ..impostazioni import Impostazioni
from ..messaggi import ErroreMediabox, info, ok
from ..rete import attendi, controlla
from . import casa

INDIRIZZO = "http://adguard:3000"
SEGNO = Path("/volumi/adguard_conf/.mediabox-preparato")
DNS_CIFRATI = ["https://cloudflare-dns.com/dns-query", "https://dns.quad9.net/dns-query"]
DNS_AVVIO = ["1.1.1.1", "9.9.9.9", "2606:4700:4700::1111", "2620:fe::fe"]
LISTE = [
    ("AdGuard DNS filter", "https://adguardteam.github.io/HostlistsRegistry/assets/filter_1.txt"),
    ("AdAway Default Blocklist", "https://adguardteam.github.io/HostlistsRegistry/assets/filter_2.txt"),
    ("OISD Blocklist Small", "https://small.oisd.nl/"),
]


def password(imp: Impostazioni) -> str:
    return imp.get("ADGUARD_PASSWORD") or imp.password


class AdGuard:
    def __init__(self, imp: Impostazioni, client: httpx.Client | None = None) -> None:
        self.client = client or httpx.Client(base_url=INDIRIZZO, timeout=30)
        self.auth = (imp.utente, password(imp))

    def da_installare(self) -> bool:
        """Alla prima accensione AdGuard mostra la sua procedura iniziale (/control/install/…)."""
        r = self.client.get("/control/install/get_addresses")
        return r.status_code == 200

    def installa(self) -> None:
        dati = {
            "web": {"ip": "0.0.0.0", "port": 3000},  # noqa: S104 — dentro il contenitore, dietro Caddy
            "dns": {"ip": "0.0.0.0", "port": 53},  # noqa: S104 — pubblicato solo su 127.0.0.1:5335
            "language": "it",
            "username": self.auth[0],
            "password": self.auth[1],
        }
        controlla(self.client.post("/control/install/configure", json=dati), "preparare AdGuard Home")

    def get(self, percorso: str) -> dict:
        r = self.client.get(percorso, auth=self.auth)
        if r.status_code in (401, 403):
            raise ErroreMediabox(
                "AdGuard Home non accetta la password di mediabox.",
                "Se l'hai cambiata dalla pagina di AdGuard, scrivi quella nuova in ADGUARD_PASSWORD nel file .env "
                "(o rimetti quella di mediabox in AdGuard).",
            )
        return controlla(r, f"leggere {percorso} di AdGuard").json()

    def post(self, percorso: str, dati: dict) -> None:
        controlla(self.client.post(percorso, json=dati, auth=self.auth), f"salvare {percorso} di AdGuard")


def configura(imp: Impostazioni, esito, cartella_mediabox: Path | None = None, segno: Path = SEGNO,
              client: httpx.Client | None = None, aspetta: bool = True) -> None:
    from ..impostazioni import CARTELLA_MEDIABOX

    cartella_mediabox = cartella_mediabox or CARTELLA_MEDIABOX
    if aspetta:
        attendi("AdGuard", f"{INDIRIZZO}/", timeout=300)
    ag = AdGuard(imp, client)
    quale = "la password ADGUARD_PASSWORD del .env" if imp.get("ADGUARD_PASSWORD") else "password di mediabox"
    if ag.da_installare():
        ag.installa()
        ok(f"AdGuard Home pronto (utente {imp.utente}, {quale})")
        if aspetta:
            attendi("AdGuard", f"{INDIRIZZO}/control/status", timeout=120,
                    accetta=lambda r: r.status_code in (200, 401, 403))
    dns = ag.get("/control/dns_info")
    modifiche: dict = {}
    # tutte le richieste arrivano dal DNS del PC: con il limite di AdGuard (20 al secondo per
    # dispositivo) la casa intera resterebbe senza Internet nei momenti di punta
    if dns.get("ratelimit", 0) != 0:
        modifiche["ratelimit"] = 0
    if not segno.exists():
        modifiche.update(upstream_dns=DNS_CIFRATI, bootstrap_dns=DNS_AVVIO, upstream_mode="load_balance")
    if modifiche:
        ag.post("/control/dns_config", modifiche)
    if not segno.exists():
        presenti = {f.get("url") for f in ag.get("/control/filtering/status").get("filters") or []}
        for nome, url in LISTE:
            if url not in presenti:
                ag.post("/control/filtering/add_url", {"name": nome, "url": url, "whitelist": False})
        ag.post("/control/filtering/config", {"enabled": True, "interval": 24})
        ok("AdGuard: DNS cifrati (Cloudflare, Quad9) e liste di blocco pronte")
        try:
            segno.parent.mkdir(parents=True, exist_ok=True)
            segno.write_text("Impostazioni iniziali di mediabox già date: le scelte fatte in AdGuard restano.\n")
        except OSError:
            pass
    v = imp.valori
    if casa.annuncia(v, cartella_mediabox, "adguard"):
        info("Notifica mandata sul telefono con l'indirizzo e il primo passo")
    esito.nota(f"AdGuard Home: {casa.indirizzo(v, 'adguard')} (utente {imp.utente}, {quale}).")
    esito.da_fare(
        "AdGuard fuori casa: login.tailscale.com → DNS → Global nameservers → Custom → "
        f"{imp.get('TAILSCALE_IP') or 'l indirizzo 100.x di mediabox'}, e attiva \"Override local DNS\"."
    )
