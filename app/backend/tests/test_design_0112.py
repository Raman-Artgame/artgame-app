"""Глеб 01.12: загрузка материалов дизайнером, второй дизайнер прямо в задании, ГРЭС — задание по стадии «Дизайн»,
архив старых замечаний в каталогах."""
from artgame import db
from conftest import hdr
from test_cabinets import dz  # noqa: F401


def test_designer_can_upload_brief_without_zone():
    from artgame.files import can_upload
    for role in ("lead_designer", "designer_asst"):
        p = {"role_code": role, "zones": []}
        assert can_upload(p, "brief") and can_upload(p, "design")
    assert not can_upload({"role_code": "artist", "zones": ["mural"]}, "brief")


def test_task_from_design_stage(client, dz):  # noqa: F811
    ids, _ = dz
    mop = client.post("/api/register", json={"full_name": "Анна"}, headers=hdr(6000)).json()["id"]
    client.post(f"/api/people/{mop}", json={"role_code": "mop", "zones": ["sales"], "bitrix_user_id": 15}, headers=hdr(1000))
    from artgame.designtasks import from_stage
    deals = [{"ID": "1197", "TITLE": "1197 · ЗАВОД ГРС-2 — ЭКИБАСТУЗ", "CATEGORY_ID": "0", "STAGE_ID": "UC_VZFPUP",
              "ASSIGNED_BY_ID": "15", "UF_CRM_ARTGAME_DESIGNER": "7000"},
             {"ID": "1198", "TITLE": "Другая", "CATEGORY_ID": "0", "STAGE_ID": "NEW", "ASSIGNED_BY_ID": "15"}]
    with db.pool.connection() as c, c.transaction():
        assert from_stage(c, deals) == [1197]
    with db.pool.connection() as c, c.transaction():
        assert from_stage(c, deals) == []          # второй проход — без дубля
        t = c.execute("SELECT * FROM design_tasks WHERE deal_id=1197").fetchone()
    assert t["designer_id"] == ids[7000] and t["created_by"] == mop and t["stage"] == "new" and t["title"] == "ЗАВОД ГРС-2"
    assert t["deadline"] is not None
    # снятое или утверждённое задание не воскрешаем
    with db.pool.connection() as c, c.transaction():
        c.execute("UPDATE design_tasks SET status='dropped' WHERE deal_id=1197")
        assert from_stage(c, deals) == []


def test_task_designer_sets_second(client, dz, monkeypatch):  # noqa: F811
    ids, _ = dz
    from artgame import bx, bxw
    with db.pool.connection() as c:
        c.execute("INSERT INTO objects (id, title, city, bitrix_stage, status) VALUES (1715, 'Спортзал', 'Астана', 'UC_VZFPUP', 'early') ON CONFLICT (id) DO NOTHING")
        head = c.execute("SELECT id FROM people WHERE role_code='head' LIMIT 1").fetchone()["id"]
        tid = c.execute("""INSERT INTO design_tasks (deal_id, title, stage, created_by, designer_id) VALUES (1715, 'Спортзал, 3 зоны', 'work', %s, %s)
                           RETURNING id""", (head, ids[7100])).fetchone()["id"]
    monkeypatch.setattr(bx, "read", lambda *a, **k: {"result": {}})
    monkeypatch.setattr(bxw, "enabled", lambda: False)
    g = client.get("/api/design/object/1715", headers=hdr(7100)).json()
    assert g["can_designers"] and not g["can_edit"] and len(g["team"]) == 2
    r = client.post("/api/design/object/1715/designers", json={"lead": ids[7100], "second": ids[7000], "lead_share": 0.7}, headers=hdr(7100)).json()
    assert [(x["id"], x["share"]) for x in r["designers"]] == [(ids[7100], 0.7), (ids[7000], 0.3)]
    # задание снято — уже не его проект
    with db.pool.connection() as c:
        c.execute("UPDATE design_tasks SET status='dropped' WHERE id=%s", (tid,))
    assert client.post("/api/design/object/1715/designers", json={"lead": ids[7100]}, headers=hdr(7100)).status_code == 403


def test_catalog_comment_archive(client, dz):  # noqa: F811
    ids, _ = dz
    b = {"title": "Спорт", "style": "графика", "url": "https://pin/x", "works": 70, "authors": [ids[7100]]}
    c = client.post("/api/design/catalogs", json=b, headers=hdr(7100)).json()
    client.post(f"/api/design/catalogs/{c['id']}/send", headers=hdr(7100))
    client.post(f"/api/design/catalogs/{c['id']}/decide", json={"approve": False, "comment": "стр. 4 размыто"}, headers=hdr(1000))
    # пока на переделке — дизайнер не убирает, HEAD может
    assert client.post(f"/api/design/catalogs/{c['id']}/comment-archive", headers=hdr(7100)).status_code == 409
    client.post(f"/api/design/catalogs/{c['id']}/send", headers=hdr(7100))
    assert client.post(f"/api/design/catalogs/{c['id']}/comment-archive", headers=hdr(7000)).status_code == 403   # не исполнитель
    assert client.post(f"/api/design/catalogs/{c['id']}/comment-archive", headers=hdr(7100)).json()["ok"]
    row = client.get("/api/design/catalogs", headers=hdr(7100)).json()["rows"][0]
    assert row["comment"] is None and row["comment_archive"][0]["text"] == "стр. 4 размыто"
