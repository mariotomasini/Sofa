"""Home Assistant del PC. Solo letture locali e azioni confermate su un dispositivo alla volta."""

import re
import unicodedata

import httpx

from .rete import ErroreServizio

DOMINI = {"luce": "light", "luci": "light", "lampada": "light", "lampade": "light", "lampadina": "light",
          "presa": "switch", "prese": "switch", "interruttore": "switch", "interruttori": "switch",
          "ventilatore": "fan", "ventilatori": "fan"}
LETTURA = {"sensor", "binary_sensor", "climate", "weather", "automation", "cover", *DOMINI.values()}
AZIONI = {"accendi": "turn_on", "spegni": "turn_off"}
ENTITA = re.compile(r"[a-z_]+\.[a-z0-9_]{1,150}")
ORDINE = ["prima", "seconda", "terza", "quarta", "quinta", "sesta", "settima", "ottava", "nona", "decima"]


def parole(testo):
    semplice = "".join(c for c in unicodedata.normalize("NFKD", testo.casefold()) if not unicodedata.combining(c))
    return set(re.findall(r"[a-z0-9]{2,}", semplice))


def riconosci(testo, seguito):
    p = parole(testo)
    if seguito and re.fullmatch(r"(?:(?:la |il )?(?:prim|second|terz|quart|quint|sest|settim|ottav|non|decim)[ao]|"
                                r"\d{1,2}|accendil[oa]|spegnil[oa]|accendi|spegni|in \w+)", testo):
        return True
    if re.search(r"\b(?:come (?:si|posso|funziona|configuro)|installare|configurare|spiega|cos’è|ricorda )", testo):
        return False
    return (testo in ("home assistant", "domotica") or bool(
        (p & DOMINI.keys() or "home assistant" in testo or re.search(r"\b(light|fan|switch|sensor)\.", testo))
        and p & {"accendi", "spegni", "accese", "accesa", "spente", "spenta", "stato", "quali", "mostra",
                 "controlla", "elenca", "leggi", "temperatura", "sensori", "dispositivi", "luci", "prese"}))


async def api(s, percorso, corpo=None):
    if not getattr(s.config, "ha_url", "") or not getattr(s.config, "ha_token", ""):
        raise ErroreServizio("Attiva Home Assistant in Impostazioni → Casa e salva lì il token di accesso "
                             "a lungo termine. Si crea dal profilo di Home Assistant in Sicurezza.")
    try:
        r = await s.client.request("GET" if corpo is None else "POST", s.config.ha_url + "/api/" + percorso,
                                   headers={"Authorization": "Bearer " + s.config.ha_token}, json=corpo,
                                   timeout=10, follow_redirects=False)
        if r.status_code in (401, 403):
            raise ErroreServizio("Home Assistant ha rifiutato il token o l’operazione. Verifica Impostazioni → Casa.")
        r.raise_for_status()
        return r.json()
    except (httpx.HTTPError, ValueError):
        raise ErroreServizio("Home Assistant non ha confermato il risultato. Controlla lo stato del dispositivo.") from None


def filtra(voce):
    ident = voce.get("entity_id", "")
    if not ENTITA.fullmatch(ident) or ident.split(".")[0] not in LETTURA:
        return None
    attributi = voce.get("attributes") or {}
    nome = " ".join(str(attributi.get("friendly_name") or ident).split())[:85]
    valore = " ".join(str(voce.get("state", "?")).split())[:65]
    unita = " ".join(str(attributi.get("unit_of_measurement") or "").split())[:12]
    return ident, nome, valore, unita


async def consulta(s, dialogo, frase, seguito=False, proponi=None):
    p = parole(frase)
    chiave = "casa_" + dialogo.uid
    ultima = (s.archivio.cache_leggi(chiave) or {}) if seguito else {}
    azione = next((a for a in AZIONI if a in p), "")
    if "accendila" in p or "accendilo" in p:
        azione = "accendi"
    if "spegnila" in p or "spegnilo" in p:
        azione = "spegni"
    if "non" in p or not proponi or len(p & AZIONI.keys()) > 1:
        azione = ""
    domini = {DOMINI[t] for t in p & DOMINI.keys()}
    if not azione and proponi and ultima and not domini and riconosci(frase, True) and "non" not in p:
        azione = ultima.get("azione", "")
    if "sensori" in p or "sensore" in p:
        domini.update(("sensor", "binary_sensor"))
    termini = p - set(DOMINI) - set(AZIONI) - {
        "la", "di", "da", "in", "il", "le", "del", "della", "delle", "dei", "per", "nel", "nella", "sul",
        "mi", "che", "sono", "puoi", "mostra", "mostrami", "stato", "elenca", "home", "assistant", "su", "device",
        "domotica", "dispositivi", "sensori", "sensore", "quali", "leggi", "controlla", "spente", "spenta", "accese",
        "accesa", "tutte", "tutti", "accendila", "spegnila", "accendilo", "spegnilo", "gli", "favore", "un", "una"}
    risposta = await api(s, "states")
    if not isinstance(risposta, list):
        raise ErroreServizio("Elenco di Home Assistant non disponibile.")
    stati = {v[0]: v for r in risposta if isinstance(r, dict) and (v := filtra(r))}
    scelti = list(stati)
    if ultima and not domini and not ENTITA.fullmatch(frase):
        scelti = ultima["ids"]
        if m := re.fullmatch(r"(?:la |il )?(\d{1,2}|\w+)", frase):
            parola = m[1].removesuffix("o") + "a" if m[1].endswith("o") else m[1]
            indice = int(m[1]) if m[1].isdigit() else ORDINE.index(parola)+1 if parola in ORDINE else None
            if indice is not None:
                scelti = scelti[indice-1:indice]
                termini.clear()
    trovati = []
    for ident in scelti:
        if ident not in stati or domini and ident.split(".")[0] not in domini:
            continue
        _, nome, valore, unita = stati[ident]
        if not termini <= parole(ident + " " + nome):
            continue
        if p & {"accese", "spente"} and valore != ("on" if "accese" in p else "off"):
            continue
        trovati.append(ident)
    if not trovati:
        return "Nessuna corrispondenza. Prova «Elenca dispositivi Home Assistant» o usa il nome completo."
    ids = trovati[:25]
    s.archivio.cache_scrivi(chiave, {"ids": ids, "azione": azione if len(ids) > 1 else ""}, 600)
    if azione and len(ids) == 1:
        ident, nome, valore, _ = stati[ids[0]]
        if ident.split(".")[0] not in DOMINI.values() or valore not in ("on", "off"):
            return f"{nome} · {valore}. Posso comandare solo luci, interruttori e ventilatori disponibili."
        if valore == AZIONI[azione][5:]:
            return f"{nome} è già nello stato richiesto ({valore})."
        return proponi(["casa", ident, azione, nome], f"Home Assistant · {azione} {nome} ({ident}). Stato attuale {valore}.")
    righe = []
    for i, ident in enumerate(ids, 1):
        _, nome, valore, unita = stati[ident]
        righe.append(f"{i}. {nome} · {valore} {unita} ({ident})")
    if len(trovati) > len(ids):
        righe.append(f"Mostrati i primi {len(ids)} di {len(trovati)}. Specifica il nome per restringere la ricerca.")
    if azione:
        righe.append("Quale dispositivo? Rispondi con il numero. Nessun comando inviato.")
    return "\n".join(righe)


async def esegui(s, ident, azione, nome):
    dominio = ident.split(".")[0]
    if not ENTITA.fullmatch(ident) or dominio not in DOMINI.values() or azione not in AZIONI:
        raise ErroreServizio("Dispositivo o azione non consentiti.")
    percorso = "states/" + ident
    prima = filtra(await api(s, percorso))
    if not prima or prima[:2] != (ident, nome) or prima[2] not in ("on", "off"):
        raise ErroreServizio("Dispositivo cambiato o non disponibile. Ripeti il controllo.")
    atteso = AZIONI[azione][5:]
    if prima[2] != atteso:
        await api(s, "services/" + dominio + "/" + AZIONI[azione], {"entity_id": ident})
    dopo = filtra(await api(s, percorso))
    if dopo and dopo[0] == ident and dopo[2] == atteso:
        return f"Home Assistant conferma {nome} · {atteso}."
    return f"Home Assistant non ha ancora confermato lo stato di {nome}. Ricontrolla fra poco."
