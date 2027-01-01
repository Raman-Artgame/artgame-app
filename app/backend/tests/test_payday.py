"""HEAD 04.12: зарплата за прошлый месяц — с 1-го до pay.final_day. Месяц считается сам, видно кому сколько и что держит;
после «Выплачено» сотруднику — сообщение в бот; напоминания HEAD 1-го, накануне срока и после срока."""
import uuid
from datetime import date, datetime

from psycopg.types.json import Jsonb

from conftest import hdr
from test_dual_role import _shift
from test_production import VALS, Copying, team  # noqa: F401

from artgame import db, notify, payday
from artgame.finance import TZ


def _final_day(n=5):
    with db.pool.connection() as c:
        c.execute("INSERT INTO constants_versions (checksum, values) VALUES (%s, %s)",
                  ("t2", Jsonb({k: {"value": str(v), "status": "Утверждено", "who": "head"} for k, v in {**VALS, "pay.final_day": n}.items()})))


def test_payday_flow(client, team, monkeypatch):  # noqa: F811
    sent = []
    monkeypatch.setattr(notify, "SEND", lambda tg, text, rows=None: sent.append((tg, text)))
    s = _shift(client, 2000, "mural", 3)                                       # саппорт, ноябрь, принята
    client.post(f"/api/shift/{s['id']}/review", json={"approve": True}, headers=hdr(1000))
    s2 = _shift(client, 2000, "mural", 4)                                      # вторая — ещё на проверке
    with db.pool.connection() as c:
        st = c.execute("SELECT (started_at AT TIME ZONE 'Asia/Almaty')::date AS d FROM shifts WHERE id=%s", (s["id"],)).fetchone()["d"]
    nxt = date(st.year + (st.month == 12), st.month % 12 + 1, 3)
    ym = f"{st.year}-{st.month:02d}"
    monkeypatch.setattr(payday, "today", lambda: nxt)

    assert client.get("/api/fin/payday", headers=hdr(2000)).status_code == 403
    p = client.get("/api/fin/payday", headers=hdr(1000)).json()
    assert p["open"] is False and "pay.final_day" in p["warn"][0]                 # ключа нет — блока нет
    _final_day(5)
    p = client.get("/api/fin/payday", headers=hdr(1000)).json()
    shift = VALS["pay.support.shift"]
    sup = next(r for r in p["rows"] if r["name"] == "P2000")
    assert p["open"] and not p["late"] and p["month"] == ym and p["days_left"] == 2 and sup["left"] == shift   # пересчитано само
    assert {h["what"] for h in p["holds"]} == {"shifts"} and "P2000" in p["holds"][0]["who"]

    client.post(f"/api/shift/{s2['id']}/review", json={"approve": True}, headers=hdr(1000))   # приняли — сумма пересчиталась сама
    p = client.get("/api/fin/payday", headers=hdr(1000)).json()
    assert next(r for r in p["rows"] if r["name"] == "P2000")["left"] == 2 * shift and not p["holds"]

    body = {"client_uid": str(uuid.uuid4()), "payee_id": sup["id"], "amount": shift, "account": "cash", "op_date": nxt.isoformat()}
    assert client.post(f"/api/fin/payroll/{ym}/pay", json=body, headers=hdr(1000)).status_code == 200
    tg, text = sent[-1]
    assert tg == 2000 and "выплачено" in text and "наличными" in text and "Осталось получить" in text
    p = client.get("/api/fin/payday", headers=hdr(1000)).json()
    assert p["left"] == shift and p["owe"] >= 1

    # после срока, пока не выплачено, — блок висит как просрочка
    monkeypatch.setattr(payday, "today", lambda: nxt.replace(day=9))
    p = client.get("/api/fin/payday", headers=hdr(1000)).json()
    assert p["open"] and p["late"]


def test_payday_remind(client, team, monkeypatch):  # noqa: F811
    sent = []
    s = _shift(client, 2000, "mural", 3)
    client.post(f"/api/shift/{s['id']}/review", json={"approve": True}, headers=hdr(1000))
    _final_day(5)
    with db.pool.connection() as c:
        st = c.execute("SELECT (started_at AT TIME ZONE 'Asia/Almaty')::date AS d FROM shifts WHERE id=%s", (s["id"],)).fetchone()["d"]
    y, m = st.year + (st.month == 12), st.month % 12 + 1
    go = lambda t, g: [[{"text": t, "url": g}]]  # noqa: E731
    send = lambda tg, text, rows=None: sent.append((tg, text))  # noqa: E731
    assert payday.remind(send, go, datetime(y, m, 1, 8, tzinfo=TZ)) == 0          # до 9 утра — молчим
    n = payday.remind(send, go, datetime(y, m, 1, 10, tzinfo=TZ))
    assert n >= 2 and any(tg == 1000 and "Зарплата за" in t and "P2000" in t for tg, t in sent)
    assert any(tg == 2000 and "Расчёт за" in t for tg, t in sent)
    assert payday.remind(send, go, datetime(y, m, 1, 11, tzinfo=TZ)) == 0         # один раз
    assert payday.remind(send, go, datetime(y, m, 3, 11, tzinfo=TZ)) == 0         # не день напоминания
    sent.clear()
    assert payday.remind(send, go, datetime(y, m, 4, 11, tzinfo=TZ)) == 1         # накануне срока
    assert "срок завтра" in sent[0][1]
    assert payday.remind(send, go, datetime(y, m, 6, 11, tzinfo=TZ)) == 1         # после срока
    assert "не выплачена" in sent[-1][1]


def test_pay_official(client, team, monkeypatch):  # noqa: F811
    """HEAD 04.12: часть зарплаты официально, часть нет — метка у выплаты, итог по месяцу, поправить можно."""
    monkeypatch.setattr(notify, "SEND", lambda tg, text, rows=None: None)
    s = _shift(client, 2000, "mural", 3)
    client.post(f"/api/shift/{s['id']}/review", json={"approve": True}, headers=hdr(1000))
    with db.pool.connection() as c:
        st = c.execute("SELECT (started_at AT TIME ZONE 'Asia/Almaty')::date AS d FROM shifts WHERE id=%s", (s["id"],)).fetchone()["d"]
    ym = f"{st.year}-{st.month:02d}"
    client.post(f"/api/fin/payroll/{ym}/compute", headers=hdr(1000))
    sup = next(r for r in client.get(f"/api/fin/payroll/{ym}", headers=hdr(1000)).json()["rows"] if r["name"] == "P2000")
    pay = lambda amt, off: client.post(f"/api/fin/payroll/{ym}/pay", headers=hdr(1000), json={  # noqa: E731
        "client_uid": str(uuid.uuid4()), "payee_id": sup["id"], "amount": amt, "account": "cash", "op_date": st.isoformat(), "official": off})
    a = pay(1000, True).json()
    pay(500, False)
    p = client.get(f"/api/fin/payroll/{ym}", headers=hdr(1000)).json()
    r = next(x for x in p["rows"] if x["name"] == "P2000")
    assert a["official"] is True and r["paid_official"] == 1000 and r["paid"] == 1500 and p["paid_official"] == 1000
    assert client.post(f"/api/fin/ledger/{a['id']}/official", json={"official": False}, headers=hdr(2000)).status_code == 403
    assert client.post(f"/api/fin/ledger/{a['id']}/official", json={"official": False}, headers=hdr(1000)).json()["official"] is False
    assert client.get(f"/api/fin/payroll/{ym}", headers=hdr(1000)).json()["paid_official"] == 0


def test_payee_card(client, team, monkeypatch):  # noqa: F811
    """HEAD 04.12: «развёрнутый список полностью — за что человек получил, на каких проектах работал»."""
    monkeypatch.setattr(notify, "SEND", lambda tg, text, rows=None: None)
    s = _shift(client, 2000, "mural", 3)
    client.post(f"/api/shift/{s['id']}/review", json={"approve": True}, headers=hdr(1000))
    s2 = _shift(client, 2000, "mural", 4)
    client.post(f"/api/shift/{s2['id']}/review", json={"approve": True}, headers=hdr(1000))
    with db.pool.connection() as c:
        st = c.execute("SELECT (started_at AT TIME ZONE 'Asia/Almaty')::date AS d FROM shifts WHERE id=%s", (s["id"],)).fetchone()["d"]
    ym = f"{st.year}-{st.month:02d}"
    client.post(f"/api/fin/payroll/{ym}/compute", headers=hdr(1000))
    sup = next(r for r in client.get(f"/api/fin/payroll/{ym}", headers=hdr(1000)).json()["rows"] if r["name"] == "P2000")
    client.post(f"/api/fin/payroll/{ym}/pay", headers=hdr(1000), json={"client_uid": str(uuid.uuid4()), "payee_id": sup["id"], "amount": 1000,
                                                                     "account": "cash", "op_date": st.isoformat(), "official": True})
    assert client.get(f"/api/fin/payee/{sup['id']}/card", headers=hdr(2000)).status_code == 403
    k = client.get(f"/api/fin/payee/{sup['id']}/card?ym={ym}", headers=hdr(1000)).json()
    assert k["payee"]["name"] == "P2000" and k["month"] == ym and k["shifts"] == 2
    assert k["months"][0]["ym"] == ym and k["months"][0]["official"] == 1000 and k["official"] == 1000
    pr = k["projects"][0]
    assert len(pr["shifts"]) == 2 and pr["title"] and pr["sum"] == 2 * VALS["pay.support.shift"]
    assert k["accrued"] == sup["accrued"] and len(k["payments"]) == 1
    assert not any(o["kind"] == "diff" for o in k["other"])
    assert k["hours"] > 0 and pr["hours"] == k["hours"] and k["months"][0]["hours"] == k["hours"]   # отработанные часы


def test_head_bonus(client, team, monkeypatch):  # noqa: F811
    """HEAD 04.12: «премия от HEAD», только HEAD; сотруднику — сообщение."""
    sent = []
    monkeypatch.setattr(notify, "SEND", lambda tg, text, rows=None: sent.append((tg, text)))
    ym = datetime.now(TZ).strftime("%Y-%m")
    client.post(f"/api/fin/payroll/{ym}/compute", headers=hdr(1000))
    sup = next(r for r in client.get(f"/api/fin/payroll/{ym}", headers=hdr(1000)).json()["rows"] if r["name"] == "P2000")
    body = {"payee_id": sup["id"], "amount": 20000, "detail": "лучший объект месяца", "bonus": True}
    assert client.post(f"/api/fin/payroll/{ym}/accrual", json=body, headers=hdr(2000)).status_code == 403
    assert client.post(f"/api/fin/payroll/{ym}/accrual", json={**body, "amount": -5}, headers=hdr(1000)).status_code == 400
    a = client.post(f"/api/fin/payroll/{ym}/accrual", json=body, headers=hdr(1000)).json()
    assert a["detail"] == "Премия от HEAD: лучший объект месяца" and a["kind"] == "manual"
    assert any(tg == 2000 and "Премия от HEAD" in t and "20 000" in t.replace("\xa0", " ") for tg, t in sent)
    k = client.get(f"/api/fin/payee/{sup['id']}/card?ym={ym}", headers=hdr(1000)).json()
    assert any("Премия от HEAD" in (o["detail"] or "") for o in k["other"])


def test_pay_round(client, team, monkeypatch):  # noqa: F811
    """HEAD 04.12: «в расчётах округление 500 или 1000» — строка «округление», шаг из «Значений», пересчёт после премии/отмены."""
    monkeypatch.setattr(notify, "SEND", lambda tg, text, rows=None: None)
    with db.pool.connection() as c:
        c.execute("INSERT INTO constants_versions (checksum, values) VALUES (%s, %s)",
                  ("t3", Jsonb({k: {"value": str(v), "status": "Утверждено", "who": "head"} for k, v in {**VALS, "pay.round": 500}.items()})))
    ym = datetime.now(TZ).strftime("%Y-%m")
    client.post(f"/api/fin/payroll/{ym}/compute", headers=hdr(1000))
    sup = next(r for r in client.get(f"/api/fin/payroll/{ym}", headers=hdr(1000)).json()["rows"] if r["name"] == "P2000")
    a = client.post(f"/api/fin/payroll/{ym}/accrual", headers=hdr(1000), json={"payee_id": sup["id"], "amount": 1230, "detail": "премия", "bonus": True}).json()
    row = lambda: next(r for r in client.get(f"/api/fin/payroll/{ym}", headers=hdr(1000)).json()["rows"] if r["name"] == "P2000")  # noqa: E731
    r = row()
    assert r["accrued"] % 500 == 0 and r["accrued"] - sup["accrued"] == 1500
    assert [x["amount"] for x in r["lines"] if x["kind"] == "round"] == [270]
    client.post(f"/api/fin/accruals/{a['id']}/cancel", headers=hdr(1000))
    assert row()["accrued"] == sup["accrued"] and not [x for x in row()["lines"] if x["kind"] == "round"] or sup["accrued"] % 500
    client.post(f"/api/fin/payroll/{ym}/compute", headers=hdr(1000))
    assert row()["accrued"] % 500 == 0


def test_cancel_owner_only(client, team, monkeypatch):  # noqa: F811
    """HEAD 04.12: «откатить — только лично у меня»: второй HEAD (Дима) выплату внести может, отменить — нет."""
    monkeypatch.setattr(notify, "SEND", lambda tg, text, rows=None: None)
    pid = client.post("/api/register", json={"full_name": "Дима"}, headers=hdr(1500)).json()["id"]
    client.post(f"/api/people/{pid}", json={"role_code": "head"}, headers=hdr(1000))
    ym = datetime.now(TZ).strftime("%Y-%m")
    client.post(f"/api/fin/payroll/{ym}/compute", headers=hdr(1000))
    sup = next(r for r in client.get(f"/api/fin/payroll/{ym}", headers=hdr(1000)).json()["rows"] if r["name"] == "P2000")
    a = client.post(f"/api/fin/payroll/{ym}/pay", headers=hdr(1500), json={"client_uid": str(uuid.uuid4()), "payee_id": sup["id"], "amount": 75000,
                                                                       "account": "kaspi", "op_date": date.today().isoformat()}).json()
    assert client.get("/api/fin/dict", headers=hdr(1500)).json()["owner"] is False
    assert client.get("/api/fin/dict", headers=hdr(1000)).json()["owner"] is True
    assert client.post(f"/api/fin/ledger/{a['id']}/cancel", headers=hdr(1500)).status_code == 403
    assert client.post(f"/api/fin/ledger/{a['id']}/cancel", headers=hdr(1000)).json()["ok"]


def test_pay_note(client, team, monkeypatch):  # noqa: F811
    """HEAD 05.12: отметка сотруднику к расчёту месяца — ставит только HEAD, сотрудник видит в «Мои выплаты», новая заменяет старую."""
    monkeypatch.setattr(notify, "SEND", lambda tg, text, rows=None: None)
    ym = datetime.now(TZ).strftime("%Y-%m")
    client.post(f"/api/fin/payroll/{ym}/compute", headers=hdr(1000))
    sup = next(r for r in client.get(f"/api/fin/payroll/{ym}", headers=hdr(1000)).json()["rows"] if r["name"] == "P2000")
    body = {"payee_id": sup["id"], "text": "Переплата командировочных, осталось отработать 5 814 ₸"}
    assert client.post(f"/api/fin/payroll/{ym}/note", json=body, headers=hdr(2000)).status_code == 403
    assert client.post(f"/api/fin/payroll/{ym}/note", json=body, headers=hdr(1000)).json()["ok"]
    assert client.post(f"/api/fin/payroll/{ym}/note", json={**body, "text": "вторая"}, headers=hdr(1000)).status_code == 200
    row = next(r for r in client.get(f"/api/fin/payroll/{ym}", headers=hdr(1000)).json()["rows"] if r["name"] == "P2000")
    assert row["note"] == "вторая"
    assert client.get(f"/api/fin/my?ym={ym}", headers=hdr(2000)).json()["note"] == "вторая"
    client.post(f"/api/fin/payroll/{ym}/note", json={**body, "text": " "}, headers=hdr(1000))
    assert client.get(f"/api/fin/my?ym={ym}", headers=hdr(2000)).json()["note"] is None
