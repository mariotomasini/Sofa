"""Le puntate nuove delle serie seguite, cercate anche con il titolo italiano.

Sonarr cerca e riconosce i torrent solo con il titolo inglese: "Mare Fuori S05E01 iTALiAN"
per lui non è *The Sea Beyond*, e la puntata resta "da trovare". Ogni tanto Cerca prende le
puntate già uscite che Sonarr non ha trovato, le cerca su Prowlarr con il titolo italiano,
quello originale e quelli di Sonarr, e scarica la versione nella lingua preferita. A download
finito la consegna a Sonarr (download.py), come faceva il vecchio pulsante "Cerca le puntate".

Anche le puntate che Sonarr sta già scaricando in un'altra lingua: se si trova la versione nella
lingua preferita parte quella, e il download di Sonarr si annulla (resta solo se è quasi finito:
arriva, e la versione buona lo sostituisce dopo). Queste si controllano più spesso (ogni mezz'ora),
perché un download dura poco.

E le puntate già scaricate in un'altra lingua (Sonarr le tiene "da migliorare", ma con il titolo
inglese la versione italiana non la trova mai): ogni sei ore si cercano anche quelle, poche serie
alla volta e a turno, dopo le puntate nuove. Quando arriva la versione buona Sonarr la mette al
posto di quella che c'era.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
import time

from .automatici import NOMI, lingua_da, stato_coda, tutte_le_pagine
from .lingue_release import lingue_audio
from .rete import ErroreServizio

log = logging.getLogger("cerca.puntate_italiane")

OGNI = 3 * 3600  # le puntate escono a orari diversi: un giro ogni tre ore basta
OGNI_IN_DOWNLOAD = 30 * 60  # quelle in download in un'altra lingua: ogni mezz'ora, prima che finiscano
QUASI_FINITO = 0.9  # da qui il download di Sonarr non si annulla più: si lascia finire
MAX_PER_GIRO = 8  # torrent avviati al massimo in un giro, per non riempire la coda
MAX_SERIE_PER_GIRO = 15  # serie cercate in un giro (ognuna sono fino a 4 ricerche su Prowlarr)
OGNI_DA_MIGLIORARE = 6 * 3600  # le puntate già scaricate in un'altra lingua: non c'è fretta
MAX_SERIE_DA_MIGLIORARE = 8  # e poche serie per volta, a turno: prima quelle cercate da più tempo
# Quelle che Cerca non trova da sé le cerca anche Sonarr (riconosce nomi che Cerca non capisce,
# come la numerazione degli anime): al massimo queste puntate per giro, per non intasare gli indexer
MAX_PUNTATE_A_SONARR = 40
ORE_ATTESA = 24  # una puntata già avviata da qui non si riprova prima di un giorno
MAX_TENTATI = 500
CHIAVE_TITOLI = "titoli_serie:"
CHIAVE_STATO = "puntate_italiane"

RE_EPISODIO = re.compile(r"Stagione (\d+) · Episodio (\d+)")
RE_STAGIONE = re.compile(r"Stagione (\d+)$")
RE_INTERVALLO = re.compile(r"Stagione (\d+) · Episodi (\d+)–(\d+)$")


def _pacchetto(contenuto: str, stagione: int, numeri) -> bool:
    """Un torrent con tutte queste puntate della stagione: la stagione intera, o un gruppo di
    puntate ("S03E01-22") che le comprende tutte."""
    if m := RE_STAGIONE.match(contenuto):
        return int(m.group(1)) == stagione
    if m := RE_INTERVALLO.match(contenuto):
        return int(m.group(1)) == stagione and all(int(m.group(2)) <= n <= int(m.group(3)) for n in numeri)
    return False


def ricorda_titoli(archivio, serie_id: int, titoli: list[str]) -> None:
    """Il titolo italiano e quello originale della serie, come li mostra Cerca (Sonarr ha solo l'inglese)."""
    nuovi = [t.strip() for t in titoli if t and t.strip()]
    if not serie_id or not nuovi:
        return
    vecchi = titoli_ricordati(archivio, serie_id)
    archivio.stato_scrivi(f"{CHIAVE_TITOLI}{serie_id}", json.dumps(list(dict.fromkeys(nuovi + vecchi))[:4]))


def titoli_ricordati(archivio, serie_id: int) -> list[str]:
    try:
        return json.loads(archivio.stato_leggi(f"{CHIAVE_TITOLI}{serie_id}") or "[]")
    except ValueError:
        return []


def scegli(risultati: list[dict], mancanti: list[tuple], lingua: str,
           tentati: set[str]) -> list[tuple[dict, list[int]]]:
    """Quali torrent scaricare: [(risultato, id delle puntate che contiene)].

    `risultati` sono già in ordine dal migliore (Prowlarr.cerca_serie); `mancanti` sono
    (id puntata, stagione, numero) o (id puntata, stagione, numero, numero assoluto): con il
    numero assoluto vale anche un torrent di anime numerato di fila ("Titolo - 02 [ITA]").
    Solo torrent con abbastanza fonti e con l'audio nella lingua preferita. Se di una stagione
    mancano più puntate va bene anche la stagione intera (o un torrent con un gruppo di puntate
    che le comprende tutte).
    """
    buoni = [r for r in risultati
             if not r.get("poche_fonti") and r.get("protocollo") == "torrent"
             and r.get("id") not in tentati and lingua in lingue_audio(r.get("titolo", ""))]
    per_stagione: dict[int, dict[int, int]] = {}
    assoluti: dict[int, int] = {}
    for id_puntata, stagione, numero, *resto in mancanti:
        per_stagione.setdefault(stagione, {})[numero] = id_puntata
        if resto and resto[0]:
            assoluti[id_puntata] = resto[0]
    scelti: list[tuple[dict, list[int]]] = []
    for stagione, puntate in sorted(per_stagione.items()):
        if len(puntate) > 1:
            pacchetto = next((r for r in buoni if _pacchetto(r.get("contenuto", ""), stagione, puntate)), None)
            if pacchetto:
                scelti.append((pacchetto, list(puntate.values())))
                continue
        for numero, id_puntata in sorted(puntate.items()):
            singola = next((r for r in buoni if ((m := RE_EPISODIO.match(r.get("contenuto", "")))
                                                 and (int(m.group(1)), int(m.group(2))) == (stagione, numero))
                            or (not r.get("contenuto") and r.get("assoluto")
                                and r["assoluto"] == assoluti.get(id_puntata))), None)
            if singola:
                scelti.append((singola, [id_puntata]))
    return scelti


def assoluto(e: dict) -> int | None:
    """Il numero della puntata contando dall'inizio (anime): quello di Sonarr o, nella prima
    stagione, il numero della puntata (è lo stesso)."""
    if e.get("absoluteEpisodeNumber"):
        return int(e["absoluteEpisodeNumber"])
    if e.get("seasonNumber") == 1 and e.get("episodeNumber"):
        return int(e["episodeNumber"])
    return None


def in_altra_lingua(r: dict, lingue: tuple[str, ...]) -> bool:
    """Un download di Sonarr in una lingua diversa da quella preferita (e la si sa: un "MULTi"
    senza lingue scritte potrebbe avere anche la preferita, e non si tocca)."""
    lingua = lingua_da(r.get("customFormats"), r.get("languages"), lingue)
    return bool(lingua) and lingua != NOMI.get(lingue[0], "Italiano") and stato_coda(r)[0] in ("download", "coda")


def file_in_altra_lingua(file: dict | None, lingue: tuple[str, ...]) -> bool:
    """Un file già scaricato con l'audio in una lingua diversa da quella preferita (e la si sa:
    un "MULTi" senza lingue scritte potrebbe avere anche la preferita, e non si tocca)."""
    file = file or {}
    lingua = lingua_da(file.get("customFormats"), file.get("languages"), lingue, file.get("mediaInfo"))
    return bool(lingua) and lingua != NOMI.get(lingue[0], "Italiano")


def da_annullare(coda: list[dict], coperte: set[int]) -> list[int]:
    """Le voci della coda di Sonarr da annullare ora che le puntate `coperte` arrivano nella
    lingua preferita. Un torrent con più puntate (una stagione) solo se le copre tutte; uno quasi
    finito no: si lascia arrivare."""
    per_torrent: dict[str, list[dict]] = {}
    for r in coda:
        per_torrent.setdefault((r.get("downloadId") or "").lower() or f"voce:{r.get('id')}", []).append(r)
    ids = []
    for voci in per_torrent.values():
        puntate = {r.get("episodeId") for r in voci}
        dimensione, mancante = int(voci[0].get("size") or 0), int(voci[0].get("sizeleft") or 0)
        quasi_finito = dimensione and (dimensione - mancante) / dimensione >= QUASI_FINITO
        if puntate <= coperte and not quasi_finito:
            ids.extend(r["id"] for r in voci if r.get("id"))
    return ids


class PuntateItaliane:
    def __init__(self, config, archivio, serie, prowlarr, download) -> None:
        self.config = config
        self.archivio = archivio
        self.serie = serie
        self.prowlarr = prowlarr
        self.download = download
        self._ultimo_completo: float | None = None  # il primo giro è sempre completo
        self._ultimo_da_migliorare: float | None = None  # e cerca anche le puntate da migliorare
        self._in_coda: set[int] = set()  # le puntate nella coda di Sonarr (non in un'altra lingua)

    @property
    def lingua(self) -> str:
        return (self.config.lingue_audio or ("it",))[0]

    def _stato(self) -> dict:
        try:
            stato = json.loads(self.archivio.stato_leggi(CHIAVE_STATO) or "{}")
        except ValueError:
            stato = {}
        return {"avviate": stato.get("avviate") or {}, "tentati": stato.get("tentati") or [],
                "migliorate": stato.get("migliorate") or {}}

    def _salva(self, stato: dict) -> None:
        limite = time.time() - ORE_ATTESA * 3600
        stato["avviate"] = {k: v for k, v in stato["avviate"].items() if v >= limite}
        stato["tentati"] = stato["tentati"][-MAX_TENTATI:]
        self.archivio.stato_scrivi(CHIAVE_STATO, json.dumps(stato))

    async def _mancanti(self, avviate: dict, solo_in_download: bool = False
                        ) -> tuple[dict[int, tuple[dict, list[tuple[int, int, int]]]], list[dict]]:
        """Le puntate già uscite che Sonarr cerca e non ha in coda (o ha in coda in un'altra lingua),
        per serie; e la coda di Sonarr, per annullare poi quelle sostituite."""
        coda = await tutte_le_pagine(self.serie._api, "queue", {})
        altra_lingua = {r.get("episodeId") for r in coda if in_altra_lingua(r, self.config.lingue_audio)}
        self._in_coda = {r.get("episodeId") for r in coda} - altra_lingua
        mancanti = await tutte_le_pagine(self.serie._api, "wanted/missing", {
            "monitored": "true", "includeSeries": "true"})
        per_serie = self._per_serie(mancanti, avviate, lambda e: not solo_in_download or e.get("id") in altra_lingua)
        return per_serie, [r for r in coda if r.get("episodeId") in altra_lingua]

    def _per_serie(self, puntate: list[dict], avviate: dict, buona
                   ) -> dict[int, tuple[dict, list[tuple[int, int, int]]]]:
        """Le puntate da cercare, per serie: (serie, [(id puntata, stagione, numero)]). Si saltano
        quelle in coda in Sonarr, quelle già avviate da Cerca, gli speciali e quelle che `buona` scarta."""
        per_serie: dict[int, tuple[dict, list[tuple[int, int, int]]]] = {}
        dirette: dict[int, set[int]] = {}  # puntate che Cerca scarica già da AnimeUnity
        for e in puntate:
            id_puntata = e.get("id")
            if (not id_puntata or id_puntata in self._in_coda or str(id_puntata) in avviate or not buona(e)
                    or not e.get("seasonNumber")):  # gli speciali (stagione 0) hanno nomi a caso
                continue
            serie = e.get("series") or {}
            id_serie = e.get("seriesId") or serie.get("id")
            if id_serie and id_serie not in dirette:
                dirette[id_serie] = self.archivio.puntate_in_download(id_serie)
            if id_puntata in dirette.get(id_serie, ()):
                continue
            if id_serie:
                per_serie.setdefault(id_serie, (serie, []))[1].append(
                    (id_puntata, e["seasonNumber"], e.get("episodeNumber") or 0, assoluto(e)))
        return per_serie

    async def _da_migliorare(self, avviate: dict, migliorate: dict
                             ) -> list[tuple[int, tuple[dict, list[tuple[int, int, int]]]]]:
        """Le puntate già scaricate in un'altra lingua che Sonarr vorrebbe migliorare, per serie:
        prima le serie cercate da più tempo (o mai).
        Quelle con l'audio giusto nelle tracce non ci sono: controlla_tracce le toglie da Sonarr."""
        lingue = self.config.lingue_audio
        puntate = await tutte_le_pagine(self.serie._api, "wanted/cutoff", {
            "monitored": "true", "includeSeries": "true", "includeEpisodeFile": "true"})
        per_serie = self._per_serie(puntate, avviate, lambda e: file_in_altra_lingua(e.get("episodeFile"), lingue))
        return sorted(per_serie.items(), key=lambda x: (migliorate.get(str(x[0]), 0), len(x[1][1])))

    async def giro(self, solo_in_download: bool = False, da_migliorare: bool = False) -> int:
        """Un controllo: quanti torrent ha avviato. `solo_in_download`: solo le puntate che Sonarr
        sta scaricando in un'altra lingua (il giro veloce, ogni mezz'ora). `da_migliorare`: dopo le
        puntate nuove anche quelle già scaricate in un'altra lingua (ogni sei ore)."""
        if not self.serie.attivo or not self.config.prowlarr_chiave:
            return 0
        stato = self._stato()
        per_serie, altra_lingua = await self._mancanti(stato["avviate"], solo_in_download)
        coperte: set[int] = set()
        # prima le serie con meno puntate mancanti: di solito quelle in corso, con la puntata nuova
        nuove = sorted(per_serie.items(), key=lambda x: len(x[1][1]))[:MAX_SERIE_PER_GIRO]
        da_cercare: list[tuple[int, tuple[dict, list[tuple]]]] = []
        altre: list[tuple[int, tuple[dict, list[tuple]]]] = []
        if da_migliorare and not solo_in_download:
            try:
                altre = await self._da_migliorare(stato["avviate"], stato["migliorate"])
            except Exception:  # noqa: BLE001 - le puntate nuove si cercano lo stesso
                log.warning("Elenco delle puntate da migliorare di Sonarr non disponibile", exc_info=True)
                altre = []
            cercate_ora = {i for i, _ in nuove}
            for id_serie, (_, puntate) in altre:
                if id_serie in cercate_ora:  # la serie si cerca già: nella stessa ricerca anche queste
                    per_serie[id_serie][1].extend(puntate)
            da_cercare = [x for x in altre if x[0] not in cercate_ora][:MAX_SERIE_DA_MIGLIORARE]
            con_altre = {i for i, _ in altre}
            adesso = time.time()  # a turno: la prossima volta prima le serie non cercate adesso
            stato["migliorate"].update({str(i): adesso for i, _ in [*nuove, *da_cercare] if i in con_altre})
        avviati = await self._cerca_e_scarica(nuove, stato, coperte, 0)
        avviati = await self._cerca_e_scarica(da_cercare, stato, coperte, avviati)
        self._salva(stato)
        if da_migliorare and not solo_in_download:
            # come la lente della serie: quello che Cerca non ha trovato lo cerca anche Sonarr,
            # che capisce nomi che Cerca non riconosce e, se trova la versione buona, la mette al
            # posto di quella che c'è. Sonarr da solo non le ricerca mai (guarda solo le novità).
            guardate = {i for i, _ in [*nuove, *da_cercare]}
            a_sonarr = [p[0] for i, (_, puntate) in altre if i in guardate for p in puntate
                        if p[0] not in coperte][:MAX_PUNTATE_A_SONARR]
            if a_sonarr:
                try:
                    await self.serie.cerca_puntate(a_sonarr)
                    log.info("Puntate in un'altra lingua: chieste a Sonarr %s puntate", len(a_sonarr))
                except Exception:  # noqa: BLE001 - si riprova al prossimo giro
                    log.warning("Ricerca delle puntate da migliorare in Sonarr non avviata", exc_info=True)
        await self._annulla_sostituite(altra_lingua, coperte)
        if avviati:
            log.info("Puntate col titolo italiano: avviati %s download", avviati)
        return avviati

    async def _cerca_e_scarica(self, elenco: list[tuple[int, tuple[dict, list[tuple[int, int, int]]]]],
                               stato: dict, coperte: set[int], avviati: int) -> int:
        """Cerca su Prowlarr le serie di `elenco` e avvia i torrent nella lingua preferita, finché
        il giro ne ha avviati MAX_PER_GIRO. Restituisce quanti ne ha avviati il giro in tutto."""
        for id_serie, (serie, mancanti) in elenco:
            if avviati >= MAX_PER_GIRO:
                break
            titoli = [*titoli_ricordati(self.archivio, id_serie), serie.get("title", ""),
                      *(a.get("title", "") for a in serie.get("alternateTitles") or [])]
            try:
                risposta = await self.prowlarr.cerca_serie(id_serie, titoli)
            except Exception:  # noqa: BLE001 - Prowlarr lento o un indexer giù: si riprova al prossimo giro
                log.debug("Ricerca puntate di %s non riuscita", serie.get("title"), exc_info=True)
                continue
            for risultato, puntate in scegli(risposta.get("risultati") or [], mancanti, self.lingua,
                                             set(stato["tentati"])):
                if avviati >= MAX_PER_GIRO:
                    break
                if await self._scarica(id_serie, serie, risultato):
                    avviati += 1
                    stato["avviate"].update({str(p): time.time() for p in puntate})
                    coperte.update(puntate)
                stato["tentati"].append(risultato["id"])
        return avviati

    async def _scarica(self, id_serie: int, serie: dict, risultato: dict) -> bool:
        try:
            originale = await asyncio.to_thread(self.prowlarr.risultato_originale, id_serie, risultato["id"], "serie")
            magnet, file_torrent = await self.prowlarr.scarica_torrent(originale)
            nome = titoli_ricordati(self.archivio, id_serie)[:1] or [serie.get("title", "")]
            poster = next((i.get("remoteUrl") for i in serie.get("images") or [] if i.get("coverType") == "poster"), "")
            await self.download.da_torrent(
                fonte="prowlarr", categoria="cerca", film=None,
                titolo=f"{nome[0]} · {risultato.get('contenuto') or risultato.get('titolo', '')}",
                magnet=magnet, file_torrent=file_torrent, serie=id_serie, poster=poster or "",
            )
            return True
        except Exception:  # noqa: BLE001 - quel torrent non si riprova, gli altri sì
            log.warning("Download di %s non avviato", risultato.get("titolo"), exc_info=True)
            return False

    async def forza(self, id_serie: int, ids: list[int]) -> str:
        """Cerca adesso la versione nella lingua preferita di queste puntate, anche se sono già
        scaricate (in un'altra lingua) o se i loro torrent erano già stati provati. Quello che non
        trova con i titoli italiani lo chiede anche a Sonarr, che lo sostituisce appena esce."""
        nome_lingua = NOMI.get(self.lingua, self.lingua).lower()
        episodi = {e["id"]: e for e in await self.serie._api("GET", "episode", params={"seriesId": id_serie}) or []
                   if e.get("id") in set(ids)}
        if not episodi:
            raise ErroreServizio("Non trovo queste puntate in Sonarr.", "Riapri la serie e riprova.")
        mancanti = [(i, e.get("seasonNumber") or 0, e.get("episodeNumber") or 0, assoluto(e)) for i, e in episodi.items()]
        coperte: set[int] = set()
        if self.config.prowlarr_chiave:
            serie = await self.serie._api("GET", f"series/{id_serie}") or {}
            titoli = [*titoli_ricordati(self.archivio, id_serie), serie.get("title", ""),
                      *(a.get("title", "") for a in serie.get("alternateTitles") or [])]
            risposta = await self.prowlarr.cerca_serie(id_serie, titoli)
            stato = self._stato()
            for risultato, puntate in scegli(risposta.get("risultati") or [], mancanti, self.lingua, set()):
                if await self._scarica(id_serie, serie, risultato):
                    coperte.update(puntate)
                    stato["avviate"].update({str(p): time.time() for p in puntate})
                stato["tentati"].append(risultato["id"])
            self._salva(stato)
        resto = [i for i in episodi if i not in coperte]
        if resto:  # Sonarr con i titoli inglesi: se trova la versione buona sostituisce il file da solo
            await self.serie.scarica_puntate(resto)
        if coperte and not resto:
            return f"Trovata in {nome_lingua}: parte adesso, la vedi nella pagina Download."
        if coperte:
            return (f"Trovate in {nome_lingua} {len(coperte)} puntate su {len(episodi)}: partono adesso. "
                    "Le altre le cerca anche Sonarr e le sostituisce appena escono.")
        return (f"Per ora non la trovo in {nome_lingua}. L'ho chiesta anche a Sonarr: "
                "appena esce sostituisce da solo quella che hai.")

    async def _annulla_sostituite(self, coda: list[dict], coperte: set[int]) -> None:
        """Le versioni in un'altra lingua che Sonarr stava scaricando: ora arriva quella buona.
        Si mettono nella lista nera di Sonarr (solo quella versione), così non la riprende."""
        for id_voce in da_annullare(coda, coperte):
            try:
                await self.serie._api("DELETE", f"queue/{id_voce}", params={
                    "removeFromClient": "true", "blocklist": "true", "skipRedownload": "true"})
            except Exception:  # noqa: BLE001 - già tolta (stesso torrent di un'altra puntata) o Sonarr occupato
                log.debug("Voce %s della coda di Sonarr non annullata", id_voce, exc_info=True)
        if sostituite := coperte & {r.get("episodeId") for r in coda}:
            log.info("Trovata la versione in %s di %s puntate che si stavano scaricando in un'altra lingua",
                     NOMI.get(self.lingua, self.lingua).lower(), len(sostituite))

    async def ciclo(self) -> None:
        while True:
            completo = self._ultimo_completo is None or time.monotonic() - self._ultimo_completo >= OGNI
            migliora = completo and (self._ultimo_da_migliorare is None
                                     or time.monotonic() - self._ultimo_da_migliorare >= OGNI_DA_MIGLIORARE)
            try:
                await self.giro(solo_in_download=not completo, da_migliorare=migliora)
                if completo:
                    self._ultimo_completo = time.monotonic()
                if migliora:
                    self._ultimo_da_migliorare = time.monotonic()
            except Exception:  # noqa: BLE001 - Sonarr spento o in avvio: si riprova al prossimo giro
                log.warning("Controllo delle puntate col titolo italiano non riuscito", exc_info=True)
            await asyncio.sleep(OGNI_IN_DOWNLOAD)
