"""HEAD 14.12: в «Проверке» → «В Продакшн» только готовое (без «до»), кнопка «Оставить в отчётах», открывается проектом."""
import uuid

from artgame import db
from conftest import hdr
from test_production import FakeDrive, team  # noqa: F401
from test_prod_one_place_0712 import _shift_file


def _named(by: int, name: str, oid: int = 731, stage: str | None = None) -> int:
    from psycopg.types.json import Jsonb
    fid = f"drvR{uuid.uuid4().hex[:8]}"
    FakeDrive.store[fid] = {"parents": [f"deal-{oid}/МЕДИА/Отчёты"], "size": "5", "mimeType": "image/jpeg", "data": b"12345"}
    with db.pool.connection() as c:
        return c.execute("""INSERT INTO files (client_uid, object_id, kind, name, mime, size, drive_id, status, uploaded_by, ai_tags)
                            VALUES (%s, %s, 'photo', %s, 'image/jpeg', 5, %s, 'ready', %s, %s) RETURNING id""",
                         (str(uuid.uuid4()), oid, name, fid, by, Jsonb({"stage": stage}) if stage else None)).fetchone()["id"]


def test_only_ready_keep_and_by_project(client, team):  # noqa: F811
    with db.pool.connection() as c:
        c.execute("INSERT INTO objects (id, title, city) VALUES (733, 'Школа', 'Шымкент') ON CONFLICT (id) DO NOTHING")
        c.execute("UPDATE objects SET gip_person_id=%s WHERE id=731", (team[5000],))
    ok1, ok2 = _shift_file(team[2000]), _named(team[2000], "стена готово.jpg", 733)
    bef_name = _named(team[2000], "до работ.jpg")                   # «до» в имени, автометки нет
    bef_ai = _named(team[2000], "IMG_1.jpg", stage="до")
    proc = _named(team[2000], "IMG_2.jpg", stage="процесс")
    with db.pool.connection() as c:
        c.execute("UPDATE files SET review='pending', review_note='Предложил Claude' WHERE id = ANY(%s)", ([ok1, ok2, bef_name, bef_ai, proc],))
    # «до» и процесс в ленту не идут
    feed = {x["id"] for x in client.get("/api/media?scope=review", headers=hdr(1000)).json()["items"]}
    assert {ok1, ok2} <= feed and not feed & {bef_name, bef_ai, proc}
    # проекты: список с числами, внутри — файлы одного проекта
    assert client.get("/api/media/review/objects", headers=hdr(5000)).status_code == 403
    objs = {o["id"]: o for o in client.get("/api/media/review/objects", headers=hdr(1000)).json()["objects"]}
    assert objs[731]["n"] >= 1 and objs[733]["n"] == 1 and objs[733]["title"] == "Школа" and objs[733]["cover"]
    one = client.get("/api/media?scope=review&object_id=733", headers=hdr(1000)).json()["items"]
    assert [x["id"] for x in one] == [ok2]
    # куратор не может предложить «до»
    fresh = _named(team[2000], "до.jpg")
    assert client.post(f"/api/files/{fresh}/to-prod", headers=hdr(5000)).status_code == 409
    pr = {x["id"]: x for x in client.get("/api/objects/731/report-pick", headers=hdr(5000)).json()["items"]}
    assert pr[fresh]["not_ready"] and not pr[ok1]["not_ready"]
    # «Оставить в отчётах»: уходит из ленты, остаётся файлом, Claude не предложит снова
    assert client.post("/api/media/review/keep", json={"ids": [ok2]}, headers=hdr(5000)).status_code == 403
    assert client.post("/api/media/review/keep", json={"ids": [ok2]}, headers=hdr(1000)).json()["kept"] == 1
    with db.pool.connection() as c:
        f = c.execute("SELECT review, review_note, status FROM files WHERE id=%s", (ok2,)).fetchone()
    assert f == {"review": "rejected", "review_note": "Оставить в отчётах", "status": "ready"}
    assert 733 not in {o["id"] for o in client.get("/api/media/review/objects", headers=hdr(1000)).json()["objects"]}
    assert client.post("/api/media/review/keep", json={"ids": [ok2]}, headers=hdr(1000)).json()["kept"] == 0


def test_mediatag_never_drops_people_choice(client, team, monkeypatch):  # noqa: F811
    """HEAD 29.12 (Владимир Грузков, 1825): автометка сняла 23 готовых файла. Загруженное человеком и выбор куратора ИИ не снимает —
    HEAD видит их с сомнением на плитке; подбор самого Claude по-прежнему уходит в отчёты."""
    from test_mediatag import _jpeg
    from artgame import mediatag, prodladder
    up, cur, ai = (_named(team[2000], f"IMG_{n}.jpg") for n in (10, 11, 12))
    with db.pool.connection() as c:
        c.execute("UPDATE objects SET prod_due_at=now() - interval '1 hour' WHERE id=731")
        c.execute("UPDATE files SET kind='media', media_type='photo', review='pending' WHERE id=%s", (up,))
        c.execute("UPDATE files SET review='pending', review_note='Выбрал(а) куратор Тест' WHERE id=%s", (cur,))
        c.execute("UPDATE files SET review='pending', review_note='Предложил Claude' WHERE id=%s", (ai,))
        c.execute("UPDATE files SET ai_tagged_at=now() WHERE kind IN ('media','photo') AND id <> ALL(%s)", ([up, cur, ai],))
        prodladder.arrived(c, 731)
        assert c.execute("SELECT prod_got_at FROM objects WHERE id=731").fetchone()["prod_got_at"]
    monkeypatch.setattr(mediatag, "THUMB", lambda f: _jpeg())
    monkeypatch.setattr(mediatag, "ASK", lambda img, hint, rubs: {"stage": "процесс", "ok": True, "project": True, "nice": 4})
    assert mediatag.run(50)["done"] == 3
    with db.pool.connection() as c:
        r = {x["id"]: x["review"] for x in c.execute("SELECT id, review FROM files WHERE id = ANY(%s)", ([up, cur, ai],))}
        assert c.execute("SELECT prod_got_at FROM objects WHERE id=731").fetchone()["prod_got_at"]   # продакшн не «слетел»
    assert r == {up: "pending", cur: "pending", ai: "rejected"}
    feed = {x["id"] for x in client.get("/api/media?scope=review", headers=hdr(1000)).json()["items"]}
    assert {up, cur} <= feed and ai not in feed
    items = {x["id"]: x for o in client.get("/api/media/best/plan", headers=hdr(1000)).json()["objects"] for x in o["items"]}
    assert all(not items[i]["pick"] and "процесс" in items[i]["doubt"] for i in (up, cur))   # сама галочка не стоит, HEAD решает глазами


def test_curator_overrides_ai_stage(client, team):  # noqa: F811
    """Куратор ГИП может выбрать кадр отчёта, который ИИ счёл «процессом»; точное «до» — по-прежнему нельзя."""
    with db.pool.connection() as c:
        c.execute("UPDATE objects SET gip_person_id=%s WHERE id=731", (team[5000],))
    proc, bef = _named(team[2000], "IMG_20.jpg", stage="процесс"), _named(team[2000], "стена до.jpg", stage="до")
    pr = {x["id"]: x["not_ready"] for x in client.get("/api/objects/731/report-pick", headers=hdr(5000)).json()["items"]}
    assert not pr[proc] and pr[bef]
    assert client.post(f"/api/files/{proc}/to-prod", headers=hdr(5000)).json()["review"] == "pending"
    assert client.post(f"/api/files/{bef}/to-prod", headers=hdr(5000)).status_code == 409


def test_migration_219_restores_1825(client, team):  # noqa: F811
    from pathlib import Path
    sql = (Path(__file__).parent.parent / "migrations/219_prod_1825_back.sql").read_text()
    with db.pool.connection() as c:
        c.execute("INSERT INTO objects (id, title, prod_due_at) VALUES (1825, 'Узор', now()) ON CONFLICT (id) DO NOTHING")
        for i, by in ((14894, None), (14895, team[5000])):
            c.execute("""INSERT INTO files (id, client_uid, object_id, kind, name, mime, size, drive_id, status, uploaded_by, media_type, review, review_note, reviewed_by, reviewed_at)
                         VALUES (%s, %s, 1825, 'media', 'a.jpg', 'image/jpeg', 5, %s, 'ready', %s, 'photo', 'rejected', 'Оставить в отчётах', %s, now())""",
                      (i, str(uuid.uuid4()), f"d{i}", team[2000], by))
        c.execute("INSERT INTO prod_bonus (object_id, person_id, caps, hours, status) VALUES (1825, %s, 50, 0.2, 'cancelled')", (team[2000],))
        c.execute("INSERT INTO audit_log (action, entity, entity_id, data) VALUES ('prod_arrived', 'objects', '1825', '{\"hours\": 0.2}')")
        c.execute(sql)
        c.execute(sql)   # второй раз — пусто
        r = {x["id"]: x["review"] for x in c.execute("SELECT id, review FROM files WHERE object_id=1825")}
        o = c.execute("SELECT prod_got_at, prod_due_at FROM objects WHERE id=1825").fetchone()
        b = c.execute("SELECT status FROM prod_bonus WHERE object_id=1825").fetchone()
    assert r == {14894: "pending", 14895: "rejected"}   # решение человека не тронули
    assert o["prod_got_at"] and o["prod_due_at"] < o["prod_got_at"] and b["status"] == "recorded"


def test_migration_221_restores_1775(client, team):  # noqa: F811
    from pathlib import Path
    sql = (Path(__file__).parent.parent / "migrations/221_prod_1775_back.sql").read_text()
    with db.pool.connection() as c:
        c.execute("INSERT INTO objects (id, title, prod_due_at, prod_frozen_at) VALUES (1775, 'KFC', now(), now()) ON CONFLICT (id) DO NOTHING")
        c.execute("""INSERT INTO files (id, client_uid, object_id, kind, name, mime, size, drive_id, status, uploaded_by, media_type, review, review_note, reviewed_at)
                     VALUES (14774, %s, 1775, 'media', 'a.mov', 'video/quicktime', 5, 'd14774', 'ready', %s, 'video', 'rejected', 'Оставить в отчётах', now())""",
                  (str(uuid.uuid4()), team[2000]))
        c.execute("INSERT INTO audit_log (action, entity, entity_id, data) VALUES ('prod_arrived', 'objects', '1775', '{\"hours\": 72.1}')")
        c.execute(sql)
        c.execute(sql)
        o = c.execute("SELECT prod_got_at, prod_due_at, prod_frozen_at FROM objects WHERE id=1775").fetchone()
        assert c.execute("SELECT review FROM files WHERE id=14774").fetchone()["review"] == "pending"
        assert c.execute("SELECT count(*) AS n FROM audit_log WHERE action='prod_restore' AND entity_id='1775'").fetchone()["n"] == 1
    assert o["prod_got_at"] > o["prod_due_at"] and o["prod_frozen_at"] is None
