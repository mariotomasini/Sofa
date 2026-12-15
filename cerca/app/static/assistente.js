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

function configurazione() {
  const d = collegamenti[$("fornitore").value];
  $("chiave").value = "";
  $("chiave").placeholder = d.attivo ? "Salvata sul PC · lascia vuoto per mantenerla" : "Incolla la chiave qui";
  $("campo-modello").hidden = ["GitHub","n8n"].includes($("fornitore").value);
  $("modello").value = d.modello;
}
function collega(dati) {
  const modello = $("provider").value;
  collegamenti = dati;
  const precedente = $("fornitore").value;
  $("fornitore").replaceChildren();
  $("provider").replaceChildren(new Option("Qwen locale", "locale"));
  for (const [nome, d] of Object.entries(dati)) {
    $("fornitore").add(new Option(nome + (d.attivo ? " · salvato" : ""), nome));
    if (d.attivo && d.modello && !["GitHub","n8n"].includes(nome)) {
      $("provider").add(new Option(nome, nome));
    }
  }
  seleziona(modello);
  $("provider").hidden = !$("chiavi").hidden || $("provider").length < 2;
  if (precedente) $("fornitore").value = precedente;
  configurazione();
}
$("fornitore").onchange = configurazione;

let chat = "", titolo = "", prima = 0, aggiornamento;
const mobile = matchMedia("(max-width:820px)");
const bozze = new Map();
const log = $("dialogo"), campo = $("domanda");
function menu(aperto) {
  $("laterale").classList.toggle("aperto", aperto);
  $("velo").hidden = !aperto;
  $("menu").setAttribute("aria-expanded", String(aperto));
  document.querySelector("main").inert = aperto;
  if (aperto) $("chiudi").focus();
}
$("menu").onclick = () => menu(true);
$("velo").onclick = $("chiudi").onclick = () => { menu(false); $("menu").focus(); };
mobile.onchange = () => menu(false);
document.addEventListener("keydown", e => {
  if (e.key === "Escape" && !$("velo").hidden) $("chiudi").click();
});
function sezione(id) {
  menu(false);
  $("parliamo").hidden = id !== "chat";
  if (id !== "chat") window.voceSofa?.termina();
  document.querySelectorAll("section").forEach(s => s.hidden = s.id !== id);
  $("torna").hidden = id === "chat";
  $("provider").hidden = id === "chiavi" || $("provider").length < 2;
  $("titolo").textContent = id === "chat" ? titolo : id === "codice" ? "Coding" : "Chiavi e modelli";
  $("esito").textContent = "";
  if (id === "chat") dimensiona();
}
$("torna").onclick = () => sezione("chat");
document.querySelectorAll("[data-sezione]").forEach(b => b.onclick = () => sezione(b.dataset.sezione));
function seleziona(nome) {
  $("provider").value = nome || "locale";
  if (!$("provider").value) $("provider").value = "locale";
  preparaInvio();
}
function preparaInvio() {
  const provider = $("provider").value;
  $("allegati").open = false;
  $("risultato").checked = $("condividi").checked = false;
  $("allegati").hidden = provider === "locale" || ($("risultato").parentNode.hidden && $("condividi").parentNode.hidden);
  $("destinazione").textContent = "Includi nel prossimo invio a " + provider;
  $("suggerisci").textContent = "Proponi modifica con " + (provider === "locale" ? "Qwen locale" : provider);
}
$("provider").onchange = preparaInvio;
document.addEventListener("click", e => {
  if (!$("allegati").contains(e.target)) $("allegati").open = false;
});
$("allegati").onkeydown = e => {
  if (e.key === "Escape") $("allegati").open = false;
};
function dimensiona() {
  campo.style.height = "auto";
  campo.style.height = campo.scrollHeight + "px";
  $("scrivi").querySelector("[type=submit]").disabled = attesa || !chat || campo.value.length > campo.maxLength || !campo.value.trim();
}
function blocca(valore) {
  attesa = valore;
  $("allegati").inert = attesa;
  document.querySelectorAll(".nuova,nav button,#progetto button,article button,#provider,[data-sezione]")
    .forEach(b => b.disabled = attesa);
  dimensiona();
}
function elenco(d) {
  $("risultato").value = d.ultimo_risultato || 0;
  $("risultato").parentNode.hidden = !d.ultimo_risultato;
  $("condividi").parentNode.hidden = !d.ha_appunti;
  preparaInvio();
  $("elenco").replaceChildren();
  for (const voce of d.conversazioni) {
    const r = document.createElement("div");
    const b = document.createElement("button"), nome = document.createElement("span");
    nome.textContent = b.title = voce.titolo || "Nuova chat";
    b.append(nome);
    b.onclick = () => apri(voce.id);
    r.append(b);
    if (voce.id === chat) {
      titolo = voce.titolo || "Assistente";
      $("titolo").textContent = titolo;
      r.className = "attiva";
      b.setAttribute("aria-current", "page");
      const modifica = document.createElement("button");
      modifica.className = "icona";
      modifica.setAttribute("aria-label", "Rinomina conversazione");
      modifica.innerHTML = '<svg><path d="M5 15L17 3l4 4L9 19l-5 1zM14 6l4 4"/></svg>';
      modifica.onclick = async () => {
        const nome = prompt("Titolo della conversazione", voce.titolo)?.trim();
        if (!nome || attesa) return;
        blocca(true);
        try {
          elenco(await richiesta("conversazioni", {chat, titolo:nome}));
          sezione("chat");
        }
        catch (e) { alert(e.message); }
        finally { blocca(false); }
      };
      r.append(modifica);
    }
    $("elenco").append(r);
  }
  $("progetto").hidden = !d.in_corso;
  if (d.in_corso) {
    const domanda = d.in_corso.domanda;
    $("riprendi").textContent = domanda ? "n8n · Riprendi la domanda" : "n8n · Rivedi piano";
    $("riprendi").onclick = () => {
      if (!domanda) return invia("Rivedi piano");
      const voce = Array.from(log.querySelectorAll("article")).reverse().find(a => a.textContent.endsWith(domanda));
      if (voce) voce.scrollIntoView({block:"center"});
      else alert(domanda);
      campo.focus({preventScroll:true});
    };
  }
}
$("annulla").onclick = () => invia("Annulla");
function riga(testo, autore) {
  const nodo = document.createElement("article");
  if (autore === "Tu") {
    nodo.className = "mio";
    const span = document.createElement("span");
    span.textContent = testo;
    nodo.append(span);
  } else {
    const titolo = document.createElement("strong");
    titolo.textContent = autore;
    if (testo !== "Un momento…") {
      const leggi = document.createElement("button");
      leggi.className = "leggi-voce";
      leggi.setAttribute("aria-label", "Ascolta o ferma la risposta");
      leggi.dataset.testo = testo;
      leggi.innerHTML = '<svg viewBox="0 0 24 24"><path d="M3 9h4l5-4v14l-5-4H3zM16 9q3 3 0 6M19 6q6 6 0 12"/></svg>';
      titolo.append(leggi);
    }
    const link = testo.match(/\n(https:\/\/[a-z0-9-]+\.[a-z0-9-]+\.ts\.net:8443\/assistente\/)$/);
    if (link && testo.startsWith("Ultimo collegamento privato verificato")) {
      const apri = document.createElement("a");
      apri.href = link[1];
      apri.textContent = link[1];
      nodo.append(titolo, document.createTextNode(testo.slice(0, link.index + 1)), apri);
    } else nodo.append(titolo, document.createTextNode(testo));
  }
  return nodo;
}
function cronologia(righe) {
  const blocco = document.createDocumentFragment();
  for (const r of righe) blocco.append(riga(r.domanda, "Tu"), riga(r.testo, r.ai || "Sofa"));
  $("precedenti").after(blocco);
  prima = righe[0]?.id;
  $("precedenti").hidden = righe.length < 40;
}
$("precedenti").onclick = async () => {
  const id = chat;
  $("precedenti").disabled = true;
  try {
    const d = await richiesta("cronologia?chat=" + id + "&prima=" + prima);
    if (id !== chat) return;
    const ancora = log.querySelector("article"), y = ancora.getBoundingClientRect().top;
    cronologia(d.cronologia);
    log.scrollTop += ancora.getBoundingClientRect().top - y;
  } catch (e) { alert(e.message); }
  finally { $("precedenti").disabled = false; }
};
function motore(stato) {
  clearTimeout(aggiornamento);
  $("motore").textContent = stati[stato];
  if (!["spento","pronto"].includes(stato)) aggiornamento = setTimeout(async () => {
    try { motore((await richiesta("api?chat=" + chat)).motore); }
    catch { $("motore").textContent = "Stato non disponibile."; }
  }, 15000);
}
async function apri(id, iniziale = false) {
  if (attesa) return;
  if (id === "" && chat && !$("inizio").hidden && !campo.value) {
    sezione("chat");
    campo.focus();
    return;
  }
  blocca(true);
  try {
    if (id === "") id = (await richiesta("conversazioni", {})).chat;
    let d;
    try { d = await richiesta("api?chat=" + encodeURIComponent(id)); }
    catch (e) {
      if (!iniziale || id === "principale") throw e;
      d = await richiesta("api");
    }
    if (chat) bozze.set(chat, {testo:campo.value, modello:$("provider").value});
    window.voceSofa?.termina();
    chat = d.chat;
    try { localStorage.setItem("sofa.chat", chat); } catch {}
    campo.value = bozze.get(chat)?.testo || "";
    collega(d.collegamenti);
    seleziona(bozze.get(chat)?.modello || d.in_corso?.provider || d.conversazioni.find(c => c.id === chat).provider);
    $("link-n8n").href = d.n8n ? "/n8n" : "/impostazioni/";
    motore(d.motore);
    elenco(d);
    log.querySelectorAll("article").forEach(a => a.remove());
    $("inizio").hidden = !!d.cronologia.length;
    cronologia(d.cronologia);
    sezione("chat");
    log.scrollTop = log.scrollHeight;
  } catch (e) { alert(e.message); }
  finally { blocca(false); }
}
document.querySelectorAll(".nuova").forEach(b => b.onclick = () => apri(""));
async function invia(testo, conferma = "", attiva = false) {
  if (!chat || attesa || (!testo && !conferma)) return;
  blocca(true);
  const provider = $("provider").value;
  $("inizio").hidden = true;
  const mia = riga(testo || (attiva ? "Crea e attiva in n8n" : "Confermo"), "Tu");
  const lavoro = riga("Un momento…", "Sofa");
  log.append(mia, lavoro);
  log.scrollTop = log.scrollHeight;
  try {
    const corpo = {chat, testo, conferma, provider, attiva,
      condividi_appunti:$("condividi").checked,
      condividi_risultato:$("risultato").checked ? Number($("risultato").value) : 0};
    preparaInvio();
    const d = await richiesta("api", corpo);
    log.querySelectorAll("article button:not(.leggi-voce)").forEach(b => b.remove());
    elenco(d);
    const voce = riga(d.testo, d.ai || "Sofa");
    lavoro.replaceWith(voce);
    function azione(etichetta, attiva) {
      const b = document.createElement("button");
      b.textContent = etichetta;
      if (attiva) b.className = "primario";
      b.onclick = () => invia("", d.conferma, attiva);
      voce.append(b);
    }
    if (d.conferma) azione(d.progetto ? "Salva bozza" : "Conferma", false);
    if (d.attivabile) azione("Crea e attiva in n8n", true);
    voce.scrollIntoView({block:"start"});
    return d;
  } catch (e) {
    lavoro.replaceWith(riga(e.message, "Sofa"));
    if (!campo.value && !conferma) campo.value = testo;
    log.scrollTop = log.scrollHeight;
  } finally { lavoro.remove(); blocca(false); }
}
campo.oninput = dimensiona;
campo.onkeydown = e => {
  if (e.key === "Enter" && !e.shiftKey && !e.isComposing && !mobile.matches) {
    e.preventDefault();
    $("scrivi").requestSubmit();
  }
};
$("scrivi").onsubmit = e => {
  e.preventDefault();
  if (attesa || !chat || campo.value.length > campo.maxLength || !campo.value.trim()) return;
  const testo = campo.value.trim();
  campo.value = "";
  invia(testo);
};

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
window.chatSofa = {
  invia, id: () => chat, pronta: () => !!chat && !attesa && !$("chat").hidden && $("velo").hidden
};
let iniziale = "principale";
try { iniziale = localStorage.getItem("sofa.chat") || iniziale; } catch {}
apri(iniziale, true);
