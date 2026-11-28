"""Надёжность по фактам (HEAD 28.11 «5. Обязательно»): срыв пробной, «да» без выхода, «опоздал» у куратора, смены без срывов."""
import uuid

from artgame import db, reliability, talent
from conftest import hdr

ROWS = [
    {"kind": "person", "sheet": "Художники", "name": "Пропал Пробной", "phone": "87010000001", "city": "Астана", "status": "Пригласить", "comment": "Хорошие работы"},
    {"kind": "person", "sheet": "Художники", "name": "Сказал Да", "phone": "87010000002", "city": "Астана", "status": "Резерв", "comment": "Стабильно выходит"},
    {"kind": "person", "sheet": "Художники", "name": "Работяга", "phone": "87010000003", "city": "Астана", "status": "В команде", "comment": ""},
    {"kind": "person", "sheet": "Художники", "name": "Только Слова", "phone": "87010000004", "city": "Астана", "status": "Резерв", "comment": "Игнорит звонки"},
    {"kind": "person", "sheet": "Художники", "name": "Пусто", "phone": "87010000005", "city": "Астана", "status": "Новый", "comment": ""},
]


def test_reliability_facts(client, monkeypatch):
    monkeypatch.setattr(talent, "ROWS", lambda: [dict(r) for r in ROWS])
    client.post("/api/register", json={"full_name": "HEAD"}, headers=hdr(1000))
    for tg, name, ph in ((3001, "Сказал Да", "87010000002"), (3002, "Работяга", "87010000003"), (3003, "Гип", None)):
        client.post("/api/register", json={"full_name": name, **({"phone": ph} if ph else {})}, headers=hdr(tg))
    with db.pool.connection() as c:
        ids = {r["tg_id"]: r["id"] for r in c.execute("UPDATE people SET status='active', role_code='support' WHERE tg_id IN (3001,3002,3003) RETURNING id, tg_id").fetchall()}
        c.execute("INSERT INTO objects (id, title, city, bitrix_stage, gip_person_id) VALUES (903, 'Объект Факты', 'Астана', 'UC_AV00QK', %s)", (ids[3003],))
        c.execute("""INSERT INTO candidates (token, dir, full_name, phone, stage, trial_on, trial_verdict, trial_review, trial_reviewed_at)
                     VALUES ('tok-r1', 'art', 'Пропал Пробной', '87010000001', 'rejected', current_date - 5, 'no', '{"noshow": true}', now())""")
        rq = c.execute("""INSERT INTO staff_requests (object_id, need, roles, date_from, date_to) VALUES (903, 2, '{support}', current_date - 6, current_date - 4)
                          RETURNING id""").fetchone()["id"]
        c.execute("INSERT INTO staff_offers (request_id, person_id, status, answered_at) VALUES (%s, %s, 'yes', now()), (%s, %s, 'yes', now())",
                  (rq, ids[3001], rq, ids[3002]))
        for i in range(6):   # Работяга вышел и работал; один раз «опоздал» — смешанно не будет, у него больше плюсов, но минус есть
            c.execute("""INSERT INTO shifts (client_uid, person_id, object_id, zone_code, started_at, ended_at, status, cur_stars, cur_note, cur_by, cur_at)
                         VALUES (%s, %s, 903, 'mural', now() - make_interval(days => %s), now() - make_interval(days => %s) + interval '8 hours', 'approved', 5, NULL, %s, now())""",
                      (uuid.uuid4(), ids[3002], 5 - i % 2, 5 - i % 2, ids[3003]))
    assert client.post("/api/hr/base/sync", headers=hdr(1000)).status_code == 200
    by = {x["name"]: x for x in client.get("/api/hr/base", headers=hdr(1000)).json()["items"]}
    assert by["Пропал Пробной"]["reliable"] == "risk" and "не пришёл на пробную" in by["Пропал Пробной"]["reliable_why"]
    # «Стабильно выходит» в комментарии, но сказал «да» и не вышел — факт главнее слов
    assert by["Сказал Да"]["reliable"] == "risk" and "не вышел на № 903" in by["Сказал Да"]["reliable_why"]
    assert by["Только Слова"]["reliable"] == "risk" and by["Только Слова"]["reliable_src"] == "comment"
    assert by["Пусто"]["reliable"] is None
    with db.pool.connection() as c:
        tid = c.execute("SELECT id FROM talent WHERE phone='87010000003'").fetchone()["id"]
        assert c.execute("SELECT reliable, reliable_src, reliable_why FROM talent WHERE id=%s", (tid,)).fetchone() == \
            {"reliable": "ok", "reliable_src": "facts", "reliable_why": "сказал «да» и вышел на № 903; 6 смен вышел; средняя оценка кураторов 5.0"}
        c.execute("UPDATE shifts SET cur_note='Опоздал на час' WHERE id=(SELECT max(id) FROM shifts WHERE person_id=%s)", (ids[3002],))
        reliability.apply(c, [tid])
        assert c.execute("SELECT reliable FROM talent WHERE id=%s", (tid,)).fetchone()["reliable"] is None   # плюсы и минус — решает HEAD
    # HEAD руками — главнее, перенос не трогает; «По фактам» — снова считает
    hid = by["Сказал Да"]["id"]
    assert client.post(f"/api/hr/base/{hid}", json={"reliable": "ok"}, headers=hdr(1000)).json()["reliable_src"] == "head"
    client.post("/api/hr/base/sync", headers=hdr(1000))
    with db.pool.connection() as c:
        assert c.execute("SELECT reliable FROM talent WHERE id=%s", (hid,)).fetchone()["reliable"] == "ok"
    back = client.post(f"/api/hr/base/{hid}", json={"reliable": ""}, headers=hdr(1000)).json()
    assert back["reliable"] == "risk" and back["reliable_src"] == "facts"
    d = client.get(f"/api/hr/dossier?talent={hid}", headers=hdr(1000)).json()["reliable"]
    assert d["value"] == "risk" and not d["by_head"] and any(f["strong"] for f in d["facts"])
