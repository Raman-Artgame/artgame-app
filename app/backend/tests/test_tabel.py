"""Табель месяца и выходные на неделю (HEAD 01.12): клетки из смен, итоги, прогул ≠ выходной, лидерборд только утверждённое,
срок отметки выходных — понедельник 10:00, после — только с сегодня и «поздно»; куратор ГИП видит выходные в «Команде»."""
from datetime import date, datetime

from artgame import db, tabel
from artgame.finance import TZ
from conftest import hdr
from test_finance import setup, uid
from test_production import team  # noqa: F401


def sh(client, tg, start, end, approve=True, stars=None, area=None):
    s = client.post("/api/shifts", json={"client_uid": uid(), "object_id": 731, "zone_code": "mural",
                                          "started_at": start, "ended_at": end}, headers=hdr(tg)).json()
    with db.pool.connection() as c:
        if area is not None:
            c.execute("UPDATE shifts SET area_m2=%s, plan_m2=20, stage='paint' WHERE id=%s", (area, s["id"]))
    if approve:
        body = {"approve": True, **({"stars": stars} if stars else {})}
        assert client.post(f"/api/shift/{s['id']}/review", json=body, headers=hdr(1000)).json()["status"] == "approved"
    return s["id"]


def at(monkeypatch, y, m, d, h=12):
    monkeypatch.setattr(tabel, "_now", lambda: datetime(y, m, d, h, tzinfo=TZ))


def test_tabel_grid_totals_leaders(client, monkeypatch):
    ids = setup(client, monkeypatch)
    at(monkeypatch, 2026, 11, 20)
    monkeypatch.setattr(tabel, "OFF_FROM", date(2026, 11, 1))
    with db.pool.connection() as c:
        c.execute("UPDATE people SET created_at='2026-11-01' WHERE id=%s", (ids[2000],))
        c.execute("INSERT INTO days_off (person_id, day) VALUES (%s, '2026-11-07')", (ids[2000],))
    for d in (3, 4, 5):
        sh(client, 2000, f"2026-11-0{d}T09:00:00+05:00", f"2026-11-0{d}T19:00:00+05:00", stars=5, area=24)
    sh(client, 2000, "2026-11-06T09:00:00+05:00", "2026-11-06T14:00:00+05:00", approve=False, area=10)   # на проверке
    sh(client, 3000, "2026-11-04T09:00:00+05:00", "2026-11-04T19:00:00+05:00", stars=4, area=10)
    assert client.get("/api/tabel", params={"ym": "2026-11"}, headers=hdr(2000)).status_code == 403
    t = client.get("/api/tabel", params={"ym": "2026-11"}, headers=hdr(1000)).json()
    assert len(t["days"]) == 30
    r = next(x for x in t["rows"] if x["id"] == ids[2000])
    c = {x["d"]: x for x in r["cells"]}
    assert c[3]["st"] == "work" and c[3]["h"] == 10 and c[3]["kpd"] == 1.2 and c[3]["stars"] == 5
    assert c[6]["st"] == "pend" and c[6]["h"] == 5
    assert c[7]["st"] == "off"
    assert c[2]["st"] == "absent" and c[10]["st"] == "absent"
    assert c[25]["st"] == "future"
    tot = r["tot"]
    assert tot["days"] == 4 and tot["hours"] == 35 and tot["shifts"] == 3.5 and tot["m2"] == 82 and tot["off"] == 1
    assert tot["absent"] == 19 - 4 - 1   # 1–19 ноября без смен и без выходного
    assert "_ok" not in r
    lb = t["leaders"]
    assert lb["m2"][0] == {"id": ids[2000], "name": "P2000", "value": 72}    # на проверке не считается
    assert [x["id"] for x in lb["kpd"]] == [ids[2000]]                       # у P3000 одна смена — ниже порога
    assert lb["shifts"][0]["value"] == 3
    # свой табель — только своя строка; чужой день — нельзя
    my = client.get("/api/tabel/my", params={"ym": "2026-11"}, headers=hdr(2000)).json()
    assert [x["id"] for x in my["rows"]] == [ids[2000]] and "leaders" not in my
    day = client.get("/api/tabel/day", params={"person_id": ids[2000], "day": "2026-11-03"}, headers=hdr(2000)).json()
    assert day["shifts"][0]["hours"] == 10 and day["shifts"][0]["stage_title"] == "Роспись" and day["shifts"][0]["cur_stars"] == 5
    assert client.get("/api/tabel/day", params={"person_id": ids[3000], "day": "2026-11-04"}, headers=hdr(2000)).status_code == 403
    # фильтр по объекту — прогулы не считаем (человек мог быть на другом объекте)
    t2 = client.get("/api/tabel", params={"ym": "2026-11", "object_id": 731}, headers=hdr(1000)).json()
    assert all(x["st"] != "absent" for r in t2["rows"] for x in r["cells"])


def test_days_off_deadline_and_crew(client, monkeypatch):
    ids = setup(client, monkeypatch)
    at(monkeypatch, 2026, 12, 6, 19)   # воскресенье вечером: следующая неделя 7–13.12
    sent = []
    from artgame import notify
    monkeypatch.setattr(notify, "SEND", lambda tg, text, rows=None: sent.append(tg))
    with db.pool.connection() as c:
        assert tabel.tick(c, datetime(2026, 12, 6, 19, tzinfo=TZ)) >= 2
        assert tabel.tick(c, datetime(2026, 12, 6, 20, tzinfo=TZ)) == 0   # один раз
    assert 2000 in sent and 6000 not in sent   # МОП не на сменах
    w = client.get("/api/daysoff", headers=hdr(2000)).json()["weeks"]
    assert w[1]["week"] == "2026-12-07" and w[1]["open"] and not w[1]["saved"]
    r = client.post("/api/daysoff", json={"week": "2026-12-07", "days": ["2026-12-09", "2026-12-10"]}, headers=hdr(2000)).json()
    assert [d["off"] for d in r["days"]] == [False, False, True, True, False, False, False] and r["saved"]
    # после понедельника 10:00 — прошлые дни не менять, будущие можно с пометкой «поздно»
    at(monkeypatch, 2026, 12, 8, 11)
    assert client.post("/api/daysoff", json={"week": "2026-12-07", "days": ["2026-12-07", "2026-12-09", "2026-12-10"]},
                       headers=hdr(2000)).status_code == 400
    r = client.post("/api/daysoff", json={"week": "2026-12-07", "days": ["2026-12-09", "2026-12-10", "2026-12-12"]}, headers=hdr(2000)).json()
    assert [d["late"] for d in r["days"] if d["off"]] == [False, False, True]
    r = client.post("/api/daysoff", json={"week": "2026-12-07", "days": ["2026-12-09"]}, headers=hdr(2000)).json()
    assert [d["day"] for d in r["days"] if d["off"]] == ["2026-12-09"]
    with db.pool.connection() as c:   # снятое не удаляется
        assert c.execute("SELECT count(*) AS n FROM days_off WHERE person_id=%s AND removed_at IS NOT NULL", (ids[2000],)).fetchone()["n"] == 2
    # куратор (HEAD) в «Команде» объекта видит выходные кандидатов на неделю вперёд
    crew = client.get("/api/objects/731/crew", headers=hdr(1000)).json()
    cand = next(x for x in crew["candidates"] if x["id"] == ids[2000])
    assert cand["off"] == ["ср 9"]


def test_shift_sliders_and_curator_fix(client, team):  # noqa: F811
    """Ползунки в конце смены (HEAD 01.12): заливка/детализация (доля смены), готовность рисунка, доп. работы; куратор ГИП правит."""
    import uuid
    from test_files import JPEG
    ids = team
    with db.pool.connection() as c:
        c.execute("UPDATE objects SET gip_person_id=%s WHERE id=731", (ids[3000],))
    u = str(uuid.uuid4())
    client.post("/api/shifts/start", json={"client_uid": u, "object_id": 731, "zone_code": "mural", "started_at": "2026-11-20T09:00:00+05:00",
                                           "photo_before": JPEG}, headers=hdr(5000))
    fin = {"client_uid": u, "ended_at": "2026-11-20T19:00:00+05:00", "work_done": "Фон слева", "photo_after": JPEG}
    assert client.post("/api/shifts/finish", json={**fin, "fill_pct": 70, "detail_pct": 40}, headers=hdr(5000)).status_code == 400
    s = client.post("/api/shifts/finish", json={**fin, "fill_pct": 70, "detail_pct": 20, "ready_pct": 35, "works": ["tape", "fix", "bad"]},
                    headers=hdr(5000)).json()
    with db.pool.connection() as c:
        r = c.execute("SELECT fill_pct, detail_pct, ready_pct, works FROM shifts WHERE id=%s", (s["id"],)).fetchone()
    assert (r["fill_pct"], r["detail_pct"], r["ready_pct"], r["works"]) == (70, 20, 35, ["fix", "tape"])
    assert client.get("/api/shift-progress/last", params={"object_id": 731}, headers=hdr(5000)).json()["ready_pct"] == 35
    # чужой не правит, куратор ГИП — да; было → стало сохраняется
    assert client.post(f"/api/shift-progress/{s['id']}", json={"fill_pct": 50}, headers=hdr(2000)).status_code == 403
    assert client.post(f"/api/shift-progress/{s['id']}", json={"fill_pct": 50, "detail_pct": 30, "ready_pct": 30, "works": ["tape"]},
                       headers=hdr(3000)).json()["works"] == ["tape"]
    day = client.get("/api/tabel/day", params={"person_id": ids[5000], "day": "2026-11-20"}, headers=hdr(1000)).json()["shifts"][0]
    assert (day["fill_pct"], day["detail_pct"], day["ready_pct"], day["works"], day["progress_by"]) == (50, 30, 30, ["Проклейка"], "P3000")
    with db.pool.connection() as c:
        assert c.execute("SELECT progress_was FROM shifts WHERE id=%s", (s["id"],)).fetchone()["progress_was"]["fill_pct"] == 70
