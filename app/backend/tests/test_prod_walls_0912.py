"""HEAD 09.12: норма продакшна по размеру проекта — «у каждой стены 2–3 фото и 1 видео» (prod.wall.photos=2, prod.wall.videos=1).
Стен приложение считает само (номера стен в отчётах смен, утверждённые эскизы); куратор ГИП / МОП / HEAD поправляют."""
import uuid

from psycopg.types.json import Jsonb

from artgame import db, prodladder
from artgame.closing import prod_state
from conftest import hdr
from test_production import FakeDrive, team  # noqa: F401
from test_prod_one_place_0712 import _shift_file


def _norm_keys():
    with db.pool.connection() as c:
        v = c.execute("SELECT values FROM constants_versions ORDER BY id DESC LIMIT 1").fetchone()["values"]
        v.update({k: {"value": n, "status": "Утверждено", "who": "head"} for k, n in (("prod.wall.photos", "2"), ("prod.wall.videos", "1"))})
        c.execute("INSERT INTO constants_versions (checksum, values) VALUES ('w', %s)", (Jsonb(v),))


def _wall(by: int, wall: int):
    with db.pool.connection() as c:
        sid = c.execute("""INSERT INTO shifts (client_uid, person_id, object_id, zone_code, started_at, status)
                           VALUES (%s, %s, 731, 'mural', now(), 'submitted') RETURNING id""", (str(uuid.uuid4()), by)).fetchone()["id"]
        c.execute("INSERT INTO shift_videos (shift_id, wall, tag, reason) VALUES (%s, %s, 'after', 'тест')", (sid, wall))


def test_no_keys_any_file_counts(client, team):  # noqa: F811
    a = _shift_file(team[2000])
    assert client.post(f"/api/files/{a}/to-prod", headers=hdr(1000)).json()["review"] == "approved"
    with db.pool.connection() as c:
        assert prodladder.norm(c, 731) is None and prodladder.has(c, 731) and prod_state(c, 731)["has"]


def test_norm_by_walls(client, team):  # noqa: F811
    _norm_keys()
    _wall(team[2000], 3)   # в отчёте смены — стена 3
    with db.pool.connection() as c:
        c.execute("UPDATE objects SET prod_due_at=now() - interval '1 hour' WHERE id=731")
    files = [_shift_file(team[2000]) for _ in range(6)] + [_shift_file(team[2000], "video/mp4") for _ in range(3)]
    for f in files[:5] + files[6:]:
        client.post(f"/api/files/{f}/to-prod", headers=hdr(1000))
    with db.pool.connection() as c:
        n = prodladder.norm(c, 731)
        assert n["walls"] == 3 and n["need_photo"] == 6 and n["need_video"] == 3 and n["photo"] == 5 and n["video"] == 3
        assert not n["ok"] and prodladder.short(n) == "1 фото" and not prod_state(c, 731)["has"]
        assert c.execute("SELECT prod_got_at FROM objects WHERE id=731").fetchone()["prod_got_at"] is None   # лестница идёт
    p = client.get("/api/objects/731/promo", headers=hdr(1000)).json()
    assert p["norm"]["left_photo"] == 1 and p["can_walls"]
    # художник стены не правит; HEAD поправил на 2 — норма набрана, продакшн «пришёл»
    assert client.post("/api/objects/731/walls", json={"n": 2}, headers=hdr(5000)).status_code == 403
    r = client.post("/api/objects/731/walls", json={"n": 2}, headers=hdr(1000)).json()
    assert r["norm"]["walls"] == 2 and r["norm"]["walls_auto"] == 3 and r["norm"]["ok"]
    with db.pool.connection() as c:
        assert c.execute("SELECT prod_got_at FROM objects WHERE id=731").fetchone()["prod_got_at"] is not None
    # «Считать само» — снова 3 стены
    assert client.post("/api/objects/731/walls", json={"n": None}, headers=hdr(1000)).json()["norm"]["walls"] == 3


def test_sketches_count_as_walls(client, team):  # noqa: F811
    _norm_keys()
    with db.pool.connection() as c:
        for i in range(4):
            c.execute("""INSERT INTO files (client_uid, object_id, kind, name, mime, size, drive_id, status, uploaded_by, approved_at)
                         VALUES (%s, 731, 'design', %s, 'image/jpeg', 5, %s, 'ready', %s, now())""",
                      (str(uuid.uuid4()), f"эскиз {i}.jpg", f"d{i}", team[3000]))
        w = prodladder.walls(c, 731)
        assert w["n"] == 4 and w["from"] == "по утверждённым эскизам"
