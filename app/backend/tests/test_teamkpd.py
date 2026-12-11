"""КПД и загрузка всей команды за месяц (HEAD 05.12 «Из того, что уже есть»): табель, смены, сделки МОП."""
from datetime import datetime

from artgame import bx, db, tabel, teamkpd
from conftest import hdr
from test_production import VALS, Copying, team  # noqa: F401


def test_team_month(client, team, monkeypatch):  # noqa: F811
    monkeypatch.setattr(tabel, "_now", lambda: datetime(2026, 12, 5, 12, tzinfo=tabel.TZ))
    art = team[5000]
    mop = client.post("/api/register", json={"full_name": "Ануар"}, headers=hdr(6100)).json()["id"]
    client.post(f"/api/people/{mop}", json={"role_code": "mop", "bitrix_user_id": 55}, headers=hdr(1000))
    with db.pool.connection() as c:
        c.execute("UPDATE people SET created_at='2026-11-01' WHERE id=%s", (art,))
        for day, h, area, plan, stars in (("01", 12, 6, 8, 3), ("02", 10, 8, 8, 3)):
            c.execute("""INSERT INTO shifts (client_uid, person_id, object_id, zone_code, started_at, ended_at, status, kind,
                                             work_done, area_m2, plan_m2, cur_stars, role_code)
                         VALUES (gen_random_uuid(), %s, 731, 'mural', %s, %s, 'approved', 'work', 'фон', %s, %s, %s, 'artist')""",
                      (art, f"2026-12-{day} 09:00+05", f"2026-12-{day} {9 + h}:00+05", area, plan, stars))
    monkeypatch.setattr(bx, "month_deals", lambda y, m, fresh=False: ([{"manager_id": 55, "sum": 232000}, {"manager_id": 56, "sum": 1}], "", ""))
    monkeypatch.setattr(bx, "_vals", lambda: {"vat": 16})
    monkeypatch.setattr(bx, "deals_net", lambda ds, vat: sum(d["sum"] for d in ds) / 1.16)
    assert client.get("/api/teamkpd", params={"ym": "2026-12"}, headers=hdr(5000)).status_code == 403
    m = client.get("/api/teamkpd", params={"ym": "2026-12"}, headers=hdr(1000)).json()
    r = next(x for x in m["rows"] if x["id"] == art)
    assert r["days"] == 2 and r["avail"] == 4 and r["load"] == 0.5 and r["over"] == 2 and r["hours"] == 22
    assert r["kpd"] == 0.875 and r["stars"] == 3 and r["absent"] == 2
    assert any("★" in n for n in r["notes"]) and any("не вышел" in n for n in r["notes"])
    assert [x["name"] for x in m["mop"]] == ["Ануар"] and m["mop"][0]["deals"] == 1 and m["mop"][0]["net"] == 200000
    assert not any(x["id"] == mop for x in m["rows"])                  # МОП — только блоком «Продажи»
    t = teamkpd.summary_text(m)
    assert "Загрузка и КПД команды за декабрь" in t and "P5000 — 2 дн." in t and "выручка без НДС 200 000 ₸" in t


def test_team_month_without_bitrix(client, team, monkeypatch):  # noqa: F811
    mop = client.post("/api/register", json={"full_name": "Ануар"}, headers=hdr(6101)).json()["id"]
    client.post(f"/api/people/{mop}", json={"role_code": "mop"}, headers=hdr(1000))
    monkeypatch.setattr(bx, "month_deals", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("нет сети")))
    m = client.get("/api/teamkpd", params={"ym": "2026-11"}, headers=hdr(1000)).json()
    assert m["mop"][0]["deals"] is None and "не прочитаны" in m["warn"]
