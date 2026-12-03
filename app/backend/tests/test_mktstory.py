"""«✨ Подсказать» в редакторе сторис (HEAD 03.12): только элементы из пака, в общем бюджете ИИ маркетинга."""
from conftest import hdr

from artgame import db, mktbudget, mktstory


def test_suggest(client, monkeypatch):
    client.post("/api/register", json={"full_name": "Раман Холопов"}, headers=hdr(1000))
    i = client.post("/api/register", json={"full_name": "Айгерим SMM"}, headers=hdr(2000)).json()["id"]
    client.post(f"/api/people/{i}", json={"role_code": "marketer", "zones": ["marketing"], "mkt_job": "smm"}, headers=hdr(1000))
    client.post("/api/register", json={"full_name": "Куаныш"}, headers=hdr(3000))
    seen = {}

    def fake(b):
        seen["b"] = b
        return {"frame": "frame_1", "elements": ["star_white", "нет_такого", "pin", "swoosh"], "text": "Астана, 42 м²",
                "font": "compacta", "color": "#FFFFFF", "place": "top", "why": "уличный регистр", "_usd": 0.002, "_model": "claude-haiku-5-5"}
    monkeypatch.setattr(mktstory, "ASK", fake)
    body = {"image": "AAAA", "frames": [{"id": "frame_1", "title": "Рамка 1"}],
            "elements": [{"id": "star_white", "title": "Звезда"}, {"id": "pin", "title": "Пин"}, {"id": "swoosh", "title": "Росчерк"}]}
    assert client.post("/api/mkt/story/suggest", json=body, headers=hdr(3000)).status_code == 403
    r = client.post("/api/mkt/story/suggest", json=body, headers=hdr(2000)).json()
    assert r["frame"] == "frame_1" and r["elements"] == ["star_white", "pin"] and "left" in r["budget"]
    with db.pool.connection() as c:
        assert c.execute("SELECT kind FROM mkt_ai_use").fetchone()["kind"] == "story"
    assert "Нейрослоп" in mktstory.SYSTEM and mktbudget.EST["story"] > 0
    with db.pool.connection() as c:
        mktbudget.record(c, "trend", 15)
    assert client.post("/api/mkt/story/suggest", json=body, headers=hdr(2000)).status_code == 429
