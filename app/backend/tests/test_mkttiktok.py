"""TikTok-агент (HEAD 04.12): утверждённый ролик — в черновики TikTok в день выхода, SMM — в бот; «Вышло» по статусу."""
import os
import time
from datetime import datetime, timezone
from pathlib import Path

import pytest
from conftest import hdr

from artgame import db, mkttiktok, notify


def test_tiktok_drafts_and_publish(client, monkeypatch, tmp_path):
    vid = tmp_path / "501.part"
    vid.write_bytes(b"x" * 1000)
    client.post("/api/register", json={"full_name": "Раман Холопов"}, headers=hdr(1000))
    smm = client.post("/api/register", json={"full_name": "Айгерим SMM"}, headers=hdr(2000)).json()["id"]
    client.post(f"/api/people/{smm}", json={"role_code": "marketer", "zones": ["marketing"], "mkt_job": "smm"}, headers=hdr(1000))
    sent, calls, puts = [], [], []
    monkeypatch.setattr(notify, "SEND", lambda tg, text, rows=None: sent.append((tg, text)))
    monkeypatch.setattr(mkttiktok, "TOKEN", lambda data: {"access": "A2", "access_until": time.time() + 3600, "refresh": "R2",
                                                         "refresh_until": time.time() + 9e6, "open_id": "o"})
    monkeypatch.setattr(mkttiktok, "FETCH", lambda fid, until: (str(vid), "video/mp4") if fid == 501 else None)
    monkeypatch.setattr(mkttiktok, "PUT", lambda url, path, mime, chunk, count: puts.append((url, os.path.getsize(path), chunk, count)))

    def api(token, path, body):
        calls.append((token, path, body))
        if path.endswith("init/"):
            return {"publish_id": "v_inbox_1", "upload_url": "https://up.example/1"}
        return {"status": "PUBLISH_COMPLETE", "publicaly_available_post_id": [7311]}
    monkeypatch.setattr(mkttiktok, "API", api)
    with db.pool.connection() as c:
        # просроченный доступ — агент сам обновляет по refresh
        mkttiktok._put(c, "tiktok_auth", {"access": "A1", "access_until": time.time() - 10, "refresh": "R1", "refresh_until": time.time() + 9e6})
        mkttiktok._put(c, "tiktok_user", {"username": "artgame.kz"})
        for pid, st, fids in ((801, "approved", [501]), (802, "pending", [501]), (803, "approved", [999])):
            c.execute("""INSERT INTO mkt_posts (id, title, channel, kind, plan_date, status, author_id, file_ids, caption)
                         VALUES (%s, %s, 'tiktok', 'reels', current_date, %s, %s, %s, 'Роспись кофейни #artgame')""",
                      (pid, f"Ролик {pid}", st, smm, fids))
        c.execute("UPDATE people SET tg_id=2000 WHERE id=%s", (smm,))
    done = mkttiktok.to_drafts(datetime.now(timezone.utc))
    assert done == [801]                                    # не утверждённый — ждёт; без видео — ошибка с причиной
    assert calls[0][0] == "A2" and calls[0][2]["source_info"] == {"source": "FILE_UPLOAD", "video_size": 1000, "chunk_size": 1000, "total_chunk_count": 1}
    assert puts == [("https://up.example/1", 1000, 1000, 1)] and not vid.exists()   # отправили — файл на сервере не нужен
    assert any("черновиках TikTok" in t and "#artgame" in t for _, t in sent)
    with db.pool.connection() as c:
        assert c.execute("SELECT pub_error FROM mkt_posts WHERE id=803").fetchone()["pub_error"].startswith("нет готового видео")
        assert mkttiktok._get(c, "tiktok_auth")["refresh"] == "R2"
    assert mkttiktok.to_drafts() == []                      # второй раз не отправляем
    assert mkttiktok.check() == 1
    with db.pool.connection() as c:
        p = c.execute("SELECT status, url FROM mkt_posts WHERE id=801").fetchone()
    assert p["status"] == "published" and p["url"] == "https://www.tiktok.com/@artgame.kz/video/7311"


def test_chunks():
    assert mkttiktok._chunks(3_000_000) == (3_000_000, 1)
    assert mkttiktok._chunks(200 * 1024 * 1024) == (mkttiktok.CHUNK, 20)


def test_connect_and_callback(client, monkeypatch):
    client.post("/api/register", json={"full_name": "Раман Холопов"}, headers=hdr(1000))
    monkeypatch.setattr(mkttiktok.settings, "tiktok_client_key", "ck")
    monkeypatch.setattr(mkttiktok, "TOKEN", lambda data: {"access": "A", "access_until": time.time() + 3600, "refresh": "R",
                                                         "refresh_until": time.time() + 9e6, "got": data["code"]})
    url = client.post("/api/mkt/tiktok/connect", json={}, headers=hdr(1000)).json()["url"]
    st = url.split("state=")[1]
    assert "client_key=ck" in url and "video.upload" in url
    assert "устарела" in client.get("/api/mkt/tiktok/callback", params={"code": "c", "state": "чужая"}).text
    url = client.post("/api/mkt/tiktok/connect", json={}, headers=hdr(1000)).json()["url"]
    st = url.split("state=")[1]
    assert "подключён" in client.get("/api/mkt/tiktok/callback", params={"code": "c1", "state": st}).text
    assert client.get("/api/mkt/tiktok", headers=hdr(1000)).json()["connected"]


def test_keys_from_head(client):
    """HEAD 04.12: ключи TikTok вставляются в «Площадках», а не на сервере."""
    client.post("/api/register", json={"full_name": "Раман Холопов"}, headers=hdr(1000))
    head = hdr(1000)
    r = client.post("/api/mkt/tiktok/keys", json={"client_key": "awabc123def", "client_secret": "s3cr3t-abcdefghijklmn"}, headers=head)
    assert r.status_code == 200
    assert mkttiktok._app() == ("awabc123def", "s3cr3t-abcdefghijklmn")
    assert client.post("/api/mkt/tiktok/keys", json={"client_key": "a b", "client_secret": "x"}, headers=head).status_code == 422
    s = client.get("/api/mkt/tiktok", headers=head).json()
    assert s["keys"] and s["redirect"].endswith("/api/mkt/tiktok/callback") and "secret" not in str(s)
    u = client.post("/api/mkt/tiktok/connect", json={}, headers=head).json()["url"]
    assert "client_key=awabc123def" in u


def test_timer_entry_opens_pool_2312(client):
    """Таймер запускает модуль отдельно (python -m): с 04.12 он падал без пула базы, кнопки в приложении работали."""
    import subprocess
    import sys
    r = subprocess.run([sys.executable, "-c", "import sys, runpy; from artgame import mktclips as m; m.sounds = lambda: []; m.mirror = lambda: 0; "
                        "m.cuts = lambda *a, **k: 0; runpy.run_module('artgame.mkttiktok', run_name='__main__')"], capture_output=True, text=True, timeout=60,
                       cwd=str(Path(__file__).resolve().parent.parent), env={**os.environ, "ARTGAME_DATABASE_URL": os.environ["ARTGAME_TEST_DATABASE_URL"],
                                                                             "ARTGAME_TIKTOK_CLIENT_KEY": "k", "ARTGAME_TIKTOK_CLIENT_SECRET": "s"})
    assert r.returncode == 0 and "'drafts': []" in r.stdout and "'published': 0" in r.stdout, r.stdout + r.stderr


def test_video_by_parts_and_slow_2312(client, monkeypatch, tmp_path):
    """23.12: ролик на 547 МБ полз с Диска 19 КБ/с и часами держал таймер. Берём частями; после обрыва и между проходами — с того же места."""
    from artgame import db, drive, files, mkttiktok as m
    data = bytes(range(256)) * 40
    seen = []

    class D:
        bad = 1

        def meta(self, fid):
            return {"size": str(len(data))}

        def stream(self, fid, rng):
            a, b = map(int, rng[6:].split("-"))
            seen.append(a)
            if a and D.bad:              # вторая часть в первый раз обрывается
                D.bad -= 1
                yield data[a:a + 10]
                return
            yield data[a:b + 1]
    monkeypatch.setattr(drive, "Drive", D)
    monkeypatch.setattr(m, "PART", 4096)
    monkeypatch.setattr(files, "THUMBS", tmp_path / "thumbs")
    me = client.post("/api/register", json={"full_name": "Раман Холопов"}, headers=hdr(1000)).json()["id"]
    with db.pool.connection() as c:
        c.execute("INSERT INTO objects (id, title) VALUES (990, 'T') ON CONFLICT DO NOTHING")
        fid = c.execute("""INSERT INTO files (client_uid, object_id, kind, name, mime, size, drive_id, status, uploaded_by)
                           VALUES (gen_random_uuid(), 990, 'media', 'v.mp4', 'video/mp4', 1, 'dV', 'ready', %s) RETURNING id""", (me,)).fetchone()["id"]
    path, mime = m._video(fid, m.time.monotonic() + 30)
    p = Path(path)
    assert mime == "video/mp4" and p.read_bytes() == data and seen == [0, 4096, 4106, 8202]
    p.write_bytes(data[:5000])           # прошлый проход не успел
    with pytest.raises(m.Slow):
        m._video(fid, m.time.monotonic() - 1)
    assert p.stat().st_size == 5000
    seen.clear()
    assert m._video(fid, m.time.monotonic() + 30) == (path, mime) and p.read_bytes() == data and seen[0] == 5000
    monkeypatch.setattr(D, "stream", lambda self, fid, rng: iter(()))   # Диск молчит — не крутимся вечно
    p.unlink()
    with pytest.raises(m.Slow):
        m._video(fid, m.time.monotonic() + 30)
    # отправка кусками: собирается ровно тот же файл
    p.write_bytes(data)
    got = []
    monkeypatch.setattr(m.httpx, "put", lambda url, content, timeout, headers: got.append((content, headers["Content-Range"])) or type("R", (), {"status_code": 201}))
    m._upload("u", str(p), "video/mp4", 4000, 2)
    assert b"".join(x for x, _ in got) == data and got[-1][1] == f"bytes 4000-{len(data) - 1}/{len(data)}"
