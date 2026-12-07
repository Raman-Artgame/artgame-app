"""TikTok сам (HEAD 04.12): рилс Instagram → TikTok после «Утверждаю»; нарезки из архива «Медиа» → «на утверждение»."""
import json
import os
import shutil
import subprocess

import pytest
from conftest import hdr

from artgame import db, mktclips, notify


def _head(client):
    return client.post("/api/register", json={"full_name": "Раман Холопов"}, headers=hdr(1000)).json()["id"]


def test_mirror_reels(client, monkeypatch):
    hid = _head(client)
    monkeypatch.setattr(mktclips, "AI", lambda kind, system, content, schema, mt=0: {
        "caption": "Кофейня ожила за три дня", "hashtags": ["роспись", "#алматы", "роспись"], "_usd": 0.001, "_model": "claude-haiku-5-5"})
    with db.pool.connection() as c:
        f = c.execute("""INSERT INTO files (client_uid, object_id, kind, name, mime, size, drive_id, uploaded_by, status)
                         VALUES (gen_random_uuid(), 0, 'pub', 'r.mp4', 'video/mp4', 10, 'drvR', %s, 'ready') RETURNING id""", (hid,)).fetchone()["id"]
        pid = c.execute("""INSERT INTO mkt_posts (title, channel, kind, plan_date, caption, status, author_id, file_ids)
                           VALUES ('Кофейня до/после', 'instagram', 'reels', current_date + 2, 'Подпись инсты', 'pending', %s, %s) RETURNING id""",
                        (hid, [f])).fetchone()["id"]
        photo = c.execute("""INSERT INTO mkt_posts (title, channel, kind, plan_date, status, author_id, reviewed_at)
                             VALUES ('Карусель', 'instagram', 'carousel', current_date, 'approved', %s, now()) RETURNING id""", (hid,)).fetchone()["id"]
    assert mktclips.mirror() == []                                   # ещё не утверждён
    r = client.post(f"/api/mkt/posts/{pid}/review", json={"approve": True}, headers=hdr(1000))
    assert r.status_code == 200
    with db.pool.connection() as c:
        t = c.execute("SELECT * FROM mkt_posts WHERE src_post=%s", (pid,)).fetchone()
        assert not c.execute("SELECT 1 FROM mkt_posts WHERE src_post=%s", (photo,)).fetchone()
    assert t["channel"] == "tiktok" and t["status"] == "approved" and t["file_ids"] == [f] and t["agent"] == "tiktok"
    assert t["caption"] == "Кофейня ожила за три дня\n\n#роспись #алматы"
    assert mktclips.mirror() == []                                   # второй раз — без дубля
    with db.pool.connection() as c:
        mktclips._put(c, "tiktok_clips", {"mirror": False})
        assert mktclips.cfg(c)["mirror"] is False and mktclips.cfg(c)["per_week"] == 4


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="нет ffmpeg")
def test_cuts(client, monkeypatch, tmp_path):
    hid = _head(client)
    src = str(tmp_path / "src.mp4")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc=size=640x360:rate=25:duration=40", "-pix_fmt", "yuv420p", src],
                   check=True, timeout=120)
    sent, ups, seen = [], {}, {}
    monkeypatch.setattr(notify, "SEND", lambda tg, text, rows=None: sent.append(text))
    monkeypatch.setattr(mktclips, "DOWNLOAD", lambda f, path: shutil.copy(src, path))

    def up(name, path):
        ups[name] = path
        shutil.copy(path, str(tmp_path / name))
        return "drvCUT" + str(len(ups))
    monkeypatch.setattr(mktclips, "UPLOAD", up)

    def ai(kind, system, content, schema, mt=0):
        seen["frames"] = sum(1 for x in content if x["type"] == "image")
        seen["kind"] = kind
        return {"usable": True, "why": "", "whole": False, "shots": [2, 5, 8, 11, 14, 17, 20, 23, 26, 39.9],
                "hook": "Было: серая стена", "title": "Проход по готовой стене", "caption": "Смотри до конца",
                "hashtags": ["роспись", "муралы"], "sound": "энергичный бит ~120 BPM", "_usd": 0.03, "_model": "claude-sonnet-5-5"}
    monkeypatch.setattr(mktclips, "AI", ai)
    with db.pool.connection() as c:
        c.execute("UPDATE people SET tg_id=1000 WHERE id=%s", (hid,))
        c.execute("INSERT INTO objects (id, title, city, status, publish_ok) VALUES (931, 'Паркинг', 'Алматы', 'active', NULL), "
                  "(932, 'Закрытый', 'Астана', 'active', false) ON CONFLICT (id) DO NOTHING")

        def put(o, n, tags):
            return c.execute("""INSERT INTO files (client_uid, object_id, kind, name, mime, size, drive_id, uploaded_by, status, ai_tags)
                                VALUES (gen_random_uuid(), %s, 'media', %s, 'video/mp4', 1000, %s, %s, 'ready', %s) RETURNING id""",
                             (o, n, "d" + n, hid, json.dumps(tags))).fetchone()["id"]
        good = put(931, "good.mp4", {"nice": 5, "desc": "проход по стене паркинга"})
        put(931, "bad.mp4", {"nice": 1})                       # некрасиво
        put(932, "secret.mp4", {"nice": 5})                    # клиент запретил показ
    out = mktclips.cuts(force=True)
    assert out == {"cuts": 1}                                   # годится один файл из трёх
    assert seen == {"frames": mktclips.FRAMES, "kind": "tiktok_cut"}
    with db.pool.connection() as c:
        p = c.execute("SELECT * FROM mkt_posts WHERE agent='tiktok_cut'").fetchone()
        nf = c.execute("SELECT * FROM files WHERE id=%s", (p["file_ids"][0],)).fetchone()
    assert p["status"] == "pending" and p["channel"] == "tiktok" and p["src_ids"] == [good] and p["object_id"] == 931
    assert p["caption"] == "Смотри до конца\n\n#роспись #муралы" and p["title"] == "Нарезка: Проход по готовой стене"
    assert nf["kind"] == "pub" and nf["drive_id"] == "drvCUT1" and "10 планов, 12 с" in nf["note"] and p["sound"] == "энергичный бит ~120 BPM"
    m = mktclips._probe(str(tmp_path / nf["name"]))
    assert (m["w"], m["h"]) == (1080, 1920) and 11.8 <= m["dur"] <= 12.2      # 2+8×1+2 с: склейки ровно по биту 120 BPM
    assert sent and "ждут «Утверждаю»" in sent[0]
    assert mktclips.cuts() == {"cuts": 0}                       # сегодня уже резали
    # «Утверждаю» HEAD — обычный путь: публикация TikTok утверждена, ляжет в черновики в свой день
    monkeypatch.setattr("artgame.marketing.file_finals", lambda pid: None)
    assert client.post(f"/api/mkt/posts/{p['id']}/review", json={"approve": True}, headers=hdr(1000)).status_code == 200
    s = client.get("/api/mkt/tiktok", headers=hdr(1000)).json()
    x = next(x for x in s["posts"] if x["id"] == p["id"])
    assert x["status"] == "approved" and x["files"][0]["url"] and s["clips"]["last"]["n"] == 1


def test_plan_and_sounds(client, monkeypatch):
    _head(client)
    assert mktclips.plan([0, 3, 100], 20) == [(0.0, 2.0), (3.0, 1.0), (18.0, 2.0)]   # за край ролика не выходим
    calls = []
    monkeypatch.setattr(mktclips, "SEARCH", lambda s, a: calls.append(1) or {
        "items": [{"title": "Трек", "artist": "Кто-то", "mood": "бит 120", "why": "в топе КЗ"}], "_usd": 0.1, "_model": "claude-sonnet-5-5"})
    assert mktclips.sounds()[0]["title"] == "Трек"
    assert mktclips.sounds() and len(calls) == 1                 # неделю не ищем заново
    with db.pool.connection() as c:
        assert mktclips.sound_hint(c) == "Трек — Кто-то"


def test_clips_cfg(client):
    _head(client)
    assert client.post("/api/mkt/tiktok/clips", json={"mirror": True, "cuts": False, "per_week": 3}, headers=hdr(1000)).status_code == 200
    assert client.get("/api/mkt/tiktok", headers=hdr(1000)).json()["clips"]["per_week"] == 3
    assert client.post("/api/mkt/tiktok/clips/run", json={}, headers=hdr(1000)).json()["result"]["cuts"] in (0, "нет ffmpeg на сервере")
    assert client.post("/api/mkt/tiktok/clips", json={"mirror": True, "cuts": True, "per_week": 99}, headers=hdr(1000)).status_code == 422


def test_candidates_marketing_folder(client):
    """HEAD 04.12: «не наблюдаю контента из папки маркетинг» — в нарезки идут и 02 КОНТЕНТ / 03 ВЫШЛО, но не бренд-паки и не свои нарезки."""
    hid = _head(client)
    with db.pool.connection() as c:
        def put(kind, n, folder):
            return c.execute("""INSERT INTO files (client_uid, object_id, kind, name, mime, size, drive_id, uploaded_by, status, src_folder)
                                VALUES (gen_random_uuid(), 0, %s, %s, 'video/mp4', 1000, %s, %s, 'ready', %s) RETURNING id""",
                             (kind, n, "d" + n, hid, folder)).fetchone()["id"]
        src = put("src", "kontent.mp4", "02 КОНТЕНТ/Процесс")
        pub = put("pub", "vyshlo.mp4", "03 ВЫШЛО")
        put("src", "brand.mp4", "01 БРЕНД/Футажи")
        put("pub", "tiktok_cut.mp4", None)
        ids = {r["id"] for r in mktclips.candidates(c, 10)}
    assert ids == {src, pub}
