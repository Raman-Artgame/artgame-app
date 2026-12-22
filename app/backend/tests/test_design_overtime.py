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


def test_design_day_and_overtime(client, team):  # noqa: F811
    pid = client.post("/api/register", json={"full_name": "Глеб"}, headers=hdr(7300)).json()["id"]
    client.post(f"/api/people/{pid}", json={"role_code": "lead_designer", "zones": ["design"]}, headers=hdr(1000))
    d = client.get("/api/work/dict", headers=hdr(7300)).json()
    assert d["workshop_zone"] == "design" and d["workshop"][0] == "Рабочий день"
    # рабочий день 10:00–21:00 (11 ч) и 10:00–18:00 (8 ч)
    for day, end in (("2026-11-03", "21:00"), ("2026-11-04", "18:00")):
        uid = str(uuid.uuid4())
        s = client.post("/api/shifts/start", json={"client_uid": uid, "object_id": 0, "zone_code": "design",
                                                   "started_at": f"{day}T10:00:00+05:00", "workshop": "Рабочий день"}, headers=hdr(7300))
        assert s.status_code == 200, s.text
        assert s.json()["kind"] == "workshop"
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


def test_designer_never_gets_artist_shift(client, team):  # noqa: F811
    """HEAD 22.12: у дизайнера без зоны «Дизайн» (или со второй ролью художника) «Смена» показывала форму росписи."""
    for tg, body in ((7310, {"role_code": "designer_asst", "zones": []}),
                     (7311, {"role_code": "designer_asst", "zones": ["mural"]}),
                     (7312, {"role_code": "lead_designer", "zones": ["design", "mural"], "extra_roles": ["artist"]})):
        pid = client.post("/api/register", json={"full_name": f"Дизайнер {tg}"}, headers=hdr(tg)).json()["id"]
        client.post(f"/api/people/{pid}", json=body, headers=hdr(1000))
        d = client.get("/api/work/dict", headers=hdr(tg)).json()
        assert d["workshop_zone"] == "design" and d["workshop"][0] == "Рабочий день", body
        s = client.post("/api/shifts/start", json={"client_uid": str(uuid.uuid4()), "object_id": 0, "zone_code": "design",
                                                   "started_at": "2026-11-03T10:00:00+05:00", "workshop": "Рабочий день"}, headers=hdr(tg))
        assert s.status_code == 200, s.text
    # переключился на роль художника («Я сейчас») — смена художника
    d = client.get("/api/work/dict", headers={**hdr(7312), "X-Act-Role": "artist"}).json()
    assert d["workshop_zone"] == "mural"
