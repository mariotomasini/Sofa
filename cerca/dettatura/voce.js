"use strict";
(() => {
  const el = id => document.getElementById(id);
  const chat = window.chatSofa, campo = el(chat ? "domanda" : "testo"), micro = el("microfono");
  const stato = el("audio-stato"), file = el("audio-file");
  const diretta = !!(window.isSecureContext && navigator.mediaDevices?.getUserMedia && window.MediaRecorder);
  let contesto, lettore, registratore, corrente, dialogo = false, pausa = false;
  const messaggio = testo => { stato.textContent = testo; };
  function aiuto() {
    messaggio("Il microfono richiede HTTPS. Puoi importare un audio o usare la dettatura della tastiera. ");
    if (chat) {
      const link = document.createElement("a");
      link.href = "/dettatura/";
      link.textContent = "Dettatura";
      const attiva = document.createElement("button");
      attiva.textContent = "Configura HTTPS con Tailscale";
      attiva.onclick = () => {
        if (chat.pronta()) { messaggio(""); chat.invia("Attiva HTTPS voce"); }
      };
      stato.append(link, " ", attiva);
    }
  }
  function contestoAudio() {
    if (!contesto || contesto.state === "closed") contesto = new (window.AudioContext || window.webkitAudioContext)();
    return contesto.resume();
  }
  function arresta() {
    corrente?.abort();
    corrente = null;
    if (lettore) lettore.stop();
    lettore = null;
    if (registratore?.state === "recording") registratore.stop();
    registratore?.stream.getTracks().forEach(t => t.stop());
    registratore = null;
    micro.classList.remove("attivo");
    micro.disabled = false;
    micro.setAttribute("aria-label", diretta ? "Detta un messaggio" : "Importa audio");
    if (chat) {
      el("interrompi").disabled = true;
      el("scrivi").hidden = false;
    } else {
      el("ascolta").textContent = "Ascolta";
      el("importa").disabled = false;
    }
  }
  function termina() {
    arresta();
    dialogo = pausa = false;
    if (chat) {
      el("turno").hidden = true;
      el("parliamo").setAttribute("aria-pressed", "false");
      el("pausa").textContent = "Pausa";
    }
    messaggio("");
  }
  window.voceSofa = {termina};
  function sessione() {
    arresta();
    corrente = new AbortController();
    return corrente.signal;
  }
  function errore(e, segnale) {
    if (segnale.aborted) return;
    termina();
    messaggio(e.name === "NotAllowedError" ? "Consenti il microfono nelle impostazioni del browser." :
      e.name === "NotFoundError" ? "Microfono non disponibile." : e.message || "Audio non disponibile.");
  }
  async function invia(percorso, corpo, segnale) {
    const r = await fetch("/dettatura/" + percorso, {method:"POST", headers:{"X-Sofa-Audio":"1"},
      body:corpo, signal:segnale, cache:"no-store"});
    if (!r.ok) {
      const dettaglio = await r.json().catch(() => ({}));
      throw Error(dettaglio.errore || "Servizio vocale non disponibile. Riprova fra poco.");
    }
    return r;
  }
  async function leggi(testo, segnale) {
    const semplice = testo.replace(/[\x60*_#]/g, "").trim();
    // Segmenti brevi per cominciare la riproduzione senza attendere la risposta intera.
    const parti = semplice.match(/[\s\S]{1,520}(?:\s|$)|[\s\S]{1,520}/g) || [];
    for (const parte of parti) {
      if (!parte.trim()) continue;
      const r = await invia("parla", parte, segnale);
      const audio = await contesto.decodeAudioData(await r.arrayBuffer());
      if (segnale.aborted) return;
      await new Promise(resolve => {
        lettore = contesto.createBufferSource();
        lettore.buffer = audio;
        lettore.connect(contesto.destination);
        lettore.onended = resolve;
        lettore.start();
      });
      if (segnale.aborted) return;
      lettore = null;
    }
  }
  async function ascolta(testo) {
    if (dialogo || registratore) return;
    if (corrente) { termina(); return; }
    if (!testo.trim()) return;
    const segnale = sessione();
    try {
      await contestoAudio();
      messaggio("Piper · Lettura in corso…");
      if (!chat) el("ascolta").textContent = "Ferma";
      micro.disabled = true;
      await leggi(testo, segnale);
      if (!segnale.aborted) termina();
    } catch (e) { errore(e, segnale); }
  }
  function registra(stream, segnale, automatico) {
    return new Promise((resolve, reject) => {
      const parti = [];
      const rec = new MediaRecorder(stream);
      registratore = rec;
      let analizzatore, sorgente;
      if (automatico) {
        sorgente = contesto.createMediaStreamSource(stream);
        analizzatore = contesto.createAnalyser();
        analizzatore.fftSize = 1024;
        sorgente.connect(analizzatore);
      }
      const campioni = new Uint8Array(1024);
      const inizio = performance.now();
      let parlato = 0, ultimo = inizio;
      const timer = setInterval(() => {
        if (rec.state !== "recording") return;
        const ora = performance.now(), durata = (ora - inizio) / 1000;
        if (segnale.aborted || durata >= (automatico ? 60 : chat ? 100 : 295)) { rec.stop(); return; }
        messaggio((automatico ? "Ti ascolto" : "Registrazione") + " · " + Math.floor(durata) + " s");
        if (!automatico) return;
        analizzatore.getByteTimeDomainData(campioni);
        let energia = 0;
        for (const x of campioni) energia += (x - 128) ** 2;
        if (Math.sqrt(energia / campioni.length) > 2.5) { ultimo = ora; parlato++; }
        if (parlato >= 3 && ora - ultimo > 1450) rec.stop();
        else if (durata > 18 && parlato < 3) { rec.stop(); reject(Error("Non ho sentito la voce. Microfono spento.")); }
      }, 100);
      rec.ondataavailable = e => { if (e.data.size) parti.push(e.data); };
      rec.onerror = () => reject(Error("Registrazione interrotta."));
      rec.onstop = () => {
        clearInterval(timer);
        sorgente?.disconnect();
        stream.getTracks().forEach(t => t.stop());
        resolve(new Blob(parti, {type:rec.mimeType || "audio/webm"}));
      };
      try { rec.start(); }
      catch (e) { clearInterval(timer); reject(e); }
    });
  }
  function controlli(testo, attivo) {
    if (!chat || !dialogo) return;
    el("interrompi").textContent = testo;
    el("interrompi").disabled = !attivo;
    el("scrivi").hidden = true;
  }
  async function ciclo(audio) {
    if (chat && !chat.pronta()) { messaggio("Attendi la risposta in corso."); return; }
    const segnale = sessione(), automatico = dialogo;
    try {
      micro.disabled = true;
      if (!chat) el("importa").disabled = true;
      if (!audio) {
        controlli("Fine frase", false);
        if (automatico) await contestoAudio();
        if (segnale.aborted) return;
        const stream = await navigator.mediaDevices.getUserMedia({audio:{echoCancellation:true, noiseSuppression:true}});
        if (segnale.aborted) { stream.getTracks().forEach(t => t.stop()); return; }
        micro.classList.add("attivo");
        micro.setAttribute("aria-label", "Ferma dettatura");
        micro.disabled = false;
        controlli("Fine frase", true);
        audio = await registra(stream, segnale, automatico);
      }
      if (segnale.aborted) return;
      registratore = null;
      micro.classList.remove("attivo");
      micro.disabled = true;
      controlli("Trascrivo…", false);
      if (audio.size > 24 * 1024 * 1024) throw Error("Scegli un audio fino a 24 MiB.");
      messaggio("Whisper · Trascrizione in italiano…");
      const r = await invia("trascrivi", audio, segnale);
      const {testo} = await r.json();
      if (segnale.aborted) return;
      if (!automatico || campo.value || !chat.pronta()) {
        campo.value = [campo.value.trimEnd(), testo].filter(Boolean).join(chat ? " " : "\n");
        campo.dispatchEvent(new Event("input"));
        termina();
        if (chat && campo.value.length > campo.maxLength) messaggio("Testo lungo. Dividilo in più messaggi.");
        else messaggio(chat ? "Controlla il testo e premi Invia." : "Trascrizione pronta.");
        return;
      }
      if (testo.length > campo.maxLength) {
        campo.value = testo;
        campo.dispatchEvent(new Event("input"));
        throw Error("Testo lungo. Dividilo in più messaggi.");
      }
      controlli("Rispondo…", false);
      messaggio("Sofa sta rispondendo…");
      const risposta = await chat.invia(testo);
      if (segnale.aborted) return;
      if (!risposta) { termina(); return; }
      messaggio("Piper · Risposta vocale");
      controlli(risposta.conferma ? "Ferma voce" : "Salta voce", true);
      await leggi(risposta.testo, segnale);
      if (segnale.aborted) return;
      if (risposta.conferma) { termina(); messaggio("Verifica la proposta e conferma sullo schermo."); return; }
      ciclo();
    } catch (e) { errore(e, segnale); }
  }
  micro.disabled = false;
  micro.onclick = () => {
    if (registratore?.state === "recording") registratore.stop();
    else if (!diretta) { aiuto(); file.click(); }
    else ciclo();
  };
  file.onchange = () => {
    const audio = file.files[0];
    file.value = "";
    if (audio) ciclo(audio);
  };
  addEventListener("pagehide", termina);
  document.addEventListener("visibilitychange", () => { if (document.hidden && corrente) termina(); });
  if (chat) {
    const avvia = el("parliamo");
    avvia.disabled = false;
    avvia.onclick = () => {
      if (dialogo) { termina(); return; }
      if (!diretta) { aiuto(); return; }
      if (!chat.pronta() || campo.value.trim() || corrente) {
        messaggio("Completa prima il messaggio in corso."); return;
      }
      dialogo = true;
      el("turno").hidden = false;
      avvia.setAttribute("aria-pressed", "true");
      ciclo();
    };
    el("termina").onclick = termina;
    el("pausa").onclick = () => {
      if (pausa && !chat.pronta()) return;
      pausa = !pausa;
      el("pausa").textContent = pausa ? "Riprendi" : "Pausa";
      if (pausa) { arresta(); controlli("In pausa", false); messaggio("Microfono spento."); }
      else ciclo();
    };
    el("interrompi").onclick = () => {
      if (registratore?.state === "recording") registratore.stop();
      else if (el("interrompi").textContent === "Ferma voce") {
        termina();
        messaggio("Verifica la proposta e conferma sullo schermo.");
      } else if (corrente) { arresta(); ciclo(); }
    };
    el("menu").addEventListener("click", termina);
    el("dialogo").addEventListener("click", e => {
      const b = e.target.closest(".leggi-voce");
      if (b) ascolta(b.dataset.testo);
    });
  } else {
    if (!diretta) aiuto();
    else messaggio("Tocca il microfono per iniziare. Toccalo di nuovo per fermarti.");
    el("importa").onclick = () => file.click();
    el("ascolta").onclick = () => ascolta(campo.value);
    el("copia").onclick = async () => {
      campo.select();
      try { await navigator.clipboard.writeText(campo.value); messaggio("Testo copiato."); }
      catch { messaggio(document.execCommand("copy") ? "Testo copiato." : "Testo selezionato. Scegli Copia."); }
    };
    el("scarica").onclick = () => {
      const a = document.createElement("a");
      a.download = "Dettatura.txt";
      a.href = URL.createObjectURL(new Blob([campo.value], {type:"text/plain;charset=utf-8"}));
      a.click();
      setTimeout(() => URL.revokeObjectURL(a.href), 5000);
    };
  }
})();
