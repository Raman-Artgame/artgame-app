"""Одно досье на человека (HEAD 28.11): строка Базы + анкета + аккаунт склеиваются по телефону."""
import uuid

from artgame import db, talent
from conftest import hdr

ROWS = [
    {"kind": "person", "sheet": "Художники", "name": "Кадырхан", "phone": "87011112233", "city": "Астана", "status": "В команде",
     "comment": "Отлично рисует, всегда готов выйти"},
    {"kind": "person", "sheet": "Помощник принтера", "name": "Кадырхан К.", "phone": "87011112233", "city": "Астана", "status": "Резерв", "comment": ""},
    {"kind": "person", "sheet": "Художники", "name": "Чужой", "phone": "87019998877", "city": "Алматы", "status": "Новый", "comment": ""},
]


def test_dossier(client, monkeypatch):
    monkeypatch.setattr(talent, "ROWS", lambda: [dict(r) for r in ROWS])
    client.post("/api/register", json={"full_name": "HEAD"}, headers=hdr(1000))
    client.post("/api/register", json={"full_name": "Кадырхан Тестов", "phone": "+7 701 111 22 33"}, headers=hdr(2001))
    client.post("/api/register", json={"full_name": "Гип Куратор"}, headers=hdr(2003))
    with db.pool.connection() as c:
        pid = c.execute("UPDATE people SET status='active', role_code='support' WHERE tg_id=2001 RETURNING id").fetchone()["id"]
        gip = c.execute("UPDATE people SET status='active', role_code='lead_artist' WHERE tg_id=2003 RETURNING id").fetchone()["id"]
        c.execute("INSERT INTO objects (id, title, city, bitrix_stage, gip_person_id) VALUES (902, 'Школа Досье', 'Астана', 'UC_AV00QK', %s)", (gip,))
        cid = c.execute("""INSERT INTO candidates (token, dir, full_name, phone, city, stage, trial_on, trial_stars, trial_verdict,
                           trial_review, trial_reviewed_at, hired_at, person_id)
                           VALUES ('tok-dos', 'art', 'Кадырхан', '87011112233', 'Астана', 'hired', '2026-11-10', 4, 'take',
                           '{"comment": "аккуратный"}', now(), now(), %s) RETURNING id""", (pid,)).fetchone()["id"]
        for st, stars in (("approved", 5), ("approved", 4), ("rejected", None)):
            c.execute("""INSERT INTO shifts (client_uid, person_id, object_id, zone_code, started_at, ended_at, status, cur_stars, cur_by, cur_at, cur_note)
                         VALUES (%s, %s, 902, 'mural', now() - interval '3 days', now() - interval '3 days' + interval '8 hours', %s, %s, %s, now(), 'молодец')""",
                      (uuid.uuid4(), pid, st, stars, gip))
    client.post("/api/hr/base/sync", headers=hdr(1000))
    with db.pool.connection() as c:
        tids = [r["id"] for r in c.execute("SELECT id FROM talent WHERE phone='87011112233' ORDER BY id").fetchall()]
        other = c.execute("SELECT id FROM talent WHERE phone='87019998877'").fetchone()["id"]
        c.execute("INSERT INTO talent_ratings (talent_id, stars, comment, object_id, by_id) VALUES (%s, 3, 'опоздал', 902, %s)", (tids[0], gip))
        from psycopg.types.json import Jsonb
        for t in (9, 7):   # шкала 1–10   # колесо баланса (HEAD 01.12): две оценки — средние на карте
            c.execute("INSERT INTO wheel_marks (source, cand_id, by_id, marks) VALUES ('trial', %s, %s, %s)", (cid, gip, Jsonb({"time": t, "neat": 10, "speed": 4})))

    assert client.get(f"/api/hr/dossier?talent={tids[0]}", headers=hdr(2003)).status_code == 403   # только HEAD
    d = client.get(f"/api/hr/dossier?talent={tids[1]}", headers=hdr(1000)).json()
    # с любой точки входа — один и тот же человек: обе строки базы, анкета, аккаунт
    assert len(d["base"]) == 2 and len(d["cands"]) == 1 and d["app"]["id"] == pid and d["name"] == "Кадырхан Тестов"
    assert d["now"]["tone"] == "ok" and d["now"]["label"] == "Саппорт"
    assert d["work"]["shifts"] == 2 and d["work"]["rejected"] == 1 and d["work"]["hours"] == 16 and d["work"]["stars"] == 4.5
    assert d["projects"][0]["title"] == "Школа Досье" and d["projects"][0]["shifts"] == 2
    assert d["stars"] == 4.0 and d["stars_n"] == 3   # 5 + 4 смены + 3 после проекта
    w = d["wheel"]
    assert w["n"] == 2 and ["Пунктуальность", 8.0] in w["axes"] and "Чистоплотность" in w["best"] and "Скорость" in w["weak"] and len(w["axes"]) == 12
    kinds = {e["kind"] for e in d["events"]}
    assert {"form", "trial", "hired", "app", "shift", "rate"} <= kinds
    assert any(e.get("note") == "аккуратный" for e in d["events"])
    for q in (f"cand={cid}", f"person={pid}"):
        assert client.get(f"/api/hr/dossier?{q}", headers=hdr(1000)).json()["base"] == d["base"]
    o = client.get(f"/api/hr/dossier?talent={other}", headers=hdr(1000)).json()
    assert len(o["base"]) == 1 and o["app"] is None and o["work"]["shifts"] == 0 and o["now"]["label"] == "Новый"
    assert client.get("/api/hr/dossier?talent=999999", headers=hdr(1000)).status_code == 404
