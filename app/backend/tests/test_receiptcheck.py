"""Проверка чеков расходов (HEAD 05.12): не чек, сумма, дата, повтор чека, лимит такси в день, такси без смены."""
import base64
import uuid

from psycopg.types.json import Jsonb

from artgame import db, drive, receiptcheck
from artgame.config import settings
from conftest import hdr
from test_photocheck import _jpeg
from test_production import VALS, team  # noqa: F401

STORE = {}


def _setup(monkeypatch, answer=None, strict=None, limit=None):
    STORE.clear()

    def save(conn, dept, name, data, deal_id=None):
        i = f"drv-{len(STORE) + 1}"
        STORE[i] = base64.b64decode(data.split(",", 1)[1])
        return i
    monkeypatch.setattr(drive, "save_receipt", save)
    monkeypatch.setattr(receiptcheck, "load_bytes", lambda did: STORE[did])
    monkeypatch.setattr(settings, "anthropic_key", "k" if answer is not None else "")
    calls = []

    def ask(e, cat, part, strict_=False, **kw):
        strict_ = kw.get("strict", strict_)
        calls.append("strict" if strict_ else "first")
        a = (strict if strict_ and strict is not None else answer)
        return a(e) if callable(a) else a
    monkeypatch.setattr(receiptcheck, "_ask", lambda e, cat, part, strict=False: ask(e, cat, part, strict))
    if limit:
        with db.pool.connection() as c:
            c.execute("INSERT INTO constants_versions (checksum, values) VALUES (%s, %s)",
                      ("t2", Jsonb({k: {"value": str(v), "status": "Утверждено", "who": "head"}
                                    for k, v in {**VALS, receiptcheck.LIMIT_KEY: limit}.items()})))
    return calls


def _exp(client, tg, amount, cat="transport", receipt=None, seed=1):
    r = client.post("/api/expenses", json={"client_uid": str(uuid.uuid4()), "object_id": 731, "zone_code": "mural", "category": cat,
                                           "amount": amount, "paid_by": "own", "note": "такси на объект",
                                           "receipt": receipt or _jpeg(seed)}, headers=hdr(tg))
    assert r.status_code == 200, r.text
    return r.json()["id"]


def _check(eid):
    with db.pool.connection() as c:
        return c.execute("SELECT * FROM expense_receipt_checks WHERE expense_id=%s", (eid,)).fetchone()


def _texts(eid):
    return [f["text"] for f in _check(eid)["flags"]]


def _shift_today(tg_pid):
    with db.pool.connection() as c:
        c.execute("""INSERT INTO shifts (client_uid, person_id, object_id, zone_code, started_at, ended_at, status)
                     VALUES (gen_random_uuid(), %s, 731, 'mural', now() - interval '1 hour', now(), 'submitted')""", (tg_pid,))


OK = {"is_receipt": "yes", "what": "чек Яндекс Go", "amount": 2300, "date": "", "kind": "taxi"}


def test_amount_mismatch_second_opinion(client, team, monkeypatch):  # noqa: F811
    calls = _setup(monkeypatch, answer={**OK, "amount": 1300})
    _shift_today(team[2000])
    eid = _exp(client, 2000, 2300)
    assert receiptcheck.run()["warn"] == 1
    assert calls == ["first", "strict"]                  # нашла расхождение — второе мнение
    assert _texts(eid) == ["На чеке 1 300 ₸, вписано 2 300 ₸"]
    r = client.get("/api/review", headers=hdr(1000)).json()["expenses"]
    assert r[0]["receipt_check"]["status"] == "warn"


def test_strict_clears_false_alarm(client, team, monkeypatch):  # noqa: F811
    _setup(monkeypatch, answer={**OK, "amount": 1300}, strict=OK)
    _shift_today(team[2000])
    eid = _exp(client, 2000, 2300)
    receiptcheck.run()
    assert _check(eid)["status"] == "ok" and _check(eid)["model"] == "claude-sonnet-5-5"
    assert client.get("/api/review", headers=hdr(1000)).json()["expenses"][0]["receipt_check"]["status"] == "ok"


def test_not_a_receipt_and_category(client, team, monkeypatch):  # noqa: F811
    _setup(monkeypatch, answer=lambda e: {"is_receipt": "no", "what": "переписка в WhatsApp", "amount": 0, "date": "", "kind": "other"}
           if float(e["amount"]) == 1000 else {**OK, "amount": float(e["amount"]), "kind": "shop"})
    _shift_today(team[2000])
    a = _exp(client, 2000, 1000, seed=1)
    b = _exp(client, 2000, 1500, seed=2)
    receiptcheck.run()
    assert _texts(a) == ["Не чек: переписка в WhatsApp"]
    assert _texts(b) == ["На фото чек магазина, а статья «Такси / доставка»"]


def test_date_far_from_expense(client, team, monkeypatch):  # noqa: F811
    _setup(monkeypatch, answer={**OK, "date": "2026-10-08"})
    _shift_today(team[2000])
    eid = _exp(client, 2000, 2300)
    receiptcheck.run()
    assert any(t.startswith("Дата на чеке 08.10.2026") for t in _texts(eid)), _texts(eid)


def test_same_receipt_twice_without_claude(client, team, monkeypatch):  # noqa: F811
    _setup(monkeypatch)
    _shift_today(team[2000])
    pic = _jpeg(7)
    a = _exp(client, 2000, 2000, receipt=pic)
    b = _exp(client, 5000, 2000, receipt=pic)                # тот же чек у другого человека
    receiptcheck.run()
    assert _check(a)["status"] == "ok" and _check(a)["model"] is None
    assert any("Этот чек уже был: тот же файл у траты P2000" in t for t in _texts(b)), _texts(b)


def test_taxi_day_limit_and_no_shift(client, team, monkeypatch):  # noqa: F811
    _setup(monkeypatch, limit=5000)
    d = client.get("/api/work/dict", headers=hdr(2000)).json()
    assert d["taxi"] == {"limit": 5000.0, "spent": 0.0, "left": 5000.0}
    a = _exp(client, 2000, 3000, seed=1)
    b = _exp(client, 2000, 2500, seed=2)
    # до таймера: HEAD уже видит ⚠ лимита и «нет смены» в «Проверке»
    r = {x["id"]: x for x in client.get("/api/review", headers=hdr(1000)).json()["expenses"]}
    assert r[b]["receipt_check"]["status"] == "warn" and any("при лимите 5 000 ₸" in t for t in r[b]["receipt_check"]["flags"])
    receiptcheck.run()
    assert any("Такси за" in t and "5 500 ₸ при лимите 5 000 ₸" in t for t in _texts(a))
    assert any("смены в этот день нет" in t for t in _texts(a))
    assert client.get("/api/work/dict", headers=hdr(2000)).json()["taxi"]["left"] == 0


def test_taxi_within_limit_on_shift_day_ok(client, team, monkeypatch):  # noqa: F811
    _setup(monkeypatch, limit=5000)
    _shift_today(team[2000])
    a = _exp(client, 2000, 2300, seed=1)
    b = _exp(client, 2000, 2400, seed=2)
    receiptcheck.run()
    assert _check(a)["status"] == "ok" and _check(b)["status"] == "ok"


def test_new_receipt_rechecks(client, team, monkeypatch):  # noqa: F811
    _setup(monkeypatch)
    _shift_today(team[2000])
    eid = _exp(client, 2000, 2300)
    receiptcheck.run()
    assert _check(eid)["status"] == "ok"
    with db.pool.connection() as c:
        receiptcheck.redo(c, eid)
    assert receiptcheck.run()["ok"] == 1
