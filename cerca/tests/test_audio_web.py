"""YouTube e SoundCloud, le ultime fonti della musica: scelta, ordine delle fonti, download finito."""

import asyncio
import json
import shutil
from pathlib import Path

import pytest

from app.audio_web import SoundCloud, YouTube, candidati, errore_fonte, leggi_progresso, tagga
from app.download import GestoreDownload
from app.musica_download import ScaricaMusica
from app.rete import ErroreServizio


def v(id_video, titolo, canale="Qualcuno", durata=192):
    return {"id": id_video, "title": titolo, "channel": canale, "duration": durata}


# --- scelta del video ----------------------------------------------------------------

def test_prima_il_canale_topic_poi_la_durata_giusta():
    video = [
        v("ufficiale", "Marracash - CRAZY LOVE", "Marracash", 219),  # video con l'intro: troppo lungo
        v("testo", "Marracash - Crazy Love (Testo/Lyrics)", "Fan", 190),
        v("topic", "Crazy Love", "Marracash - Topic", 192),
        v("altro", "Mahmood - Soldi", "Mahmood", 192),
    ]
    assert [x["id"] for x in candidati(video, "Marracash", "Crazy Love", 192)] == ["topic", "testo"]


def test_si_scartano_live_cover_e_concerti():
    video = [
        v("live", "Marracash - Crazy Love (Radio Italia Live 18/02/2022)", "Radio Italia"),
        v("cover", "Crazy Love - Marracash cover chitarra", "Chitarrista"),
        v("concerto", "30/06/22 - Marracash \"Crazy Love\" (Tim Summer Hits)", "Nunzio", 180),
        v("mix", "Marracash - Crazy Love e tutte le altre", "Marracash", 3600),
        v("buono", "Marracash - Crazy Love", "Top Squad", 193),
    ]
    assert [x["id"] for x in candidati(video, "Marracash", "Crazy Love", 192)] == ["buono"]


def test_live_va_bene_se_e_nel_titolo_del_brano():
    video = [v("x", "Pino Daniele - Napule è (Live)", "Pino Daniele - Topic", 300)]
    assert candidati(video, "Pino Daniele", "Napule è (Live)", 300)
    assert not candidati(video, "Pino Daniele", "Napule è", 300)


def test_senza_durata_su_deezer_va_bene_lo_stesso():
    assert candidati([v("x", "Marracash - Crazy Love", durata=0)], "Marracash", "Crazy Love", 0)


def test_l_artista_deve_esserci():
    assert not candidati([v("x", "Crazy Love", "Van Morrison - Topic")], "Marracash", "Crazy Love", 192)


def test_avanzamento_di_yt_dlp():
    assert leggi_progresso("mbx 1000 4000 NA 250.5") == (1000, 4000, 250)
    assert leggi_progresso("mbx 1000 NA 5000 NA") == (1000, 5000, 0)
    assert leggi_progresso("[download] 10%") is None


def test_messaggio_se_youtube_blocca():
    assert "robot" in errore_fonte("YouTube", "ERROR: Sign in to confirm you’re not a bot").cosa
    assert "mediabox update" in errore_fonte("SoundCloud", "ERROR: qualcosa").cosa_fare


def test_soundcloud_prima_il_profilo_dell_artista_niente_anteprime_ne_bootleg():
    risultati = [  # come li dà yt-dlp: "uploader", niente "channel"
        {"id": "1", "title": "CRAZY LOVE", "uploader": "Marracash", "duration": 192.7},
        {"id": "2", "title": "CRAZY LOVE", "uploader": "Marracash", "duration": 30.0},  # anteprima
        {"id": "3", "title": "MARRACASH - CRAZY LOVE (LAAGS & Bwonces Bootleg)", "uploader": "Bwonces", "duration": 192},
        {"id": "4", "title": "Marracash - Crazy Love", "uploader": "fan", "duration": 193},
    ]
    assert [x["id"] for x in candidati(risultati, "Marracash", "Crazy Love", 192)] == ["1", "4"]


def test_indirizzi_delle_due_fonti():
    config = type("C", (), {"musica_youtube": True, "musica_soundcloud": False})()
    assert YouTube(config).indirizzo({"id": "abc"}) == "https://www.youtube.com/watch?v=abc"
    assert SoundCloud(config).indirizzo({"id": "9", "url": "https://api.soundcloud.com/tracks/x"}).endswith("/x")
    assert SoundCloud(config).indirizzo({"id": "9"}) == "https://api.soundcloud.com/tracks/9"
    assert not SoundCloud(config).attivo


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="serve ffmpeg")
def test_etichette_e_nome_con_il_punto(tmp_path):
    origine = tmp_path / "abc.m4a"
    import subprocess
    subprocess.run(["ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i", "sine=duration=1", "-c:a", "aac",
                    str(origine)], check=True)
    finale = asyncio.run(tagga(origine, tmp_path / "Mr. Brightside", {"title": "Mr. Brightside", "artist": "The Killers"}))
    assert finale.name == "Mr. Brightside.m4a" and finale.is_file() and not origine.exists()


# --- ordine delle fonti ---------------------------------------------------------------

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
    def __init__(self):
        self.archivio = ArchivioFinto()
        self.lavori = []
        self.torrent = None
        self.finiti = []

    async def da_torrent(self, **kw):
        self.torrent = kw
        return kw["id_download"]

    def cerca_in_sottofondo(self, id_download, coro):
        self.lavori.append(coro)

    def musica_finita(self, id_download):
        self.finiti.append(id_download)


class DeezerFinto:
    async def _get(self, percorso, durata=0):
        if percorso.startswith("album/"):
            return {"title": "Status", "artist": {"name": "Marracash"}, "release_date": "2015-01-20",
                    "cover_medium": "", "nb_tracks": 2,
                    "tracks": {"data": [{"title_short": "Status", "duration": 200},
                                        {"title_short": "Brano che non c'è", "duration": 180}]}}
        return {"title": "Sabbie mobili", "artist": {"name": "Marracash"}, "duration": 210,
                "album": {"title": "Status", "cover_medium": ""}}


class ProwlarrFinto:
    def __init__(self, *risultati, errore=False):
        self.risultati, self.errore = list(risultati), errore

    async def _cerca_testo(self, testo, categoria):
        if self.errore:
            raise ErroreServizio("Prowlarr non risponde.")
        return self.risultati

    async def scarica_torrent(self, risultato):
        return risultato["magnetUrl"], None


class YouTubeFinto:
    attivo = True
    nome, chiave = "YouTube", "youtube"

    def __init__(self, blocca=False, non_scaricabili=(), manca=()):
        self.blocca, self.non_scaricabili, self.manca = blocca, set(non_scaricabili), set(manca)
        self.ricerche, self.scaricati = [], []

    async def cerca(self, testo):
        self.ricerche.append(testo)
        if self.blocca:
            raise errore_fonte(self.nome, "Sign in to confirm you're not a bot")
        if "non c" in testo or any(m in testo for m in self.manca):
            return []
        titolo = testo.removeprefix("Marracash ")
        durata = {"Sabbie mobili": 210, "Status": 200}[titolo]
        return [v("primo", f"Marracash - {titolo}", "Marracash - Topic", durata),
                v("secondo", f"Marracash - {titolo} (Audio)", "Marracash", durata)]

    async def scarica(self, video, cartella, avanzamento=None, durata=0):
        id_video = video["id"]
        if id_video in self.non_scaricabili:
            raise FileNotFoundError(id_video)
        cartella.mkdir(parents=True, exist_ok=True)
        if avanzamento:
            avanzamento(5, 10, 1)
        file = cartella / f"{self.chiave}-{id_video}.opus"
        file.write_bytes(b"x" * 10)
        self.scaricati.append(id_video)
        return file


class SoundCloudFinto(YouTubeFinto):
    nome, chiave = "SoundCloud", "soundcloud"


TORRENT = {"title": "Marracash - Status (2015) MP3", "seeders": 20, "size": 10**8, "protocol": "torrent",
           "guid": "g", "indexerId": 1, "magnetUrl": "magnet:?xt=urn:btih:" + "a" * 40}


def config(tmp_path):
    return type("C", (), {"cartella_musica": str(tmp_path / "musica"), "min_fonti": 3,
                          "cartella_download": tmp_path / "downloads"})()


def esegui(scarica, download, cosa="brano"):
    async def prova():
        esito = await (scarica.brano(1) if cosa == "brano" else scarica.album(1))
        for lavoro in download.lavori:
            await lavoro
        return esito

    return asyncio.run(prova())


def test_youtube_solo_se_gli_indexer_non_ce_l_hanno(tmp_path):
    download, yt = DownloadFinto(), YouTubeFinto()
    esegui(ScaricaMusica(config(tmp_path), DeezerFinto(), ProwlarrFinto(TORRENT), download, fonti_web=[yt]), download)
    assert download.torrent is not None and yt.ricerche == []


def test_brano_da_youtube(tmp_path):
    download, yt = DownloadFinto(), YouTubeFinto(non_scaricabili={"primo"})
    esito = esegui(ScaricaMusica(config(tmp_path), DeezerFinto(), ProwlarrFinto(), download, fonti_web=[yt]), download)
    assert "su YouTube" in esito["messaggio"]
    assert yt.scaricati == ["secondo"]  # il primo video non si scarica: si prova il prossimo
    voce = download.archivio.voci[7]
    assert voce["tipo"] == "audio_web" and voce["fonte"] == "youtube" and voce["stato"] == "completato"
    assert json.loads(voce["nome_file"])["dove"] == "Marracash/Status" and download.finiti == [7]
    file = sorted(p.name for p in Path(voce["percorso"]).iterdir())
    assert file == ["Sabbie mobili.opus"]  # niente avanzi della cartella "in_corso"


def test_prowlarr_spento_si_prova_youtube(tmp_path):
    download, yt = DownloadFinto(), YouTubeFinto()
    esegui(ScaricaMusica(config(tmp_path), DeezerFinto(), ProwlarrFinto(errore=True), download, fonti_web=[yt]), download)
    assert download.archivio.voci[7]["stato"] == "completato" and yt.scaricati == ["primo"]


def test_album_da_youtube_un_brano_alla_volta(tmp_path):
    download, yt = DownloadFinto(), YouTubeFinto()
    esegui(ScaricaMusica(config(tmp_path), DeezerFinto(), ProwlarrFinto(), download, fonti_web=[yt]), download, "album")
    voce = download.archivio.voci[7]
    assert yt.ricerche == ["Marracash Status", "Marracash Brano che non c è"]
    assert sorted(p.name for p in Path(voce["percorso"]).iterdir()) == ["01 - Status.opus"]
    dati = json.loads(voce["nome_file"])
    assert dati["dove"] == "Marracash/Status (2015)" and dati["nota"] == "Non trovati su YouTube: Brano che non c'è."


def test_youtube_bloccato_lo_dice(tmp_path):
    download, yt = DownloadFinto(), YouTubeFinto(blocca=True)
    scarica = ScaricaMusica(config(tmp_path), DeezerFinto(), ProwlarrFinto(), download, fonti_web=[yt])
    with pytest.raises(ErroreServizio, match="robot"):
        esegui(scarica, download)


def test_youtube_spento_come_prima(tmp_path):
    download, yt = DownloadFinto(), YouTubeFinto()
    yt.attivo = False
    scarica = ScaricaMusica(config(tmp_path), DeezerFinto(), ProwlarrFinto(), download, fonti_web=[yt])
    with pytest.raises(ErroreServizio) as exc:
        esegui(scarica, download)
    assert "YouTube" not in exc.value.cosa and yt.ricerche == []


def test_non_trovato_dice_tutte_le_fonti(tmp_path):
    download = DownloadFinto()
    yt = YouTubeFinto()
    yt.cerca = lambda testo: asyncio.sleep(0, [])
    scarica = ScaricaMusica(config(tmp_path), DeezerFinto(), ProwlarrFinto(), download, fonti_web=[yt])
    with pytest.raises(ErroreServizio, match="sui tuoi indexer né su YouTube"):
        esegui(scarica, download)


# --- a download finito -----------------------------------------------------------------

class JellyfinFinto:
    def __init__(self):
        self.avvisi = []

    async def avvisa_nuovo(self, percorso):
        self.avvisi.append(percorso)


def test_i_brani_finiti_vanno_nella_musica(tmp_path):
    from app.db import Archivio
    archivio = Archivio(tmp_path / "db.sqlite")
    cfg = type("C", (), {"cartella_musica": str(tmp_path / "musica"), "cartella_download": tmp_path / "downloads",
                         "indirizzo_pubblico": "http://x"})()
    jellyfin = JellyfinFinto()
    gestore = GestoreDownload(cfg, archivio, None, None, None, None, jellyfin)
    cartella = tmp_path / "downloads" / "audio_web" / "mediabox-1"
    cartella.mkdir(parents=True)
    (cartella / "01 - Status.opus").write_bytes(b"x")
    id_download = archivio.nuovo_download(
        tmdb_id=None, titolo="Marracash · Status", anno="", poster="", fonte="youtube", tipo="audio_web",
        url="deezer:album:1", categoria="musica", stato="completato", percorso=str(cartella),
        nome_file=json.dumps({"dove": "Marracash/Status (2015)", "nota": "Non trovati su YouTube: Brano 2."}))
    asyncio.run(gestore._passa_a_radarr(id_download))
    voce = archivio.download(id_download)
    assert voce["stato"] == "importato" and voce["messaggio"] == "Non trovati su YouTube: Brano 2."
    assert (tmp_path / "musica" / "Marracash" / "Status (2015)" / "01 - Status.opus").is_file()
    assert not cartella.exists() and jellyfin.avvisi == [str(tmp_path / "musica" / "Marracash" / "Status (2015)")]


def test_se_youtube_blocca_si_prova_soundcloud(tmp_path):
    download, yt, sc = DownloadFinto(), YouTubeFinto(blocca=True), SoundCloudFinto()
    esito = esegui(ScaricaMusica(config(tmp_path), DeezerFinto(), ProwlarrFinto(), download, fonti_web=[yt, sc]), download)
    assert "su YouTube e su SoundCloud" in esito["messaggio"]
    voce = download.archivio.voci[7]
    assert voce["stato"] == "completato" and voce["fonte"] == "soundcloud" and sc.scaricati == ["primo"]


def test_album_un_brano_da_youtube_uno_da_soundcloud(tmp_path):
    download = DownloadFinto()
    yt, sc = YouTubeFinto(manca={"Status"}), SoundCloudFinto()
    esegui(ScaricaMusica(config(tmp_path), DeezerFinto(), ProwlarrFinto(), download, fonti_web=[yt, sc]), download,
           "album")
    voce = download.archivio.voci[7]
    assert sorted(p.name for p in Path(voce["percorso"]).iterdir()) == ["01 - Status.opus"]
    assert sc.ricerche == ["Marracash Status", "Marracash Brano che non c è"]
    assert json.loads(voce["nome_file"])["nota"] == "Non trovati su YouTube né su SoundCloud: Brano che non c'è."


def test_tutte_e_due_bloccate_lo_dice(tmp_path):
    download = DownloadFinto()
    fonti = [YouTubeFinto(blocca=True), SoundCloudFinto(blocca=True)]
    scarica = ScaricaMusica(config(tmp_path), DeezerFinto(), ProwlarrFinto(), download, fonti_web=fonti)
    with pytest.raises(ErroreServizio, match="SoundCloud ha bloccato"):
        esegui(scarica, download)


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="serve ffmpeg")
def test_un_anteprima_di_30_secondi_si_scarta(tmp_path, monkeypatch):
    import subprocess

    async def finto_esegui(self, argomenti, attesa, su_riga=None):
        file = tmp_path / "soundcloud-1.mp3"
        subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i", "sine=duration=30", str(file)],
                       check=True)
        return 0, [str(file)], ""

    monkeypatch.setattr(SoundCloud, "_esegui", finto_esegui)
    sc = SoundCloud(type("C", (), {"musica_soundcloud": True})())
    with pytest.raises(FileNotFoundError):
        asyncio.run(sc.scarica({"id": "1"}, tmp_path, durata=192))
    assert asyncio.run(sc.scarica({"id": "1"}, tmp_path, durata=31)).is_file()  # durata giusta: va bene
