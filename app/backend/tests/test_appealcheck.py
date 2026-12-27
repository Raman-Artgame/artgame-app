"""Бот проверяет «Правки» (HEAD 27.12): часы, пересечения, кто был на объекте, чек и фото. Решает всё равно HEAD."""
import uuid
from datetime import datetime, timedelta

from artgame import appealcheck, db, photocheck, receiptcheck
from artgame.appeals import TZ
from artgame.config import settings
from conftest import hdr
from test_files import FakeDrive
from test_photocheck import OK as PHOTO_OK, _jpeg
from test_production import team  # noqa: F401
from test_receiptcheck import OK, STORE, _setup

DAY = datetime.now(TZ).date() - timedelta(days=5)


def _shift(pid, start, hours, obj=731, day=DAY, status="approved"):
    h, m = (int(x) for x in start.split(":"))
    t = datetime(day.year, day.month, day.day, h, m, tzinfo=TZ)
    with db.pool.connection() as c:
        return c.execute("""INSERT INTO shifts (client_uid, person_id, object_id, zone_code, started_at, ended_at, status, work_done)
                            VALUES (gen_random_uuid(),%s,%s,'mural',%s,%s,%s,'фон') RETURNING id""", (pid, obj, t, t + timedelta(hours=hours), status)).fetchone()["id"]


def _ask(client, tg, kind, **kw):
    r = client.post("/api/appeals", json={"client_uid": str(uuid.uuid4()), "kind": kind, "why": "забыла внести", **kw}, headers=hdr(tg))
    assert r.status_code == 200, r.text
    return r.json()["id"]


def _late(client, tg, start="9:30", hours=16, **kw):
    return _ask(client, tg, "shift_late", day=DAY.isoformat(), object_id=731, zone_code="mural", start_time=start, hours=hours, work_done="слой белого, проклейка", **kw)


def _exp(client, tg, amount=3640, **kw):
    return _ask(client, tg, "expense_late", day=DAY.isoformat(), object_id=731, zone_code="mural", amount=amount, category="transport",
                paid_by="own", note="такси Косшы", **{"receipt": _jpeg(1), **kw})


def _bot(client, aid):
    return next(a["bot"] for a in client.get("/api/review", headers=hdr(1000)).json()["appeals"] if a["id"] == aid)


def test_late_shift_against_others(client, team, monkeypatch):  # noqa: F811
    monkeypatch.setattr(settings, "anthropic_key", "")
    _shift(team[5000], "10:00", 9)
    a = _late(client, 2000)
    b = _bot(client, a)
    assert b["status"] == "warn"
    assert "16 ч подряд: с 09:30 до 01:30 следующего дня" in b["flags"]
    assert "Остальные закончили не позже 19:00, здесь — до 01:30" in b["flags"]
    assert "Фото нет: работу проверить не по чему" in b["flags"]
    assert any("P5000 10:00–19:00" in f for f in b["facts"]) and "Со своими сменами не пересекается" in b["facts"]
    _shift(team[2000], "18:00", 3, status="submitted")   # внёс обычную смену, пока обращение ждало
    assert any(f.startswith("Пересекается со своей сменой") for f in _bot(client, a)["flags"])


def test_late_shift_traces(client, team, monkeypatch):  # noqa: F811
    monkeypatch.setattr(settings, "anthropic_key", "")
    a = _late(client, 2000, hours=8)
    assert any(f.startswith("Не вижу следов на объекте") for f in _bot(client, a)["flags"])
    _shift(team[2000], "10:00", 8, day=DAY - timedelta(days=1))
    b = _bot(client, a)
    assert b["flags"] == ["Фото нет: работу проверить не по чему"]
    assert any(f"{DAY - timedelta(days=1):%d.%m}" in f for f in b["facts"])


def test_late_shift_photo(client, team, monkeypatch):  # noqa: F811
    monkeypatch.setattr(photocheck, "load_bytes", lambda did: FakeDrive.store[did]["data"])
    monkeypatch.setattr(settings, "anthropic_key", "k")
    monkeypatch.setattr(photocheck, "_ask", lambda s, t, imgs, strict=False: PHOTO_OK)
    _shift(team[2000], "10:00", 8, day=DAY - timedelta(days=1))
    a = _late(client, 2000, hours=8, photos=[_jpeg(5)])
    b = _bot(client, a)
    assert b["status"] == "wait" and b["wait"] == "Фото ещё читаю, до 15 минут"
    assert appealcheck.run() == {"ok": 1, "warn": 0, "error": 0}
    b = _bot(client, a)
    assert b["status"] == "ok" and "На фото видна работа из описания" in b["facts"]
    assert appealcheck.run() == {"ok": 0, "warn": 0, "error": 0}   # второй раз не читает


def test_late_expense_receipt(client, team, monkeypatch):  # noqa: F811
    calls = _setup(monkeypatch, answer={**OK, "amount": 3640, "date": DAY.isoformat()})
    _shift(team[2000], "10:00", 8)
    a = _exp(client, 2000)
    assert _bot(client, a)["wait"] == "Чек ещё читаю, до 15 минут"
    assert appealcheck.run()["ok"] == 1 and calls == ["first"]
    b = _bot(client, a)
    assert b["status"] == "ok" and b["flags"] == []
    assert b["facts"] == ["В этот день была смена на этом объекте", "Сумма на чеке сходится: 3 640 ₸", "Дата на чеке сходится"]
    twin = _exp(client, 5000)                 # тот же чек у другого человека
    assert appealcheck.run()["warn"] == 1
    fl = _bot(client, twin)["flags"]
    assert any(f.startswith("Этот чек уже был у P2000") for f in fl) and any("смены в этот день нет" in f for f in fl)
    assert client.post(f"/api/appeals/{twin}/decide", json={"approve": True}, headers=hdr(1000)).status_code == 200   # решает HEAD, бот не держит


def test_late_expense_mismatch_and_failure(client, team, monkeypatch):  # noqa: F811
    calls = _setup(monkeypatch, answer={**OK, "amount": 1640})
    a = _exp(client, 2000)
    monkeypatch.setattr(receiptcheck, "load_bytes", lambda did: (_ for _ in ()).throw(OSError("диск")))
    for _ in range(4):
        appealcheck.run()
    b = _bot(client, a)
    assert b["wait"] == "Чек прочитать не вышло, посмотри сам" and calls == []
    monkeypatch.setattr(receiptcheck, "load_bytes", lambda did: STORE[did])
    with db.pool.connection() as c:
        c.execute("UPDATE appeal_checks SET tries=0")
    assert appealcheck.run()["warn"] == 1 and calls == ["first", "strict"]
    b = _bot(client, a)
    assert "На чеке 1 640 ₸, вписано 3 640 ₸" in b["flags"] and not any("сходится" in f for f in b["facts"] if "Сумма" in f)


def test_expense_fix_reads_new_amount(client, team, monkeypatch):  # noqa: F811
    _setup(monkeypatch, answer={**OK, "amount": 5000})
    r = client.post("/api/expenses", json={"client_uid": str(uuid.uuid4()), "object_id": 731, "zone_code": "mural", "category": "transport",
                                           "amount": 500, "paid_by": "own", "note": "такси", "receipt": _jpeg(3)}, headers=hdr(2000)).json()
    receiptcheck.run()
    a = _ask(client, 2000, "expense_fix", target_id=r["id"], amount=5000)
    assert appealcheck.run()["ok"] == 1           # свой же чек — не повтор
    b = _bot(client, a)
    assert b["status"] == "ok" and "Сумма на чеке сходится: 5 000 ₸" in b["facts"]


def test_shift_fix_text_only(client, team, monkeypatch):  # noqa: F811
    monkeypatch.setattr(settings, "anthropic_key", "")
    s = _shift(team[2000], "10:00", 8, status="submitted")
    a = _ask(client, 2000, "shift_fix", target_id=s, work_done="фон и контур")
    assert _bot(client, a) == {"status": "ok", "flags": [], "facts": ["Часы и объект не меняются"], "wait": None}

