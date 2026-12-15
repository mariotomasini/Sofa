"""Cronologia locale per conversazione. Gli appunti appartengono al profilo del Pannello."""

from __future__ import annotations

import hashlib
import json
import re
import secrets
import time

from .rete import ErroreServizio

PRIMA = "principale"
PAGINA = 40
CONSULTAZIONI = {"pc", "moduli", "servizi", "flussi", "libreria", "download"}


def titolo(testo):
    if testo.casefold().startswith("ricorda "):
        return "Appunti"
    return " ".join(testo.split())[:72] or "Nuova chat"


def prepara(db, utente):
    if db._righe("SELECT 1 FROM conversazioni WHERE utente=? AND id=?", (utente, PRIMA)):
        return
    vecchie = json.loads(db.stato_leggi("chat_" + utente) or "[]")
    with db._transazione() as conn:
        creata = conn.execute("INSERT OR IGNORE INTO conversazioni(utente,id,titolo,aggiornata) VALUES(?,?,?,?)",
                              (utente, PRIMA, "Chat precedente" if vecchie else "", time.time()))
        if creata.rowcount:
            conn.executemany("INSERT INTO turni_chat(utente,chat,dati) VALUES(?,?,?)",
                             [(utente, PRIMA, json.dumps(r)) for r in vecchie])


def nuova(db, utente):
    prepara(db, utente)
    ident = secrets.token_hex(16)
    db._esegui("INSERT INTO conversazioni(utente,id,titolo,aggiornata) VALUES(?,?,?,?)",
               (utente, ident, "", time.time()))
    return ident


def elenco(db, utente):
    return db._righe("SELECT id, titolo, provider FROM conversazioni WHERE utente=? ORDER BY aggiornata DESC", (utente,))


class Dialogo:
    def __init__(self, db, utente, ident=PRIMA):
        prepara(db, utente)
        self.db = db
        self.utente = utente
        self.id = ident
        if not db._righe("SELECT 1 FROM conversazioni WHERE utente=? AND id=?", (utente, ident)):
            raise ErroreServizio("Conversazione non disponibile. Riapri la lista delle chat.")
        self.uid = utente if ident == PRIMA else hashlib.sha256(f"{utente}:{ident}".encode()).hexdigest()
        self.proposta = "proposta_" + self.uid
        self.lavoro = "piano_" + self.uid
        self.piano = json.loads(db.stato_leggi(self.lavoro) or "null")
        self.righe = self.leggi()

    def leggi(self, prima=0):
        righe = self.db._righe("SELECT id,dati FROM turni_chat WHERE utente=? AND chat=? AND id<? ORDER BY id DESC LIMIT ?",
                               (self.utente, self.id, prima or 2**63 - 1, PAGINA))
        return [dict(json.loads(r["dati"]), id=r["id"]) for r in reversed(righe)]

    def rinomina(self, nome):
        if not nome.strip():
            raise ErroreServizio("Scrivi un titolo.")
        self.db._esegui("UPDATE conversazioni SET titolo=? WHERE utente=? AND id=?", (titolo(nome), self.utente, self.id))

    def registra(self, domanda, risposta, provider, fonte=""):
        riga = {"domanda": domanda, "testo": risposta["testo"], "ai": risposta.get("ai", False),
                "fonte": fonte, "provider": provider}
        with self.db._transazione() as conn:
            turno = conn.execute("INSERT INTO turni_chat(utente,chat,dati) VALUES(?,?,?)",
                                 (self.utente, self.id, json.dumps(riga)))
            conn.execute("UPDATE conversazioni SET titolo=CASE WHEN titolo='' THEN ? ELSE titolo END, aggiornata=?, "
                         "provider=CASE WHEN ?='' THEN provider ELSE ? END WHERE utente=? AND id=?",
                         (titolo(domanda), time.time(), provider, provider, self.utente, self.id))

        self.righe.append(dict(riga, id=turno.lastrowid))

    def situazione(self):
        dati = {"chat": self.id, "conversazioni": elenco(self.db, self.utente)}
        dati["ha_appunti"] = bool(self.db.stato_leggi("appunti_" + self.utente))
        if self.righe and self.righe[-1].get("fonte") in CONSULTAZIONI:
            dati["ultimo_risultato"] = self.righe[-1]["id"]
        if self.piano:
            dati["in_corso"] = {"provider": self.piano["provider"], "domanda": self.piano.get("domanda", "")}
        return dati

    def chiudi(self):
        self.db.stato_togli(self.lavoro)
        self.db.stato_togli(self.proposta)
        self.piano = None

    def salva_piano(self, piano):
        self.db.stato_scrivi(self.lavoro, json.dumps(piano))
        self.piano = piano

    def recenti(self, provider, risultato=0):
        # Per il cloud ammetti solo il risultato appena mostrato e autorizzato esplicitamente.
        turni = []
        spazio = 4200
        for r in reversed(self.righe[-6:]):
            fonte = r.get("fonte", "")
            if fonte == "chat" and r.get("provider") == provider:
                domanda, risposta = r["domanda"], r["testo"]
            elif fonte in ("analisi", "rete", "casa") and provider == "locale":
                domanda, risposta = r["domanda"], r["testo"]
            elif fonte in CONSULTAZIONI:
                if provider == "locale" or r["id"] == risultato == self.righe[-1]["id"]:
                    domanda, risposta = r["domanda"], r["testo"]
                else:
                    domanda = f"Consultazione locale di Sofa ({fonte})"
                    risposta = f"Ho mostrato i dati di {fonte} sul PC. Chiedi una nuova consultazione per i dettagli."
            else:
                continue
            if spazio < 240:
                break
            domanda = domanda[:min(1200, spazio // 2)]
            limite = min(1800, spazio - len(domanda))
            if len(risposta) > limite:
                risposta = risposta[:limite//2] + " […] " + risposta[-(limite//2-5):]
            spazio -= len(domanda) + len(risposta)
            turni[:0] = [{"role": "user", "content": domanda}, {"role": "assistant", "content": risposta}]
        return turni

    def cerca(self, frase):
        parole = re.findall(r"\w+", frase.casefold())[:8]
        if not parole:
            return "Scrivi «Cerca nelle chat» seguito dalle parole da trovare."
        righe = self.db._righe(
            "SELECT c.titolo,t.dati FROM turni_chat t JOIN conversazioni c ON c.utente=t.utente AND c.id=t.chat "
            "WHERE t.utente=? ORDER BY t.id DESC LIMIT 2000", (self.utente,))
        trovati = []
        for riga in righe:
            dati = json.loads(riga["dati"])
            testo = dati["domanda"] + " · " + dati["testo"]
            if dati.get("fonte") != "ricerca" and all(p in testo.casefold() for p in parole):
                inizio = max(0, testo.casefold().find(parole[0]) - 60)
                trovati.append(f"• {riga['titolo']} — {testo[inizio:inizio+240]}")
                if len(trovati) == 5:
                    break
        return "\n".join(trovati) or "Non ho trovato corrispondenze negli ultimi 2.000 scambi."
