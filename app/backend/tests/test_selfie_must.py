"""Селфи обязательно с 13.12 (HEAD 12.12): «Позже» больше нет; HEAD не просим («мне можно не напоминать пока что»)."""
from datetime import date

from artgame import team as tm
from conftest import hdr
from test_production import VALS, Copying, team  # noqa: F401


def test_selfie_must_from_13_12(client, team, monkeypatch):  # noqa: F811
    monkeypatch.setattr(tm, "PHOTO_MUST_FROM", date(2100, 1, 1))   # до 13.12 — как раньше: «Позже» до завтра
    me = client.get("/api/me", headers=hdr(5000)).json()
    assert me["photo_ask"] and not me["photo_must"]
    assert client.post("/api/me/photo/later", headers=hdr(5000)).status_code == 200
    assert not client.get("/api/me", headers=hdr(5000)).json()["photo_ask"]
    monkeypatch.setattr(tm, "PHOTO_MUST_FROM", date(2026, 1, 1))   # с 13.12: «Позже» не спасает
    me = client.get("/api/me", headers=hdr(5000)).json()
    assert me["photo_ask"] and me["photo_must"]
    assert client.post("/api/me/photo/later", headers=hdr(5000)).status_code == 400
    assert not client.get("/api/me", headers=hdr(1000)).json()["photo_ask"]   # HEAD — не просим
