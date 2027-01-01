"""Видео «до/после» смены (HEAD 03.12): план работ, загрузка, «Не могу снять», ⚠ без видео «после», стены, «В Продакшн»."""
import base64
import uuid
from artgame import db, photocheck
from conftest import hdr
from test_files import FakeDrive
from test_photocheck import OK, _jpeg, _ripe, _setup
from test_production import VALS, Copying, team  # noqa: F401

VID = "data:video/mp4;base64," + base64.b64encode(b"\x00\x00\x00\x18ftypmp42" + b"x" * 2000).decode()


def _start(client, tg, day):
    uid = str(uuid.uuid4())
    r = client.post("/api/shifts/start", json={"client_uid": uid, "object_id": 731, "zone_code": "mural",
                                               "started_at": f"2026-11-{day:02d}T09:00:00+05:00", "photo_before": _jpeg(day),
                                               "plan": "  Фон левой стены и контур зебры "}, headers=hdr(tg))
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
        s = c.execute("SELECT video_req, plan FROM shifts WHERE id=%s", (sid,)).fetchone()
    assert s["video_req"] and s["plan"] == "Фон левой стены и контур зебры"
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


def test_old_shift_no_video_flag(client, team, monkeypatch):  # noqa: F811
    _setup(monkeypatch, OK)
    uid, sid = _start(client, 5000, 4)
    # смена до запуска видео (video_req=false) — ⚠ «нет видео» не ставим
    with db.pool.connection() as c:
        c.execute("UPDATE shifts SET video_req=false WHERE id=%s", (sid,))
    _finish(client, 5000, uid, 4)
    _ripe(video=True)
    photocheck.run()
    assert _check(sid)["status"] == "ok"


def test_more_walls_and_close_up(client, team, monkeypatch):  # noqa: F811
    """HEAD 03.12: «не только для одной стенки» — стена 2 со своими «до/после»; крупный план оставили — ⚠."""
    _setup(monkeypatch, OK)
    uid, sid = _start(client, 5000, 6)
    post = lambda path, body: client.post(f"/api/shifts/by-uid/{uid}/{path}", json={"client_uid": str(uuid.uuid4()), **body}, headers=hdr(5000))
    assert post("video", {"tag": "before", "video": VID, "close_kept": True}).status_code == 200
    assert post("wall-photo", {"wall": 2, "tag": "before", "photo": _jpeg(61)}).status_code == 200
    assert post("video", {"wall": 2, "tag": "before", "video": VID}).status_code == 200
    assert post("wall-photo", {"wall": 1, "tag": "before", "photo": _jpeg(62)}).status_code == 422   # стена 1 — фото самой смены
    _finish(client, 5000, uid, 6)
    assert post("video", {"tag": "after", "video": VID}).status_code == 200
    assert post("wall-photo", {"wall": 2, "tag": "after", "photo": _jpeg(63)}).status_code == 200
    _ripe(video=True)
    photocheck.run()
    # HEAD 12.12: одно видео «после» на смену — у стены 2 своего не нужно
    texts = [f["text"] for f in _check(sid)["flags"]]
    assert texts == ["Фото «до» (стена 1) снято вблизи — просили переснять общим планом"], texts
    assert post("video", {"wall": 2, "tag": "after", "video": VID}).status_code == 200   # старые телефоны со своим видео стены — принимаем
    photocheck.run()
    assert [f["code"] for f in _check(sid)["flags"]] == ["close"]
    x = next(s for s in client.get("/api/review", headers=hdr(1000)).json()["shifts"] if s["id"] == sid)
    assert [(w["wall"], w["tag"]) for w in x["wall_photos"]] == [(2, "before"), (2, "after")]
    assert [(v["wall"], v["tag"]) for v in x["videos"]] == [(1, "before"), (1, "after"), (2, "before"), (2, "after")]


def test_frame_check(client, team, monkeypatch):  # noqa: F811
    from artgame.config import settings
    monkeypatch.setattr(settings, "anthropic_key", "")
    assert client.post("/api/shifts/frame-check", json={"photo": _jpeg(1)}, headers=hdr(5000)).json() == {"wide": True, "checked": False}
    monkeypatch.setattr(settings, "anthropic_key", "k")

    class R:
        stop_reason = "end_turn"
        content = [type("B", (), {"type": "text", "text": '{"wide": false, "hint": "Отойди на 3 шага"}'})()]

    class C:
        messages = type("M", (), {"create": staticmethod(lambda **kw: R())})()
    from artgame import ai
    monkeypatch.setattr(ai, "client", lambda timeout=60: C())
    assert client.post("/api/shifts/frame-check", json={"photo": _jpeg(1)}, headers=hdr(5000)).json() == {"wide": False, "checked": True, "hint": "Отойди на 3 шага"}


def test_before_video_optional(client, team, monkeypatch):  # noqa: F811
    """HEAD 03.12: видео «до» — по желанию; без него ⚠ нет, если есть «после»."""
    _setup(monkeypatch, OK)
    uid, sid = _start(client, 5000, 8)
    _finish(client, 5000, uid, 8)
    client.post(f"/api/shifts/by-uid/{uid}/video", json={"client_uid": str(uuid.uuid4()), "tag": "after", "video": VID}, headers=hdr(5000))
    _ripe(video=True)
    photocheck.run()
    assert _check(sid)["status"] == "ok", _check(sid)["flags"]


def test_extra_photos_before_and_limit(client, team, monkeypatch):  # noqa: F811
    """HEAD 04.12: «фотографий можно делать и загружать до 10 шт» — доп. фото «до» в начале смены и «после» в конце, по 10."""
    _setup(monkeypatch, OK)
    uid, sid = _start(client, 5000, 20)
    add = (lambda tag, n: client.post(f"/api/shifts/by-uid/{uid}/photos", json={"client_uid": str(uuid.uuid4()), "photo": _jpeg(1000 + n), "tag": tag},
                                      headers=hdr(5000)))
    for n in range(10):
        assert add("before", n).status_code == 200   # смена ещё идёт — «до» принимаются
    r = add("before", 10)
    assert r.status_code == 400 and "10" in r.json()["detail"]
    _finish(client, 5000, uid, 20)
    for n in range(10):
        assert add("after", 100 + n).status_code == 200
    assert add("after", 110).status_code == 400
    with db.pool.connection() as c:
        tags = c.execute("SELECT tag, count(*) AS n FROM shift_photos WHERE shift_id=%s GROUP BY tag ORDER BY tag", (sid,)).fetchall()
    assert [(t["tag"], t["n"]) for t in tags] == [("after", 10), ("before", 10)]


def test_offline_video_wait_and_late(client, team, monkeypatch):  # noqa: F811
    """HEAD 05.12: без сети видео «после» в очереди телефона — «грузится», а не «нет видео»; дойдёт и к проверенной смене;
    из «Моих смен» видно, чего нет (дослать)."""
    _setup(monkeypatch, OK)
    uid, sid = _start(client, 5000, 6)
    r = client.post("/api/shifts/finish", json={"client_uid": uid, "ended_at": "2026-11-06T19:00:00+05:00", "area_m2": 5,
                                                "work_done": "Фон", "photo_after": _jpeg(56), "video_wait": 1}, headers=hdr(5000))
    assert r.status_code == 200, r.text
    _ripe(video=True)
    photocheck.run()
    assert [f["code"] for f in _check(sid)["flags"]] == ["video_wait"], _check(sid)["flags"]
    rv = {x["id"]: x for x in client.get("/api/review", headers=hdr(1000)).json()["shifts"]}
    assert rv[sid]["video_wait"] == 1
    my = {x["id"]: x for x in client.get("/api/my", headers=hdr(5000)).json()["shifts"]}
    assert my[sid]["video_wait"] == 1 and my[sid]["videos"] == []
    # HEAD успел принять смену, видео пришло позже — всё равно ложится к смене
    with db.pool.connection() as c:
        c.execute("UPDATE shifts SET status='approved' WHERE id=%s", (sid,))
    r = client.post(f"/api/shifts/by-uid/{uid}/video", json={"client_uid": str(uuid.uuid4()), "tag": "after", "video": VID}, headers=hdr(5000))
    assert r.status_code == 200 and r.json()["file_id"], r.text
    my = {x["id"]: x for x in client.get("/api/my", headers=hdr(5000)).json()["shifts"]}
    assert my[sid]["video_wait"] == 0 and my[sid]["videos"][0]["url"]
    # отменённой — нет
    with db.pool.connection() as c:
        c.execute("UPDATE shifts SET status='cancelled' WHERE id=%s", (sid,))
    assert client.post(f"/api/shifts/by-uid/{uid}/video", json={"client_uid": str(uuid.uuid4()), "tag": "after", "wall": 2, "video": VID},
                       headers=hdr(5000)).status_code == 400


def test_big_original_video_in_parts(client, team, monkeypatch):  # noqa: F811
    """HEAD 10.12: телефон не сжал видео из галереи (21 МБ) — оригинал уходит прямо в Google частями и встаёт к стене."""
    _setup(monkeypatch, OK)
    uid, sid = _start(client, 5000, 4)
    _finish(client, 5000, uid, 4)
    vu = str(uuid.uuid4())
    req = {"client_uid": vu, "tag": "after", "wall": 1, "name": "IMG_0042.MOV", "mime": "video/quicktime", "size": 21_000_000}
    assert client.post(f"/api/shifts/by-uid/{uid}/video-big", json=req, headers=hdr(2000)).status_code == 404   # чужая смена
    r = client.post(f"/api/shifts/by-uid/{uid}/video-big", json=req, headers=hdr(5000)).json()
    assert r["upload_url"] == "https://upload.example/session"
    parent, size, mime = FakeDrive.pending
    assert size == 21_000_000 and mime == "video/quicktime"
    # повтор из очереди (ссылка потерялась) — тот же файл, не второй
    assert client.post(f"/api/shifts/by-uid/{uid}/video-big", json=req, headers=hdr(5000)).json()["file_id"] == r["file_id"]
    FakeDrive.store["drvBIGVIDEO1"] = {"parents": [parent], "size": "21000000", "mimeType": mime, "data": b""}
    FakeDrive.store["drvWRONGSIZE"] = {"parents": [parent], "size": "5", "mimeType": mime, "data": b""}
    done = {"tag": "after", "wall": 1}
    assert client.post(f"/api/shifts/by-uid/{uid}/video-big/{r['file_id']}/done", json={**done, "drive_id": "drvWRONGSIZE"}, headers=hdr(5000)).status_code == 400
    assert client.post(f"/api/shifts/by-uid/{uid}/video-big/{r['file_id']}/done", json={**done, "drive_id": "drvBIGVIDEO1"}, headers=hdr(5000)).json()["ok"]
    with db.pool.connection() as c:
        v = c.execute("SELECT * FROM shift_videos WHERE shift_id=%s AND wall=1 AND tag='after'", (sid,)).fetchone()
        f = c.execute("SELECT * FROM files WHERE id=%s", (r["file_id"],)).fetchone()
    assert v["file_id"] == r["file_id"] and f["status"] == "ready" and f["drive_id"] == "drvBIGVIDEO1"
    # видео уже стоит — повтор «начать» сразу «готово»
    assert client.post(f"/api/shifts/by-uid/{uid}/video-big", json=req, headers=hdr(5000)).json()["done"]
    from artgame import shiftvideo
    with db.pool.connection() as c:
        s = c.execute("SELECT * FROM shifts WHERE id=%s", (sid,)).fetchone()
        assert not [x for x in shiftvideo.flags(c, s) if x["code"] in ("video", "video_wait")]


def test_one_video_per_shift_and_forgot_reminder(client, team, monkeypatch):  # noqa: F811
    """HEAD 12.12: одно видео «после» на смену, но обязательное; «дошлю сегодня» — вечером бот напоминает один раз."""
    from datetime import datetime
    from zoneinfo import ZoneInfo
    from artgame import prodnudge
    _setup(monkeypatch, OK)
    uid, sid = _start(client, 5000, 7)
    post = lambda path, body: client.post(f"/api/shifts/by-uid/{uid}/{path}", json={"client_uid": str(uuid.uuid4()), **body}, headers=hdr(5000))
    assert post("wall-photo", {"wall": 2, "tag": "before", "photo": _jpeg(71)}).status_code == 200
    _finish(client, 5000, uid, 7)
    assert post("wall-photo", {"wall": 2, "tag": "after", "photo": _jpeg(72)}).status_code == 200
    # крупное фото стены 2 — строка «одно видео на смену» ради отметки, не причина
    assert post("video", {"wall": 2, "tag": "after", "close_kept": True, "reason": "одно видео на смену"}).status_code == 200
    assert post("video", {"tag": "after", "reason": "дошлю сегодня · приложение: попыток снять или выбрать видео не было"}).status_code == 200
    _ripe(video=True)
    photocheck.run()
    texts = [f["text"] for f in _check(sid)["flags"]]
    assert texts == ["Фото «после» (стена 2) снято вблизи — просили переснять общим планом",
                     "Нет видео «после»: дошлю сегодня · приложение: попыток снять или выбрать видео не было"], texts
    sent = []
    with db.pool.connection() as c:
        c.execute("UPDATE shifts SET ended_at=now() WHERE id=%s", (sid,))
    now = datetime.now(ZoneInfo("Asia/Almaty")).replace(hour=19, minute=30)
    assert prodnudge.video_late(lambda tg, text, *a: sent.append((tg, text)), now) == 1
    assert sent[0][0] == 5000 and "Дослать видео" in sent[0][1]
    assert prodnudge.video_late(lambda tg, text, *a: sent.append((tg, text)), now) == 0   # один раз
    # видео дошло — ⚠ уходит
    assert post("video", {"tag": "after", "video": VID}).status_code == 200
    photocheck.run()
    assert [f["code"] for f in _check(sid)["flags"]] == ["close"]


def test_video_late_skips_real_reason(client, team, monkeypatch):  # noqa: F811
    from datetime import datetime
    from zoneinfo import ZoneInfo
    from artgame import prodnudge
    _setup(monkeypatch, OK)
    uid, sid = _start(client, 5000, 8)
    _finish(client, 5000, uid, 8)
    client.post(f"/api/shifts/by-uid/{uid}/video", json={"client_uid": str(uuid.uuid4()), "tag": "after", "reason": "Камера не работает"}, headers=hdr(5000))
    with db.pool.connection() as c:
        c.execute("UPDATE shifts SET ended_at=now() WHERE id=%s", (sid,))
    now = datetime.now(ZoneInfo("Asia/Almaty")).replace(hour=19, minute=30)
    assert prodnudge.video_late(lambda *a: None, now) == 0


def test_wide_video_accepted_with_warning(client, team, monkeypatch):  # noqa: F811
    """HEAD 27.12: горизонтальное видео не теряем — принимаем с ⚠; в «Проверке» видно и видео, и пометку."""
    from artgame import shiftvideo
    _setup(monkeypatch, OK)
    for day, wide in ((4, True), (5, False)):
        uid, sid = _start(client, 5000, day)
        _finish(client, 5000, uid, day)
        req = {"client_uid": str(uuid.uuid4()), "tag": "after", "wide": wide, "size": 3_000_000}
        r = client.post(f"/api/shifts/by-uid/{uid}/video-big", json=req, headers=hdr(5000)).json()
        parent, size, mime = FakeDrive.pending
        drv = f"drvWIDEVIDEO{day}"
        FakeDrive.store[drv] = {"parents": [parent], "size": str(size), "mimeType": mime, "data": b""}
        assert client.post(f"/api/shifts/by-uid/{uid}/video-big/{r['file_id']}/done", json={"tag": "after", "wide": wide, "drive_id": drv},
                           headers=hdr(5000)).json()["ok"]
        with db.pool.connection() as c:
            fl = shiftvideo.flags(c, c.execute("SELECT * FROM shifts WHERE id=%s", (sid,)).fetchone())
        assert [x["code"] for x in fl] == (["video_wide"] if wide else []), fl
        rv = {x["id"]: x for x in client.get("/api/review", headers=hdr(1000)).json()["shifts"]}
        assert rv[sid]["videos"][0]["url"] and rv[sid]["videos"][0]["wide"] is wide


def test_late_button_after_an_hour(client, team, monkeypatch):  # noqa: F811
    """HEAD 27.12 (Елизавета): видео так и не пришло — через час смена не «грузится», в «Кабинете» есть «Дослать видео»."""
    _setup(monkeypatch, OK)
    uid, sid = _start(client, 5000, 6)
    client.post("/api/shifts/finish", json={"client_uid": uid, "ended_at": "2026-11-06T19:00:00+05:00", "area_m2": 5, "work_done": "Фон",
                                            "photo_after": _jpeg(56), "video_wait": 1}, headers=hdr(5000))
    def seen():
        mine = {x["id"]: x for x in client.get("/api/my", headers=hdr(5000)).json()["shifts"]}
        rv = {x["id"]: x for x in client.get("/api/review", headers=hdr(1000)).json()["shifts"]}
        return mine[sid]["video_wait"], rv[sid]["video_wait"]
    assert seen() == (1, 1)
    with db.pool.connection() as c:
        c.execute("UPDATE shifts SET submitted_at=now() - interval '61 minutes' WHERE id=%s", (sid,))
    assert seen() == (0, 0)


def test_promised_video_holds_shift(client, team, monkeypatch):  # noqa: F811
    """HEAD 01.01: «Дошлю сегодня» — смену не утвердить, пока видео не пришло или HEAD не отпустил."""
    _setup(monkeypatch, OK)
    later = "дошлю сегодня · приложение: попыток снять или выбрать видео не было"

    def make(day, reason):
        uid, sid = _start(client, 5000, day)
        _finish(client, 5000, uid, day)
        vid(uid, reason=reason)
        with db.pool.connection() as c:   # куратор оценил — смена у HEAD, годится и для «утвердить все 4–5★»
            c.execute("UPDATE shifts SET cur_at=now(), cur_stars=5 WHERE id=%s", (sid,))
        return uid, sid

    def vid(uid, **b):
        assert client.post(f"/api/shifts/by-uid/{uid}/video", json={"client_uid": str(uuid.uuid4()), "tag": "after", **b}, headers=hdr(5000)).status_code == 200

    row = lambda sid: {x["id"]: x for x in client.get("/api/review", headers=hdr(1000)).json()["shifts"]}[sid]
    ok = lambda sid: client.post(f"/api/shift/{sid}/review", json={"approve": True, "stars": 5}, headers=hdr(1000))
    uid, sid = make(3, later)
    assert row(sid)["video_hold"] and row(sid)["quick"] is None
    assert ok(sid).status_code == 409 and "Ждём видео" in ok(sid).json()["detail"]
    client.post("/api/review/bulk", json={"min_stars": 4}, headers=hdr(1000))
    assert client.post("/api/review/shifts/pack", json={"ids": [sid], "stars": 5}, headers=hdr(1000)).json()["approved"] == 0
    mine = {x["id"]: x for x in client.get("/api/my", headers=hdr(5000)).json()["shifts"]}
    assert mine[sid]["status"] == "submitted" and mine[sid]["video_hold"]
    vid(uid, video=VID)   # видео пришло — держать нечего
    assert not row(sid)["video_hold"] and ok(sid).status_code == 200
    # HEAD отпускает сам; сотрудник — не может; отклонить можно и без видео
    _, s2 = make(4, later)
    assert client.post(f"/api/shift/{s2}/video-release", headers=hdr(5000)).status_code == 403
    assert client.post(f"/api/shift/{s2}/video-release", headers=hdr(1000)).status_code == 200
    assert not row(s2)["video_hold"] and row(s2)["videos"][0]["reason"].startswith("HEAD отпустил без видео")
    assert ok(s2).status_code == 200
    _, s3 = make(5, later)
    assert client.post(f"/api/shift/{s3}/review", json={"approve": False, "reason": "нет видео"}, headers=hdr(1000)).status_code == 200
    _, s4 = make(6, "Камера не работает")   # настоящая причина — не держим
    assert not row(s4)["video_hold"] and ok(s4).status_code == 200
