"""Лёгкая копия тяжёлого видео для просмотра (HEAD 27.12): очередь, сжатие, Range, оригинал не меняется."""
import json
import shutil
import subprocess

import pytest
from conftest import hdr

from artgame import db, files, vidview


def _view(client, fid):
    r = client.get(files.sign(fid, "content").replace("/content?", "/view?"))
    assert r.status_code == 200, r.text
    return r.json()


def _row(fid):
    with db.pool.connection() as c:
        return c.execute("SELECT * FROM files WHERE id=%s", (fid,)).fetchone()


@pytest.fixture
def put(client, monkeypatch, tmp_path):
    monkeypatch.setattr(files, "THUMBS", tmp_path / "thumbs")
    me = client.post("/api/register", json={"full_name": "Раман Холопов"}, headers=hdr(1000)).json()["id"]

    def f(name, size, kind="pub", days=0, mime="video/mp4"):
        with db.pool.connection() as c:
            return c.execute("""INSERT INTO files (client_uid, object_id, kind, name, mime, size, drive_id, uploaded_by, status, created_at)
                                VALUES (gen_random_uuid(), 0, %s, %s, %s, %s, %s, %s, 'ready', now() - make_interval(days => %s)) RETURNING id""",
                             (kind, name, mime, size, "d" + name, me, days)).fetchone()["id"]
    return f


def test_state_and_queue(client, put, monkeypatch):
    monkeypatch.setattr(vidview.shutil, "which", lambda x: "/bin/" + x)
    MB = vidview.MB
    light, big, mid = put("l.mp4", 5 * MB), put("b.mp4", 258 * MB), put("m.mp4", 15 * MB, "media")
    old, photo = put("o.mp4", 90 * MB, "media", 200), put("p.jpg", 50 * MB, mime="image/jpeg")
    assert vidview._next([])["id"] == big                    # готовое для публикаций — раньше обычного
    assert vidview._next([big])["id"] == mid
    assert vidview._next([big, mid]) is None                 # архив сам не пережимаем
    assert _view(client, light) == {"state": "orig", "size": 5 * MB} and _view(client, photo)["state"] == "orig"
    assert _view(client, mid)["state"] == "orig"             # среднее играет и оригиналом, но копию просим
    assert _row(mid)["preview_want_at"] and not _row(light)["preview_want_at"]
    assert _view(client, old)["state"] == "wait"             # открыли старое — первым в очередь
    assert vidview._next([])["id"] == old
    r = client.get(files.sign(big, "thumb").replace("/thumb?", "/view?"))
    assert r.status_code == 403                              # чужая подпись не подходит
    monkeypatch.setattr(vidview.shutil, "which", lambda x: None)
    assert _view(client, big)["state"] == "orig"             # нет ffmpeg — не ждём вечно


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="нет ffmpeg")
def test_encode(client, put, monkeypatch, tmp_path):
    src = tmp_path / "src.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=size=1080x1920:rate=50:duration=3", "-f", "lavfi", "-i", "sine=duration=3",
                    "-c:v", "libx264", "-preset", "ultrafast", "-b:v", "30M", "-minrate", "30M", "-maxrate", "30M", "-bufsize", "30M", "-x264-params", "nal-hrd=cbr",
                    "-pix_fmt", "yuv420p", "-c:a", "aac", str(src)], check=True, timeout=120)
    monkeypatch.setattr(vidview, "HEAVY", 1000)
    monkeypatch.setattr(vidview, "WAIT", 1000)
    monkeypatch.setattr(vidview, "FREE_MIN", 0)
    monkeypatch.setattr(vidview, "FETCH", lambda f, path, until: shutil.copy(src, path))
    fid = put("reel.mp4", src.stat().st_size)
    assert _view(client, fid)["state"] == "wait"
    assert vidview.run() == {"ready": 1, "skip": 0, "errors": []}
    v = _view(client, fid)
    assert v["state"] == "ready" and [p.name for p in vidview._dir().iterdir()] == [f"{fid}.mp4"]   # оригинал с сервера убран
    r = client.get(v["url"], headers={"Range": "bytes=0-1"})
    p = vidview.path_of(fid)
    assert r.status_code == 206 and len(r.content) == 2 and r.headers["content-range"] == f"bytes 0-1/{p.stat().st_size}"
    assert client.get(v["url"].replace("/preview?", "/content?")).status_code == 403
    j = json.loads(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_name,width,height,r_frame_rate", "-of", "json", str(p)],
                                  capture_output=True, text=True).stdout)["streams"]
    assert (j[0]["codec_name"], j[0]["width"], j[0]["height"], j[0]["r_frame_rate"]) == ("h264", 720, 1280, "30/1") and j[1]["codec_name"] == "aac"
    data = p.read_bytes()
    assert p.stat().st_size < src.stat().st_size / 5 and data.index(b"moov") < data.index(b"mdat")   # играет сразу
    assert vidview.run()["ready"] == 0                       # второй раз не жмём
    # лёгкий поток в большом файле — копия не нужна
    again = put("light.mp4", 5000)
    monkeypatch.setattr(vidview, "FETCH", lambda f, path, until: path.write_bytes(data))
    assert vidview.run()["skip"] == 1 and _view(client, again)["state"] == "orig"
    # кэш переполнен — убрали; открыли снова — снова в очередь
    monkeypatch.setattr(vidview, "CACHE_MAX", 10)
    vidview.clean()
    assert not p.exists() and _row(fid)["preview"] == "gone" and vidview._next([]) is None
    assert _view(client, fid)["state"] == "wait" and vidview._next([])["id"] == fid


def test_fail_and_slow(client, put, monkeypatch):
    from artgame.mkttiktok import Slow
    monkeypatch.setattr(vidview.shutil, "which", lambda x: "/bin/" + x)
    monkeypatch.setattr(vidview, "FREE_MIN", 0)
    fid = put("bad.mp4", 60 * vidview.MB)

    def slow(f, path, until):
        path.write_bytes(b"half")
        raise Slow("скачано 1 из 60 МБ")
    monkeypatch.setattr(vidview, "FETCH", slow)
    vidview.run()
    assert _row(fid)["preview_tries"] == 0 and (vidview._dir() / f"{fid}.src").exists()   # докачаем в следующий раз

    def bad(f, path, until):
        raise RuntimeError("битый файл")
    monkeypatch.setattr(vidview, "FETCH", bad)
    for _ in range(3):
        vidview.run()
    assert _row(fid)["preview"] == "fail" and _view(client, fid)["state"] == "orig"       # не вышло — играем оригинал
    assert not list(vidview._dir().iterdir())
