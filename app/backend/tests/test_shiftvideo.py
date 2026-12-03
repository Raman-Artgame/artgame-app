"""Видео «до/после» смены (HEAD 03.12): загрузка, «Не могу снять», ⚠ без видео, напоминание, «В Продакшн»."""
import base64
import uuid
from datetime import datetime, timezone

from artgame import db, photocheck, shiftvideo
from conftest import hdr
from test_files import FakeDrive
from test_photocheck import OK, _jpeg, _ripe, _setup
from test_production import VALS, Copying, team  # noqa: F401

VID = "data:video/mp4;base64," + base64.b64encode(b"\x00\x00\x00\x18ftypmp42" + b"x" * 2000).decode()


def _start(client, tg, day):
    uid = str(uuid.uuid4())
    r = client.post("/api/shifts/start", json={"client_uid": uid, "object_id": 731, "zone_code": "mural",
                                               "started_at": f"2026-11-{day:02d}T09:00:00+05:00", "photo_before": _jpeg(day)}, headers=hdr(tg))
    assert r.status_code == 200, r.text
    return uid, r.json()["id"]


def _finish(client, tg, uid, day):
    r = client.post("/api/shifts/finish", json={"client_uid": uid, "ended_at": f"2026-11-{day:02d}T19:00:00+05:00", "area_m2": 5,
                                                "work_done": "Фон", "photo_after": _jpeg(day + 50)}, headers=hdr(tg))
    assert r.status_code == 200, r.text


def _check(sid):
    with db.pool.connection() as c:
        return c.execute("SELECT * FROM shift_photo_checks WHERE shift_id=%s", (sid,)).fetchone()


def test_video_before_after_and_flags(client, team, monkeypatch):  # noqa: F811
    _setup(monkeypatch, OK)
    uid, sid = _start(client, 5000, 3)
    with db.pool.connection() as c:
        assert c.execute("SELECT video_req FROM shifts WHERE id=%s", (sid,)).fetchone()["video_req"]
    r = client.post(f"/api/shifts/by-uid/{uid}/video", json={"client_uid": str(uuid.uuid4()), "tag": "before", "video": VID}, headers=hdr(5000))
    assert r.status_code == 200 and r.json()["file_id"], r.text
    fid = r.json()["file_id"]
    with db.pool.connection() as c:
        f = c.execute("SELECT * FROM files WHERE id=%s", (fid,)).fetchone()
    assert f["mime"] == "video/mp4" and FakeDrive.store[f["drive_id"]]["data"].startswith(b"\x00\x00\x00\x18ftyp")
    # чужой смене — нельзя; без видео и причины — нельзя
    assert client.post(f"/api/shifts/by-uid/{uid}/video", json={"client_uid": str(uuid.uuid4()), "tag": "after", "video": VID},
                       headers=hdr(2000)).status_code == 404
    assert client.post(f"/api/shifts/by-uid/{uid}/video", json={"client_uid": str(uuid.uuid4()), "tag": "after"},
                       headers=hdr(5000)).status_code == 422
    _finish(client, 5000, uid, 3)
    _ripe(video=True)
    photocheck.run()
    c1 = _check(sid)
    assert c1["status"] == "warn" and [f["text"] for f in c1["flags"]] == ["Нет видео «после»"], c1["flags"]
    # «Не могу снять» — причина видна в ⚠
    assert client.post(f"/api/shifts/by-uid/{uid}/video", json={"client_uid": str(uuid.uuid4()), "tag": "after", "reason": "сел телефон"},
                       headers=hdr(5000)).status_code == 200
    assert _check(sid)["status"] == "redo"
    photocheck.run()
    assert [f["text"] for f in _check(sid)["flags"]] == ["Нет видео «после»: сел телефон"]
    # видео всё-таки дошло — ⚠ уходит
    client.post(f"/api/shifts/by-uid/{uid}/video", json={"client_uid": str(uuid.uuid4()), "tag": "after", "video": VID}, headers=hdr(5000))
    photocheck.run()
    assert _check(sid)["status"] == "ok"
    rv = {x["id"]: x for x in client.get("/api/review", headers=hdr(1000)).json()["shifts"]}
    vids = rv[sid]["videos"]
    assert [v["tag"] for v in vids] == ["before", "after"] and all(v["url"] for v in vids)
    # HEAD — лучшее видео в Продакшн; не HEAD — нельзя
    assert client.post(f"/api/shift-media/{fid}/prod", headers=hdr(5000)).status_code == 403
    assert client.post(f"/api/shift-media/{fid}/prod", headers=hdr(1000)).json()["prod"]
    assert client.get("/api/review", headers=hdr(1000)).json()["shifts"][0]["videos"][0]["prod"]


def test_old_shift_no_video_flag_and_remind(client, team, monkeypatch):  # noqa: F811
    _setup(monkeypatch, OK)
    uid, sid = _start(client, 5000, 4)
    with db.pool.connection() as c:
        c.execute("UPDATE shifts SET created_at = now() - interval '2 hours' WHERE id=%s", (sid,))
    sent = []
    assert shiftvideo.remind(lambda tg, text: sent.append((tg, text)), datetime.now(timezone.utc)) == 1
    assert sent[0][0] == 5000 and "видео «до»" in sent[0][1]
    assert shiftvideo.remind(lambda *a: sent.append(a), datetime.now(timezone.utc)) == 0   # один раз
    # смена до запуска видео (video_req=false) — ⚠ «нет видео» не ставим
    with db.pool.connection() as c:
        c.execute("UPDATE shifts SET video_req=false WHERE id=%s", (sid,))
    _finish(client, 5000, uid, 4)
    _ripe(video=True)
    photocheck.run()
    assert _check(sid)["status"] == "ok"
