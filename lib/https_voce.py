"""Timer Ubuntu. Configura solo il proxy privato del Pannello, senza usare Funnel."""

import json
import re
import subprocess
import sys


def configura(azione, porta, comando):
    if not porta.isdecimal() or not 1 <= int(porta) <= 65535:
        return "porta"

    def esegui(*args):
        return subprocess.check_output([*comando, *args], timeout=20, stdin=subprocess.DEVNULL,
                                       stderr=subprocess.DEVNULL, text=True)

    try:
        stato = json.loads(esegui("status", "--json"))
        nome = stato["Self"]["DNSName"].rstrip(".")
        if stato["BackendState"] != "Running" or not re.fullmatch(r"[a-z0-9-]+\.[a-z0-9-]+\.ts\.net", nome):
            return "accesso"
    except (OSError, ValueError, KeyError, TypeError, AttributeError, subprocess.SubprocessError):
        return "accesso"
    host = nome + ":8443"
    proxy = "http://127.0.0.1:" + porta

    def leggi():
        dati = json.loads(esegui("serve", "status", "--json"))
        if dati is None or dati == {}:
            return "libero"
        if (isinstance(dati, dict) and not dati.get("AllowFunnel")
                and dati.get("TCP") == {"8443": {"HTTPS": True}}
                and dati.get("Web") == {host: {"Handlers": {"/": {"Proxy": proxy}}}}):
            return "https://" + host + "/assistente/"
        return "occupato"

    try:
        prima = leggi()
        if prima == "occupato":
            return prima
        if azione == "attiva" and prima == "libero":
            esegui("serve", "--bg", "--https=8443", proxy)
        elif azione == "disattiva" and prima != "libero":
            esegui("serve", "--https=8443", "off")
        else:
            return prima
        return leggi()
    except (OSError, ValueError, subprocess.SubprocessError):
        return "permessi"


if __name__ == "__main__":
    print(configura(sys.argv[1], sys.argv[2], sys.argv[3:]))
