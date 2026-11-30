"""Coda adattiva: più torrent insieme quando vanno piano, finché serve."""

import asyncio

from app.coda_adattiva import (
    ATTESA_DOPO_CAMBIO,
    BASE,
    CHIAVE,
    FINESTRA,
    MASSIMO,
    PAUSA_SE_INUTILE,
    CodaAdattiva,
    Stato,
    decidi,
    ricorda_banda,
)

MB = 1024**2
OBIETTIVO = 4 * MB


def test_lento_con_coda_apre_due_posti():
    stato = Stato()
    nuovo, perche = decidi(stato, 0.6 * MB, in_coda=3, adesso=10_000, obiettivo=OBIETTIVO)
    assert nuovo == BASE + 2 and stato.velocita_prima == 0.6 * MB and "in coda" in perche


def test_senza_coda_non_cambia_niente():
    assert decidi(Stato(), 0.6 * MB, in_coda=0, adesso=10_000, obiettivo=OBIETTIVO)[0] == BASE


def test_aspetta_dopo_un_cambio():
    stato = Stato(massimo=10, ultimo_cambio=10_000)
    assert decidi(stato, 0.5 * MB, 5, 10_000 + ATTESA_DOPO_CAMBIO - 1, OBIETTIVO)[0] == 10


def test_se_e_servito_continua_a_salire():
    stato = Stato(massimo=10, ultimo_cambio=0, velocita_prima=0.6 * MB)
    assert decidi(stato, 1.5 * MB, 4, 10_000, OBIETTIVO)[0] == 12


def test_se_non_e_servito_torna_indietro_e_si_ferma():
    stato = Stato(massimo=12, ultimo_cambio=0, velocita_prima=3 * MB)
    nuovo, _ = decidi(stato, 3.1 * MB, 4, 10_000, OBIETTIVO)
    assert nuovo == 10 and stato.bloccato_fino == 10_000 + PAUSA_SE_INUTILE
    # nella pausa non riprova, anche se è ancora lento
    stato.massimo, stato.ultimo_cambio = nuovo, 10_000
    assert decidi(stato, 3 * MB, 4, 10_000 + ATTESA_DOPO_CAMBIO, OBIETTIVO)[0] == 10


def test_mai_oltre_il_massimo_ne_sotto_la_base():
    assert decidi(Stato(massimo=MASSIMO), 0.1 * MB, 9, 10_000, OBIETTIVO)[0] == MASSIMO
    assert decidi(Stato(massimo=BASE), 20 * MB, 0, 10_000, OBIETTIVO)[0] == BASE


def test_molto_veloce_richiude_un_posto():
    assert decidi(Stato(massimo=14), 7 * MB, 2, 10_000, OBIETTIVO)[0] == 13


def test_banda_tiene_solo_gli_ultimi_giorni():
    giorno = 86400
    banda = ricorda_banda({}, 5 * MB, 0)
    banda = ricorda_banda(banda, 2 * MB, 3 * giorno)
    assert max(banda.values()) == 5 * MB
    assert max(ricorda_banda(banda, 1 * MB, 9 * giorno).values()) == 2 * MB


class ArchivioFinto:
    def __init__(self):
        self.dati = {}

    def stato_leggi(self, k):
        return self.dati.get(k)

    def stato_scrivi(self, k, v):
        self.dati[k] = v


class QbitFinto:
    def __init__(self, massimo=BASE, coda=True):
        self.pref = {"queueing_enabled": coda, "max_active_downloads": massimo}
        self.scritte = []

    async def preferenze(self):
        return dict(self.pref)

    async def imposta_preferenze(self, valori):
        self.scritte.append(valori)
        self.pref.update(valori)


def torrent(velocita, in_coda):
    attivi = [{"hash": f"a{i}", "state": "downloading", "dlspeed": velocita // 5} for i in range(5)]
    return attivi + [{"hash": f"q{i}", "state": "queuedDL", "dlspeed": 0} for i in range(in_coda)]


def gira(coda, velocita, in_coda, da, a):
    for adesso in range(da, a, 15):
        asyncio.run(coda.adatta(torrent(velocita, in_coda), adesso))


def test_gestore_alza_misura_e_ricorda():
    qbit, archivio = QbitFinto(), ArchivioFinto()
    coda = CodaAdattiva(archivio, qbit, OBIETTIVO)
    gira(coda, 626 * 1024, 3, 100_000, 100_000 + FINESTRA)  # 5 minuti lenti, come nella foto
    assert qbit.scritte == [{"max_active_downloads": 10, "max_active_torrents": 12}]
    # i posti in più sono serviti: dopo l'attesa sale ancora
    gira(coda, 1500 * 1024, 3, 100_000 + FINESTRA, 100_000 + 3 * FINESTRA)
    assert qbit.pref["max_active_downloads"] >= 12
    # resta dopo un riavvio
    assert CodaAdattiva(archivio, qbit, OBIETTIVO)._leggi().massimo == qbit.pref["max_active_downloads"]


def test_gestore_non_tocca_un_valore_messo_a_mano_o_la_coda_spenta():
    for qbit in (QbitFinto(massimo=50), QbitFinto(coda=False)):
        gira(CodaAdattiva(ArchivioFinto(), qbit, OBIETTIVO), 100 * 1024, 5, 0, 2 * FINESTRA)
        assert qbit.scritte == []


def test_banda_mai_sotto_l_obiettivo():
    coda = CodaAdattiva(ArchivioFinto(), QbitFinto(), OBIETTIVO)
    assert coda.banda() == OBIETTIVO
    coda.osserva(torrent(10 * MB, 0), 0)
    assert coda.banda() == 10 * MB
    assert CHIAVE in coda.archivio.dati


def test_linea_piena_non_apre_posti_all_infinito():
    """Se più torrent non alzano la velocità (la linea è piena), torna indietro e si ferma."""
    qbit = QbitFinto()
    coda = CodaAdattiva(ArchivioFinto(), qbit, OBIETTIVO)
    gira(coda, 3 * MB, 6, 0, 4 * 3600)
    assert max(s["max_active_downloads"] for s in qbit.scritte) <= BASE + 2
    assert qbit.pref["max_active_downloads"] == BASE
