from pathlib import Path
from types import SimpleNamespace

import pytest
from dettatura import server
from fastapi.testclient import TestClient


@pytest.fixture
def voce(monkeypatch):
    monkeypatch.setenv("SOFA_VOCE", "accesso")
    monkeypatch.setattr(server.app.state, "pronto", True, raising=False)
    monkeypatch.setattr(server.app.state, "piper", True, raising=False)
    return TestClient(server.app, headers={"X-Sofa-Voce": "accesso", "X-Sofa-Audio": "1"})


def test_voce_solo_dal_pannello(voce):
    assert voce.get("/").is_success
    assert voce.get("/voce.js").is_success
    assert voce.get("/", headers={"X-Sofa-Voce": "x"}).status_code == 403
    assert voce.post("/trascrivi", headers={"X-Sofa-Audio": ""}).status_code == 403
    assert voce.post("/trascrivi", content=b"").status_code == 400
    assert voce.post("/parla", content="a" * 1201).status_code == 400


def test_trascrizione_temporanea(voce, monkeypatch):
    tracce = []

    def converti(file):
        tracce.append(Path(file))
        assert tracce[-1].read_bytes() == b"audio"
        return SimpleNamespace(returncode=0, stdout="Buongiorno.\n")

    monkeypatch.setattr(server, "converti", converti)
    monkeypatch.setattr(server, "LIMITE", 5)
    assert voce.post("/trascrivi", content=b"troppo").status_code == 413
    assert voce.post("/trascrivi", content=b"audio").json() == {"testo": "Buongiorno."}
    assert not tracce[0].exists()
    server.app.state.pronto = False
    assert voce.post("/trascrivi", content=b"audio").status_code == 503


def test_piper(voce, monkeypatch):
    def parla(testo):
        assert testo == "Apri link in chat"
        return SimpleNamespace(returncode=0, stdout=b"RIFF...")

    monkeypatch.setattr(server, "parla", parla)
    r = voce.post("/parla", content="Apri https://example.org")
    assert r.headers["content-type"] == "audio/wav" and r.content.startswith(b"RIFF")
