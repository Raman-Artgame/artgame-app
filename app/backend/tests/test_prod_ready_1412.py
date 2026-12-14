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


def test_mediatag_keeps_before_in_reports(client, team, monkeypatch):  # noqa: F811
    """Загрузку, которая ждёт HEAD, автометка признала «до» — она уходит в отчёты сама, HEAD её не видит."""
    from test_mediatag import _jpeg
    from artgame import mediatag
    a, b = _named(team[2000], "IMG_10.jpg"), _named(team[2000], "IMG_11.jpg")
    with db.pool.connection() as c:
        c.execute("UPDATE files SET kind='media', media_type='photo', review='pending' WHERE id = ANY(%s)", ([a, b],))
        c.execute("UPDATE files SET ai_tagged_at=now() WHERE kind IN ('media','photo') AND id <> ALL(%s)", ([a, b],))
    monkeypatch.setattr(mediatag, "THUMB", lambda f: _jpeg())
    monkeypatch.setattr(mediatag, "ASK", lambda img, hint, rubs: {"stage": "до" if "IMG_10" in hint else "после", "ok": True, "project": True, "nice": 4})
    mediatag.run(50)
    with db.pool.connection() as c:
        r = {x["id"]: (x["review"], x["review_note"]) for x in c.execute("SELECT id, review, review_note FROM files WHERE id = ANY(%s)", ([a, b],))}
    assert r[a] == ("rejected", "Оставить в отчётах") and r[b] == ("pending", None)
