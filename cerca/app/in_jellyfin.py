"""Cerca dentro Jellyfin: quando cerchi un titolo che non hai, Jellyfin te lo propone da scaricare.

Come arriva lo script in Jellyfin, senza plugin: Caddy manda a Cerca la pagina principale di
Jellyfin (/jellyfin/web/index.html); Cerca la prende da Jellyfin così com'è e aggiunge una riga
<script> (static/jellyfin-cerca.js). Se Cerca non risponde, Caddy passa la pagina originale di
Jellyfin: Jellyfin si apre sempre, al massimo senza i titoli di Cerca.

Lo script, nella pagina di ricerca di Jellyfin, chiede a /api/jellyfin/cerca i film e le serie
che non sono in libreria e mostra per ognuno "Scarica" o "Segui la serie", con le stesse API dei
pulsanti di Cerca. Jellyfin e Cerca stanno sullo stesso indirizzo: vale il cookie di "Chi guarda".

Funziona dove Jellyfin usa la sua pagina web: browser, app per iPhone e Android, TV Samsung e LG.
Le app scritte a parte (Android TV, Fire TV, Swiftfin) non caricano la pagina: lì non c'è.
"""

from __future__ import annotations

MASSIMO = 12
SEGNO = "<!-- mediabox: Cerca in Jellyfin -->"


def con_script(pagina: str, versione: str) -> str:
    """La pagina di Jellyfin con lo script di Cerca prima di </body> (una volta sola)."""
    if SEGNO in pagina:
        return pagina
    riga = f'{SEGNO}<script defer src="/static/jellyfin-cerca.js?v={versione}"></script>'
    posto = pagina.lower().rfind("</body>")
    if posto == -1:
        return pagina + riga
    return pagina[:posto] + riga + pagina[posto:]


def scheda(t: dict) -> dict:
    """Solo quello che serve allo script: niente trame lunghe né dati interni."""
    voce = {k: t.get(k) for k in ("id", "titolo", "titolo_originale", "anno", "poster") if t.get(k) is not None}
    if t.get("serie"):
        voce.update(serie=True, imdb=t.get("imdb_id") or "", tvdb=t.get("tvdb"),
                    # le serie di TVmaze hanno un id loro, non quello di TMDB
                    tmdb=None if t.get("generi_tvmaze") else t.get("id"))
    return voce


def fuori_libreria(elenco: list[dict], libreria: set[int], serie: bool = False) -> list[dict]:
    """Toglie quello che è già in Jellyfin (lo mostra già la ricerca di Jellyfin) e i titoli senza locandina."""
    risultato = []
    for t in elenco or []:
        if not t.get("poster") or not t.get("titolo"):
            continue
        id_tmdb = None if (serie and t.get("generi_tvmaze")) else t.get("id")
        if id_tmdb in libreria:
            continue
        risultato.append(scheda(t))
        if len(risultato) >= MASSIMO:
            break
    return risultato
