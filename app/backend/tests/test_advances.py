"""Авансы. HEAD 16.11: HEAD сам выплачивает не больше заработанного. HEAD 13.12: сотрудник запрашивает аванс в любой день,
не больше наработанного; HEAD одобряет кнопкой (приложение или бот) и выплачивает — строка ФОТ за месяц."""
import uuid
from datetime import date

from conftest import hdr
from test_dual_role import _shift, past_day
from test_production import VALS, Copying, team  # noqa: F401

from artgame import advances, db, notify


def _month(client, team):  # noqa: F811
    s = _shift(client, 2000, "mural", past_day())                                         # саппорт, смена принята
    client.post(f"/api/shift/{s['id']}/review", json={"approve": True}, headers=hdr(1000))
    with db.pool.connection() as c:   # месяц смены — не зашиваем ноябрь (тесты гоняются в любой месяц)
        st = c.execute("SELECT (started_at AT TIME ZONE 'Asia/Almaty')::date AS d FROM shifts WHERE id=%s", (s["id"],)).fetchone()["d"]
    return st.year, st.month


def test_advance_by_head(client, team, monkeypatch):  # noqa: F811
    Y, M = _month(client, team)
    shift = VALS["pay.support.shift"]
    assert client.get("/api/fin/advances", headers=hdr(2000)).status_code == 403
    body = {"client_uid": str(uuid.uuid4()), "amount": 1000, "account": "kaspi"}
    monkeypatch.setattr(advances, "today", lambda: date(Y, M, 4))               # окна 15–20 больше нет (HEAD 13.12)
    a = client.get("/api/fin/advances", headers=hdr(1000)).json()
    sup = next(x for x in a["rows"] if x["name"] and x["earned"] == shift and x["weekly"])
    assert a["open"] and sup["max"] == shift and sup["paid"] == 0
    body["payee_id"] = sup["payee_id"]
    assert client.post("/api/fin/advances/pay", json={**body, "amount": shift + 1}, headers=hdr(1000)).status_code == 409  # больше заработанного
    assert client.post("/api/fin/advances/pay", json=body, headers=hdr(2000)).status_code == 403
    assert client.post("/api/fin/advances/pay", json=body, headers=hdr(1000)).json()["left"] == shift - 1000
    assert client.post("/api/fin/advances/pay", json=body, headers=hdr(1000)).json()["repeat"]                   # повтор
    my = client.get(f"/api/fin/my?ym={Y}-{M:02d}", headers=hdr(2000)).json()
    assert my["paid"] == 1000 and my["left"] == shift - 1000                     # аванс — в «Выплачено», вычтен из «Осталось»
    a = client.get("/api/fin/advances", headers=hdr(1000)).json()
    assert next(x for x in a["rows"] if x["payee_id"] == sup["payee_id"])["max"] == shift - 1000
    w = client.get("/api/fin/weekly", headers=hdr(1000)).json()                  # понедельник: без аванса
    assert next(x for x in w["rows"] if x["person_id"] == team[2000])["total"] == shift - 1000
    with db.pool.connection() as c:
        assert c.execute("SELECT count(*) n FROM fin_accruals").fetchone()["n"] == 0   # расчёт онлайн, ничего не пишет


def test_advance_request_flow(client, team, monkeypatch):  # noqa: F811
    Y, M = _month(client, team)
    shift = VALS["pay.support.shift"]
    sent = []
    monkeypatch.setattr(notify, "SEND", lambda tg, text, rows=None: sent.append((tg, text, rows)))
    monkeypatch.setattr(advances, "today", lambda: date(Y, M, 7))
    m = client.get("/api/advance/my", headers=hdr(2000)).json()
    assert m["in_pay"] and m["can"] == shift and m["requests"] == []
    ask = lambda amount, uid=None: client.post("/api/advance/ask", json={"client_uid": uid or str(uuid.uuid4()), "amount": amount, "note": "на дорогу"},  # noqa: E731
                                              headers=hdr(2000))
    assert ask(shift + 1).status_code == 409                                     # не больше наработанного
    assert client.post("/api/advance/ask", json={"client_uid": str(uuid.uuid4()), "amount": 10}, headers=hdr(1000)).status_code == 403  # HEAD себе — нет
    uid = str(uuid.uuid4())
    rid = ask(3000, uid).json()["id"]
    assert ask(3000, uid).json()["repeat"]                                       # повтор того же нажатия
    assert ask(100).status_code == 409                                           # второй открытый запрос — нельзя
    head_msg = next(x for x in sent if x[0] == 1000)
    assert "P2000" in head_msg[1] and "3 000" in head_msg[1] and head_msg[2][0][0]["callback_data"] == f"av_ok_{rid}"
    m = client.get("/api/advance/my", headers=hdr(2000)).json()
    assert m["can"] == shift - 3000 and m["open"] and m["requests"][-1]["status"] == "asked"
    p = client.get("/api/head/pulse", headers=hdr(1000)).json()
    assert [x["id"] for x in p["advances"]] == [rid]
    a = client.get("/api/fin/advances", headers=hdr(1000)).json()
    assert a["requests"][0]["id"] == rid and "tg_id" not in a["requests"][0]
    req_pay = {"client_uid": str(uuid.uuid4()), "request_id": rid, "account": "kaspi"}
    assert client.post("/api/fin/advances/pay", json=req_pay, headers=hdr(1000)).status_code == 409   # сначала одобрить
    # «Одобрить» кнопкой в боте: не HEAD — нельзя, HEAD — да
    assert advances.on_button(2000, f"av_ok_{rid}")[0] == "Решает только HEAD"
    assert advances.on_button(1000, f"av_ok_{rid}")[0].startswith("Одобрено")
    assert "Уже решено" in advances.on_button(1000, f"av_no_{rid}")[0]
    assert any(x[0] == 2000 and "одобрен" in x[1] for x in sent)
    assert client.post(f"/api/advance/{rid}/cancel", headers=hdr(2000)).status_code == 409   # одобренный сам не отменить
    r = client.post("/api/fin/advances/pay", json=req_pay, headers=hdr(1000)).json()
    assert r["ok"] and r["left"] == shift - 3000
    assert client.post("/api/fin/advances/pay", json={**req_pay, "client_uid": str(uuid.uuid4())}, headers=hdr(1000)).status_code == 409   # второй раз — нет
    assert any(x[0] == 2000 and "выплачен" in x[1] for x in sent)
    my = client.get(f"/api/fin/my?ym={Y}-{M:02d}", headers=hdr(2000)).json()
    assert my["paid"] == 3000 and my["payments"][0]["advance"]
    m = client.get("/api/advance/my", headers=hdr(2000)).json()
    assert m["can"] == shift - 3000 and not m["open"] and m["requests"][-1]["status"] == "paid"
    assert client.get("/api/head/pulse", headers=hdr(1000)).json()["advances"] == []
    # новый запрос → отказ с причиной; отмена своего
    rid2 = ask(500).json()["id"]
    assert client.post(f"/api/fin/advances/requests/{rid2}/decide", json={"approve": False, "reason": "в понедельник"}, headers=hdr(2000)).status_code == 403
    assert client.post(f"/api/fin/advances/requests/{rid2}/decide", json={"approve": False, "reason": "в понедельник"}, headers=hdr(1000)).json()["status"] == "rejected"
    assert any(x[0] == 2000 and "в понедельник" in x[1] for x in sent)
    rid3 = ask(500).json()["id"]
    assert client.post(f"/api/advance/{rid3}/cancel", headers=hdr(2000)).json()["ok"]
    assert client.get("/api/advance/my", headers=hdr(2000)).json()["can"] == shift - 3000


def test_advance_salary_only_days_passed(client, team, monkeypatch):  # noqa: F811
    """Оклад «наработан» только за прошедшие дни: 10-го из 30 — треть."""
    with db.pool.connection() as c:
        pid = c.execute("SELECT id FROM people WHERE tg_id=3000").fetchone()["id"]
        c.execute("INSERT INTO fin_payees (person_id, name, grp, scheme, amount, pay_rule, status) VALUES (%s,'P3000','core','salary',300000,'month','active') "
                  "ON CONFLICT (person_id) DO UPDATE SET scheme='salary', amount=300000, amount_key=NULL", (pid,))
    monkeypatch.setattr(advances, "today", lambda: date(2026, 11, 10))
    m = client.get("/api/advance/my", headers=hdr(3000)).json()
    assert m["salary_month"] == 300000 and m["salary_part"] == 100000 and m["can"] == 100000


def test_advance_payer_gets_approved_and_head_gets_paid(client, team, monkeypatch):  # noqa: F811
    """HEAD 24.12: одобренный аванс — сразу Дмитрию Яковлеву в бот «оплатить» (только ему, один раз, и одобренные до выкладки);
    он отмечает оплату — HEAD лично приходит «оплачено»."""
    Y, M = _month(client, team)
    sent = []
    monkeypatch.setattr(notify, "SEND", lambda tg, text, rows=None: sent.append((tg, text, rows)))
    monkeypatch.setattr(advances, "today", lambda: date(Y, M, 7))
    ask = lambda amount: client.post("/api/advance/ask", json={"client_uid": str(uuid.uuid4()), "amount": amount}, headers=hdr(2000))  # noqa: E731
    # одобрен ДО выкладки (плательщика ещё нет): никому «оплатить» не ушло — как аванс Маликова 23.12
    old = ask(2000).json()["id"]
    with db.pool.connection() as c:
        c.execute("UPDATE advance_requests SET status='approved', decided_at=now() WHERE id=%s", (old,))
    # Дмитрий Яковлев: галочку «Оплачивает авансы» ставит миграция 214 по имени или лично HEAD
    pid = client.post("/api/register", json={"full_name": "Дмитрий Яковлев"}, headers=hdr(7700)).json()["id"]
    client.post(f"/api/people/{pid}", json={"role_code": "artist", "zones": ["mural"]}, headers=hdr(1000))
    with db.pool.connection() as c:   # второй HEAD (не лично Раман) галочку поставить не может
        c.execute("INSERT INTO people (tg_id, full_name, role_code, status) VALUES (1001, 'Алина', 'head', 'active')")
    assert client.post(f"/api/people/{pid}", json={"pays_advances": True}, headers=hdr(1001)).status_code == 403
    assert client.post(f"/api/people/{pid}", json={"pays_advances": True}, headers=hdr(1000)).status_code == 200
    assert client.get("/api/advance/to-pay", headers=hdr(2000)).status_code == 403
    with db.pool.connection() as c:   # до галочки «оплатить» ушло лично HEAD; галочка снимает отметку — плательщику при следующем проходе
        c.execute("UPDATE advance_requests SET payer_notified_at=now() WHERE id=%s", (old,))
    client.post(f"/api/people/{pid}", json={"pays_advances": True}, headers=hdr(1000))
    sent.clear()
    assert advances.notify_payers() == 1                                         # старый одобренный — один раз
    assert advances.notify_payers() == 0                                         # второй проход — не дублирует
    assert [x[0] for x in sent] == [7700] and "Оплатить аванс" in sent[0][1] and "go=advpay" in sent[0][2][0][0]["web_app"]["url"]
    # новый запрос: одобрил HEAD → Дмитрию сразу, другим HEAD — нет
    with db.pool.connection() as c:
        c.execute("UPDATE advance_requests SET status='paid' WHERE id=%s", (old,))
    rid = ask(1500).json()["id"]
    sent.clear()
    assert advances.on_button(1000, f"av_ok_{rid}")[0].startswith("Одобрено")
    assert [x[0] for x in sent if "Оплатить аванс" in x[1]] == [7700]
    assert not any(x[0] == 1001 and "Оплатить" in x[1] for x in sent)
    tp = client.get("/api/advance/to-pay", headers=hdr(7700)).json()
    assert [x["id"] for x in tp["requests"]] == [rid] and tp["accounts"]
    pay = {"client_uid": str(uuid.uuid4()), "request_id": rid, "account": "kaspi"}
    assert client.post("/api/fin/advances/pay", json={**pay, "request_id": None, "payee_id": 1, "amount": 10}, headers=hdr(7700)).status_code == 403  # без запроса — только HEAD
    sent.clear()
    assert client.post("/api/fin/advances/pay", json=pay, headers=hdr(7700)).json()["ok"]
    head_msg = [x for x in sent if x[0] == 1000]
    assert head_msg and "Аванс оплачен" in head_msg[0][1] and "Дмитрий Яковлев" in head_msg[0][1] and "1 500" in head_msg[0][1]
    assert any(x[0] == 2000 and "выплачен" in x[1] for x in sent)
    assert client.get("/api/advance/to-pay", headers=hdr(7700)).json()["requests"] == []
    assert advances.notify_payers() == 0
