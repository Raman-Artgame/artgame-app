"""«План» (HEAD 22.12): кто на каком объекте вперёд, перегруз, права куратора, «Как на прошлой неделе», сообщения бота."""
from datetime import datetime

from artgame import db, notify, plan, tabel
from artgame.finance import TZ
from conftest import hdr
from test_finance import setup, uid

D = "2026-12-%02d"


def ready(client, monkeypatch, day=22, hour=12):
    ids = setup(client, monkeypatch)
    monkeypatch.setattr(tabel, "_now", lambda: datetime(2026, 12, day, hour, tzinfo=TZ))
    with db.pool.connection() as c:
        c.execute("INSERT INTO objects (id, title, city, bitrix_stage) VALUES (732, 'Школа', 'Астана', 'UC_AV00QK')")
        c.execute("UPDATE objects SET gip_person_id=%s WHERE id=731", (ids[3000],))
    return ids


def put(client, pid, day, oid=731, tg=1000, on=True):
    return client.post("/api/plan/cell", json={"object_id": oid, "person_id": pid, "day": D % day, "on": on}, headers=hdr(tg))


def get(client, tg=1000, **q):
    return client.get("/api/plan", params={"start": "2026-12-21", **q}, headers=hdr(tg)).json()


def kinds(t):
    return sorted(x["kind"] for x in t["problems"])


def test_cells_problems_and_soft_remove(client, monkeypatch):
    ids = ready(client, monkeypatch)
    a = ids[2000]
    with db.pool.connection() as c:
        c.execute("INSERT INTO days_off (person_id, day) VALUES (%s, '2026-12-24')", (a,))
    assert put(client, a, 21).status_code == 400                    # прошлое — из смен
    r = put(client, a, 24)
    assert r.status_code == 409 and "выходной" in r.json()["detail"]
    assert put(client, ids[6000], 23).status_code == 404            # МОП не на сменах
    assert put(client, a, 23).json() == {"ok": True, "joined": True}   # сразу в команде объекта
    assert put(client, a, 23).json()["joined"] is False
    assert put(client, a, 23, oid=732).status_code == 200
    t = get(client)
    row = next(x for x in t["people"] if x["id"] == a)
    c23 = next(x for x in row["cells"] if x["d"] == D % 23)
    assert c23["objs"] == [731, 732] and c23["flags"] == ["two"]
    assert next(x for x in row["cells"] if x["d"] == D % 24)["off"] is True
    assert kinds(t) == ["two"]
    put(client, a, 23, oid=732, on=False)
    assert kinds(get(client)) == []
    with db.pool.connection() as c:
        assert c.execute("SELECT count(*) AS n FROM plan_days WHERE removed_at IS NOT NULL").fetchone()["n"] == 1
        assert c.execute("SELECT count(*) AS n FROM object_crew WHERE object_id=731 AND person_id=%s", (a,)).fetchone()["n"] == 1
    # поставили, а потом человек отметил выходной
    with db.pool.connection() as c:
        c.execute("INSERT INTO days_off (person_id, day) VALUES (%s, '2026-12-23')", (a,))
    assert kinds(get(client)) == ["off"]


def test_streak_counts_past_shifts(client, monkeypatch):
    ids = ready(client, monkeypatch)
    for d in range(17, 22):
        client.post("/api/shifts", json={"client_uid": uid(), "object_id": 731, "zone_code": "mural", "started_at": f"2026-12-{d}T09:00:00+05:00",
                                         "ended_at": f"2026-12-{d}T19:00:00+05:00"}, headers=hdr(2000))
    put(client, ids[2000], 22)
    assert kinds(get(client)) == []          # ровно 6 подряд — ещё не перегруз
    put(client, ids[2000], 23)
    p = get(client)["problems"]
    assert [x["kind"] for x in p] == ["streak"] and p[0]["text"].startswith("7 дней")


def test_need_dates_and_curator_rights(client, monkeypatch):
    ids = ready(client, monkeypatch)
    # план не включён: куратору не виден и ставить нельзя; HEAD — можно
    assert client.get("/api/plan", headers=hdr(3000)).status_code == 403
    assert put(client, ids[2000], 23, tg=3000).status_code == 403
    assert client.post("/api/plan/object/731", json={"on": True}, headers=hdr(3000)).status_code == 403
    assert client.post("/api/plan/object/731", json={"on": True}, headers=hdr(1000)).status_code == 200
    assert kinds(get(client)) == ["nodate"]
    assert client.post("/api/plan/object/731", json={"start": D % 25, "due": D % 23}, headers=hdr(3000)).status_code == 400
    assert client.post("/api/plan/object/731", json={"start": D % 22, "due": D % 24, "need": 2}, headers=hdr(3000)).status_code == 200
    assert client.post("/api/plan/object/731", json={"start": D % 25}, headers=hdr(3000)).status_code == 400   # позже сохранённой сдачи
    assert put(client, ids[2000], 23, tg=3000).status_code == 200
    assert put(client, ids[2000], 23, oid=732, tg=3000).status_code == 403   # чужой объект
    assert put(client, ids[2000], 23, tg=2000).status_code == 403            # художник
    t = get(client, tg=3000)
    o = next(x for x in t["objects"] if x["id"] == 731)
    assert o["mine"] and o["on"] and o["need"] == 2 and t["head"] is False
    c = {x["d"]: x for x in o["cells"]}
    assert c[D % 23]["n"] == 1 and c[D % 23]["low"] and not c[D % 25]["low"] and not c[D % 21]["low"]
    assert [x["text"] for x in t["problems"]] == ["никого не поставили: 22.12, 24.12"]
    assert next(x for x in t["objects"] if x["id"] == 732)["mine"] is False
    my = client.get("/api/plan/my", headers=hdr(2000)).json()["days"]
    assert [(x["day"], x["id"]) for x in my] == [(D % 23, 731)]


def test_extra_and_next_week_from_friday(client, monkeypatch):
    ids = ready(client, monkeypatch, day=24)
    client.post("/api/plan/object/731", json={"on": True, "start": D % 20, "due": "2027-01-10", "need": 1}, headers=hdr(1000))
    for d in (22, 23):
        client.post("/api/shifts", json={"client_uid": uid(), "object_id": 731, "zone_code": "mural", "started_at": f"2026-12-{d}T09:00:00+05:00",
                                         "ended_at": f"2026-12-{d}T19:00:00+05:00"}, headers=hdr(2000))
    with db.pool.connection() as c:
        c.execute("UPDATE plan_objects SET on_at='2026-12-22 10:00+05'")
    t = get(client)
    flags = {x["d"]: x["flags"] for x in next(x for x in t["people"] if x["id"] == ids[2000])["cells"]}
    assert flags[D % 22] == [] and flags[D % 23] == ["extra"]     # план включили 22-го — «не по плану» со следующего дня
    low = lambda t: [x["d"] for x in next(o for o in t["objects"] if o["id"] == 731)["cells"] if x["low"]]
    assert low(t) == [D % d for d in (24, 25, 26, 27)]
    monkeypatch.setattr(tabel, "_now", lambda: datetime(2026, 12, 25, 12, tzinfo=TZ))
    assert low(get(client))[-1] == "2027-01-03"


def test_copy_last_week(client, monkeypatch):
    ids = ready(client, monkeypatch)
    client.post("/api/shifts", json={"client_uid": uid(), "object_id": 731, "zone_code": "mural", "started_at": "2026-12-21T09:00:00+05:00",
                                     "ended_at": "2026-12-21T19:00:00+05:00"}, headers=hdr(2000))      # пн — вышел
    put(client, ids[2000], 23); put(client, ids[3000], 23); put(client, ids[2000], 25); put(client, ids[2000], 26)
    with db.pool.connection() as c:
        c.execute("INSERT INTO days_off (person_id, day) VALUES (%s, '2027-01-01')", (ids[2000],))
    put(client, ids[2000], 26, oid=732)
    client.post("/api/plan/cell", json={"object_id": 732, "person_id": ids[2000], "day": "2027-01-02"}, headers=hdr(1000))
    r = client.post("/api/plan/copy", json={"object_id": 731, "week": "2026-12-30"}, headers=hdr(1000)).json()
    assert r == {"added": 3, "off": 1}       # пн 28 и ср 30 (двое); пт — выходной, сб — на другом объекте
    assert client.post("/api/plan/copy", json={"object_id": 731, "week": "2026-12-30"}, headers=hdr(1000)).json()["added"] == 0
    assert client.post("/api/plan/copy", json={"object_id": 731, "week": "2026-12-15"}, headers=hdr(1000)).status_code == 400


def test_bot_tomorrow_and_friday(client, monkeypatch):
    ids = ready(client, monkeypatch)
    sent = []
    monkeypatch.setattr(notify, "SEND", lambda tg, text, *a: sent.append((tg, text)))
    put(client, ids[2000], 23)
    ev = lambda d, h: datetime(2026, 12, d, h, tzinfo=TZ)
    with db.pool.connection() as c:
        assert plan.tick(c, ev(22, 19)) == 0          # план на объекте не включён — молчим
    client.post("/api/plan/object/731", json={"on": True}, headers=hdr(1000))
    sent.clear()
    with db.pool.connection() as c:
        assert plan.tick(c, ev(22, 15)) == 0
        assert plan.tick(c, ev(22, 19)) == 1 and plan.tick(c, ev(22, 20)) == 0
    assert sent == [(2000, "Завтра, ср 23.12: ты на объекте № 731 «Кафе», Астана.")]
    put(client, ids[2000], 23, on=False)
    with db.pool.connection() as c:
        assert plan.tick(c, ev(22, 21)) == 1 and plan.tick(c, ev(22, 21)) == 0
    assert "не нужно" in sent[-1][1]
    sent.clear()
    with db.pool.connection() as c:                   # пятница: куратору днём, HEAD вечером, по одному разу
        assert plan.tick(c, ev(25, 12)) == 1 and plan.tick(c, ev(25, 13)) == 0
        assert plan.tick(c, ev(25, 18)) == 1 and plan.tick(c, ev(25, 18)) == 0
    assert [x[0] for x in sent] == [3000, 1000] and "28.12–03.01" in sent[0][1]
    client.post("/api/plan/cell", json={"object_id": 731, "person_id": ids[2000], "day": "2026-12-29"}, headers=hdr(1000))
    with db.pool.connection() as c:
        c.execute("DELETE FROM plan_nags")
        assert plan.tick(c, ev(25, 12)) == 0


def test_mop_full_plan(client, monkeypatch):
    """HEAD 28.12: «открыть МОП этот кабинет полноценно» — весь план и табель, люди на любой объект; художнику закрыто."""
    ids = ready(client, monkeypatch)
    t = get(client, tg=6000)
    assert t["head"] is True and {731, 732} <= {o["id"] for o in t["objects"] if o["mine"]}
    assert put(client, ids[2000], 23, oid=732, tg=6000).status_code == 200      # не куратор, план не включён
    assert client.post("/api/plan/object/732", json={"on": True, "start": D % 22, "due": D % 29, "need": 2}, headers=hdr(6000)).status_code == 200
    assert client.post("/api/plan/copy", json={"object_id": 732, "week": D % 28}, headers=hdr(6000)).json()["added"] == 1
    assert put(client, ids[2000], 23, oid=732, tg=6000, on=False).status_code == 200
    r = client.get("/api/tabel", params={"ym": "2026-12"}, headers=hdr(6000))
    assert r.status_code == 200 and "leaders" not in r.json()
    assert "leaders" in client.get("/api/tabel", params={"ym": "2026-12"}, headers=hdr(1000)).json()
    assert client.get("/api/tabel/day", params={"person_id": ids[2000], "day": D % 23}, headers=hdr(6000)).status_code == 200
    # художнику закрыто, как было; ставить людей мимо «Плана» МОП по-прежнему нельзя
    assert client.get("/api/plan", headers=hdr(2000)).status_code == 403
    assert client.get("/api/tabel", params={"ym": "2026-12"}, headers=hdr(2000)).status_code == 403
