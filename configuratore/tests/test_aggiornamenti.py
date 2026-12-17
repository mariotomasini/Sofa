"""Aggiornamenti da GitHub: si scarica e si installa solo quello che è cambiato."""

import io
import json
import zipfile
from pathlib import Path

import httpx

from configuratore import aggiornamenti as agg


def archivio(file: dict[str, str]) -> bytes:
    dati = io.BytesIO()
    with zipfile.ZipFile(dati, "w") as z:
        for nome, contenuto in file.items():
            info = zipfile.ZipInfo(f"mariotomasini-Sofa-abc123/{nome}")
            info.external_attr = (0o755 if nome == "mediabox" else 0o644) << 16
            z.writestr(info, contenuto)
    return dati.getvalue()


NUOVA = {
    "VERSION": "1.3.0\n",
    "mediabox": "#!/bin/bash\necho nuovo\n",
    "cerca/app/main.py": "print('cerca')\n",
    "configuratore/configuratore/x.py": "print('nuovo')\n",
    ".env.example": "IMG_A=2\nIMG_B=2\nIMG_C=1\n",
    ".env": "ADMIN_PASSWORD=da-non-usare\n",
    "generato/docker-compose.yml": "da non toccare\n",
}


def prepara(tmp_path):
    for nome, contenuto in {
        "VERSION": "1.3.0\n",
        "mediabox": "#!/bin/bash\necho vecchio\n",
        "cerca/app/main.py": "print('cerca')\n",
        "configuratore/configuratore/x.py": "print('vecchio')\n",
        ".env.example": "IMG_A=1\nIMG_B=1\nIMG_C=1\n",
        ".env": "ADMIN_PASSWORD=segreta\nIMG_A=1\nIMG_B=scelta-a-mano\nIMG_C=1\n",
        "generato/docker-compose.yml": "mio\n",
    }.items():
        (tmp_path / nome).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / nome).write_text(contenuto)
    return tmp_path


def github(release=None, sha="abc123", file=NUOVA, rotto=False):
    richieste = []

    def gestore(r: httpx.Request) -> httpx.Response:
        richieste.append(r.url.path)
        if rotto:
            raise httpx.ConnectError("niente rete")
        if r.url.path.endswith("/releases/latest"):
            if release:
                return httpx.Response(200, json={"tag_name": release, "name": f"mediabox {release}",
                                                 "published_at": "2026-11-20T10:00:00Z",
                                                 "zipball_url": f"https://api.github.com/repos/x/y/zipball/{release}"})
            return httpx.Response(404, json={"message": "Not Found"})
        if r.url.path.endswith("/commits/main"):
            return httpx.Response(200, json={"sha": sha, "commit": {"message": "Cerca più veloce\n\ndettagli",
                                                                     "committer": {"date": "2026-11-20T09:00:00Z"}}})
        if "/zipball/" in r.url.path:
            return httpx.Response(200, content=archivio(file))
        return httpx.Response(404)

    return httpx.Client(transport=httpx.MockTransport(gestore)), richieste


def test_senza_release_segue_il_ramo_principale_e_installa_solo_il_necessario(tmp_path):
    cartella = prepara(tmp_path)
    client, _ = github()
    esito = agg.controlla(cartella, client)
    assert esito["disponibile"] and esito["ultima"]["fonte"] == "main"
    assert esito["ultima"]["messaggio"] == "Cerca più veloce"

    piano = agg.installa(cartella, client)
    assert piano["cerca"] is False  # Cerca non è cambiato: niente da ricostruire
    assert piano["configuratore"] is True and piano["configura"] is True
    assert piano["file_cambiati"] == 3  # mediabox, configuratore, .env.example
    assert piano["immagini"] == ["IMG_A"]  # IMG_B era stata cambiata a mano, IMG_C è uguale
    env = (cartella / ".env").read_text()
    assert "ADMIN_PASSWORD=segreta" in env and "IMG_A=2" in env and "IMG_B=scelta-a-mano" in env
    assert (cartella / "generato/docker-compose.yml").read_text() == "mio\n"
    assert (cartella / "mediabox").read_text().endswith("nuovo\n")
    assert (cartella / "mediabox").stat().st_mode & 0o111  # resta eseguibile
    assert json.loads((cartella / agg.PIANO).read_text())["id"] == "abc123"
    assert agg.installata(cartella)["id"] == "abc123"
    assert agg.leggi_stato(cartella)["fase"] == "installo"
    # la pagina delle impostazioni gira con un altro utente: i file di stato devono essere leggibili da tutti
    for nome in (agg.STATO, agg.PIANO, agg.INSTALLATA):
        assert (cartella / nome).stat().st_mode & 0o044 == 0o044

    # stesso commit: niente da fare, e non si scarica niente
    client, richieste = github()
    assert agg.controlla(cartella, client)["disponibile"] is False
    assert agg.installa(cartella, client) is None
    assert not any("zipball" in r for r in richieste)
    assert agg.leggi_stato(cartella)["fase"] == "aggiornato"


def test_con_le_release_conta_il_numero_di_versione(tmp_path):
    cartella = prepara(tmp_path)
    client, _ = github(release="v1.3.0")
    assert agg.controlla(cartella, client)["disponibile"] is False  # stessa versione
    client, _ = github(release="v1.4.0", file={**NUOVA, "VERSION": "1.4.0\n"})
    esito = agg.controlla(cartella, client)
    assert esito["disponibile"] and esito["ultima"]["versione"] == "1.4.0"
    piano = agg.installa(cartella, client)
    assert piano["versione"] == "1.4.0" and agg.installata(cartella)["fonte"] == "release"


def test_senza_internet_lo_dice(tmp_path, monkeypatch):
    monkeypatch.setattr(agg.time, "sleep", lambda s: None)
    cartella = prepara(tmp_path)
    client, _ = github(rotto=True)
    esito = agg.controlla(cartella, client)
    assert esito["disponibile"] is False and "Internet" in esito["errore"]


def test_archivio_sbagliato_non_tocca_niente(tmp_path):
    cartella = prepara(tmp_path)
    client, _ = github(file={"README.md": "altro progetto"})
    try:
        agg.installa(cartella, client)
        raise AssertionError("doveva fallire")
    except agg.ErroreAggiornamento as exc:
        assert "mediabox" in str(exc)
    assert (cartella / "mediabox").read_text().endswith("vecchio\n")
    assert agg.leggi_stato(cartella)["fase"] == "errore"


def github_che_cambia(stato: dict):
    """GitHub finto: un commit su main (con ETag), nessuna Release."""
    chiamate = []

    def gestore(r: httpx.Request) -> httpx.Response:
        chiamate.append((r.url.path, r.headers.get("If-None-Match", "")))
        if r.url.path.endswith("/releases/latest"):
            return httpx.Response(404)
        etag = f'"{stato["sha"]}"'
        if r.headers.get("If-None-Match") == etag:
            return httpx.Response(304)
        return httpx.Response(200, headers={"etag": etag}, json={
            "sha": stato["sha"], "commit": {"message": "Novità", "committer": {"date": "2026-11-27T10:00:00Z"}}})

    return httpx.Client(transport=httpx.MockTransport(gestore)), chiamate


def test_controllo_ogni_minuto_avvia_l_aggiornamento_da_solo(tmp_path):
    (tmp_path / ".env").write_text("AGGIORNAMENTI_AUTOMATICI=si\nMEDIA_DIR=/srv/media\n")
    (tmp_path / agg.INSTALLATA).write_text(json.dumps({"fonte": "main", "id": "aaa"}))
    github = {"sha": "aaa"}
    client, chiamate = github_che_cambia(github)

    # stessa versione installata: niente da fare; il minuto dopo GitHub risponde 304 (gratis)
    assert agg.un_controllo(tmp_path, client, adesso=1000) == "nessuna"
    assert agg.un_controllo(tmp_path, client, adesso=1060) == "uguale"
    assert chiamate[-1][1] == '"aaa"'

    # esce un commit nuovo: parte l'aggiornamento, come con il pulsante "Aggiorna ora"
    github["sha"] = "bbb"
    assert agg.un_controllo(tmp_path, client, adesso=1120) == "avviato"
    assert (tmp_path / ".da-aggiornare").exists()
    assert (tmp_path / ".da-applicare").read_text() == "/srv/media"
    assert agg.leggi_stato(tmp_path)["fase"] == "in_attesa"

    # mentre aggiorna non si richiede di nuovo
    assert agg.un_controllo(tmp_path, client, adesso=1180) == "occupato"

    # aggiornamento fallito (la versione installata è ancora quella vecchia): non riparte ogni minuto
    (tmp_path / ".da-aggiornare").unlink()
    agg.scrivi_stato(tmp_path, "errore", "no")
    assert agg.un_controllo(tmp_path, client, adesso=1240) == "uguale"
    assert agg.un_controllo(tmp_path, client, adesso=1120 + agg.CONTROLLO_COMPLETO_OGNI) == "gia_chiesto"


def test_controllo_spento_dalle_impostazioni(tmp_path):
    (tmp_path / ".env").write_text("AGGIORNAMENTI_AUTOMATICI=no\n")
    client, chiamate = github_che_cambia({"sha": "x"})
    assert agg.un_controllo(tmp_path, client, adesso=1) == "spento" and chiamate == []


def test_perche_github_non_risponde_in_parole_semplici():
    import httpx

    dns = httpx.ConnectError("[Errno -3] Temporary failure in name resolution")
    assert "DNS" in agg.perche_rete(dns)
    assert "15 secondi" in agg.perche_rete(httpx.ConnectTimeout("timed out"))
    assert "lentamente" in agg.perche_rete(httpx.ReadTimeout("timed out"))
    assert "data e ora" in agg.perche_rete(httpx.ConnectError("[SSL: CERTIFICATE_VERIFY_FAILED]"))
    assert "ConnectError" in agg.perche_rete(httpx.ConnectError("Connection reset"))


def test_un_intoppo_passeggero_si_riprova(monkeypatch):
    import httpx

    monkeypatch.setattr(agg.time, "sleep", lambda s: None)
    chiamate = []

    def gestore(r):
        chiamate.append(r.url.path)
        if len(chiamate) == 1:
            raise httpx.ConnectError("[Errno -3] Temporary failure in name resolution")
        if r.url.path.endswith("/releases/latest"):
            return httpx.Response(404)
        return httpx.Response(200, json={"sha": "abc", "commit": {"message": "Prova"}})

    with httpx.Client(transport=httpx.MockTransport(gestore)) as client:
        nuova = agg.ultima(Path("/inesistente"), client)
    assert nuova["id"] == "abc" and len(chiamate) == 3


def test_scaricata_prima_del_backup_si_installa_senza_internet(tmp_path, monkeypatch):
    monkeypatch.setattr(agg.time, "sleep", lambda s: None)
    cartella = prepara(tmp_path)
    client, _ = github()
    assert agg.scarica(cartella, client)["id"] == "abc123"
    assert (cartella / agg.SCARICATO).exists()
    # dopo il backup GitHub non risponde: l'installazione usa quella già scaricata
    rotto, richieste = github(rotto=True)
    piano = agg.installa(cartella, rotto)
    assert piano is not None and richieste == []
    assert not (cartella / agg.SCARICATO).exists() and not (cartella / agg.SCARICATO_INFO).exists()
    assert agg.installata(cartella)["id"] == "abc123"


def test_niente_di_nuovo_non_scarica(tmp_path, monkeypatch):
    cartella = prepara(tmp_path)
    client, _ = github()
    agg.installa(cartella, client)
    assert agg.scarica(cartella, client) is None and not (cartella / agg.SCARICATO).exists()


def test_un_aggiornamento_interrotto_non_blocca_per_sempre(tmp_path):
    import time

    from configuratore import aggiornamenti as a

    adesso = time.time()
    a.scrivi_stato(tmp_path, "installo", "Aggiorno…")
    assert a._in_corso(tmp_path, adesso)
    assert not a._in_corso(tmp_path, adesso + a.SCADE_DOPO + 60)
    a.scrivi_stato(tmp_path, "fatto")
    assert not a._in_corso(tmp_path, adesso)
