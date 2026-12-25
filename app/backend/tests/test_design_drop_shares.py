"""HEAD 30.11 (пожелания дизайнеров): «Неактуально» возвращает задание МОП; дизайнер проекта и второй дизайнер с долями единиц."""
from datetime import date, datetime, timezone

from artgame import db
from conftest import hdr
from test_cabinets import dz  # noqa: F401


def test_drop_returns_to_mop(client, dz):  # noqa: F811
    ids, calls = dz
    mop = client.post("/api/register", json={"full_name": "МОП"}, headers=hdr(6000)).json()["id"]
    client.post(f"/api/people/{mop}", json={"role_code": "mop", "zones": ["sales"], "bitrix_user_id": 4565}, headers=hdr(1000))
    a = client.post("/api/bx/deals/1601/design-tasks", json={"title": "Столовая", "deadline": "2026-12-04"}, headers=hdr(6000)).json()
    client.post(f"/api/design/tasks/{a['id']}", json={"stage": "work"}, headers=hdr(7100))
    # без причины и чужому — нельзя; «Другое» — только с пояснением
    assert client.post(f"/api/design/tasks/{a['id']}/drop", json={"reason": "x"}, headers=hdr(7100)).status_code == 400
    assert client.post(f"/api/design/tasks/{a['id']}/drop", json={"reason": "other"}, headers=hdr(7100)).status_code == 400
    assert client.post(f"/api/design/tasks/{a['id']}/drop", json={"reason": "lost"}, headers=hdr(6000)).status_code == 403
    n = len(calls)
    t = client.post(f"/api/design/tasks/{a['id']}/drop", json={"reason": "lost", "note": "не отвечает неделю"}, headers=hdr(7100)).json()
    assert t["stage"] == "drop" and t["stage_name"] == "Неактуально" and t["drop"]["reason_name"] == "Клиент слился" and not t["drop"]["seen"]
    assert len(calls) == n          # в Битрикс ничего не пишем
    # на доске — в колонке «Неактуально», в карточке сделки МОП видит снятое
    d = client.get("/api/design/tasks", headers=hdr(7100)).json()
    assert [x["stage"] for x in d["items"]] == ["drop"] and d["drop_reasons"][0]["name"] == "Клиент слился"
    r = client.get("/api/bx/deals/1601/design-tasks", headers=hdr(6000)).json()
    assert r["items"][0]["drop"]["note"] == "не отвечает неделю"
    with db.pool.connection() as c:
        from artgame.designtasks import dropped_for
        assert [g["deal_id"] for g in dropped_for(c, [1601])] == [1601]
    # второй раз снять нельзя; «Понял» у МОП убирает строку из «Сегодня»
    assert client.post(f"/api/design/tasks/{a['id']}/drop", json={"reason": "stale"}, headers=hdr(7100)).status_code == 404
    assert client.post(f"/api/design/tasks/{a['id']}/seen", headers=hdr(7100)).status_code == 403
    assert client.post(f"/api/design/tasks/{a['id']}/seen", headers=hdr(6000)).json()["ok"]
    with db.pool.connection() as c:
        assert not dropped_for(c, [1601])
    # МОП снова просит дизайн — задание возвращается на доску в ту же стадию
    t = client.post(f"/api/design/tasks/{a['id']}/revive", headers=hdr(6000)).json()
    assert t["stage"] == "work" and t["drop"] is None and t["designer_id"] == ids[7100]
    # утверждённое неактуальным не делаем
    with db.pool.connection() as c:
        c.execute("UPDATE design_tasks SET stage='done' WHERE id=%s", (a["id"],))
    assert client.post(f"/api/design/tasks/{a['id']}/drop", json={"reason": "stale"}, headers=hdr(7000)).status_code == 400


def test_project_designers_split(client, dz, monkeypatch):  # noqa: F811
    ids, _ = dz
    from artgame import bx, bxw
    with db.pool.connection() as c:
        c.execute("INSERT INTO objects (id, title, city, bitrix_stage) VALUES (1810, 'Айболит ТЦ', 'Астана', 'UC_AV00QK') ON CONFLICT (id) DO NOTHING")
        c.execute("""INSERT INTO design_units (deal_id, title, person_id, bitrix_user_id, size, units, approved_at)
                     VALUES (1810, 'Айболит ТЦ', %s, 7000, 'm', 2, %s)""", (ids[7000], datetime.now(timezone.utc)))
    monkeypatch.setattr(bx, "read", lambda *a, **k: {"result": {"UF_CRM_ARTGAME_DESIGNER": "7000"}})
    calls = []
    monkeypatch.setattr(bxw, "enabled", lambda: True)
    monkeypatch.setattr(bxw, "CALL", lambda m, prm: calls.append((m, prm)) or {"result": True})
    g = client.get("/api/design/object/1810", headers=hdr(7000)).json()
    assert [x["id"] for x in g["designers"]] == [ids[7000]] and g["designers"][0]["share"] == 1 and g["unit_got"]
    # ставят только Главный и HEAD; один и тот же человек дважды — нельзя
    assert client.post("/api/design/object/1810/designers", json={"lead": ids[7100]}, headers=hdr(7100)).status_code == 403
    assert client.post("/api/design/object/1810/designers", json={"lead": ids[7100], "second": ids[7100]}, headers=hdr(7000)).status_code == 400
    assert client.post("/api/design/object/1810/designers", json={"lead": ids[2000]}, headers=hdr(7000)).status_code == 400
    # Айболит: дизайнер проекта — второй, Главный доводил эскизы; 2 единицы пополам
    r = client.post("/api/design/object/1810/designers", json={"lead": ids[7100], "second": ids[7000]}, headers=hdr(1000)).json()
    assert r["bx"] == "ok" and [(x["id"], x["share"], x["lead"]) for x in r["designers"]] == [(ids[7100], 0.5, True), (ids[7000], 0.5, False)]
    assert calls[0] == ("crm.deal.update", {"id": 1810, "fields": {"UF_CRM_ARTGAME_DESIGNER": 7001}})
    ym = date.today().strftime("%Y-%m")
    monkeypatch.setattr("artgame.design.sync_work_units", lambda *a, **k: 0)
    assert client.get(f"/api/design/units?ym={ym}", headers=hdr(7100)).json()["mine"] == 1
    assert client.get(f"/api/design/units?ym={ym}", headers=hdr(7000)).json()["mine"] == 1
    rows = client.get(f"/api/design/units?ym={ym}", headers=hdr(1000)).json()["rows"]
    assert [(r["person_id"], float(r["units"]), float(r["units_total"])) for r in rows] == [(ids[7100], 1, 2), (ids[7000], 1, 2)]
    # доли меняются; для ФОТ — по долям
    client.post("/api/design/object/1810/designers", json={"lead": ids[7100], "second": ids[7000], "lead_share": 0.75}, headers=hdr(7000))
    from artgame import constants as consts
    from artgame.design import accruals
    with db.pool.connection() as c:
        start = datetime(date.today().year, date.today().month, 1, tzinfo=timezone.utc)
        by, _, _ = accruals(c, consts.latest(c), start, start.replace(year=start.year + 1))
    assert by == {ids[7100]: 1.5, ids[7000]: 0.5}
    # снова один дизайнер — вся единица ему
    client.post("/api/design/object/1810/designers", json={"lead": ids[7000]}, headers=hdr(7000))
    assert client.get(f"/api/design/units?ym={ym}", headers=hdr(7000)).json()["mine"] == 2


def test_units_link_and_app_designer(client, dz, monkeypatch):  # noqa: F811
    """HEAD 30.11 «почему единиц нету»: у Глеба в приложении нет Битрикс ID → связываем по имени; у сделки без дизайнера
    в Битриксе единица идёт исполнителю утверждённого задания."""
    ids, _ = dz
    from artgame import bx
    from test_cabinets import DEALS
    gleb = client.post("/api/register", json={"full_name": "Gleb Fokin"}, headers=hdr(7300)).json()["id"]
    client.post(f"/api/people/{gleb}", json={"role_code": "lead_designer", "zones": ["design"]}, headers=hdr(1000))
    DEALS.update({"1703": {"ID": "1703", "TITLE": "Щиток", "STAGE_ID": "WON", "CATEGORY_ID": "0", "UF_CRM_ARTGAME_DESIGNER": "3009",
                           "UF_CRM_ARTGAME_DESIGN_COMPLEXITY": "43343"},
                  "1765": {"ID": "1765", "TITLE": "ЖК Шым", "STAGE_ID": "UC_AV00QK", "CATEGORY_ID": "0", "UF_CRM_ARTGAME_DESIGN_COMPLEXITY": "43343"}})
    real = bx.READ

    def read(method, params=None):
        if method == "user.get":
            return {"result": [{"ID": "3009", "NAME": "Глеб", "LAST_NAME": "Фокин"}]}
        return real(method, params)
    monkeypatch.setattr(bx, "READ", read)
    bx._cache.clear()
    with db.pool.connection() as c:
        c.execute("""INSERT INTO design_tasks (deal_id, deal_title, title, stage, designer_id, created_by, approved_at)
                     VALUES (1765, 'ЖК Шым', 'Карта', 'done', %s, %s, now())""", (ids[7100], ids[7100]))
    from artgame.design import sync_work_units
    sync_work_units(fresh=True)
    with db.pool.connection() as c:
        assert c.execute("SELECT bitrix_user_id FROM people WHERE id=%s", (gleb,)).fetchone()["bitrix_user_id"] == 3009
        u = {r["deal_id"]: r["person_id"] for r in c.execute("SELECT deal_id, person_id FROM design_units WHERE deal_id IN (1703, 1765)").fetchall()}
    assert u == {1703: gleb, 1765: ids[7100]}
