"""Конвейер «объект → контент» (HEAD 03.12): сдали проект — набор публикаций, без разрешения клиента в план нельзя."""
from conftest import hdr

from artgame import db


def test_conveyor(client):
    client.post("/api/register", json={"full_name": "Раман Холопов"}, headers=hdr(1000))
    i = client.post("/api/register", json={"full_name": "Айгерим SMM"}, headers=hdr(2000)).json()["id"]
    client.post(f"/api/people/{i}", json={"role_code": "marketer", "zones": ["marketing"], "mkt_job": "smm"}, headers=hdr(1000))
    with db.pool.connection() as c:
        c.execute("""INSERT INTO objects (id, title, city, done_on, publish_ok) VALUES
                     (771, 'Кофейня Арт', 'Алматы', current_date - 2, NULL), (772, 'Школа', 'Астана', current_date - 1, false),
                     (773, 'Старый', 'Астана', current_date - 90, true)""")
        c.execute("""INSERT INTO files (id, client_uid, object_id, kind, name, mime, size, drive_id, uploaded_by, status, media_type, ai_tags)
                     SELECT 970 + g, gen_random_uuid(), 771, 'media', 'f.jpg', 'image/jpeg', 1, 'dc' || g, id, 'ready', 'photo',
                            jsonb_build_object('stage', CASE WHEN g < 2 THEN 'до' ELSE 'после' END)
                     FROM people, generate_series(0, 4) g WHERE people.id=%s""", (i,))
    d = client.get("/api/mkt/conveyor", headers=hdr(2000)).json()
    assert [o["id"] for o in d["items"]] == [771] and d["can"]       # запрет клиента и старые объекты — не показываем
    o = d["items"][0]
    assert o["material"]["before"] == 2 and o["material"]["after"] == 3 and o["todo"] == 6 and o["publish_ok"] is None
    # HEAD 03.12: показ разрешён по умолчанию; нельзя — только где HEAD отметил «нет»
    r = client.post("/api/mkt/conveyor/772/plan", json={"key": "reels_ba"}, headers=hdr(2000))
    assert r.status_code == 409 and "против" in r.json()["detail"]
    pid = client.post("/api/mkt/conveyor/771/plan", json={"key": "reels_ba"}, headers=hdr(2000)).json()["id"]
    assert client.post("/api/mkt/conveyor/771/plan", json={"key": "reels_ba"}, headers=hdr(2000)).json()["id"] == pid   # не дублируем
    with db.pool.connection() as c:
        post = c.execute("SELECT * FROM mkt_posts WHERE id=%s", (pid,)).fetchone()
    assert post["kind"] == "reels" and post["object_id"] == 771 and post["status"] == "draft" and "Кофейня Арт" in post["title"]
    for k in ("stories", "photos", "carousel", "reels_tl"):
        client.post("/api/mkt/conveyor/771/plan", json={"key": k}, headers=hdr(2000))
    client.post("/api/mkt/conveyor/771/skip", json={"key": "review"}, headers=hdr(2000))
    assert client.get("/api/mkt/conveyor", headers=hdr(2000)).json()["items"] == []        # всё в плане или «не будем»


def test_pillars_grid(client):
    """Сетка столпов (Книга бренда) в контент-плане: столп — свой или по рубрике; реклама не считается."""
    from conftest import hdr
    client.post("/api/register", json={"full_name": "Раман Холопов"}, headers=hdr(1000))
    i = client.post("/api/register", json={"full_name": "Айгерим SMM"}, headers=hdr(2000)).json()["id"]
    client.post(f"/api/people/{i}", json={"role_code": "marketer", "zones": ["marketing"], "mkt_job": "smm"}, headers=hdr(1000))
    rub = {r["title"]: r["id"] for r in client.get("/api/mkt/rubrics", headers=hdr(2000)).json()}
    for t, extra in [("Таймлапс", {"rubric_id": rub["До/после"]}), ("Отзыв", {"pillar": "Продажа"}), ("Ещё", {}), ("Реклама", {"kind": "ad"})]:
        r = client.post("/api/mkt/posts", json={"title": t, "plan_date": "2026-12-10", **extra}, headers=hdr(2000))
        assert r.status_code == 200, r.text
    assert client.post("/api/mkt/posts", json={"title": "x", "pillar": "Мемы"}, headers=hdr(2000)).status_code == 400
    g = client.get("/api/mkt/posts?ym=2026-12", headers=hdr(2000)).json()["pillars"]
    by = {x["title"]: x for x in g["items"]}
    assert g["total"] == 3 and g["none"] == 1 and by["Работы"]["planned"] == 1 and by["Продажа"]["planned"] == 1
    base = g["base"]                     # объём месяца по договору (рилс + посты) или больше, если план уже больше
    assert base >= 3 and by["Работы"]["share"] == 35 and by["Экспертность"]["short"] == round(base * 0.25)


def test_material_counts_shift_photos(client):
    """HEAD 03.12 (№943 ФОК «0 фото»): фото отчётов смен (kind='photo') — тоже материал; этап по имени, пока нет автометки."""
    from conftest import hdr
    from artgame import db
    from artgame.mktconv import _material
    pid = client.post("/api/register", json={"full_name": "Раман Холопов"}, headers=hdr(1000)).json()["id"]
    with db.pool.connection() as c:
        c.execute("INSERT INTO objects (id, title, city, done_on) VALUES (943, 'ФОК', 'Атырау', current_date - 30)")
        for i, n in enumerate(["943 Иван 2026-11-01 после (задним числом).jpg", "943 Иван 2026-10-20 до.jpg", "photo_2511.jpg", "доска.jpg"]):
            c.execute("""INSERT INTO files (client_uid, object_id, kind, name, mime, size, drive_id, uploaded_by, status)
                         VALUES (gen_random_uuid(), 943, 'photo', %s, 'image/jpeg', 1, %s, %s, 'ready')""", (n, f"sp{i}", pid))
        m = _material(c, 943)
    assert m["photos"] == 4 and m["after"] == 1 and m["before"] == 1


def test_story_pack(client):
    """Сторис-пакет из объекта (HEAD 04.12): до → процесс → после ×2 → призыв; скрин и брак не берём."""
    import json
    from conftest import hdr
    from artgame import db
    client.post("/api/register", json={"full_name": "Раман Холопов"}, headers=hdr(1000))
    with db.pool.connection() as c:
        pid = c.execute("SELECT id FROM people LIMIT 1").fetchone()["id"]
        c.execute("INSERT INTO objects (id, title, city, done_on) VALUES (951, 'Кафе Нур', 'Астана', current_date - 2)")
        for i, (mime, tags) in enumerate([("image/jpeg", {"stage": "до", "nice": 3}), ("image/jpeg", {"stage": "процесс", "nice": 4}),
                                          ("image/jpeg", {"stage": "после", "nice": 5}), ("image/jpeg", {"stage": "после", "nice": 4}),
                                          ("image/jpeg", {"stage": "после", "nice": 3}), ("image/jpeg", {"stage": "после", "nice": 5, "ok": False}),
                                          ("image/png", None)]):
            c.execute("""INSERT INTO files (id, client_uid, object_id, kind, name, mime, size, drive_id, uploaded_by, status, ai_tags)
                         VALUES (%s, gen_random_uuid(), 951, 'photo', 'f', %s, 1, %s, %s, 'ready', %s)""",
                      (9510 + i, mime, f"sp{i}", pid, json.dumps(tags) if tags else None))
    r = client.post("/api/mkt/conveyor/951/plan", json={"key": "stories"}, headers=hdr(1000)).json()
    assert r["n"] == 5
    with db.pool.connection() as c:
        rows = c.execute("SELECT kind, src_ids, caption FROM mkt_posts WHERE object_id=951 ORDER BY id").fetchall()
    assert [x["src_ids"][0] for x in rows] == [9510, 9511, 9512, 9513, 9514]
    assert rows[0]["caption"].startswith("Было. Астана") and "директ" in rows[-1]["caption"] and all(x["kind"] == "stories" for x in rows)
