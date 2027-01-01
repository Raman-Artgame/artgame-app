"""HEAD 10.11: выплаты по понедельникам — саппортам смены, всем чеки «свои деньги»; «Выплачено» у HEAD, статус у сотрудника."""
import uuid

from conftest import hdr
from test_dual_role import _shift, past_day
from test_files import JPEG
from test_production import VALS, Copying, team  # noqa: F401

from artgame import db


def test_weekly_payouts(client, team):  # noqa: F811
    s = _shift(client, 2000, "mural", past_day())                                                   # саппорт
    client.post(f"/api/shift/{s['id']}/review", json={"approve": True}, headers=hdr(1000))
    e = client.post("/api/expenses", json={"client_uid": str(uuid.uuid4()), "object_id": 731, "zone_code": "mural", "category": "paint",
                                           "amount": 4500, "paid_by": "own"}, headers=hdr(5000)).json()   # художник, свои деньги
    co = client.post("/api/expenses", json={"client_uid": str(uuid.uuid4()), "object_id": 731, "zone_code": "mural", "category": "paint",
                                            "amount": 9000, "paid_by": "company"}, headers=hdr(5000)).json()
    for x in (e, co):
        client.post(f"/api/expense/{x['id']}/review", json={"approve": True}, headers=hdr(1000))
    assert client.get("/api/fin/weekly", headers=hdr(5000)).status_code == 403
    w = client.get("/api/fin/weekly", headers=hdr(1000)).json()
    rows = {r["person_id"]: r for r in w["rows"]}
    assert rows[team[2000]]["weekly"] and rows[team[2000]]["total"] == VALS["pay.support.shift"]
    assert rows[team[5000]]["total"] == 4500 and rows[team[5000]]["checks"] == 1   # «деньги компании» — не к выплате
    assert w["total"] == VALS["pay.support.shift"] + 4500 and w["monday"]
    art = rows[team[5000]]
    # HEAD 16.11: расшифровка — каждый чек и каждая смена, ничего не пишет
    dt = client.get(f"/api/fin/weekly/{art['payee_id']}/detail", headers=hdr(1000)).json()
    assert [c["amount"] for c in dt["months"][0]["checks"]] == [4500] and dt["months"][0]["checks"][0]["category"]
    ds = client.get(f"/api/fin/weekly/{rows[team[2000]]['payee_id']}/detail", headers=hdr(1000)).json()["months"][0]
    assert len(ds["shifts"]) == 1 and ds["shifts_sum"] == VALS["pay.support.shift"] and ds["shifts"][0]["object_title"]
    assert client.get(f"/api/fin/weekly/{art['payee_id']}/detail", headers=hdr(5000)).status_code == 403
    body = {"client_uid": str(uuid.uuid4()), "payee_id": art["payee_id"], "account": "kaspi", "op_date": w["monday"], "amount": 4000}
    assert client.post("/api/fin/weekly/pay", json=body, headers=hdr(1000)).status_code == 409   # сумма не та
    assert client.post("/api/fin/weekly/pay", json={**body, "amount": 4500}, headers=hdr(1000)).json()["paid"] == 4500
    assert client.post("/api/fin/weekly/pay", json={**body, "amount": 4500}, headers=hdr(1000)).json()["repeat"]   # повтор
    mine = {x["id"]: x for x in client.get("/api/my", headers=hdr(5000)).json()["expenses"]}
    assert mine[e["id"]]["payout_status"] == "paid"
    sup = rows[team[2000]]
    client.post("/api/fin/weekly/pay", json={"client_uid": str(uuid.uuid4()), "payee_id": sup["payee_id"], "account": "kaspi",
                                             "op_date": w["monday"], "amount": sup["total"]}, headers=hdr(1000))
    assert client.get("/api/fin/weekly", headers=hdr(1000)).json()["rows"] == []
    my = client.get(f"/api/fin/my?ym={past_day():%Y-%m}", headers=hdr(2000)).json()
    assert my["paid"] == VALS["pay.support.shift"] and my["left"] == 0
    with db.pool.connection() as c:
        assert c.execute("SELECT count(*) n FROM fin_accruals").fetchone()["n"] == 0   # расчёт онлайн, ничего не пишет


def test_trip_costs_and_receipt(client, team, monkeypatch):  # noqa: F811
    """HEAD 10.11: галочка «Командировка» в проекте → пункты расходов; питание пересчитывается; выплата с чеком перевода."""
    from artgame import drive
    monkeypatch.setattr(drive, "save_receipt", lambda conn, z, name, data, deal_id=None: "drv-r")
    from psycopg.types.json import Jsonb
    with db.pool.connection() as c:
        c.execute("INSERT INTO constants_versions (checksum, values) VALUES (%s, %s)",
                  ("t2", Jsonb({k: {"value": str(v), "status": "Утверждено", "who": "head"} for k, v in {**VALS, "pay.trip_food": 3000}.items()})))
    s = _shift(client, 2000, "mural", past_day())
    client.post(f"/api/shift/{s['id']}/review", json={"approve": True}, headers=hdr(1000))
    d = client.get("/api/objects/731/trip-costs", headers=hdr(3000)).json()
    assert d["can_edit"] and not d["on"] and [i["code"] for i in d["items"]][:2] == ["lodging", "trip_road"]
    assert client.get("/api/objects/731/trip-costs", headers=hdr(5000)).json()["can_edit"] is False
    assert client.post("/api/objects/731/trip-set", json={"trip": True}, headers=hdr(5000)).status_code == 403
    r = client.post("/api/objects/731/trip-set", json={"trip": True}, headers=hdr(3000)).json()     # Главный художник
    assert r["on"] and r["retrip"] == 1 and r["food"]["days"] == 1 and r["food"]["amount"] == 3000
    body = {"client_uid": str(uuid.uuid4()), "item": "lodging", "amount": 45000, "note": "3 ночи"}
    r = client.post("/api/objects/731/trip-costs", json=body, headers=hdr(3000)).json()
    assert r["costs"][0]["category_title"].startswith("Проживание") and r["costs"][0]["status"] == "submitted"
    r = client.post("/api/objects/731/trip-costs", json={**body, "client_uid": str(uuid.uuid4()), "item": "trip_road", "amount": 30000,
                                                       "receipt": JPEG}, headers=hdr(1000)).json()
    road = next(c for c in r["costs"] if c["category"] == "trip_road")
    assert road["status"] == "approved" and road["paid_by"] == "company" and road["receipt_url"]
    assert r["total"] == 45000 + 30000 + 3000
    # выплата саппорту в понедельник: смена + питание, с чеком перевода; видна в «уже выплачено»
    w = client.get("/api/fin/weekly", headers=hdr(1000)).json()
    sup = next(x for x in w["rows"] if x["person_id"] == team[2000])
    assert sup["total"] == VALS["pay.support.shift"] + 3000
    client.post("/api/fin/weekly/pay", json={"client_uid": str(uuid.uuid4()), "payee_id": sup["payee_id"], "account": "kaspi",
                                             "op_date": w["monday"], "amount": sup["total"], "receipt": JPEG}, headers=hdr(1000))
    paid = client.get("/api/fin/weekly", headers=hdr(1000)).json()["paid"]
    assert paid[0]["name"] == "P2000" and paid[0]["receipt_url"]
    # наличными: без чека, сотрудник подтверждает «Получил»
    e = client.post("/api/expenses", json={"client_uid": str(uuid.uuid4()), "object_id": 731, "zone_code": "mural", "category": "paint",
                                           "amount": 2000, "paid_by": "own"}, headers=hdr(5000)).json()
    client.post(f"/api/expense/{e['id']}/review", json={"approve": True}, headers=hdr(1000))
    art = next(x for x in client.get("/api/fin/weekly", headers=hdr(1000)).json()["rows"] if x["person_id"] == team[5000])
    client.post("/api/fin/weekly/pay", json={"client_uid": str(uuid.uuid4()), "payee_id": art["payee_id"], "account": "cash",
                                             "op_date": w["monday"], "amount": 2000}, headers=hdr(1000))
    from artgame.finance import now_ym   # выплата — за месяц работы, а не месяц ближайшего понедельника (29.12 → 04.01)
    pay = client.get(f"/api/fin/my?ym={now_ym()}", headers=hdr(5000)).json()["payments"][-1]
    assert pay["account_code"] == "cash" and pay["ack_at"] is None
    assert client.post(f"/api/fin/my/ack/{pay['id']}", headers=hdr(2000)).status_code == 404     # чужую — нельзя
    assert client.post(f"/api/fin/my/ack/{pay['id']}", headers=hdr(5000)).json()["ack_at"]
    assert client.get("/api/fin/weekly", headers=hdr(1000)).json()["paid"][0]["ack_at"]


def test_pulse_kpi(client, monkeypatch):
    """HEAD 10.11: плитки Пульта — ждут оплаты саппорт/расходы, упущено, долг клиентов, в работе."""
    from artgame import bx
    client.post("/api/register", json={"full_name": "HEAD"}, headers=hdr(1000))

    def fake(method, params, fresh=False):
        f = params["filter"]
        if f.get("STAGE_SEMANTIC_ID") == "F":
            return [{"ID": "1", "TITLE": "1 · Киберклуб", "UF_CRM_ARTGAME_FIN03_LOST": "280000|KZT", "UF_CRM_1753381316974": "Дорого"},
                    {"ID": "2", "UF_CRM_ARTGAME_FIN03_LOST": None, "OPPORTUNITY": "0"},
                    {"ID": "6", "TITLE": "6 · ТЕСТ сделка", "UF_CRM_ARTGAME_FIN03_LOST": "105000|KZT"}]
        if f.get("STAGE_ID") == ["UC_AV00QK"]:
            return [{"ID": "3", "OPPORTUNITY": "1500000.00"}]
        return [{"ID": "4", "UF_CRM_ARTGAME_FIN03_DEBT": "500000|KZT"}, {"ID": "5", "UF_CRM_ARTGAME_FIN03_DEBT": "0|KZT"}]
    monkeypatch.setattr(bx, "read_all", fake)
    k = client.get("/api/fin/kpi", headers=hdr(1000)).json()
    assert {k2: k["lost"][k2] for k2 in ("sum", "count")} == {"sum": 280000, "count": 1}
    assert k["lost"]["items"][0]["title"] == "Киберклуб" and k["lost"]["items"][0]["reason"] == "Дорого"
    assert k["debt"] == {"sum": 500000, "count": 1}
    assert k["in_work"] == {"sum": 1500000, "count": 1} and k["due_support"] == 0 and k["due_expenses"] == 0
    monkeypatch.setattr(bx, "read_all", lambda *a, **kw: (_ for _ in ()).throw(RuntimeError("нет связи")))
    assert "bx_error" in client.get("/api/fin/kpi", headers=hdr(1000)).json()


def test_print_shift_is_workshop(client):
    """HEAD 10.11: смена мастера печати без объекта — «Мастерская», а не «Офис / без объекта»."""
    from datetime import datetime, timedelta, timezone
    client.post("/api/register", json={"full_name": "HEAD"}, headers=hdr(1000))
    pid = client.post("/api/register", json={"full_name": "Владимир"}, headers=hdr(6100)).json()["id"]
    client.post(f"/api/people/{pid}", json={"role_code": "print_master", "zones": ["print"]}, headers=hdr(1000))
    assert any(o["id"] == 0 and o["title"] == "Мастерская" for o in client.get("/api/work/dict", headers=hdr(6100)).json()["objects"])
    t0 = datetime.now(timezone.utc).replace(microsecond=0)
    with db.pool.connection() as c:
        c.execute("""INSERT INTO shifts (client_uid, person_id, object_id, zone_code, started_at, ended_at, status)
                     VALUES (%s,%s,0,'print',%s,%s,'submitted')""", (uuid.uuid4(), pid, t0, t0 + timedelta(minutes=1)))
    today = client.get("/api/head/pulse", headers=hdr(1000)).json()["today"]
    assert today[0]["object_title"] == "Мастерская"
    assert client.get("/api/my", headers=hdr(6100)).json()["shifts"][0]["object_title"] == "Мастерская"


def test_kpi_tiles_detail(client, team, monkeypatch):
    """HEAD 10.11: каждая плитка «Деньги» раскрывается — кто ждёт оплаты, чьи чеки, должники, сделки в работе."""
    from artgame import bx
    monkeypatch.setattr(bx, "read_all", lambda m, prm, fresh=False: [
        {"ID": "943", "TITLE": "943 · ФОК — АТЫРАУ", "STAGE_ID": "UC_BMKDS4", "OPPORTUNITY": "9787500", "UF_CRM_ARTGAME_FIN03_DEBT": "6597500|KZT",
         "UF_CRM_ARTGAME_FIN03_RECEIVED": "3190000|KZT"},
        # тестовая сделка (HEAD 11.11, 1409) — ни в одной плитке
        {"ID": "1409", "TITLE": "1409 · ТЕСТ ARTGAME — ДОКУМЕНТЫ — НЕ КЛИЕНТ — АЛМАТЫ", "STAGE_ID": "UC_BMKDS4", "OPPORTUNITY": "200000",
         "UF_CRM_ARTGAME_FIN03_DEBT": "105000|KZT", "UF_CRM_ARTGAME_FIN03_LOST": "105000|KZT"}])
    e = client.post("/api/expenses", json={"client_uid": str(uuid.uuid4()), "object_id": 731, "zone_code": "mural", "category": "paint",
                                            "amount": 4500, "note": "краска"}, headers=hdr(5000)).json()
    client.post(f"/api/expense/{e['id']}/review", json={"approve": True}, headers=hdr(1000))
    ex = client.get("/api/fin/kpi/expenses", headers=hdr(1000)).json()
    assert ex["items"][0]["title"] == "P5000" and ex["items"][0]["lines"][0]["amount"] == 4500 and "краска" in ex["items"][0]["lines"][0]["t"]
    assert client.get("/api/fin/kpi/support", headers=hdr(1000)).json()["items"] == []
    d = client.get("/api/fin/kpi/debt", headers=hdr(1000)).json()["items"]
    assert len(d) == 1 and d[0]["amount"] == 6597500 and "ФОК" in d[0]["title"]
    assert [x["amount"] for x in client.get("/api/fin/kpi/in_work", headers=hdr(1000)).json()["items"]] == [9787500]
    k = client.get("/api/fin/kpi", headers=hdr(1000)).json()
    assert k["debt"] == {"sum": 6597500, "count": 1} and k["in_work"] == {"sum": 9787500, "count": 1}
    assert [x["id"] for x in k["lost"]["items"]] == [943]   # мок отдаёт те же сделки на любой запрос: тестовой нет и в «Упущенной»
    assert client.get("/api/fin/kpi/cash_in", headers=hdr(1000)).json()["items"] == []
    assert client.get("/api/fin/kpi/nope", headers=hdr(1000)).status_code == 404
    assert client.get("/api/fin/kpi/debt", headers=hdr(5000)).status_code == 403


def test_weekly_paid_earlier(client, team):  # noqa: F811
    """HEAD 20.11: в понедельник заплатили мимо приложения, потом добавились смены — вносим прошлую выплату, остаток — на следующий."""
    was = str(past_day(25))                                     # выплата мимо приложения — в прошлом месяце
    for _ in range(2):
        s = _shift(client, 2000, "mural", past_day())
        client.post(f"/api/shift/{s['id']}/review", json={"approve": True}, headers=hdr(1000))
    e1, e2 = [client.post("/api/expenses", json={"client_uid": str(uuid.uuid4()), "object_id": 731, "zone_code": "mural", "category": "paint",
                                                  "amount": a, "paid_by": "own"}, headers=hdr(5000)).json() for a in (3000, 1500)]
    for x in (e1, e2):
        client.post(f"/api/expense/{x['id']}/review", json={"approve": True}, headers=hdr(1000))
    w = client.get("/api/fin/weekly", headers=hdr(1000)).json()
    rows = {r["person_id"]: r for r in w["rows"]}
    sup, art = rows[team[2000]], rows[team[5000]]
    shift = VALS["pay.support.shift"]
    body = {"client_uid": str(uuid.uuid4()), "payee_id": sup["payee_id"], "account": "kaspi", "op_date": was, "earlier": True}
    assert client.post("/api/fin/weekly/pay", json={**body, "amount": 2 * shift + 1}, headers=hdr(1000)).status_code == 409   # больше, чем к выплате
    assert client.post("/api/fin/weekly/pay", json={**body, "amount": shift}, headers=hdr(1000)).json()["paid"] == shift
    w = client.get("/api/fin/weekly", headers=hdr(1000)).json()
    assert next(r for r in w["rows"] if r["person_id"] == team[2000])["total"] == shift          # осталось за вторую смену
    assert any("внесено позже" in (x["note"] or "") and str(x["op_date"]) == was for x in w["paid"])
    # не саппорт: только чеки целиком, от старых к новым
    ab = {"client_uid": str(uuid.uuid4()), "payee_id": art["payee_id"], "account": "kaspi", "op_date": was, "earlier": True}
    r = client.post("/api/fin/weekly/pay", json={**ab, "amount": 2000}, headers=hdr(1000))
    assert r.status_code == 409 and "3 000" in r.json()["detail"]
    assert client.post("/api/fin/weekly/pay", json={**ab, "amount": 3000}, headers=hdr(1000)).json()["paid"] == 3000
    mine = {x["id"]: x["payout_status"] for x in client.get("/api/my", headers=hdr(5000)).json()["expenses"]}
    assert mine[e1["id"]] == "paid" and mine[e2["id"]] == "to_pay"
    w = client.get("/api/fin/weekly", headers=hdr(1000)).json()
    assert next(r for r in w["rows"] if r["person_id"] == team[5000])["total"] == 1500


def test_payees_archive(client, team):  # noqa: F811
    """HEAD 20.11: «этих можно убрать, оставить только актуальных» — пачкой в архив, ничего не удаляется."""
    a = client.post("/api/fin/payees", json={"name": "Радослав", "grp": "core", "scheme": "manual", "pay_rule": "month"}, headers=hdr(1000)).json()
    rows = {x["id"]: x for x in client.get("/api/fin/payees", headers=hdr(1000)).json()}
    assert rows[a["id"]]["status"] == "active" and rows[a["id"]]["person_active"] is None
    assert client.post("/api/fin/payees/archive", json={"ids": [a["id"]]}, headers=hdr(5000)).status_code == 403
    assert client.post("/api/fin/payees/archive", json={"ids": [a["id"]]}, headers=hdr(1000)).json()["archived"] == 1
    rows = {x["id"]: x for x in client.get("/api/fin/payees", headers=hdr(1000)).json()}
    assert rows[a["id"]]["status"] == "archived"
