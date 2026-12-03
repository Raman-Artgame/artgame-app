"""Автометки «Медиа» на Haiku (HEAD 03.12): этап, тип кадра, годность, рубрики; ручные метки не трогаем."""
import io

from conftest import hdr

from artgame import db, mediatag


def _jpeg() -> bytes:
    from PIL import Image
    buf = io.BytesIO()
    Image.new("RGB", (64, 48), (200, 30, 60)).save(buf, "JPEG")
    return buf.getvalue()


def test_mediatag_run(client, monkeypatch):
    client.post("/api/register", json={"full_name": "Раман Холопов"}, headers=hdr(1000))
    with db.pool.connection() as c:
        c.execute("INSERT INTO objects (id, title, city) VALUES (741, 'Кофейня Арт', 'Алматы') ON CONFLICT DO NOTHING")
        for i, (name, created) in enumerate([("стена.jpg", "now()"), ("ролик.mp4", "now()"), ("старое.mp4", "now() - interval '5 days'")]):
            c.execute(f"""INSERT INTO files (id, client_uid, object_id, kind, name, mime, size, drive_id, uploaded_by, status, media_type, created_at)
                          SELECT {960 + i}, gen_random_uuid(), 741, 'media', %s, %s, 1, %s, id, 'ready', %s, {created} FROM people LIMIT 1""",
                      (name, "image/jpeg" if i == 0 else "video/mp4", f"dt{i}", "photo" if i == 0 else "video"))
        rub = {r["title"]: r["id"] for r in c.execute("SELECT id, title FROM mkt_rubrics")}
        c.execute("INSERT INTO file_tags (file_id, rubric_id) VALUES (960, %s)", (rub["Отзывы"],))   # ручная метка
    seen = {}
    monkeypatch.setattr(mediatag, "THUMB", lambda f: _jpeg() if f["id"] == 960 else None)

    def ask(img, hint, rubs):
        seen["hint"] = hint
        return {"stage": "после", "shot": "общий план", "ok": True, "issue": "", "pillar": "Работы",
                "rubrics": [rub["Готовые работы"], 99999], "desc": "Красная роспись в кофейне"}
    monkeypatch.setattr(mediatag, "ASK", ask)
    r = mediatag.run(50)
    assert r["done"] == 1 and r["skip"] == 2 and "Кофейня Арт, Алматы" in seen["hint"]
    with db.pool.connection() as c:
        f = c.execute("SELECT ai_tags, ai_tagged_at FROM files WHERE id=960").fetchone()
        tags = {(t["rubric_id"], t["auto"]) for t in c.execute("SELECT rubric_id, auto FROM file_tags WHERE file_id=960")}
        fresh = c.execute("SELECT ai_tagged_at FROM files WHERE id=961").fetchone()
        old = c.execute("SELECT ai_tags FROM files WHERE id=962").fetchone()
    assert f["ai_tags"]["stage"] == "после" and f["ai_tags"]["desc"].startswith("Красная")
    assert tags == {(rub["Отзывы"], False), (rub["Готовые работы"], True)}    # ручная осталась, чужой id не записан
    assert fresh["ai_tagged_at"] is None and old["ai_tags"] == {"none": True}   # свежее видео ждёт кадра, старое — больше не ждём
    # поиск по описанию и фильтр по этапу в «Медиа»
    d = client.get("/api/mkt/library", params={"q": "красная"}, headers=hdr(1000)).json()
    assert [x["id"] for x in d["items"]] == [960] and d["items"][0]["ai"]["stage"] == "после"
    assert [x["id"] for x in client.get("/api/mkt/library", params={"stage": "после"}, headers=hdr(1000)).json()["items"]] == [960]
    assert client.get("/api/mkt/library", params={"stage": "до"}, headers=hdr(1000)).json()["items"] == []
