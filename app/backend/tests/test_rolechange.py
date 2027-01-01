"""Должность с даты (HEAD 22.12): ставка — по дню смены, минимум — по должности на конец месяца, личная ставка заканчивается."""
from datetime import date
from pathlib import Path

from artgame import db, rolechange
from conftest import hdr
from test_dual_role import _shift
from test_production import team  # noqa: F401

SQL = (Path(__file__).parent.parent / "migrations/205_role_changes.sql").read_text()


def _person(client, tg, name, role):
    pid = client.post("/api/register", json={"full_name": name}, headers=hdr(tg)).json()["id"]
    client.post(f"/api/people/{pid}", json={"role_code": role, "zones": ["mural"]}, headers=hdr(1000))
    with db.pool.connection() as c:
        c.execute("INSERT INTO object_crew (object_id, person_id) VALUES (731, %s) ON CONFLICT DO NOTHING", (pid,))
    return pid


def _plan(pid, a, b, day):
    with db.pool.connection() as c:
        c.execute("INSERT INTO role_changes (person_id, from_role, to_role, from_date) VALUES (%s,%s,%s,%s)", (pid, a, b, day))


def _apply(day):
    with db.pool.connection() as c:
        return rolechange.apply_due(c, day)


def _row(client, ym, pid):
    out = client.post(f"/api/fin/payroll/{ym}/compute", headers=hdr(1000)).json()
    with db.pool.connection() as c:
        f = c.execute("SELECT id FROM fin_payees WHERE person_id=%s", (pid,)).fetchone()["id"]
    r = next(r for r in out["rows"] if r["id"] == f)
    return r, {x["kind"]: float(x["amount"]) for x in r["lines"] + r["pending"]}


def _approve(pid):
    with db.pool.connection() as c:
        c.execute("UPDATE shifts SET status='approved' WHERE person_id=%s", (pid,))


def _consts():
    with db.pool.connection() as c:
        c.execute("""UPDATE constants_versions SET values = values || '{"pay.support.shift": {"value": "10000", "status": "Утверждено", "who": "head"},
          "pay.support.hour": {"value": "1000", "status": "Утверждено", "who": "head"}, "pay.artist.shift": {"value": "15000", "status": "Утверждено", "who": "head"},
          "pay.artist.hour": {"value": "1500", "status": "Утверждено", "who": "head"}, "pay.chief.shift": {"value": "20000", "status": "Утверждено", "who": "head"},
          "pay.pro.shift": {"value": "30000", "status": "Утверждено", "who": "head"}, "pay.chief.min_month": {"value": "150000", "status": "Утверждено", "who": "head"},
          "pay.pro.min_month": {"value": "300000", "status": "Утверждено", "who": "head"}}'::jsonb""")


def test_migration_finds_five_people(client, team):  # noqa: F811
    with db.pool.connection() as c:
        for i, n, r in [(85, "Куанышбек Набибек", "lead_artist"), (53, "Елизавета Звягина", "lead_artist"), (59, "Ангелина Вдовина", "artist"),
                        (79, "Индира Урынгалиева", "support"), (82, "Аля Буторина", "support"), (62, "Другая Вдовина", "artist")]:
            c.execute("INSERT INTO people (id, tg_id, full_name, role_code, status) VALUES (%s,%s,%s,%s,'active')", (i, 7000 + i, n, r))
    with db.pool.connection() as c:
        c.execute(SQL); c.execute(SQL)   # повтор — без дублей
        rows = c.execute("SELECT p.full_name, to_role, from_date FROM role_changes JOIN people p ON p.id=person_id ORDER BY person_id").fetchall()
    assert [(r["full_name"].split()[0], r["to_role"], str(r["from_date"])) for r in rows] == [
        ("Елизавета", "artist_pro", "2027-01-01"), ("Ангелина", "lead_artist", "2026-12-15"), ("Индира", "artist", "2026-12-15"),
        ("Аля", "artist", "2026-12-15"), ("Куанышбек", "artist_pro", "2027-01-01")]
    people = client.get("/api/people", headers=hdr(1000)).json()
    assert next(p for p in people if p["full_name"].startswith("Куаныш"))["role_next"] == {"role": "artist_pro", "on": "2027-01-01"}


def test_support_to_artist_backdated(client, team):  # noqa: F811
    """Индира: личная ставка 1 100 ₸/ч остаётся только у смен до повышения; дальше — ставка художника; выплаты — за месяц."""
    _consts()
    pid = _person(client, 7100, "Индира Тест", "support")
    client.post(f"/api/people/{pid}", json={"hour_rate": 1100}, headers=hdr(1000))
    _shift(client, 7100, "mural", 14)
    _shift(client, 7100, "mural", 15)
    _approve(pid)
    assert _row(client, "2026-11", pid)[1]["piece"] == 22000
    _plan(pid, "support", "artist", "2026-11-15")
    assert _apply(date(2026, 11, 22)) == 1 and _apply(date(2026, 11, 22)) == 0
    r, k = _row(client, "2026-11", pid)
    assert k["piece"] == 11000 + 15000 and r["pay_rule"] == "month" and r["grp"] == "core"
    assert client.get("/api/me", headers=hdr(7100)).json()["role_code"] == "artist"
    # забытая смена до повышения — по прежней должности и ставке
    assert _shift(client, 7100, "mural", 10)["role_code"] == "support"
    _approve(pid)
    assert _row(client, "2026-11", pid)[1]["piece"] == 11000 * 2 + 15000


def test_acting_becomes_lead(client, team):  # noqa: F811
    pid = _person(client, 7200, "Ангелина Тест", "artist")
    client.post(f"/api/people/{pid}", json={"acting_role": "lead_artist"}, headers=hdr(1000))
    _plan(pid, "artist", "lead_artist", "2026-11-15")
    _apply(date(2026, 11, 22))
    me = client.get("/api/me", headers=hdr(7200)).json()
    assert me["role_code"] == "lead_artist" and not me.get("acting")


def test_future_promotion_keeps_old_month(client, team):  # noqa: F811
    _consts()
    pid = _person(client, 7300, "Куаныш Тест", "lead_artist")
    _shift(client, 7300, "mural", 29)
    _approve(pid)
    _plan(pid, "lead_artist", "artist_pro", "2026-12-01")
    assert _apply(date(2026, 11, 30)) == 0
    assert client.get("/api/me", headers=hdr(7300)).json()["role_code"] == "lead_artist"
    assert _shift(client, 7300, "mural", date(2026, 12, 1))["role_code"] == "artist_pro"   # таймер ещё не сработал
    assert _apply(date(2026, 12, 1)) == 1
    k = _row(client, "2026-11", pid)[1]                         # ноябрь закрывают в декабре: минимум и ставка — Главного
    assert k["piece"] == 20000 and k["topup"] == 130000
    _approve(pid)
    assert _row(client, "2026-12", pid)[1]["piece"] == 30000


def test_manual_role_cancels_plan(client, team):  # noqa: F811
    pid = _person(client, 7400, "Другой Тест", "artist")
    _plan(pid, "artist", "lead_artist", "2026-11-15")
    client.post(f"/api/people/{pid}", json={"role_code": "support"}, headers=hdr(1000))
    assert _apply(date(2026, 11, 22)) == 0
    assert client.get("/api/me", headers=hdr(7400)).json()["role_code"] == "support"


def test_head_changed_role_by_hand(client, team):  # noqa: F811
    """22.12: HEAD сам поставил роль в «Команде» до выкладки — план на ту же роль всё равно досчитывает смены и выплаты."""
    _consts()
    sql = (Path(__file__).parent.parent / "migrations/206_role_changes_manual.sql").read_text()
    pid = _person(client, 7500, "Индира Урынгалиева", "support")
    client.post(f"/api/people/{pid}", json={"hour_rate": 1100}, headers=hdr(1000))
    _shift(client, 7500, "mural", 14)
    _shift(client, 7500, "mural", 16)
    _approve(pid)
    _row(client, "2026-11", pid)
    client.post(f"/api/people/{pid}", json={"role_code": "artist"}, headers=hdr(1000))
    with db.pool.connection() as c:
        c.execute(sql.replace("(79,", f"({pid},").replace("2026-12-15", "2026-11-15"))
        c.execute(sql.replace("(79,", f"({pid},").replace("2026-12-15", "2026-11-15"))
        assert c.execute("SELECT count(*) AS n FROM role_changes").fetchone()["n"] == 1
    assert _apply(date(2026, 11, 22)) == 1 and _apply(date(2026, 11, 22)) == 0
    r, k = _row(client, "2026-11", pid)
    assert k["piece"] == 11000 + 15000 and r["pay_rule"] == "month"


def test_back_to_acting_pro(client, team):  # noqa: F811
    """HEAD 01.01: Куаныш и Елизавета — и.о. Про до экзамена: права Про, ставка Главного; декабрь не меняется."""
    _consts()
    sql = (Path(__file__).parent.parent / "migrations/220_acting_pro.sql").read_text()
    pid = _person(client, 7600, "Куанышбек Набибек", "lead_artist")
    sql = sql.replace("(85,", f"({pid},").replace("2027-01-01", "2026-12-01")
    _shift(client, 7600, "mural", 29)
    _plan(pid, "lead_artist", "artist_pro", "2026-12-01")
    _apply(date(2026, 12, 1))
    assert _shift(client, 7600, "mural", date(2026, 12, 1))["role_code"] == "artist_pro"
    for _ in range(2):   # повтор ничего не меняет
        with db.pool.connection() as c:
            c.execute(sql)
    me = client.get("/api/me", headers=hdr(7600)).json()
    assert me["role_code"] == "artist_pro" and me["acting"] and me["role_main"] == "lead_artist" and me["roles"] == ["lead_artist"]
    assert _apply(date(2026, 12, 2)) == 0
    assert _shift(client, 7600, "mural", date(2026, 12, 2))["role_code"] == "lead_artist"
    _approve(pid)
    assert _row(client, "2026-12", pid)[1]["piece"] == 40000 and _row(client, "2026-11", pid)[1]["piece"] == 20000
    # экзамен сдан: HEAD ставит роль в «Команде» — «и.о.» снимается
    r = client.post(f"/api/people/{pid}", json={"role_code": "artist_pro"}, headers=hdr(1000)).json()
    assert r["role_code"] == "artist_pro" and r["acting_role"] is None
