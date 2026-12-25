"""КПД дизайна (HEAD 05.12): отчёт в конце рабочего дня обязателен (строки + скрин), лента дня, сводка HEAD, Малика без сверхурочных."""
from datetime import datetime, timedelta

from artgame import db, designday
from conftest import hdr
from test_design_overtime import _consts, open_day
from test_production import VALS, Copying, team  # noqa: F401
from test_xtasks import PNG

SHOT = [{"name": "s.png", "data": PNG}]


def _day(client, tg, day, start, end, report, files=SHOT):
    uid = open_day(tg, f"{day}T{start}:00+05:00")
    return uid, lambda rep=report, fl=files: client.post("/api/shifts/finish", json={
        "client_uid": uid, "ended_at": f"{day}T{end}:00+05:00", "work_done": "день", "report": rep, "report_files": fl}, headers=hdr(tg))


def test_report_required_and_kpd(client, team):  # noqa: F811
    gleb = client.post("/api/register", json={"full_name": "Глеб Д"}, headers=hdr(7400)).json()["id"]
    client.post(f"/api/people/{gleb}", json={"role_code": "lead_designer", "zones": ["design"]}, headers=hdr(1000))
    mal = client.post("/api/register", json={"full_name": "Малика"}, headers=hdr(7401)).json()["id"]
    client.post(f"/api/people/{mal}", json={"role_code": "designer_asst", "zones": ["design"]}, headers=hdr(1000))
    assert client.get("/api/work/dict", headers=hdr(7401)).json()["workshop_zone"] == "design"   # Малика тоже отмечает день

    ok = [{"kind": "deal", "ref": 1765, "title": "№1765 Школа", "hours": 6, "note": "Эскиз, две правки"},
          {"kind": "head", "hours": 3, "note": "Вывеска для HEAD"}, {"kind": "other", "hours": 2, "note": "Обед и почта"}]
    _, fin = _day(client, 7400, "2026-11-03", "10:00", "21:00", ok)
    assert fin(rep=[]).status_code == 422                                      # без отчёта нельзя
    bad = fin(rep=ok[:2])
    assert bad.status_code == 422 and "Расписано 9" in bad.json()["detail"]   # не все часы
    assert fin(rep=[{**ok[0], "ref": None, "hours": 11}]).status_code == 422  # сделка без номера
    assert fin(fl=[]).status_code == 422 and "скрин" in fin(fl=[]).json()["detail"]
    r = fin()
    assert r.status_code == 200, r.text
    # Малика: 10:00–19:00, все часы на сделку; задача утверждена в срок
    _, fin2 = _day(client, 7401, "2026-11-04", "10:00", "19:00", [{"kind": "deal", "ref": 1800, "hours": 9, "note": "Эскиз столовой"}])
    assert fin2().status_code == 200
    with db.pool.connection() as c:
        c.execute("""INSERT INTO design_tasks (deal_id, deal_title, title, stage, designer_id, created_by, deadline, approved_at, rounds)
                     VALUES (1800, 'Школа 2', 'столовая', 'done', %s, %s, '2026-11-10', '2026-11-05 12:00+05', 1)""", (mal, mal))
    # проверка видит строки и скрины
    rv = client.get("/api/review", headers=hdr(1000)).json()["shifts"]
    g = next(x for x in rv if x["person_id"] == gleb)
    assert len(g["report"]) == 3 and len(g["report_files"]) == 1

    _consts(**{"pay.design.lead.day_hours": 9})
    assert client.get("/api/designday/kpd", params={"ym": "2026-11"}, headers=hdr(5000)).status_code == 403
    me = client.get("/api/designday/kpd", params={"ym": "2026-11"}, headers=hdr(7401)).json()["people"]
    assert [x["name"] for x in me] == ["Малика"]                                # дизайнер видит только себя
    m = client.get("/api/designday/kpd", params={"ym": "2026-11"}, headers=hdr(1000)).json()
    x = {p["name"]: p for p in m["people"]}
    gl, ma = x["Глеб Д"], x["Малика"]
    assert gl["hours"] == 11 and gl["over_h"] == 2 and gl["over_days"] == 1
    assert gl["by_kind"] == {"deal": 6, "xtask": 0, "head": 3, "other": 2} and gl["head_share"] == 27
    assert gl["day_list"][0]["flag"] in ("yellow", "red")                       # пусто в приложении весь день
    assert ma["over_h"] == 0 and not ma["overtime_on"] and ma["day_list"][0]["flag"] is None   # у Малики сверхурочных нет
    assert ma["done"] == 1 and ma["per_task"] == 9 and ma["on_time"] == 100 and ma["rounds"] == 1
    assert "Малика" in designday.summary_text(m) and "9 ч на задачу" in designday.summary_text(m)


def test_feed_groups_by_deal(client, team):  # noqa: F811
    pid = client.post("/api/register", json={"full_name": "Глеб Л"}, headers=hdr(7402)).json()["id"]
    client.post(f"/api/people/{pid}", json={"role_code": "lead_designer", "zones": ["design"]}, headers=hdr(1000))
    now = datetime.now(designday.TZ)
    open_day(7402, (now - timedelta(hours=5)).isoformat())
    with db.pool.connection() as c:
        for h, act, data in ((4.5, "design_ai_sketch", {"deal": 1765}), (4, "file_add", {"kind": "design", "object": 1765}),
                             (0.5, "proj_msg_add", {"object": 1801})):
            c.execute("INSERT INTO audit_log (at, person_id, action, entity, entity_id, data) VALUES (%s,%s,%s,'x','1',%s::jsonb)",
                      (now - timedelta(hours=h), pid, act, __import__("json").dumps(data)))
    f = client.get("/api/designday/feed", headers=hdr(7402)).json()
    refs = [b["ref"] for b in f["blocks"]]
    assert refs == [1765, 1801] and f["blocks"][0]["n"] == 2 and "ИИ-эскиз" in f["blocks"][0]["what"]
    assert len(f["gaps"]) == 1 and f["gaps"][0]["hours"] == 3.5                # 4 ч → 0,5 ч: пусто 3,5 ч


def test_monthly_notice_once(client, team, monkeypatch):  # noqa: F811
    with db.pool.connection() as c:
        c.execute("UPDATE people SET tg_id=1000 WHERE role_code='head'")
    pid = client.post("/api/register", json={"full_name": "Глеб М"}, headers=hdr(7403)).json()["id"]
    client.post(f"/api/people/{pid}", json={"role_code": "lead_designer", "zones": ["design"]}, headers=hdr(1000))
    _, fin = _day(client, 7403, "2026-11-10", "10:00", "19:00", [{"kind": "other", "hours": 9, "note": "Разбор"}])
    assert fin().status_code == 200
    sent = []
    go = lambda t, g: [[{"text": t, "go": g}]]  # noqa: E731
    at = datetime(2026, 12, 1, 12, tzinfo=designday.TZ)
    assert designday.remind(lambda *a: sent.append(a), go, at) == 1
    assert designday.remind(lambda *a: sent.append(a), go, at) == 0             # второй раз — нет
    assert "КПД дизайна за ноябрь" in sent[0][1] and sent[0][2][0][0]["go"] == "people:kpd"
    assert designday.remind(lambda *a: sent.append(a), go, datetime(2026, 12, 2, 12, tzinfo=designday.TZ)) == 0


def test_kpd_without_days(client, team):  # noqa: F811
    """HEAD 22.12: смен у дизайнеров нет — в сводке остаются эскизы, сроки и правки."""
    pid = client.post("/api/register", json={"full_name": "Малика Н"}, headers=hdr(7404)).json()["id"]
    client.post(f"/api/people/{pid}", json={"role_code": "designer_asst", "zones": ["design"]}, headers=hdr(1000))
    with db.pool.connection() as c:
        c.execute("""INSERT INTO design_tasks (deal_id, deal_title, title, stage, designer_id, created_by, deadline, approved_at, rounds)
                     VALUES (1801, 'Кофейня', 'фасад', 'done', %s, %s, '2027-01-10', '2027-01-05 12:00+05', 1)""", (pid, pid))
        m = designday.month(c, "2027-01")
    t = designday.summary_text(m)
    assert "утверждено 1" in t and "не отмечено" not in t and "Флаги" not in t and " ч " not in t, t
