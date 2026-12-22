"""Глеб (HEAD 05.12): «оклад 300 остаётся + сверхурочные 1500, единицы убираем; сверхурочные — после 9 ч за день»."""
import uuid

from artgame import db
from conftest import hdr
from test_production import VALS, Copying, team  # noqa: F401
from test_xtasks import PNG


def _consts(**kv):
    with db.pool.connection() as c:
        for k, v in kv.items():
            c.execute("""UPDATE constants_versions SET values = values || jsonb_build_object(%s::text,
                         jsonb_build_object('value', %s::text, 'status', 'Утверждено', 'who', 'head'))""", (k, str(v)))


def open_day(tg, at, uid=None):
    """День, начатый до 22.12 (HEAD убрал смену у дизайнеров): через API новый уже не начать — кладём в базу."""
    uid = uid or str(uuid.uuid4())
    with db.pool.connection() as c:
        c.execute("""INSERT INTO shifts (client_uid, person_id, object_id, zone_code, started_at, status, kind, task, role_code)
                     SELECT %s, id, 0, 'design', %s, 'open', 'workshop', 'Рабочий день', role_code FROM people WHERE tg_id=%s""", (uid, at, tg))
    return uid


def test_design_day_and_overtime(client, team):  # noqa: F811
    pid = client.post("/api/register", json={"full_name": "Глеб"}, headers=hdr(7300)).json()["id"]
    client.post(f"/api/people/{pid}", json={"role_code": "lead_designer", "zones": ["design"]}, headers=hdr(1000))
    d = client.get("/api/work/dict", headers=hdr(7300)).json()
    assert d["workshop_zone"] == "design" and d["workshop"][0] == "Рабочий день"
    # рабочий день 10:00–21:00 (11 ч) и 10:00–18:00 (8 ч)
    for day, end in (("2026-11-03", "21:00"), ("2026-11-04", "18:00")):
        uid = open_day(7300, f"{day}T10:00:00+05:00")
        h = 11 if end == "21:00" else 8
        f = client.post("/api/shifts/finish", json={"client_uid": uid, "ended_at": f"{day}T{end}:00+05:00", "work_done": "Эскизы по брифам",
                                                    "report": [{"kind": "other", "hours": h, "note": "Эскизы по брифам"}],
                                                    "report_files": [{"name": "s.png", "data": PNG}]}, headers=hdr(7300))
        assert f.status_code == 200, f.text
    # художник не может «Рабочий день» дизайнера
    assert client.post("/api/shifts/start", json={"client_uid": str(uuid.uuid4()), "object_id": 0, "zone_code": "design",
                                                  "started_at": "2026-11-05T10:00:00+05:00", "workshop": "Рабочий день"}, headers=hdr(5000)).status_code == 400
    with db.pool.connection() as c:
        c.execute("UPDATE shifts SET status='approved' WHERE person_id=%s", (pid,))
    _consts(**{"pay.design.lead.month": 300000, "pay.design.norm_units": 15, "pay.design.unit_over": 10000})
    # без ключа сверхурочных — как раньше: только оклад, сверхурочных нет
    row = next(r for r in client.post("/api/fin/payroll/2026-11/compute", headers=hdr(1000)).json()["rows"] if r["name"] == "Глеб")
    assert {line["kind"] for line in row["lines"]} == {"salary"}
    # HEAD «да»: день 9 ч, час 1 500 → 2 ч сверх × 1 500
    _consts(**{"pay.design.lead.day_hours": 9, "pay.design.lead.overtime_hour": 1500})
    row = next(r for r in client.post("/api/fin/payroll/2026-11/compute", headers=hdr(1000)).json()["rows"] if r["name"] == "Глеб")
    ot = [line for line in row["lines"] if line["kind"] == "overtime"]
    assert len(ot) == 1 and float(ot[0]["amount"]) == 3000 and "2 ч" in ot[0]["detail"]
    assert not any(line["kind"] == "design_units" for line in row["lines"])
    rate = client.get("/api/fin/my", params={"ym": "2026-11"}, headers=hdr(7300)).json()["rate"]
    assert any(x["label"].startswith("Сверхурочный час") and x["amount"] == 1500 for x in rate)
    assert not any("Единица" in x["label"] for x in rate)


def test_designers_have_no_shift(client, team):  # noqa: F811
    """HEAD 22.12: «у дизайнера смену убираем» — новый день не начать, начатый закончить можно; вторая роль художника — как была."""
    for tg, body in ((7310, {"role_code": "designer_asst", "zones": ["mural"]}),
                     (7311, {"role_code": "lead_designer", "zones": ["design", "mural"], "extra_roles": ["artist"]})):
        pid = client.post("/api/register", json={"full_name": f"Дизайнер {tg}"}, headers=hdr(tg)).json()["id"]
        client.post(f"/api/people/{pid}", json=body, headers=hdr(1000))
        h = hdr(tg)
        assert client.get("/api/work/dict", headers=h).json()["no_shift"] is True
        assert client.get("/api/me", headers=h).json()["day_open"] is False
        base = {"object_id": 0, "zone_code": "design", "workshop": "Рабочий день"}
        for path, x in (("/api/shifts/start", {"started_at": "2026-11-05T10:00:00+05:00"}),
                        ("/api/shifts/past", {"day": "2026-11-05", "hours": 9, "work_done": "эскизы"}),
                        ("/api/appeals", {"kind": "shift_late", "why": "забыл внести", "day": "2026-12-20", "start_time": "10:00", "hours": 9, "work_done": "эскизы"})):
            r = client.post(path, json={"client_uid": str(uuid.uuid4()), **base, **x}, headers=h)
            assert r.status_code == 400 and "убрали" in r.json()["detail"], (path, r.text)
        uid = open_day(tg, "2026-11-03T10:00:00+05:00")
        assert client.get("/api/me", headers=h).json()["day_open"] is True
        assert client.post("/api/shifts/finish", json={"client_uid": uid, "ended_at": "2026-11-03T18:00:00+05:00", "work_done": "день",
                                                       "report": [{"kind": "other", "hours": 8, "note": "Эскизы"}],
                                                       "report_files": [{"name": "s.png", "data": PNG}]}, headers=h).status_code == 200
        assert client.get("/api/me", headers=h).json()["day_open"] is False
    d = client.get("/api/work/dict", headers={**hdr(7311), "X-Act-Role": "artist"}).json()
    assert d["no_shift"] is False and d["workshop_zone"] == "mural"


def test_units_from_month(client, team):  # noqa: F811
    """HEAD 22.12 «оставляем систему с единицами»: до units_from — сверхурочные (декабрь не трогаем), с него — единицы сверх нормы."""
    pid = client.post("/api/register", json={"full_name": "Глеб"}, headers=hdr(7330)).json()["id"]
    client.post(f"/api/people/{pid}", json={"role_code": "lead_designer", "zones": ["design"]}, headers=hdr(1000))
    open_day(7330, "2026-12-03T10:00:00+05:00")
    with db.pool.connection() as c:
        c.execute("UPDATE shifts SET status='approved', ended_at='2026-12-03 21:00+05' WHERE person_id=%s", (pid,))
        for i, at in enumerate(("2026-12-10", "2027-01-10")):
            c.execute("""INSERT INTO design_units (deal_id, title, person_id, size, units, rounds, approved_at)
                         VALUES (%s, 'Проект', %s, 'xl', 17, 0, %s)""", (9000 + i, pid, at + " 12:00+05"))
    base = {"pay.design.lead.month": 300000, "pay.design.norm_units": 15, "pay.design.unit_over": 10000,
            "pay.design.lead.day_hours": 9, "pay.design.lead.overtime_hour": 1500}

    def pay(ym):
        rows = client.post(f"/api/fin/payroll/{ym}/compute", headers=hdr(1000)).json()["rows"]
        return {x["kind"]: float(x["amount"]) for x in next(r for r in rows if r["name"] == "Глеб")["lines"]}

    _consts(**base)
    assert pay("2026-12") == {"salary": 300000, "overtime": 3000}
    assert pay("2027-01") == {"salary": 300000}                                     # даты нет — ничего не меняется
    _consts(**{"pay.design.lead.units_from": "01.01.2027"})
    assert pay("2026-12") == {"salary": 300000, "overtime": 3000}
    assert pay("2027-01") == {"salary": 300000, "design_units": 20000}
