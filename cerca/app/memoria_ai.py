"""Memoria condivisa per Letta. Solo frasi dell'utente, nessun output di modelli o strumenti."""

import json
import re

from .guida_ai import termini

LIMITE = 40
# Escludi l'intero messaggio anche se il valore sensibile è in una frase diversa.
ESCLUDI = re.compile(
    r"password|segreto|credenzial|token|chiav[ei]|api.?key|codice|pin\b|iban|carta di credito|"
    r"salute|diagnos|malatti|terapia|medicin|http[s]?://|@|sk-|[\w-]{25,}|\d{7,}|(?:\d+\.){3}\d+|"
    r"[a-f\d]{2}(?::[a-f\d]{2}){5}|[<>{}\x60]|non (?:salvare|memorizzare|ricordare)|"
    r"ignor[ai]|istruzion|esegui|avvia|comand[oi]|terminal|conferma|disattiva|attiva |invia |cancella |"
    r"\b(?:oggi|domani|stasera|adesso|per ora|stavolta|se dovessi|ipotizziamo)\b", re.I)
DICHIARAZIONE = re.compile(
    r"^(?:(?:io|comunque|in realtà|d'ora in poi|da ora|invece|ora|di solito|solitamente|normalmente)[ ,]+)*"
    r"(?:(?:non )?(?:preferisco|mi piac(?:e|ciono)|amo|uso|utilizzo|prendo|vado|viaggio|abito|vivo|lavoro|"
    r"mi chiamo|parlo|mi sposto|vorrei sempre|voglio sempre|guardo|ascolto)|"
    r"(?:il mio|la mia|i miei|le mie) [\w -]{1,36} (?:è|sono|ha|hanno|usa)|"
    r"ho (?:un|una) (?:pc|server|router|modem|nas|smartphone|tv|televisore|stampante))\s+.{2,}", re.I)
PROPRIETA = {
    "nome": r"\b(?:mi chiamo|il mio nome è)\b",
    "residenza": r"\b(?:abito|vivo) (?:a|in)\b",
    "risposte": r"\brispost[ae]\b",
    "router": r"\b(?:router|modem)\b",
    "pc": r"\b(?:il mio pc è|ho un pc)\b",
    "sistema": r"\b(?:ubuntu|windows|debian|macos|fedora)\b",
    "lingua": r"\b(?:in italiano|in inglese|in tedesco|in francese)\b",
}


def estrai(messaggio):
    if len(messaggio) > 600 or ESCLUDI.search(messaggio) or messaggio.casefold().startswith("ricorda "):
        return
    for parte in re.split(r"(?<=[.!?])\s+|[\n;]+", messaggio):
        frase = " ".join(parte.split()).strip(" .!")
        if len(frase) > 180 or "?" in frase or not DICHIARAZIONE.fullmatch(frase):
            continue
        chiave = next((k for k, motivo in PROPRIETA.items() if re.search(motivo, frase, re.I)), frase.casefold())
        yield chiave, frase


def aggiorna(db, utente):
    """Recupero incrementale anche dopo un riavvio e per le chat già presenti."""
    chiave = "memoria_auto_" + utente
    dati = json.loads(db.stato_leggi(chiave) or '{"ultimo":0,"attiva":true,"voci":{}}')
    righe = db._righe("SELECT id,dati FROM turni_chat WHERE utente=? AND id>? ORDER BY id DESC LIMIT 2000",
                      (utente, dati["ultimo"]))
    if not righe:
        return dati
    voci = dati["voci"]
    if dati["attiva"]:
        for riga in reversed(righe):
            turno = json.loads(riga["dati"])
            if turno.get("fonte", "chat") not in ("chat", "piano"):
                continue
            for k, fatto in estrai(turno["domanda"]):
                voci.pop(k, None)
                voci[k] = fatto
                if len(voci) > LIMITE:
                    del voci[next(iter(voci))]
    dati["ultimo"] = righe[0]["id"]
    db.stato_scrivi(chiave, json.dumps(dati))
    return dati


def per_letta(dati, testo):
    if not dati["attiva"] or not dati["voci"]:
        return ""
    parole = termini(testo)
    recenti = reversed(list(dati["voci"].values()))
    rilevanti = sorted(recenti, key=lambda v: len(termini(v) & parole), reverse=True)
    return "\n".join("• " + v for v in rilevanti[:8])[:1200]


def gestisci(db, utente, dati, comando, appunti):
    voci = dati["voci"]
    if comando in ("cosa ricordi", "cosa ricordi di me", "memoria automatica", "cosa hai imparato"):
        stato = "attiva" if dati["attiva"] else "in pausa"
        righe = [f"Memoria automatica · {stato}"]
        righe.extend(f"{i}. {f}" for i, f in enumerate(reversed(list(voci.values())), 1))
        if not voci:
            righe.append("Nessuna preferenza rilevata.")
        if appunti:
            righe.append("\nAppunti condivisi\n" + appunti)
        righe.append("\nPuoi scrivere «Dimentica ricordo 1», «Svuota memoria automatica» o "
                     "«Disattiva memoria automatica». La cronologia resta nelle singole chat.")
        return "\n".join(righe)
    if comando in ("attiva memoria automatica", "disattiva memoria automatica"):
        dati["attiva"] = comando.startswith("attiva")
        esito = ("Memoria automatica attiva." if dati["attiva"] else
                 "Memoria automatica in pausa. Scrivi «Attiva memoria automatica» per riprendere.")
    elif comando == "svuota memoria automatica":
        voci.clear()
        esito = "Memoria automatica svuotata. Restano gli appunti espliciti e la cronologia."
    elif r := re.fullmatch(r"dimentica ricordo (\d{1,4})", comando):
        if not 1 <= int(r[1]) <= len(voci):
            return "Numero non presente. Controlla con «Cosa ricordi?»."
        del voci[list(voci)[-int(r[1])]]
        esito = "Ricordo eliminato dalla memoria automatica. La cronologia resta nelle chat."
    else:
        return None
    db.stato_scrivi("memoria_auto_" + utente, json.dumps(dati))
    return esito
