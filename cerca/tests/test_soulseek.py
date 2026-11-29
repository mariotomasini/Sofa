"""Soulseek (slskd): scelta dei file, ordine delle fonti della musica e controllo dei download."""

import asyncio
import json
from pathlib import Path

from app.db import Archivio
from app.download import GestoreDownload, dati_soulseek, sposta_musica
from app.musica_download import ScaricaMusica, parole_ricerca
from app.rete import ErroreServizio
from app.soulseek import cartella_remota, file_del_download, nome_file, scegli_album, scegli_brano, stato_file

MB = 1024**2


def f(percorso, size=8 * MB, bitrate=320):
    return {"filename": percorso, "size": size, "bitRate": bitrate}


def risposta(utente, *file, libero=True, coda=0, velocita=1_000_000):
    return {"username": utente, "files": list(file), "hasFreeUploadSlot": libero, "queueLength": coda,
            "uploadSpeed": velocita}


def test_percorsi_remoti_di_windows():
    p = "@@abcd\\Musica\\Marracash\\Status (2015)\\05 - Sabbie mobili.mp3"
    assert nome_file(p) == "05 - Sabbie mobili.mp3"
    assert cartella_remota(p) == "@@abcd\\Musica\\Marracash\\Status (2015)"
    assert cartella_remota("solo.mp3") == ""


def test_parole_ricerca_senza_segni():
    # su Soulseek "-parola" vuol dire "senza parola"
    assert parole_ricerca("AC/DC", "Back In Black - Remastered") == "AC DC Back In Black Remastered"


def test_brano_giusto_dall_utente_migliore():
    risposte = [
        risposta("lento", f("Musica\\Marracash\\Status\\05 - Sabbie mobili.mp3"), libero=False, coda=30),
        risposta("veloce", f("Musica\\Marracash\\Status\\05 - Sabbie mobili.mp3")),
        risposta("live", f("Musica\\Marracash\\Live\\Sabbie mobili (Live).mp3")),
        risposta("altro", f("Musica\\Altro\\Sabbie mobili.mp3")),  # altro artista
        risposta("video", f("Video\\Marracash\\Sabbie mobili.mp4")),
    ]
    utente, file = scegli_brano(risposte, "Marracash", "Sabbie mobili")
    assert utente == "veloce" and file["filename"].endswith("05 - Sabbie mobili.mp3")
    # chi ha già fallito non si riprova
    assert scegli_brano(risposte, "Marracash", "Sabbie mobili", {"veloce"})[0] == "lento"
    assert scegli_brano(risposte, "Marracash", "Sabbie mobili", {"veloce", "lento"}) is None


def test_la_versione_live_se_la_chiedi():
    risposte = [risposta("u", f("Marracash\\Sabbie mobili (Live).mp3"))]
    assert scegli_brano(risposte, "Marracash", "Sabbie mobili (Live)") is not None
    assert scegli_brano(risposte, "Marracash", "Sabbie mobili") is None


def test_album_intero_da_una_cartella_sola():
    cartella = "Musica\\Marracash\\Status (2015)\\"
    completo = [f(f"{cartella}{i:02d} - Brano {i}.mp3") for i in range(1, 13)] + [f(cartella + "cover.jpg", 200_000)]
    risposte = [
        risposta("metà", *[f(f"{cartella}{i:02d} - Brano {i}.mp3") for i in range(1, 5)]),
        risposta("giusto", *completo),
        risposta("discografia", *[f(f"Marracash Discografia\\Status\\{i:02d}.mp3") for i in range(1, 13)]),
    ]
    utente, file = scegli_album(risposte, "Marracash", "Status", brani=12)
    assert utente == "giusto" and len(file) == 13  # 12 brani e la copertina
    assert scegli_album(risposte, "Marracash", "Persona", brani=12) is None


def test_stati_di_slskd():
    assert stato_file("Completed, Succeeded") == "finito"
    assert stato_file("Completed, Errored") == "errore"
    assert stato_file("Completed, Rejected") == "errore"
    assert stato_file("Queued, Remotely") == "in_corso"
    assert stato_file("InProgress") == "in_corso"


def test_file_di_un_download():
    utenti = [{"username": "u", "directories": [{"files": [{"filename": "a"}, {"filename": "b"}]}]},
              {"username": "v", "directories": [{"files": [{"filename": "a"}]}]}]
    assert file_del_download(utenti, "u", {"a"}) == [{"filename": "a"}]
    assert file_del_download(utenti, "x", {"a"}) == []


def test_sposta_nella_cartella_della_musica(tmp_path):
    origine = tmp_path / "downloads" / "soulseek" / "mediabox-1-1"
    origine.mkdir(parents=True)
    (origine / "01 - Uno.mp3").write_bytes(b"x")
    (origine / "cover.jpg").write_bytes(b"y")
    destinazione = tmp_path / "musica" / "Marracash" / "Status (2015)"
    assert sposta_musica(origine, destinazione) == 2
    assert sorted(p.name for p in destinazione.iterdir()) == ["01 - Uno.mp3", "cover.jpg"]
    assert not origine.exists()
    assert sposta_musica(origine, destinazione) == 0


# --- ScaricaMusica: prima Soulseek, poi gli indexer ------------------------------

class ArchivioFinto:
    def __init__(self):
        self.voci = {}

    def nuovo_download(self, **campi):
        self.voci[7] = {"id": 7, **campi}
        return 7

    def aggiorna_download(self, id_download, **campi):
        self.voci[id_download].update(campi)

    def download(self, id_download):
        return self.voci.get(id_download)


class DownloadFinto:
    def __init__(self, rifiuta=()):
        self.archivio = ArchivioFinto()
        self.torrent = None
        self.soulseek = []
        self.lavori = []
        self.rifiuta = set(rifiuta)

    async def da_torrent(self, **kw):
        self.torrent = kw
        return kw["id_download"]

    async def da_soulseek(self, id_download, utente, file, dove, provati, nota=""):
        if utente in self.rifiuta:
            raise ErroreServizio(f"L'utente {utente} di Soulseek non è più collegato.")
        self.soulseek.append({"utente": utente, "file": file, "dove": dove, "provati": provati, "nota": nota})

    def cerca_in_sottofondo(self, id_download, coro):
        self.lavori.append(coro)


class DeezerFinto:
    async def _get(self, percorso, durata=0):
        if percorso.startswith("album/"):
            return {"title": "Status", "artist": {"name": "Marracash"}, "release_date": "2015-01-20",
                    "cover_medium": "", "nb_tracks": 2}
        return {"title": "Sabbie mobili", "artist": {"name": "Marracash"},
                "album": {"title": "Status", "cover_medium": ""}}


class SoulseekFinto:
    attivo = True

    def __init__(self, *risposte, errore=False):
        self.risposte = list(risposte)
        self.errore = errore
        self.ricerche = []

    async def cerca(self, testo):
        self.ricerche.append(testo)
        if self.errore:
            raise ErroreServizio("Soulseek (slskd) non risponde.")
        return self.risposte


class ProwlarrFinto:
    def __init__(self, *risultati):
        self.risultati = list(risultati)
        self.ricerche = 0

    async def _cerca_testo(self, testo, categoria):
        self.ricerche += 1
        return self.risultati

    async def scarica_torrent(self, risultato):
        return risultato["magnetUrl"], None


CONFIG = type("C", (), {"cartella_musica": "/data/media/musica", "min_fonti": 3})()
TORRENT = {"title": "Marracash - Status (2015) MP3", "seeders": 20, "size": 100 * MB, "protocol": "torrent",
           "guid": "g", "indexerId": 1, "magnetUrl": "magnet:?xt=urn:btih:" + "a" * 40}


def esegui(scarica, download, cosa="brano"):
    async def prova():
        esito = await (scarica.brano(1) if cosa == "brano" else scarica.album(1))
        for lavoro in download.lavori:
            await lavoro
        return esito

    return asyncio.run(prova())


def test_brano_prima_da_soulseek():
    download = DownloadFinto()
    slsk = SoulseekFinto(risposta("u", f("Marracash\\Status\\05 - Sabbie mobili.mp3")))
    prowlarr = ProwlarrFinto(TORRENT)
    esito = esegui(ScaricaMusica(CONFIG, DeezerFinto(), prowlarr, download, slsk), download)
    assert "Soulseek" in esito["messaggio"]
    assert slsk.ricerche == ["Marracash Sabbie mobili"]
    (partito,) = download.soulseek
    assert partito["utente"] == "u" and partito["dove"] == "Marracash/Status" and partito["provati"] == []
    assert download.torrent is None and prowlarr.ricerche == 0  # gli indexer non servono


def test_utente_scollegato_si_passa_al_prossimo():
    download = DownloadFinto(rifiuta={"primo"})
    slsk = SoulseekFinto(risposta("primo", f("Marracash\\Sabbie mobili.mp3")),
                         risposta("secondo", f("Marracash\\Sabbie mobili.mp3"), libero=False))
    esegui(ScaricaMusica(CONFIG, DeezerFinto(), ProwlarrFinto(TORRENT), download, slsk), download)
    assert [p["utente"] for p in download.soulseek] == ["secondo"]


def test_se_soulseek_non_ce_l_ha_si_usano_gli_indexer():
    download = DownloadFinto()
    slsk = SoulseekFinto(risposta("u", f("Altro\\Altro.mp3")))
    esegui(ScaricaMusica(CONFIG, DeezerFinto(), ProwlarrFinto(TORRENT), download, slsk), download)
    assert download.soulseek == [] and download.torrent["cartella"] == "/data/media/musica/Marracash"


def test_se_slskd_e_spento_si_usano_gli_indexer():
    download = DownloadFinto()
    slsk = SoulseekFinto(errore=True)
    esegui(ScaricaMusica(CONFIG, DeezerFinto(), ProwlarrFinto(TORRENT), download, slsk), download)
    assert download.torrent is not None


def test_senza_soulseek_come_prima():
    download = DownloadFinto()
    esito = esegui(ScaricaMusica(CONFIG, DeezerFinto(), ProwlarrFinto(TORRENT), download), download)
    assert "Soulseek" not in esito["messaggio"] and download.torrent is not None


def test_album_da_soulseek_nella_cartella_con_l_anno():
    download = DownloadFinto()
    slsk = SoulseekFinto(risposta("u", f("Marracash\\Status\\01 - Uno.flac"), f("Marracash\\Status\\02 - Due.flac")))
    esegui(ScaricaMusica(CONFIG, DeezerFinto(), ProwlarrFinto(), download, slsk), download, "album")
    (partito,) = download.soulseek
    assert partito["dove"] == "Marracash/Status (2015)" and len(partito["file"]) == 2


def test_ripiego_esclude_gli_utenti_gia_provati_poi_indexer():
    download = DownloadFinto()
    slsk = SoulseekFinto(risposta("u", f("Marracash\\Sabbie mobili.mp3")))
    scarica = ScaricaMusica(CONFIG, DeezerFinto(), ProwlarrFinto(TORRENT), download, slsk)
    voce = {"id": 7, "url": "deezer:brano:1", "tipo": "soulseek", "fonte": "soulseek"}
    download.archivio.voci[7] = dict(voce)
    asyncio.run(scarica.ripiego(voce, ["u"]))
    # l'unico utente che ce l'ha non l'ha mandato: si va sugli indexer, e la voce torna un torrent
    assert download.soulseek == [] and download.torrent is not None
    assert download.archivio.voci[7]["tipo"] == "torrent" and download.archivio.voci[7]["fonte"] == "prowlarr"


# --- GestoreDownload: seguire i download di slskd ----------------------------------

class SlskdFinto:
    attivo = True

    def __init__(self):
        self.utenti = []
        self.tolti = []
        self.messi = []

    async def scarica(self, utente, file, cartella):
        self.messi.append((utente, cartella))

    async def trasferimenti(self):
        return self.utenti

    async def togli(self, utente, file):
        self.tolti.append((utente, [x["filename"] for x in file]))


class JellyfinFinto:
    def __init__(self):
        self.avvisi = []

    async def avvisa_nuovo(self, percorso):
        self.avvisi.append(percorso)


def gestore(tmp_path):
    config = type("C", (), {"cartella_download": tmp_path / "downloads", "cartella_musica": str(tmp_path / "musica"),
                            "indirizzo_pubblico": "http://mediabox.local"})()
    archivio = Archivio(tmp_path / "prova.db")
    g = GestoreDownload(config, archivio, None, None, None, None, JellyfinFinto())
    g.soulseek = SlskdFinto()
    return g


def nuova_voce(g):
    return g.archivio.nuovo_download(tmdb_id=None, titolo="Marracash · Status", anno="", poster="",
                                     fonte="prowlarr", tipo="torrent", url="deezer:album:1", categoria="musica",
                                     stato="ricerca")


def test_download_finito_va_nella_musica(tmp_path):
    g = gestore(tmp_path)
    id_download = nuova_voce(g)

    async def prova():
        await g.da_soulseek(id_download, "u", [f("M\\Status\\01.mp3", 10)], "Marracash/Status (2015)", [])
        voce = g.archivio.download(id_download)
        assert voce["tipo"] == "soulseek" and voce["stato"] == "in_corso" and voce["fonte"] == "soulseek"
        assert "In coda" in voce["messaggio"]
        cartella = Path(voce["percorso"])
        assert cartella == tmp_path / "downloads" / "soulseek" / f"mediabox-{id_download}-1"
        cartella.mkdir(parents=True)
        (cartella / "01.mp3").write_bytes(b"x" * 10)
        g.soulseek.utenti = [{"username": "u", "directories": [{"files": [
            {"id": "1", "filename": "M\\Status\\01.mp3", "size": 10, "bytesTransferred": 10,
             "state": "Completed, Succeeded"}]}]}]
        await g._controlla_soulseek()
        for compito in list(g._in_sottofondo):
            await compito

    asyncio.run(prova())
    voce = g.archivio.download(id_download)
    destinazione = tmp_path / "musica" / "Marracash" / "Status (2015)"
    assert voce["stato"] == "importato" and voce["percorso"] == str(destinazione)
    assert (destinazione / "01.mp3").exists()
    assert g.jellyfin.avvisi == [str(destinazione)]
    assert g.soulseek.tolti == [("u", ["M\\Status\\01.mp3"])]  # tolto dall'elenco di slskd


def test_utente_che_non_manda_si_cambia(tmp_path):
    g = gestore(tmp_path)
    id_download = nuova_voce(g)
    ripieghi = []

    async def ripiego(voce, provati):
        ripieghi.append(provati)

    g.ripiego_musica = ripiego

    async def prova():
        await g.da_soulseek(id_download, "u", [f("M\\01.mp3", 10)], "Marracash/Status", [])
        g.soulseek.utenti = [{"username": "u", "directories": [{"files": [
            {"id": "1", "filename": "M\\01.mp3", "size": 10, "bytesTransferred": 0, "state": "Completed, Rejected"}]}]}]
        await g._controlla_soulseek()
        await asyncio.sleep(0)

    asyncio.run(prova())
    assert ripieghi == [["u"]]
    assert g.archivio.download(id_download)["stato"] == "ricerca"
    assert g.soulseek.tolti == [("u", ["M\\01.mp3"])]


def test_in_coda_troppo_a_lungo_si_cambia(tmp_path):
    g = gestore(tmp_path)
    id_download = nuova_voce(g)
    g.ripiego_musica = None

    async def prova():
        await g.da_soulseek(id_download, "u", [f("M\\01.mp3", 10)], "Marracash/Status", [])
        voce = g.archivio.download(id_download)
        dati = dati_soulseek(voce)
        dati["dal"] -= 3600
        g.archivio.aggiorna_download(id_download, nome_file=json.dumps(dati))
        g.soulseek.utenti = [{"username": "u", "directories": [{"files": [
            {"id": "1", "filename": "M\\01.mp3", "size": 10, "bytesTransferred": 0, "state": "Queued, Remotely"}]}]}]
        await g._controlla_soulseek()

    asyncio.run(prova())
    voce = g.archivio.download(id_download)
    assert voce["stato"] == "errore" and "mezz'ora" in voce["messaggio"]


def test_annulla_ferma_slskd_e_cancella_i_file(tmp_path):
    g = gestore(tmp_path)
    id_download = nuova_voce(g)

    async def prova():
        await g.da_soulseek(id_download, "u", [f("M\\01.mp3", 10)], "Marracash/Status", [])
        cartella = Path(g.archivio.download(id_download)["percorso"])
        cartella.mkdir(parents=True)
        (cartella / "01.mp3").write_bytes(b"x")
        g.soulseek.utenti = [{"username": "u", "directories": [{"files": [
            {"id": "1", "filename": "M\\01.mp3", "size": 10, "state": "InProgress"}]}]}]
        await g.annulla(id_download)
        return cartella

    cartella = asyncio.run(prova())
    assert not cartella.exists() and g.archivio.download(id_download) is None
    assert g.soulseek.tolti == [("u", ["M\\01.mp3"])]


# --- un brano che da solo non si trova: l'album intero -------------------------------------

class SoulseekPerTesto(SoulseekFinto):
    """Risposte diverse per ogni ricerca (il brano, poi l'album)."""

    def __init__(self, per_testo):
        super().__init__()
        self.per_testo = per_testo

    async def cerca(self, testo):
        self.ricerche.append(testo)
        return self.per_testo.get(testo, [])


def test_brano_non_trovato_da_solo_si_prende_l_album_che_lo_contiene():
    album = risposta("u", f("Musica\\Marracash\\Status\\01 - Status.mp3"),
                     f("Musica\\Marracash\\Status\\05 - Sabbie Mobili (feat. Tizio).mp3"),
                     f("Musica\\Marracash\\Status\\cover.jpg", size=MB))
    download = DownloadFinto()
    slsk = SoulseekPerTesto({"Marracash Status": [album]})  # "Marracash Sabbie mobili" non dà niente
    prowlarr = ProwlarrFinto(TORRENT)
    esegui(ScaricaMusica(CONFIG, DeezerFinto(), prowlarr, download, slsk), download)
    assert slsk.ricerche == ["Marracash Sabbie mobili", "Marracash Status"]
    (partito,) = download.soulseek
    assert partito["dove"] == "Marracash/Status" and len(partito["file"]) == 3  # due brani e la copertina
    assert "tutto l'album" in partito["nota"] and prowlarr.ricerche == 0


def test_l_album_senza_quel_brano_non_va_bene():
    album = risposta("u", f("Marracash\\Status\\01 - Status.mp3"), f("Marracash\\Status\\02 - Altro.mp3"))
    download = DownloadFinto()
    slsk = SoulseekPerTesto({"Marracash Status": [album]})
    esegui(ScaricaMusica(CONFIG, DeezerFinto(), ProwlarrFinto(TORRENT), download, slsk), download)
    assert download.soulseek == [] and download.torrent is not None  # si passa agli indexer


def test_scegli_album_con_brano_scarta_le_altre_versioni():
    live = risposta("u", f("Marracash\\Status\\05 - Sabbie mobili (Live).mp3"), f("Marracash\\Status\\01 - Status.mp3"))
    assert scegli_album([live], "Marracash", "Status", con_brano="Sabbie mobili") is None
    assert scegli_album([live], "Marracash", "Status", con_brano="Sabbie mobili (Live)") is not None
