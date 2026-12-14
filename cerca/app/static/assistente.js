"use strict";
const $ = id => document.getElementById(id);
let collegamenti = {}, versione = "", token = "", attesa = false;
const stati = {
  spento: "Comandi pronti · Letta disattivata",
  pronto: "Letta disponibile · Qwen scaricato",
  occupato: "Letta sta rispondendo…",
  preparazione: "Avvio o download di Qwen in corso · Se persiste, controlla spazio e rete",
  irraggiungibile: "Letta non raggiungibile · I comandi restano disponibili"
};

async function richiesta(percorso, dati) {
  const r = await fetch(percorso, dati ? {
    method: "POST", headers: {"Content-Type": "application/json", "X-Sofa-Chat": "1"}, body: JSON.stringify(dati)
  } : {cache: "no-store"});
  if (!r.headers.get("content-type")?.includes("application/json")) throw Error("Ricarica il Pannello e verifica l’accesso.");
  const json = await r.json();
  if (!r.ok) throw Error(json.errore || "Operazione non confermata.");
  return json;
}

function sezione(id) {
  document.querySelectorAll("section").forEach(s => s.hidden = s.id !== id);
  document.querySelectorAll("nav button").forEach(b => b.setAttribute("aria-pressed", String(b.dataset.sezione === id)));
  $("modelli").hidden = !["chat", "codice", "pc"].includes(id);
  $("esito").textContent = "";
  $("dialogo").scrollTop = $("dialogo").scrollHeight;
}
document.querySelectorAll("nav button").forEach(b => b.onclick = () => sezione(b.dataset.sezione));

function configurazione() {
  const d = collegamenti[$("fornitore").value];
  $("chiave").value = "";
  $("chiave").placeholder = d.attivo ? "Salvata sul PC · lascia vuoto per mantenerla" : "Incolla la chiave qui";
  $("campo-modello").hidden = ["GitHub","n8n"].includes($("fornitore").value);
  $("modello").value = d.modello;
}
function collega(dati) {
  collegamenti = dati;
  const precedente = $("fornitore").value;
  $("fornitore").replaceChildren();
  $("provider").replaceChildren(new Option("Locale · Letta e Qwen", "locale"));
  for (const [nome, d] of Object.entries(dati)) {
    $("fornitore").add(new Option(nome + (d.attivo ? " · salvato" : ""), nome));
    if (d.attivo && d.modello && !["GitHub","n8n"].includes(nome)) {
      $("provider").add(new Option(nome + " · " + d.modello, nome));
    }
  }
  if (precedente) $("fornitore").value = precedente;
  configurazione();
}
$("fornitore").onchange = configurazione;

function riga(testo, autore) {
  const nodo = document.createElement("article");
  if (autore === "Tu") nodo.className = "mio";
  const titolo = document.createElement("strong");
  titolo.textContent = autore;
  nodo.append(titolo, document.createTextNode(testo));
  $("dialogo").append(nodo);
  $("dialogo").scrollTop = $("dialogo").scrollHeight;
  return nodo;
}
let aggiornamento;
async function stato(inizio = false) {
  try {
    const d = await richiesta("api");
    $("motore").textContent = stati[d.motore];
    $("attiva").hidden = d.motore !== "spento";
    $("link-n8n").hidden = !d.n8n;
    $("servizio").replaceChildren(...d.servizi.map(nome => new Option(nome, nome)));
    if (inizio) {
      collega(d.collegamenti);
      for (const voce of d.cronologia) {
        riga(voce.domanda, "Tu");
        riga(voce.testo, voce.ai || "Sofa");
      }
    }
    clearTimeout(aggiornamento);
    if (!["spento", "pronto"].includes(d.motore)) aggiornamento = setTimeout(() => stato(), 15000);
  } catch { $("motore").textContent = "Stato non disponibile. Ricarica il Pannello."; }
}
function approva(invii) {
  const p = $("provider");
  return p.value === "locale" || confirm("Inviare " + invii + " a " + p.selectedOptions[0].textContent +
    "? I dati usciranno dal PC. Possono applicarsi costi API.");
}

async function invia(testo, conferma = "", provider = "locale", progetta = false, attiva = false) {
  if (attesa || (!testo && !conferma)) return;
  $("progetta").disabled = true;
  sezione("chat");
  attesa = true;
  $("dialogo").querySelectorAll("button").forEach(b => b.remove());
  document.querySelectorAll("#chat button,[data-azione],[data-testo]").forEach(b => b.disabled = true);
  riga(testo || (attiva ? "Crea e attiva in n8n" : "Confermo"), "Tu");
  const lavoro = riga("Attendi… La prima risposta AI può richiedere qualche minuto.", "Sofa");
  try {
    const corpo = {testo, conferma, provider, progetta, attiva};
    let dati = await richiesta("api", {...corpo, solo_locale: provider !== "locale"});
    if (dati.richiede_provider) {
      if (!confirm("Inviare il messaggio a " + provider + "? Il provider può ricevere estratti della guida pubblica " +
                   "di Sofa. Potrebbero esserci costi API.")) {
        lavoro.remove();
        if (!progetta && !$("domanda").value) $("domanda").value = testo;
        riga("Messaggio non inviato al provider.", "Sofa");
        return;
      }
      dati = await richiesta("api", corpo);
    }
    lavoro.remove();
    const voce = riga(dati.testo, dati.ai || "Sofa");
    function azione(etichetta, click) {
      const b = document.createElement("button");
      b.textContent = etichetta;
      b.onclick = click;
      voce.append(b);
    }
    if (dati.progetto) {
      $("piano").value = testo;
      azione("Modifica richiesta", () => { sezione("pc"); $("piano").focus(); });
      if (dati.conferma) azione("Salva bozza", () => invia("", dati.conferma));
      if (dati.attivabile) azione("Crea e attiva in n8n", () => invia("", dati.conferma, "locale", false, true));
    } else if (dati.conferma) {
      azione("Conferma", () => invia("", dati.conferma));
    }
    const dialogo = $("dialogo");
    dialogo.scrollTop = dati.progetto
      ? dialogo.scrollTop + voce.getBoundingClientRect().top - dialogo.getBoundingClientRect().top - 8
      : dialogo.scrollHeight;
  } catch (e) {
    lavoro.remove();
    riga(e.message, "Sofa");
    if (testo && !conferma && !progetta && !$("domanda").value) $("domanda").value = testo;
    if (provider === "locale" && !conferma) stato();
  } finally {
    attesa = false;
    $("progetta").disabled = false;
    document.querySelectorAll("#chat button,[data-azione],[data-testo]").forEach(b => b.disabled = false);
  }
}
$("progetta").onclick = () => {
  const testo = $("piano").value.trim();
  if (!testo) { $("piano").focus(); return; }
  if (!attesa) invia(testo, "", $("provider").value, true);
};
$("scrivi").onsubmit = e => {
  e.preventDefault();
  if (attesa) return;
  invia($("domanda").value.trim(), "", $("provider").value);
  $("domanda").value = "";
};
document.querySelectorAll("[data-testo]").forEach(b => b.onclick = () => invia(b.dataset.testo));
document.querySelectorAll("[data-azione]").forEach(b => b.onclick = () => {
  const azione = b.dataset.azione;
  invia(azione + " " + $(azione === "Riavvia" ? "servizio" : "modulo").value);
});

function operazione(id, funzione) {
  $(id).onclick = async () => {
    $("esito").textContent = "Operazione in corso…";
    const campi = document.querySelectorAll("#codice button,#codice input,#codice textarea,#chiavi button,#chiavi select");
    campi.forEach(c => c.disabled = true);
    try { $("esito").textContent = await funzione() || ""; }
    catch (e) { $("esito").textContent = e.message; }
    finally { campi.forEach(c => c.disabled = false); }
  };
}
for (const id of ["salva", "rimuovi"]) operazione(id, async () => {
  const nome = $("fornitore").value, rimuovi = id === "rimuovi";
  if (rimuovi && !confirm("Rimuovere la chiave di " + nome + " dal PC?")) return;
  const chiave = $("chiave").value;
  $("chiave").value = "";
  collega(await richiesta("chiavi", {nome, chiave, modello: $("campo-modello").hidden ? "" : $("modello").value, rimuovi}));
  return rimuovi ? "Chiave rimossa." : "Salvato sul PC. Il servizio verificherà la chiave al primo utilizzo.";
});

function file() {
  return {repo: $("repo").value.trim(), percorso: $("percorso").value.trim(), versione,
    richiesta: $("richiesta").value, contenuto: $("contenuto").value, provider: $("provider").value};
}
function invalida() { $("revisione").hidden = true; token = ""; }
$("contenuto").oninput = invalida;
$("percorso").oninput = $("repo").oninput = () => { invalida(); $("editor").hidden = true; versione = ""; };
operazione("leggi", async () => {
  invalida();
  const {repo, percorso} = file();
  const d = await richiesta("leggi", {repo, percorso});
  versione = d.versione;
  $("contenuto").value = d.contenuto;
  $("editor").hidden = false;
  return "Caricato da " + d.base + " · " + versione.slice(0,7);
});
operazione("suggerisci", async () => {
  if (!approva("il sorgente, il percorso e la richiesta")) return;
  invalida();
  $("contenuto").value = (await richiesta("suggerisci", file())).contenuto;
  return "Proposta generata. Controlla il file completo, potrebbe essere troncato.";
});
operazione("confronta", async () => {
  invalida();
  const d = await richiesta("confronta", file());
  $("diff").textContent = d.diff;
  token = d.conferma;
  $("revisione").hidden = false;
  return "Base · " + d.base + ". Nessuna modifica inviata.";
});
operazione("pubblica", async () => {
  if (!token || !confirm("Creare un nuovo ramo e una PR in bozza su " + file().repo +
      "? Le automazioni GitHub potrebbero avviarsi.")) return;
  const conferma = token;
  invalida();
  const d = await richiesta("pubblica", {conferma});
  const link = document.createElement("a");
  link.href = d.url;
  link.textContent = "Apri la pull request su GitHub";
  link.target = "_blank";
  link.rel = "noopener";
  $("editor").append(link);
  return "Bozza creata. Nessun merge eseguito.";
});
stato(true);
