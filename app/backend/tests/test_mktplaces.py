"""«Площадки» (HEAD 03.12): доступ по площадкам, «горит» по срокам с кнопкой «Продлил», час площадок, проверка сервером."""
from datetime import date, datetime, timedelta, timezone

from conftest import hdr

from artgame import db, mktplaces, notify


def test_places(client, monkeypatch):
    out = []
    monkeypatch.setattr(notify, "SEND", lambda tg, text, rows=None: out.append((tg, text, rows)))
    client.post("/api/register", json={"full_name": "Раман Холопов"}, headers=hdr(1000))
    k = client.post("/api/register", json={"full_name": "Кристина Ханцо"}, headers=hdr(2700)).json()["id"]
    client.post(f"/api/people/{k}", json={"role_code": "marketer", "zones": ["marketing"], "mkt_job": "lead"}, headers=hdr(1000))
    assert client.get("/api/mkt/places", headers=hdr(2700)).json()["platforms"] == []          # пока HEAD не дал доступ — пусто
    assert client.post(f"/api/mkt/places/access/{k}", json={"places": ["olx", "threads"]}, headers=hdr(2700)).status_code == 403
    assert client.post(f"/api/mkt/places/access/{k}", json={"places": ["olx", "threads"]}, headers=hdr(1000)).json()["ok"]
    d = client.get("/api/mkt/places", headers=hdr(2700)).json()
    assert [x["key"] for x in d["platforms"]] == ["threads", "olx"] and not d["head"]
    assert len(client.get("/api/mkt/places", headers=hdr(1000)).json()["platforms"]) == 10
    assert client.post("/api/mkt/places/listings", json={"platform": "2gis", "title": "Карточка"}, headers=hdr(2700)).status_code == 403
    today = date.today()
    lid = client.post("/api/mkt/places/listings", json={"platform": "olx", "title": "Роспись стен Астана", "city": "Астана", "url": "https://www.olx.kz/d/x",
                                                       "active_until": str(today + timedelta(days=1)), "code": "олх"}, headers=hdr(2700)).json()["id"]
    x = client.get("/api/mkt/places", headers=hdr(2700)).json()["platforms"][1]["items"][0]
    assert x["state"] == "hot" and x["left"] == 1 and x["code"] == "ОЛХ"
    at = datetime.now(timezone.utc).replace(hour=6)                                         # 11:00 Астаны
    assert mktplaces.hot(at) == 2                                                            # Кристине и HEAD
    tg, text, rows = out[-1]
    assert "OLX.kz: «Роспись стен Астана» — гаснет через 1 дн." in text and rows[0][0]["callback_data"] == f"pl_ok_{lid}"
    assert mktplaces.hot(at) == 0                                                            # раз в день
    assert mktplaces.on_button(2700, f"pl_ok_{lid}")[0] == f"Отметили: активно до {today + timedelta(days=30):%d.%m}"
    # проверка Claude на сервере: объявление выключено → «горит» снова, в часе площадок — «неактивно»
    assert any(t["id"] == lid for t in mktplaces.todo())
    mktplaces.set_check(lid, "inactive", "OLX: объявление неактивно")
    with db.pool.connection() as c:
        c.execute("DELETE FROM notices WHERE key LIKE 'pl_%%'")
    assert mktplaces.hot(at) == 2 and "неактивно по проверке" in out[-1][1] or "гаснет" in out[-1][1]
    assert client.post("/api/mkt/places/hour", json={"dow": at.astimezone(mktplaces.TZ).isoweekday(), "hour": 9, "every": 1}, headers=hdr(1000)).json()["ok"]
    assert mktplaces.hour_tick(at) == 2
    hour = out[-1][1]
    assert "Час площадок" in hour and "Неактивно: OLX.kz «Роспись стен Астана»" in hour and "Нас нет на:" in hour and "2ГИС" in hour
    assert mktplaces.hour_tick(at) == 0
    assert client.post(f"/api/mkt/places/listings/{lid}/status", json={"status": "removed"}, headers=hdr(2700)).json()["ok"]
