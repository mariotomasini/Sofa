"""Priorità dei download: chi va a tutta velocità, chi al minimo, chi entra prima nella coda dei siti."""

import asyncio
import json
import time

from app.gruppi_download import raggruppa
from app.ordine_download import ordine_voluto
from app.priorita_download import (
    CHIAVE,
    CHIAVE_FORZATI,
    LENTO,
    PrioritaDownload,
    TurnoConPriorita,
    da_cambiare,
    limite_lenti,
    limiti_voluti,
    valore,
)

URGENTISSIMO, URGENTE, MEDIO, BASSO = valore("urgentissimo"), valore("urgente"), valore("medio"), valore("basso")


def t(h, stato="downloading", limite=0, progresso=0.5, velocita=0):
    return {"hash": h * 40, "state": stato, "dl_limit": limite, "progress": progresso, "tags": "",
            "dlspeed": velocita}


def test_valore_e_predefinito():
    assert valore(None) == valore("medio") == valore("boh")
    assert BASSO < MEDIO < URGENTE < URGENTISSIMO


def test_il_piu_urgente_a_tutta_velocita_gli_altri_al_minimo():
    torrent = [t("a"), t("b"), t("c")]
    livelli = {"a" * 40: URGENTISSIMO, "b" * 40: MEDIO, "c" * 40: BASSO}
    voluti, lenti = limiti_voluti(torrent, lambda x: livelli[x["hash"]], {7: URGENTE})
    assert voluti == {"a" * 40: 0, "b" * 40: LENTO, "c" * 40: LENTO}
    assert lenti == {7}


def test_tutti_medi_nessuno_rallenta():
    voluti, lenti = limiti_voluti([t("a"), t("b")], lambda _x: MEDIO, {3: MEDIO})
    assert voluti == {"a" * 40: 0, "b" * 40: 0} and lenti == set()


def test_un_urgente_senza_fonti_non_rallenta_nessuno():
    torrent = [t("a", stato="stalledDL"), t("b"), t("c", progresso=1)]
    livelli = {"a" * 40: URGENTISSIMO, "b" * 40: MEDIO, "c" * 40: URGENTISSIMO}
    voluti, _ = limiti_voluti(torrent, lambda x: livelli[x["hash"]], {})
    assert voluti == {"b" * 40: 0}


def test_un_download_diretto_urgente_rallenta_i_torrent():
    voluti, lenti = limiti_voluti([t("a")], lambda _x: MEDIO, {5: URGENTE, 6: MEDIO})
    assert voluti == {"a" * 40: LENTO} and lenti == {6}


def test_cambi_solo_dove_servono_e_mai_i_limiti_a_mano():
    torrent = [t("a", limite=LENTO), t("b"), t("c", limite=500_000), t("d", limite=-1),
               t("e", stato="pausedDL", limite=LENTO)]
    voluti = {"a" * 40: 0, "b" * 40: LENTO, "c" * 40: 0, "d" * 40: 0}
    assert da_cambiare(torrent, voluti) == {0: ["a" * 40, "e" * 40], LENTO: ["b" * 40]}


MB = 1024**2


def test_urgente_lento_lascia_la_banda_agli_altri():
    """Come nella foto: l'urgente ha poche fonti (200 KB/s), la linea fa 5 MB/s:
    gli altri non restano a 100 KB/s ma si dividono la banda libera."""
    torrent = [t("a", velocita=200 * 1024), t("b"), t("c"), t("d"), t("e")]
    livelli = {"a" * 40: URGENTE}
    voluti, _ = limiti_voluti(torrent, lambda x: livelli.get(x["hash"], BASSO), {}, banda=5 * MB)
    assert voluti["a" * 40] == 0
    assert voluti["b" * 40] == limite_lenti(5 * MB, 200 * 1024, 4) > 900 * 1024


def test_urgente_che_riempie_la_linea_lascia_gli_altri_al_minimo():
    torrent = [t("a", velocita=int(4.5 * MB)), t("b")]
    voluti, _ = limiti_voluti(torrent, lambda x: URGENTE if x["hash"][0] == "a" else MEDIO, {}, banda=5 * MB)
    assert voluti["b" * 40] == LENTO
    assert limite_lenti(0, 0, 3) == LENTO  # banda sconosciuta: come prima


def test_i_nostri_limiti_variabili_si_riconoscono_e_non_si_riscrivono_per_poco():
    nostri = {"a" * 40: 900 * 1024}
    torrent = [t("a", limite=900 * 1024), t("b", limite=700 * 1024), t("c", limite=900 * 1024)]
    # a: vicino al voluto, resta; b: limite a mano, resta; c: nostro ma finito → tolto
    voluti = {"a" * 40: 1000 * 1024, "b" * 40: 0}
    assert da_cambiare(torrent, voluti, {**nostri, "c" * 40: 900 * 1024}) == {0: ["c" * 40]}
    assert da_cambiare(torrent, {"a" * 40: 2 * MB}, nostri) == {2 * MB: ["a" * 40]}


def test_coda_di_qbittorrent_prima_i_piu_urgenti():
    torrent = [{"hash": h * 40, "name": n, "priority": i + 1, "added_on": i} for i, (h, n) in
               enumerate([("a", "Dune.2024"), ("b", "Dark.S01E01"), ("c", "Dark.S01E02"), ("d", "Lost.S01E01")])]
    livelli = {"d" * 40: URGENTE}
    assert ordine_voluto(torrent, [], lambda h: livelli.get(h, MEDIO)) == ["d" * 40, "a" * 40, "b" * 40, "c" * 40]


def test_le_schede_piu_urgenti_prima_a_parita_di_stato():
    cerca = [{"id": i, "titolo": n, "tmdb_id": i, "anno": "", "stato": "in_corso", "percentuale": 10}
             for i, n in [(1, "Alba"), (2, "Zeta"), (3, "Media")]]
    livelli = {"tmdb:2": ("urgentissimo", URGENTISSIMO), "tmdb:1": ("basso", BASSO)}
    gruppi = raggruppa([], [], cerca, priorita=lambda k: livelli.get(k, ("medio", MEDIO)))
    assert [g["titolo"] for g in gruppi] == ["Zeta", "Media", "Alba"]
    assert gruppi[0]["priorita"] == "urgentissimo" and gruppi[0]["priorita_modificabile"]


def test_pronto_non_si_cambia_priorita():
    cerca = [{"id": 1, "titolo": "Fatto", "tmdb_id": 1, "anno": "", "stato": "importato", "aggiornato": time.time()}]
    assert not raggruppa([], [], cerca)[0]["priorita_modificabile"]


class ArchivioFinto:
    def __init__(self, download=()):
        self.dati = {}
        self.voci = {d["id"]: d for d in download}

    def stato_leggi(self, k):
        return self.dati.get(k)

    def stato_scrivi(self, k, v):
        self.dati[k] = v

    def download(self, i):
        return self.voci.get(i)

    def download_per_hash(self, h):
        return next((d for d in self.voci.values() if d.get("hash") == h), None)

    def download_per_stato(self, *stati):
        return [d for d in self.voci.values() if d.get("stato") in stati]


class QbitFinto:
    def __init__(self):
        self.limiti = []
        self.forzati = []

    async def limita_download(self, hash_torrent, limite):
        self.limiti.append((sorted(hash_torrent), limite))

    async def forza_avvio(self, hash_torrent, forza):
        self.forzati.append((sorted(hash_torrent), forza))


def test_imposta_ricorda_e_medio_non_si_salva():
    archivio = ArchivioFinto()
    p = PrioritaDownload(archivio, QbitFinto())
    p.imposta("serie:3", "urgente")
    assert PrioritaDownload(archivio, None).livello("serie:3") == "urgente"  # resta dopo un riavvio
    p.imposta("serie:3", "medio")
    assert p.livello("serie:3") == "medio" and archivio.dati[CHIAVE] == "{}"


def test_dimentica_le_schede_sparite_da_giorni():
    archivio = ArchivioFinto()
    p = PrioritaDownload(archivio, None)
    p.imposta("film:1", "basso")
    p.imposta("film:2", "urgente")
    p._tutti()["film:1"]["visto"] = time.time() - 4 * 24 * 3600
    p._tutti()["film:2"]["visto"] = time.time() - 4 * 24 * 3600
    p.visti({"film:2"})
    assert p.livello("film:1") == "medio" and p.livello("film:2") == "urgente"


def test_applica_torrent_di_sonarr_e_di_cerca():
    puntata = {"id": 9, "serie": 4, "titolo": "Dark · Stagione 1 · Episodio 1", "tmdb_id": None, "stato": "in_corso"}
    archivio = ArchivioFinto([puntata])
    qbit = QbitFinto()
    p = PrioritaDownload(archivio, qbit)
    p.imposta("film:7", "urgentissimo")  # un film di Radarr
    p.ricorda_coda([{"hash": "a" * 40, "gruppo": "film:7"}])
    torrent = [t("a"), {**t("b"), "tags": "mediabox-9"}, t("c")]
    asyncio.run(p.applica(torrent, {9}))
    assert qbit.limiti == [(["b" * 40, "c" * 40], LENTO)]
    assert p.rallentato(9)
    # ora la serie (Cerca, puntata 9) diventa urgentissima anche lei: nessuno dei due rallenta più
    p.imposta("serie:4", "urgentissimo")
    qbit.limiti.clear()
    asyncio.run(p.applica([t("a"), {**t("b", limite=LENTO), "tags": "mediabox-9"}, t("c", limite=LENTO)], {9}))
    assert qbit.limiti == [(["b" * 40], 0)]
    assert not p.rallentato(9)


def test_turno_entra_prima_il_piu_urgente():
    async def prova():
        turno = TurnoConPriorita(1)
        livelli = {"medio": MEDIO, "urgente": MEDIO, "basso": BASSO}
        ordine = []
        await turno.entra(lambda: MEDIO)  # il posto è occupato

        async def aspetta(nome):
            async with turno.turno(lambda: livelli[nome]):
                ordine.append(nome)

        compiti = [asyncio.create_task(aspetta(n)) for n in ("basso", "medio", "urgente")]
        await asyncio.sleep(0)
        livelli["urgente"] = URGENTE  # cambiato mentre aspetta: conta quello nuovo
        turno.esci()
        await asyncio.gather(*compiti)
        return ordine

    assert asyncio.run(prova()) == ["urgente", "medio", "basso"]


def test_turno_annullato_mentre_aspetta_non_blocca_gli_altri():
    async def prova():
        turno = TurnoConPriorita(1)
        await turno.entra(lambda: MEDIO)
        annullato = asyncio.create_task(turno.entra(lambda: URGENTE))
        dopo = asyncio.create_task(turno.entra(lambda: BASSO))
        await asyncio.sleep(0)
        annullato.cancel()
        await asyncio.sleep(0)
        turno.esci()
        await asyncio.wait_for(dopo, 1)
        return turno.occupati

    assert asyncio.run(prova()) == 1


# --- urgentissimo scavalca tutto -------------------------------------------------------

def test_turno_urgentissimo_entra_anche_con_i_posti_pieni():
    async def prova():
        turno = TurnoConPriorita(1)
        await turno.entra(lambda: MEDIO)
        await asyncio.wait_for(turno.entra(lambda: URGENTISSIMO), 1)  # non aspetta
        turno.esci()
        turno.esci()
        return turno.occupati

    assert asyncio.run(prova()) == 0


def test_musica_urgentissima_rallenta_anche_i_torrent():
    voluti, _ = limiti_voluti([t("a")], lambda _x: URGENTE, {}, [URGENTISSIMO])
    assert voluti == {"a" * 40: LENTO}


def test_urgentissimo_non_forza_l_avvio():
    archivio = ArchivioFinto()
    qbit = QbitFinto()
    p = PrioritaDownload(archivio, qbit)
    p.imposta("film:7", "urgentissimo")
    p.ricorda_coda([{"hash": "a" * 40, "gruppo": "film:7"}])
    asyncio.run(p.applica([t("a", stato="queuedDL"), t("b", stato="queuedDL")], set()))
    assert qbit.forzati == []  # resta in coda (in cima): i download insieme non superano il massimo


def test_si_toglie_l_avvio_forzato_delle_versioni_vecchie():
    archivio = ArchivioFinto()
    archivio.dati[CHIAVE_FORZATI] = json.dumps(["a" * 40])
    qbit = QbitFinto()
    p = PrioritaDownload(archivio, qbit)
    # "b" è forzato a mano: resta com'è
    asyncio.run(p.applica([{**t("a"), "force_start": True}, {**t("b"), "force_start": True}], set()))
    assert qbit.forzati == [(["a" * 40], False)] and archivio.dati[CHIAVE_FORZATI] == "[]"


def test_un_film_che_aspetta_radarr_puo_diventare_urgentissimo():
    attesa = [{"gruppo": "film:3", "gruppo_titolo": "Dune", "tipo": "film", "titolo": "Dune"}]
    assert raggruppa([], attesa, [])[0]["priorita_modificabile"]
    problema = [{"id": 1, "titolo": "Rotto", "tmdb_id": 5, "anno": "", "stato": "errore"}]
    assert raggruppa([], [], problema)[0]["priorita_modificabile"]


def test_applica_con_la_banda_ricorda_i_limiti_messi():
    archivio, qbit = ArchivioFinto(), QbitFinto()
    p = PrioritaDownload(archivio, qbit)
    p.banda = lambda: 5 * MB
    p.imposta("film:7", "urgente")
    p.ricorda_coda([{"hash": "a" * 40, "gruppo": "film:7"}])
    asyncio.run(p.applica([t("a", velocita=200 * 1024), t("b")], set()))
    (hash_b, limite), = qbit.limiti
    assert hash_b == ["b" * 40] and limite > LENTO
    assert json.loads(archivio.dati["download_limiti_nostri"]) == {"b" * 40: limite}
    # l'urgente è finito: il nostro limite si toglie (dopo un riavvio, lo si riconosce dall'archivio)
    qbit.limiti.clear()
    p2 = PrioritaDownload(archivio, qbit)
    asyncio.run(p2.applica([t("a", progresso=1, stato="uploading"), t("b", limite=limite)], set()))
    assert qbit.limiti == [(["b" * 40], 0)]
