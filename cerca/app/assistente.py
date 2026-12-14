"""Chat amministratore. Solo i comandi espliciti possono proporre modifiche."""

from __future__ import annotations

import asyncio
import hashlib
import json
import re
import secrets
import shutil
import time
from pathlib import Path

import httpx
from pydantic import BaseModel, Field

from . import collegamenti_ai as api
from . import flussi_ai, guida_ai, riavvii
from .rete import ErroreServizio

N8N = "http://n8n:5678/api/v1/workflows"
LETTA = "http://letta:8080"
CONTROLLI = {"jellyfin": "http://jellyfin:8096/jellyfin/health", "cerca": "http://cerca:8000/salute"}


class Messaggio(BaseModel):
    provider: str = Field(default="locale", max_length=30)
    testo: str = Field(default="", max_length=1200)
    conferma: str = Field(default="", max_length=64)
    solo_locale: bool = False
    progetta: bool = False
    attiva: bool = False


def flusso(servizio: str, minuti: int) -> dict:
    """Modello chiuso: nessun codice, URL o credenziale scelto dal modello."""
    return {
        "name": f"Sofa · Controlla {servizio} ogni {minuti} minuti",
        "nodes": [
            {"name": "Orario", "type": "n8n-nodes-base.scheduleTrigger", "typeVersion": 1.2,
             "position": [0, 0], "parameters": {"rule": {"interval": [{"field": "minutes", "minutesInterval": minuti}]}}},
            {"name": "Controllo", "type": "n8n-nodes-base.httpRequest", "typeVersion": 4.2,
             "position": [240, 0], "parameters": {"url": CONTROLLI[servizio], "options": {"timeout": 10000}}},
        ],
        "connections": {"Orario": {"main": [[{"node": "Controllo", "type": "main", "index": 0}]]}},
        "settings": {"executionOrder": "v1"},
    }


def verifica_n8n(config):
    if not config.n8n:
        raise ErroreServizio("Attiva n8n in Impostazioni → Casa e crea il proprietario aprendo n8n.")
    if not api.credenziali("n8n"):
        raise ErroreServizio("Crea una chiave in n8n → Settings → n8n API e salvala in Chiavi → n8n.")


async def automazioni(s, bozza: dict | None = None) -> str:
    verifica_n8n(s.config)
    try:
        r = await s.client.request("POST" if bozza else "GET", N8N, json=bozza, timeout=15,
                                   headers={"X-N8N-API-KEY": api.credenziali("n8n")["chiave"]}, follow_redirects=False)
        if r.status_code in (401, 403):
            return "n8n non autorizza la richiesta. Controlla la chiave e i suoi permessi nelle impostazioni."
        r.raise_for_status()
        dati = r.json()
        if bozza:
            return f"Bozza salvata in n8n. Apri n8n per provarla e pubblicarla. ID {dati['id']}."
        righe = [f"• {f['name']} ({'attivo' if f['active'] else 'inattivo'})" for f in dati["data"]]
        if dati.get("nextCursor"):
            righe.append("Apri n8n per vedere gli altri flussi.")
        return "\n".join(righe) or "Nessun flusso in n8n."
    except (httpx.HTTPError, ValueError, KeyError, TypeError):
        return "Non ho potuto verificare il risultato. Controlla i flussi in n8n prima di riprovare."


def stato_pc(cartella: Path) -> str:
    righe = []
    righe.append(f"Disco dei dati · {shutil.disk_usage(cartella).free / 1024**3:.1f} GiB liberi")
    try:
        dati = dict(riga.split(":", 1) for riga in Path("/proc/meminfo").read_text().splitlines())
        liberi, totale = (int(dati[k].split()[0]) / 1024**2 for k in ("MemAvailable", "MemTotal"))
        righe.append(f"RAM disponibile · {liberi:.1f} GiB su {totale:.1f} GiB")
        righe.append("Carico medio Linux (1, 5 e 15 min) · " + " / ".join(Path("/proc/loadavg").read_text().split()[:3]))
    except (OSError, KeyError, ValueError, IndexError):
        pass
    return "\n".join(righe) or "Misure non ancora disponibili."


def indirizzi(config):
    url = {**CONTROLLI, "radarr": "http://radarr:7878/radarr/ping", "prowlarr": "http://prowlarr:9696/prowlarr/ping",
           "qbittorrent": "http://qbittorrent:8080/"}
    if config.n8n:
        url["n8n"] = "http://n8n:5678/healthz"
    if config.ai:
        url["letta"] = LETTA + "/stato"
        url["ollama"] = "http://ollama:11434/api/tags"
    return url


async def controlla(client, nome, url):
    try:
        r = await client.get(url, timeout=5)
        return f"{nome} · HTTP {r.status_code}"
    except httpx.HTTPError:
        return f"{nome} · non raggiungibile"


def profilo(utente: dict) -> str:
    return hashlib.sha256(utente["id"].encode()).hexdigest()


async def stato(s, utente) -> dict:
    motore = "spento"
    if s.config.ai:
        try:
            r = await s.client.get(LETTA + "/stato", timeout=3, follow_redirects=False)
            r.raise_for_status()
            dati = r.json()
            motore = "pronto" if dati["pronto"] else "preparazione"
            if dati["occupato"]:
                motore = "occupato"
        except (httpx.HTTPError, ValueError, KeyError, TypeError):
            motore = "irraggiungibile"
    return {"motore": motore, "cronologia": json.loads(s.archivio.stato_leggi("chat_" + profilo(utente)) or "[]")}


def richiesta_flusso(comando: str) -> bool:
    if re.match(r"^(come (?:si |posso |faccio |configuro)|perché |cosa significa |a cosa serve )", comando):
        return False
    if re.fullmatch(r"crea in n8n un controllo (jellyfin|cerca) ogni (5|10|15|30) minuti", comando):
        return False  # comandi rapidi disponibili anche senza AI
    if comando in ("attiva n8n", "disattiva n8n", "riavvia n8n") or comando.startswith("ricorda "):
        return False
    if re.search(r"\b(ogni|alle|quotidianamente|giornalmente)\b", comando) and re.search(
            r"avvis|monitor|controll|notific|automat", comando):
        return True
    if re.search(r"\b(treno|treni|trenitalia|meteo|pioggi[a-e]|piove)\b|https://", comando) and re.search(
            r"avvis|monitor|controll|notific|automat|n8n", comando):
        return True
    return bool(re.search(r"\b(n8n|workflow|automazione|flusso)\b", comando)
                and re.search(r"crea|imposta|configura|progetta|aggiungi|automatizza", comando))


async def consulta(s, dati):
    azione = dati["consulta"]
    if azione == "pc":
        return stato_pc(s.config.cartella_dati)
    if azione == "moduli":
        moduli = {"Letta": s.config.ai, "n8n": s.config.n8n, "ntfy": getattr(s.config, "ntfy", False)}
        extra = getattr(s.config, "moduli", "")
        elenco = ", ".join(nome + (" configurato" if valore else " non configurato") for nome, valore in moduli.items())
        return f"Sofa {guida_ai.versione()} · {elenco}" + ("\nAltri moduli configurati · " + extra if extra else "")
    if azione == "servizi":
        prove = [controlla(s.client, k, v) for k, v in indirizzi(s.config).items()]
        return "Servizi controllati dal Pannello\n" + "\n".join(await asyncio.gather(*prove))
    if azione == "flussi":
        return await automazioni(s)
    if azione in ("libreria", "download"):
        return await guida_ai.media(s.client, dati)
    raise ErroreServizio("Consultazione non disponibile.")


async def rispondi(s, utente, dati: Messaggio) -> dict:
    uid = profilo(utente)
    db = s.archivio
    chiave = "proposta_" + uid
    appunti = "appunti_" + uid
    memoria = db.stato_leggi(appunti) or ""
    testo = dati.testo.strip()
    comando = testo.casefold().strip(" ?!.")
    risposta = {}
    ultima = db.cache_leggi("titolo_" + uid)
    seguito = re.fullmatch(r"(?:e )?(?:la )?stagione (\d{1,3})", comando)
    lettura = None

    def proponi(azione, descrizione):
        token = secrets.token_hex(24)
        db.stato_scrivi(chiave, json.dumps([token, time.time() + 120, azione]))
        risposta["conferma"] = token
        return descrizione + " Confermi entro due minuti?"

    if dati.conferma:
        token, scadenza, azione = json.loads(db.stato_leggi(chiave) or '["",0,[]]')
        if token != dati.conferma or scadenza < time.time():
            raise ErroreServizio("Conferma scaduta o già usata. Ripeti la richiesta.")
        db.stato_togli(chiave)
        testo = "Confermo"
        if azione[0] == "riavvia" and azione[1] in indirizzi(s.config):
            await asyncio.to_thread(riavvii.chiedi, s.config.cartella_richieste, azione[1])
            esito = f"Riavvio di {azione[1]} richiesto. Verifica l’esito in Controllo servizi tra un minuto."
        elif azione[0] == "modulo":
            r = await s.client.post(f"http://impostazioni:8080/modulo/{azione[1]}/{azione[2]}",
                                    headers={"X-Sofa-Interno": s.interno}, timeout=15)
            if not r.is_success:
                raise ErroreServizio("Modifica non confermata. Controlla Impostazioni.")
            esito = ("Richiesta salvata. Controlla l’avanzamento in Impostazioni e ricarica la pagina."
                     if r.json()["modificato"] else "Il modulo era già configurato così.")
        elif azione[0] == "progetto":
            verifica_n8n(s.config)
            testo = "Crea e attiva in n8n" if dati.attiva else "Salva bozza in n8n"
            esito = await flussi_ai.crea(s, N8N, azione[1], dati.attiva)
        elif azione[0] == "n8n":
            esito = await automazioni(s, flusso(*azione[1:]))
        else:
            raise ErroreServizio("Servizio non disponibile.")
    elif not comando:
        raise ErroreServizio("Scrivi un messaggio.")
    elif dati.progetta or richiesta_flusso(comando):
        if dati.solo_locale and dati.provider != "locale":
            return {"richiede_provider": True}
        try:
            regole, modello = await flussi_ai.pianifica(s, dati.provider, testo, indirizzi(s.config))
        except ErroreServizio as exc:
            raise ErroreServizio(exc.cosa + " Nessun flusso creato in n8n.") from None
        dettagli = "\n".join(flussi_ai.descrizione(r) for r in regole)
        piano = "Piano n8n · ora italiana · notifiche tramite ntfy\n" + dettagli
        if any(r["tipo"] == "api" for r in regole):
            piano += ("\nControlla indirizzi e dati pubblici prima di confermare. Crea e attiva esegue "
                      "una lettura di prova senza notifiche. Salva bozza rimanda la lettura all’esecuzione.")
        if not s.config.n8n or not api.credenziali("n8n"):
            esito = piano + "\nAnteprima. Attiva n8n e collegalo in Chiavi, poi ripeti la richiesta."
        else:
            if not s.config.ntfy:
                piano += "\nManca l’argomento ntfy in Impostazioni. Puoi salvare solo la bozza."
            esito = proponi(["progetto", regole], piano)
            risposta["attivabile"] = s.config.ntfy
        risposta["progetto"] = True
        risposta["ai"] = modello
    elif seguito and ultima:
        lettura = {"consulta": "libreria", "tipo": "Series", "titolo": ultima, "stagione": int(seguito[1])}
        esito = await consulta(s, lettura)
    elif lettura := guida_ai.riconosci(comando):
        esito = await consulta(s, lettura)
    elif comando in ("versione", "versione sofa", "moduli", "quali moduli sono attivi", "configurazione sofa"):
        esito = await consulta(s, {"consulta": "moduli"})
    elif comando in ("aiuto", "cosa puoi fare", "comandi", "cosa posso chiederti"):
        esito = ("• Cosa stiamo scaricando? Quali serie abbiamo? Abbiamo scaricato il film …?\n"
                 "• Versione Sofa, Moduli, Stato del PC, Controlla i servizi o Stato Jellyfin.\n"
                 "• Terminale avvia la diagnosi Linux. Dopo un minuto scrivi Esito terminale.\n"
                 "• Riavvia Jellyfin, Attiva n8n o Disattiva Speedtest richiedono conferma.\n"
                 "• Ricorda che … e Cosa ricordi? gestiscono gli appunti.\n"
                 "• Elenca flussi n8n oppure descrivi orario, controllo e notifica. Puoi usare treni, pioggia, "
                 "API JSON pubbliche, spazio libero, servizi e promemoria.\n"
                 "• Per le modifiche GitHub apri Coding. Per le domande libere usa il modello selezionato.")
    elif comando in ("terminale", "esegui diagnosi", "uptime", "free -h", "df -h /", "uname -sr", "docker compose ps"):
        cartella = s.config.cartella_richieste
        (cartella / "diagnosi-pc").touch()
        esito = "Diagnosi richiesta al PC. Tra un minuto premi «Esito terminale»."
    elif comando == "esito terminale":
        file = s.config.cartella_richieste / "diagnosi-pc.log"
        esito = ("In attesa della diagnosi del PC." if (file.parent / "diagnosi-pc").exists() or not file.is_file()
                 else file.read_text(errors="replace")[:6000])
    elif modifica := re.fullmatch(r"(attiva|disattiva) (letta|n8n|speedtest)", comando):
        scelta = "si" if modifica[1] == "attiva" else "no"
        nota = " Scaricherà diversi GB e userà circa 4 GB di RAM." if comando == "attiva letta" else ""
        if comando == "attiva n8n":
            nota = " Apri subito n8n e crea il proprietario al primo avvio."
        esito = proponi(["modulo", modifica[2], scelta], f"Modifica di Sofa · {comando}.{nota} Il servizio può riavviarsi.")
    elif comando.startswith("ricorda "):
        nota = re.sub(r"^ricorda\s+(?:che\s+)?", "", testo, flags=re.I)
        nuovo = (memoria + "\n" + nota).strip()
        if len(nuovo) > 1500:
            raise ErroreServizio("Appunti pieni (1.500 caratteri). Controllali con «Cosa ricordi?»")
        db.stato_scrivi(appunti, nuovo)
        esito = "Appunto salvato sul PC."
    elif comando in ("appunti", "cosa ricordi", "cosa ricordi di me"):
        esito = memoria or "Non ci sono appunti. Scrivi «Ricorda che …»."
    elif comando in ("stato", "stato del pc", "stato pc", "ram", "spazio libero") or re.search(
            r"\b(quanto|quanta|mostra|verifica|controlla)\b.*\b(ram|spazio libero)\b", comando):
        esito = stato_pc(s.config.cartella_dati)
    elif comando in ("servizi", "controllo servizi", "stato servizi", "controlla i servizi",
                      "quali programmi sono attivi", "quali servizi sono attivi", "programmi attivi") or re.fullmatch(
            r"(?:quali|che) (?:programmi|servizi) (?:sono attivi|sono in esecuzione|stanno girando)(?: sul pc)?", comando):
        esito = await consulta(s, {"consulta": "servizi"})
    elif (singolo := re.fullmatch(r"(?:stato (?:di )?|controlla |come sta )([a-z0-9]+)", comando)) and (
            singolo[1] in indirizzi(s.config)):
        esito = await controlla(s.client, singolo[1], indirizzi(s.config)[singolo[1]])
    elif comando.startswith("riavvia "):
        nome = comando.split()[-1]
        ammessi = indirizzi(s.config)
        if nome in ammessi:
            esito = proponi(["riavvia", nome], f"Riavvio di {nome}. Le sessioni in corso potrebbero interrompersi.")
        else:
            esito = "Posso riavviare solo " + ", ".join(sorted(ammessi)) + "."
    elif comando in ("n8n", "automazioni", "elenca flussi", "flussi n8n", "elenca flussi n8n", "elenca i flussi n8n") or (
            comando.startswith("crea in n8n un controllo ")):
        verifica_n8n(s.config)
        if re.search(r"\b(crea|aggiungi|configura|imposta)\b", comando):
            servizio = re.search(r"\b(jellyfin|cerca)\b", comando)
            tempo = re.search(r"ogni (5|10|15|30) minut[oi]", comando)
            if servizio and tempo:
                nome, minuti = servizio[1], int(tempo[1])
                esito = proponi(["n8n", nome, minuti], f"Creo una bozza inattiva in n8n. Controllerà {nome} ogni "
                                f"{minuti} minuti e registrerà l’esito nelle esecuzioni. Nessuna notifica.")
            else:
                esito = ("Posso preparare controlli per Jellyfin o Cerca ogni 5, 10, 15 o 30 minuti. "
                         "Prova «Crea in n8n un controllo Jellyfin ogni 15 minuti».")
        else:
            esito = await automazioni(s)
    else:
        if dati.solo_locale and dati.provider != "locale":
            return {"richiede_provider": True}
        estratti = guida_ai.estratti(testo)
        if dati.provider == "locale" and not s.config.ai:
            esito = ("Guida Sofa\n" + estratti if estratti else
                     "Per le domande libere scrivi «Attiva Letta» oppure collega un provider in Chiavi.")
        else:
            risultato = await api.genera(s.client, dati.provider, testo, uid, memoria, guida=guida_ai.contesto(estratti))
            lettura = guida_ai.lettura(risultato)
            if lettura:
                esito = await consulta(s, lettura)
            elif risultato.lstrip().startswith("{") and '"consulta"' in risultato:
                esito = "Non posso eseguire questa consultazione. Scrivi «Aiuto» per i controlli disponibili."
            else:
                esito = risultato
                risposta["ai"] = "Letta · Qwen" if dati.provider == "locale" else dati.provider

    if lettura and lettura.get("consulta") == "libreria" and lettura.get("titolo"):
        db.cache_scrivi("titolo_" + uid, lettura["titolo"], 900)
    risposta["testo"] = esito
    storia = "chat_" + uid
    righe = json.loads(db.stato_leggi(storia) or "[]")
    righe.append({"domanda": testo, "testo": esito, "ai": risposta.get("ai", False)})
    db.stato_scrivi(storia, json.dumps(righe[-20:]))
    return risposta
