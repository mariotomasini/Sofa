"""Il pulsante "Riavvia" della pagina Controllo servizi: richiesta per il PC e registro."""

import dataclasses

import pytest
from tests.test_accesso import ADMIN, MARIO, cliente

from app import riavvii
from app.config import Config
from app.diagnosi import riavviabili
from app.main import app
from app.rete import ErroreServizio


def test_richiesta_e_registro(tmp_path):
    riavvii.chiedi(tmp_path, "slskd")
    assert (tmp_path / "riavvia-slskd").exists() and riavvii.in_attesa(tmp_path) == ["slskd"]
    assert not list(tmp_path.glob(".*.nuovo"))  # nessun file a metà
    (tmp_path / "riavvii.log").write_text("100\tradarr\tok\nriga rotta\n200\tslskd\terrore\n300\t../x\tok\n")
    assert riavvii.registro(tmp_path) == [{"quando": 200, "servizio": "slskd", "esito": "errore"},
                                          {"quando": 100, "servizio": "radarr", "esito": "ok"}]


def test_nomi_strani_rifiutati(tmp_path):
    for nome in ("../etc", "Radarr", "a b", ""):
        with pytest.raises(ErroreServizio):
            riavvii.chiedi(tmp_path, nome)
    with pytest.raises(ErroreServizio) as e:
        riavvii.chiedi(tmp_path / "manca", "radarr")
    assert "mediabox configura" in e.value.cosa_fare


def test_solo_i_servizi_accesi():
    assert riavviabili(Config(sonarr_url="", lidarr_url="", navidrome_url="", soulseek_url="")) == {
        "radarr", "qbittorrent", "prowlarr", "jellyfin"}
    assert "slskd" in riavviabili(Config(soulseek_url="http://slskd:5030/soulseek"))


def test_api_solo_amministratore(tmp_path):
    c = cliente(tmp_path)
    s = app.state.servizi
    s.config = dataclasses.replace(s.config, cartella_richieste=tmp_path / "richieste", sonarr_url="", lidarr_url="")
    (tmp_path / "richieste").mkdir()
    c.post("/chi-guarda", data={"id": MARIO, "password": ""})
    assert c.post("/api/diagnosi/riavvia", json={"servizio": "radarr"}).status_code == 403
    c.cookies.clear()
    c.post("/chi-guarda", data={"id": ADMIN, "password": "segreta1"})
    r = c.post("/api/diagnosi/riavvia", json={"servizio": "radarr"})
    assert r.status_code == 200 and "entro un minuto" in r.json()["messaggio"]
    assert (tmp_path / "richieste" / "riavvia-radarr").exists()
    # un servizio che la pagina non prova (o spento) non si riavvia da qui
    assert c.post("/api/diagnosi/riavvia", json={"servizio": "caddy"}).status_code == 400
    assert c.post("/api/diagnosi/riavvia", json={"servizio": "sonarr"}).status_code == 400
