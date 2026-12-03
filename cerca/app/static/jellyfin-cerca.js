/* mediabox — Cerca dentro Jellyfin.
   Nella pagina di ricerca di Jellyfin aggiunge, sotto i risultati della libreria, i film e le
   serie che non hai, con "Scarica" / "Segui la serie". Lo aggiunge Cerca alla pagina di Jellyfin
   (cerca/app/in_jellyfin.py). Non tocca nient'altro di Jellyfin: se qualcosa non va, sparisce. */
(function () {
  "use strict";
  if (window.__mediaboxCerca) return;
  window.__mediaboxCerca = true;

  var ID = "mediabox-cerca";
  var ultima = "";
  var attesa = null;
  var richiesta = 0;
  var nodo = null;  // la sezione: Jellyfin a volte ridisegna la pagina e la stacca

  var STILE =
    "#" + ID + "{margin:2em 3.3% 3em;font-size:1rem}" +
    "#" + ID + " h2{font-size:1.25em;font-weight:600;margin:0 0 .3em}" +
    "#" + ID + " .mb-nota{opacity:.7;margin:0 0 1em;font-size:.9em}" +
    "#" + ID + " .mb-riga{display:flex;gap:1em;overflow-x:auto;padding-bottom:.6em;scroll-snap-type:x proximity}" +
    "#" + ID + " .mb-carta{flex:0 0 9.5em;scroll-snap-align:start}" +
    "#" + ID + " .mb-carta img{width:100%;aspect-ratio:2/3;object-fit:cover;border-radius:.4em;background:#222;display:block}" +
    "#" + ID + " .mb-titolo{margin:.45em 0 .1em;font-size:.92em;line-height:1.25;overflow:hidden;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical}" +
    "#" + ID + " .mb-anno{opacity:.6;font-size:.82em;margin:0 0 .45em}" +
    "#" + ID + " button{width:100%;min-height:2.6em;border:0;border-radius:.4em;cursor:pointer;font:inherit;font-size:.88em;font-weight:600;background:#f0b35b;color:#1a1714}" +
    "#" + ID + " button:focus{outline:2px solid #fff;outline-offset:2px}" +
    "#" + ID + " button:disabled{background:#3a3a3a;color:#bbb;cursor:default}" +
    "#" + ID + " .mb-esito{font-size:.8em;opacity:.85;margin:.4em 0 0;line-height:1.3}" +
    "#" + ID + " a{color:#f0b35b}";

  function esc(t) {
    return String(t == null ? "" : t).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }

  function paginaRicerca() {
    return /^#!?\/search/i.test(location.hash);
  }

  // il testo cercato: dall'indirizzo (?query=…) o dal campo di ricerca visibile
  function testoCercato() {
    var m = location.hash.match(/[?&]query=([^&]*)/);
    if (m) {
      try { return decodeURIComponent(m[1].replace(/\+/g, " ")).trim(); } catch (e) { /* indirizzo strano */ }
    }
    var campi = document.querySelectorAll(".searchfields-txtSearch, #searchTextInput, input[type=search]");
    for (var i = 0; i < campi.length; i++) {
      if (campi[i].offsetParent !== null) return (campi[i].value || "").trim();
    }
    return "";
  }

  // dove mettere la sezione: in fondo alla pagina di ricerca visibile
  function contenitore() {
    var pagine = document.querySelectorAll(".page:not(.hide)");
    for (var i = pagine.length - 1; i >= 0; i--) {
      var risultati = pagine[i].querySelector(".searchResults");
      if (risultati) return risultati.parentNode;
      if (pagine[i].querySelector(".searchfields-txtSearch, #searchTextInput, input[type=search]")) return pagine[i];
    }
    return document.querySelector("#reactRoot .page, .mainAnimatedPages, main") || null;
  }

  function sezione() {
    var s = nodo;
    var dove = contenitore();
    if (!dove) return null;
    if (!s) {
      if (!document.getElementById(ID + "-stile")) {
        var st = document.createElement("style");
        st.id = ID + "-stile";
        st.textContent = STILE;
        document.head.appendChild(st);
      }
      s = document.createElement("section");
      s.id = ID;
      s.setAttribute("aria-live", "polite");
      nodo = s;
    }
    if (s.parentNode !== dove) dove.appendChild(s);
    return s;
  }

  function togli() {
    if (nodo) nodo.remove();
    nodo = null;
  }

  function carta(t) {
    var dati = esc(JSON.stringify(t));
    var etichetta = t.serie ? "Segui la serie" : "Scarica";
    return '<div class="mb-carta">' +
      '<img loading="lazy" alt="" src="' + esc(t.poster) + '">' +
      '<p class="mb-titolo">' + esc(t.titolo) + "</p>" +
      '<p class="mb-anno">' + esc(t.anno || (t.serie ? "Serie" : "Film")) + (t.anno && t.serie ? " · Serie" : "") + "</p>" +
      '<button type="button" data-mb="' + dati + '">' + etichetta + "</button>" +
      '<p class="mb-esito"></p></div>';
  }

  function disegna(dati, q) {
    var s = sezione();
    if (!s) return;
    var titoli = (dati.film || []).concat(dati.serie || []);
    if (!titoli.length) { togli(); return; }
    s.innerHTML = "<h2>Non è in libreria? Da Cerca</h2>" +
      '<p class="mb-nota">Risultati per “' + esc(q) + "”: premi Scarica e arriva in Jellyfin da solo.</p>" +
      '<div class="mb-riga">' + titoli.map(carta).join("") + "</div>";
  }

  function avviso(html) {
    var s = sezione();
    if (s) s.innerHTML = "<h2>Da Cerca</h2><p class=\"mb-nota\">" + html + "</p>";
  }

  function cerca(q) {
    var mia = ++richiesta;
    fetch("/api/jellyfin/cerca?q=" + encodeURIComponent(q), { credentials: "same-origin" })
      .then(function (r) {
        if (mia !== richiesta) return null;
        if (r.status === 401) {
          avviso('Per scaricare da qui apri <a href="/chi-guarda">Cerca</a> una volta e scegli chi guarda.');
          return null;
        }
        return r.ok ? r.json() : null;
      })
      .then(function (d) { if (d && mia === richiesta && paginaRicerca()) disegna(d, q); })
      .catch(function () { /* Cerca non risponde: niente sezione */ });
  }

  function invia(t) {
    var url = t.serie ? "/api/serie/segui" : "/api/scarica/auto";
    var corpo = t.serie
      ? { nome: t.titolo, titolo: t.titolo_originale || t.titolo, tvdb: t.tvdb || null, tmdb: t.tmdb || null, imdb: t.imdb || "" }
      : { tmdb_id: t.id };
    return fetch(url, {
      method: "POST", credentials: "same-origin",
      headers: { "Content-Type": "application/json" }, body: JSON.stringify(corpo),
    }).then(function (r) {
      return r.json().catch(function () { return {}; }).then(function (d) {
        if (!r.ok) throw new Error(d.errore || "Non è andata: riprova tra poco.");
        return d.messaggio || "Fatto!";
      });
    });
  }

  document.addEventListener("click", function (e) {
    var b = e.target.closest && e.target.closest("#" + ID + " button[data-mb]");
    if (!b) return;
    e.preventDefault();
    e.stopPropagation();
    var esito = b.parentNode.querySelector(".mb-esito");
    var t;
    try { t = JSON.parse(b.getAttribute("data-mb")); } catch (err) { return; }
    b.disabled = true;
    b.textContent = "Un attimo…";
    invia(t).then(function (msg) {
      b.textContent = t.serie ? "La seguo" : "Nei download";
      esito.textContent = msg;
    }, function (err) {
      b.disabled = false;
      b.textContent = t.serie ? "Segui la serie" : "Scarica";
      esito.textContent = err.message;
    });
  }, true);

  // Jellyfin cambia pagina senza ricaricare: controllo spesso, chiedo a Cerca solo quando
  // il testo resta uguale per mezzo secondo
  function controlla() {
    if (!paginaRicerca()) { ultima = ""; togli(); return; }
    var q = testoCercato();
    if (q.length < 2) { ultima = ""; togli(); return; }
    if (q === ultima) {
      if (nodo && !nodo.isConnected) sezione();
      return;
    }
    ultima = q;
    clearTimeout(attesa);
    attesa = setTimeout(function () { cerca(q); }, 500);
  }

  setInterval(controlla, 600);
  window.addEventListener("hashchange", controlla);
  document.addEventListener("input", function () { setTimeout(controlla, 0); }, true);
})();
