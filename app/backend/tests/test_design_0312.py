"""HEAD 03.12: второй дизайнер (соисполнитель) видит задание у себя; дизайнер проекта = исполнитель задания."""
from artgame import bx, bxw, db
from conftest import hdr
from test_cabinets import people


def test_second_designer_sees_task(client, monkeypatch):
    ids = people(client, [(7100, "designer_asst", []), (7200, "designer_asst", [])])
    with db.pool.connection() as c:
        c.execute("INSERT INTO objects (id, title, city, bitrix_stage, status) VALUES (1716, 'Школа', 'Астана', 'UC_VZFPUP', 'early') ON CONFLICT (id) DO NOTHING")
        head = c.execute("SELECT id FROM people WHERE role_code='head' LIMIT 1").fetchone()["id"]
        tid = c.execute("""INSERT INTO design_tasks (deal_id, title, stage, created_by, designer_id) VALUES (1716, 'Коридоры', 'work', %s, %s)
                           RETURNING id""", (head, ids[7100])).fetchone()["id"]
    monkeypatch.setattr(bx, "read", lambda *a, **k: {"result": {}})
    monkeypatch.setattr(bxw, "enabled", lambda: False)
    seen = lambda tg: [t for t in client.get("/api/design/tasks", headers=hdr(tg)).json()["items"] if t["id"] == tid]  # noqa: E731
    assert not seen(7200)
    assert client.post(f"/api/design/tasks/{tid}", json={"stage": "fix"}, headers=hdr(7200)).status_code == 403
    client.post("/api/design/object/1716/designers", json={"lead": ids[7100], "second": ids[7200]}, headers=hdr(7100))
    t = seen(7200)
    assert t and t[0]["co_ids"] == [ids[7200]] and t[0]["designer_id"] == ids[7100]
    # соисполнитель работает в задании: стадия, вопрос МОП; задание остаётся за дизайнером проекта
    r = client.post(f"/api/design/tasks/{tid}", json={"stage": "fix"}, headers=hdr(7200)).json()
    assert r["stage"] == "fix" and r["designer_id"] == ids[7100]
    assert client.post(f"/api/design/tasks/{tid}/ask", json={"text": "Логотип есть?"}, headers=hdr(7200)).status_code == 200
    assert client.get("/api/design/object/1716", headers=hdr(7200)).json()["can_designers"]
    # сменили дизайнера проекта — исполнитель задания тот же человек (верхнего выбора в задании больше нет)
    client.post("/api/design/object/1716/designers", json={"lead": ids[7200]}, headers=hdr(1000))
    t = seen(7200)[0]
    assert t["designer_id"] == ids[7200] and t["co_ids"] == []
    assert not seen(7100)
