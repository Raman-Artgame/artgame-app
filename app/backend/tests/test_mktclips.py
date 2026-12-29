"""TikTok сам (HEAD 04.12): рилс Instagram → TikTok после «Утверждаю»; нарезки из архива «Медиа» → «на утверждение»."""
import json
import os
import random
import shutil
import subprocess

import numpy as np
import pytest
from PIL import Image, ImageDraw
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


def _clip(path, seed: int, sec: float = 6, fast: bool = False, size="360x640"):
    """Спокойное «видео стены»: своя неподвижная картинка (seed); fast — камера несётся вдоль стены."""
    w, h = map(int, size.split("x"))
    im = Image.new("RGB", (w, h), (120, 120, 120))
    d, rnd = ImageDraw.Draw(im), random.Random(seed)
    for _ in range(40 * w // 360):
        x, y = rnd.randrange(w), rnd.randrange(h)
        d.rectangle([x, y, x + rnd.randrange(30, 140), y + rnd.randrange(30, 140)], fill=tuple(rnd.randrange(256) for _ in range(3)))
    im.save(str(path) + ".png")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-loop", "1", "-i", str(path) + ".png", "-t", str(sec), "-r", "25",
                    *(["-vf", "crop=360:640:x=t*400:y=0"] if fast else []), "-pix_fmt", "yuv420p", "-f", "mp4", str(path)],
                   check=True, timeout=120)


def test_wrap_and_story():
    assert mktclips._wrap("Печатаем прямо на стене") == ["Печатаем прямо", "на стене"]
    assert all(len(x) <= 20 for x in mktclips._wrap("Как серая стена стала целым миром за неделю"))
    rnd = np.random.default_rng(1)

    def w(src, base=None):
        t = rnd.normal(size=(24, 24)) if base is None else base["th"][0] + rnd.normal(size=(24, 24)) * 0.001
        return {"src": src, "path": f"v{src}", "t": 1.0, "t2": 1.4, "len": 3.0, "th": [t / np.linalg.norm(t)]}
    wins = {"A1": w(0), "A2": w(0), "A3": w(0), "B1": w(1), "C1": w(2), "D1": w(3)}
    wins["E1"] = w(4, wins["B1"])                                   # другой файл, та же картинка
    s = lambda *ids: [{"id": i, "role": "финал" if n == len(ids) - 1 else "деталь"} for n, i in enumerate(ids)]  # noqa: E731
    ok, why = mktclips.story(s("A1", "A2", "B1", "E1", "A3", "C1", "A2", "Z9", "D1"), wins)
    assert [x["id"] for x in ok] == ["A1", "B1", "A3", "C1", "D1"] and not why    # подряд из одного, повтор картинки, третий из A — выкинуты
    assert mktclips.story(s("A1", "B1", "A1", "B1", "C1"), wins)[0] == []           # разных мало — ролика нет
    assert "осталось 3 планов из 3 видео" in mktclips.story(s("A1", "B1", "A1", "B1", "C1"), wins)[1]
    assert mktclips.plan(ok) == [("v0", 1.4, 2.0), ("v1", 1.4, 2.0), ("v0", 1.4, 2.0), ("v2", 1.4, 2.0), ("v3", 1.0, 3.0)]


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="нет ffmpeg")
def test_windows(tmp_path):
    _clip(tmp_path / "ok.mp4", 1)
    _clip(tmp_path / "fast.mp4", 1, fast=True, size="2800x640")
    f = lambda n: mktclips.windows(str(tmp_path / n), mktclips._probe(str(tmp_path / n)))  # noqa: E731
    assert len(f("ok.mp4")) == 1                                    # картинка одна и та же — кусок один
    assert f("fast.mp4") == []                                      # камера носится — не берём
    # телефон пишет вертикаль поворотом: зритель видит 640 в высоту
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-display_rotation", "90", "-i", str(tmp_path / "ok.mp4"), "-c", "copy", str(tmp_path / "rot.mp4")],
                   check=True, timeout=60)
    m = mktclips._probe(str(tmp_path / "rot.mp4"))
    assert (m["w"], m["h"]) == (640, 360)


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="нет ffmpeg")
def test_cuts(client, monkeypatch, tmp_path):
    """HEAD 29.12: «рваные одинаковые кадры и нет логики» — ролик из разных видео одного проекта, с проверкой перед показом."""
    hid = _head(client)
    for i in range(6):
        _clip(tmp_path / f"d{i}.mp4", i)
    sent, asked, down = [], [], []
    monkeypatch.setattr(notify, "SEND", lambda tg, text, rows=None: sent.append(text))
    monkeypatch.setattr(mktclips, "DOWNLOAD", lambda f, path: (down.append(f["id"]), shutil.copy(tmp_path / f["drive_id"], path)))
    monkeypatch.setattr(mktclips, "UPLOAD", lambda name, path: (shutil.copy(path, tmp_path / name), "drvCUT")[1])
    verdict = iter([{"score": 4, "drop": [], "logic": True}, {"score": 7, "drop": [2], "logic": True}])

    def ai(kind, system, content, schema, mt=0):
        asked.append((kind, sum(1 for x in content if x["type"] == "image"), content[-1].get("text", "")))
        if kind == "tiktok_check":
            return {**next(verdict), "why": "первый кадр скучный", "_usd": 0.01, "_model": "claude-sonnet-5-5"}
        ids = [x["text"] for x in content if x["type"] == "text" and len(x["text"]) == 2]
        return {"usable": True, "why": "", "story": "печать → готовая стена", "hook": "Было: серая стена", "title": "Проход по готовой стене",
                "shots": [{"id": i, "role": "финал" if i == ids[-1] else "процесс"} for i in ids], "caption": "Смотри до конца",
                "hashtags": ["роспись", "муралы"], "sound": "энергичный бит ~120 BPM", "_usd": 0.03, "_model": "claude-sonnet-5-5"}
    monkeypatch.setattr(mktclips, "AI", ai)
    with db.pool.connection() as c:
        c.execute("UPDATE people SET tg_id=1000 WHERE id=%s", (hid,))
        c.execute("INSERT INTO objects (id, title, city, status, publish_ok) VALUES (931, 'Паркинг', 'Алматы', 'active', NULL), "
                  "(932, 'Закрытый', 'Астана', 'active', false), (933, 'Одно видео', 'Астана', 'active', NULL) ON CONFLICT (id) DO NOTHING")

        def put(o, drv, size, stage="после", **kw):
            return c.execute("""INSERT INTO files (client_uid, object_id, kind, name, mime, size, drive_id, uploaded_by, status, ai_tags, mkt_hidden_at)
                                VALUES (gen_random_uuid(), %s, 'media', %s, 'video/mp4', %s, %s, %s, 'ready', %s, CASE WHEN %s THEN now() END) RETURNING id""",
                             (o, drv, size, drv, hid, json.dumps({"nice": 4, "stage": stage}), kw.get("hidden", False))).fetchone()["id"]
        good = [put(931, f"d{i}.mp4", 1000 + i, "процесс" if i < 2 else "после") for i in range(5)]
        copy = put(931, "d0.mp4", 1000, "процесс")                  # тот же файл второй раз
        hidden = put(931, "d5.mp4", 1005, hidden=True)              # HEAD скрыл из «Медиа»
        for i in range(4):
            put(932, f"d{i}.mp4", 2000 + i)                         # клиент запретил показ
        put(933, "d0.mp4", 3000)                                    # из одного видео ролик не режем
        old = c.execute("""INSERT INTO mkt_posts (title, channel, kind, plan_date, status, author_id, agent, src_ids)
                           VALUES ('Нарезка: старая', 'tiktok', 'reels', current_date + 3, 'pending', %s, 'tiktok_cut', %s) RETURNING id""",
                        (hid, [good[0]])).fetchone()["id"]
    assert mktclips.cuts(force=True) == {"cuts": 1}
    with db.pool.connection() as c:
        assert c.execute("SELECT status FROM mkt_posts WHERE id=%s", (old,)).fetchone()["status"] == "cancelled"   # старый способ — снято
        p = c.execute("SELECT * FROM mkt_posts WHERE agent='tiktok_cut' AND status='pending'").fetchone()
        nf = c.execute("SELECT * FROM files WHERE id=%s", (p["file_ids"][0],)).fetchone()
    assert len(down) == 5 and hidden not in down and len({good[0], copy} & set(down)) == 1
    assert [k for k, *_ in asked] == ["tiktok_cut", "tiktok_check"] * 2 and asked[0][1] == asked[1][1] == 5
    assert "первый кадр скучный" in asked[2][2]                     # пересборка — с замечанием
    assert p["channel"] == "tiktok" and len(p["src_ids"]) == 4 and set(p["src_ids"]) < set(down)     # лишний план 2 убран and p["object_id"] == 931
    assert p["caption"] == "Смотри до конца\n\n#роспись #муралы" and p["title"] == "Нарезка: Проход по готовой стене"
    assert nf["kind"] == "pub" and nf["drive_id"] == "drvCUT" and "4 планов, 9 с, оценка 7/10" in nf["note"] and p["sound"] == "энергичный бит ~120 BPM"
    m = mktclips._probe(str(tmp_path / nf["name"]))
    assert (m["w"], m["h"]) == (1080, 1920) and 8.8 <= m["dur"] <= 9.2      # 3×2 + 3 с: склейки ровно по биту 120 BPM
    assert sent and "ждут «Утверждаю»" in sent[0]
    assert mktclips.cuts() == {"cuts": 0}                       # сегодня уже резали
    # «Утверждаю» HEAD — обычный путь: публикация TikTok утверждена, ляжет в черновики в свой день
    monkeypatch.setattr("artgame.marketing.file_finals", lambda pid: None)
    assert client.post(f"/api/mkt/posts/{p['id']}/review", json={"approve": True}, headers=hdr(1000)).status_code == 200
    s = client.get("/api/mkt/tiktok", headers=hdr(1000)).json()
    x = next(x for x in s["posts"] if x["id"] == p["id"])
    assert x["status"] == "approved" and x["files"][0]["url"] and s["clips"]["last"]["n"] == 1


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="нет ffmpeg")
def test_weak_not_shown(client, monkeypatch, tmp_path):
    """Проверка каждый раз говорит «слабо» — HEAD ролик не видит, проект месяц не пробуем."""
    hid = _head(client)
    monkeypatch.setattr(mktclips, "DOWNLOAD", lambda f, path: _clip(path, f["id"]))
    monkeypatch.setattr(mktclips, "RENDER", lambda *a: pytest.fail("слабое не монтируем"))

    def ai(kind, system, content, schema, mt=0):
        ids = [x["text"] for x in content if x["type"] == "text" and len(x["text"]) == 2]
        return {"score": 9, "drop": [], "logic": False, "why": "нет логики"} if kind == "tiktok_check" else {
            "usable": True, "shots": [{"id": i, "role": "финал" if i == ids[-1] else "деталь"} for i in ids]}
    monkeypatch.setattr(mktclips, "AI", ai)
    with db.pool.connection() as c:
        c.execute("INSERT INTO objects (id, title, status) VALUES (931, 'Паркинг', 'active') ON CONFLICT (id) DO NOTHING")
        for i in range(5):
            c.execute("""INSERT INTO files (client_uid, object_id, kind, name, mime, size, drive_id, uploaded_by, status, ai_tags)
                         VALUES (gen_random_uuid(), 931, 'media', 'v', 'video/mp4', %s, 'x', %s, 'ready', '{"stage": "после"}')""", (100 + i, hid))
        assert len(mktclips.projects(c, 5)) == 1
    assert mktclips.cuts(force=True) == {"cuts": 0}
    with db.pool.connection() as c:
        assert c.execute("SELECT data FROM audit_log WHERE action='tiktok_cut_skip'").fetchone()["data"]["why"].count("нет логики") == mktclips.TRIES
        assert mktclips.projects(c, 5) == []


def test_sounds(client, monkeypatch):
    _head(client)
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
    """HEAD 04.12: «не наблюдаю контента из папки маркетинг» — готовые ролики 03 ВЫШЛО идут целиком; сырьё, бренд-паки и свои нарезки — нет."""
    hid = _head(client)
    with db.pool.connection() as c:
        def put(kind, n, folder):
            return c.execute("""INSERT INTO files (client_uid, object_id, kind, name, mime, size, drive_id, uploaded_by, status, src_folder)
                                VALUES (gen_random_uuid(), 0, %s, %s, 'video/mp4', 1000, %s, %s, 'ready', %s) RETURNING id""",
                             (kind, n, "d" + n, hid, folder)).fetchone()["id"]
        put("src", "kontent.mp4", "02 КОНТЕНТ/Процесс")
        pub = put("pub", "vyshlo.mp4", "03 ВЫШЛО")
        put("src", "brand.mp4", "01 БРЕНД/Футажи")
        put("pub", "tiktok_cut.mp4", None)
        ids = {r["id"] for r in mktclips.candidates(c, 10)}
    assert ids == {pub}
