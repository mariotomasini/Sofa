"""Un torrent di musica che nessuno condivide non resta fermo per sempre: si passa a YouTube e SoundCloud."""

import asyncio
from types import SimpleNamespace

from app import download as modulo
from app.download import TORRENT_MUSICA_FERMO, GestoreDownload


def finto(senza_torrent=lambda voce: "lavoro"):
    eliminati, aggiornati, ricerche = [], [], []

    async def elimina(h, con_file):
        eliminati.append((h, con_file))

    return SimpleNamespace(
        _fermi={}, musica_senza_torrent=senza_torrent,
        qbit=SimpleNamespace(elimina=elimina),
        archivio=SimpleNamespace(aggiorna_download=lambda i, **c: aggiornati.append((i, c))),
        cerca_in_sottofondo=lambda i, lavoro: ricerche.append((i, lavoro)),
    ), eliminati, aggiornati, ricerche


def giro(d, monkeypatch, quando, scaricati=0, stato="stalledDL"):
    monkeypatch.setattr(modulo.time, "time", lambda: quando)
    t = {"hash": "abc", "state": stato}
    return asyncio.run(GestoreDownload._musica_ferma(d, {"id": 4, "categoria": "musica"}, t, scaricati))


def test_fermo_da_mezz_ora_passa_al_web(monkeypatch):
    d, eliminati, aggiornati, ricerche = finto()
    assert not giro(d, monkeypatch, 1000)
    assert not giro(d, monkeypatch, 1000 + TORRENT_MUSICA_FERMO - 1)
    assert giro(d, monkeypatch, 1000 + TORRENT_MUSICA_FERMO + 1)
    assert eliminati == [("abc", True)]
    assert ricerche == [(4, "lavoro")]
    assert aggiornati[0][1]["stato"] == "ricerca"


def test_se_avanza_o_e_in_coda_non_si_tocca(monkeypatch):
    d, eliminati, _, _ = finto()
    giro(d, monkeypatch, 0)
    assert not giro(d, monkeypatch, TORRENT_MUSICA_FERMO / 2, scaricati=100)  # ha scaricato qualcosa
    assert not giro(d, monkeypatch, TORRENT_MUSICA_FERMO, scaricati=100, stato="queuedDL")  # aspetta il turno
    assert not giro(d, monkeypatch, TORRENT_MUSICA_FERMO * 1.5, scaricati=100)
    assert not eliminati


def test_senza_youtube_e_soundcloud_si_aspetta_il_torrent(monkeypatch):
    d, eliminati, _, _ = finto(senza_torrent=lambda voce: None)
    giro(d, monkeypatch, 0)
    assert not giro(d, monkeypatch, TORRENT_MUSICA_FERMO * 2)
    assert not eliminati
