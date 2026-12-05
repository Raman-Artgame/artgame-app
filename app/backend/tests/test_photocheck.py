"""Проверка фото-отчётов смен (HEAD 03.12): повторы по отпечатку, ответ Claude → ⚠, «Утвердить все 4–5★» без ⚠."""
import base64
import io
import uuid

from artgame import db, photocheck
from artgame.config import settings
from conftest import hdr
from test_files import FakeDrive
from test_production import VALS, Copying, team  # noqa: F401


def _jpeg(seed: int) -> str:
    """Настоящая картинка: случайные прямоугольники, разные для разных seed (разный отпечаток)."""
    import random
    from PIL import Image, ImageDraw
    rnd = random.Random(seed)
    im = Image.new("RGB", (320, 240), (128, 128, 128))
    d = ImageDraw.Draw(im)
    for _ in range(30):
        x, y = rnd.randrange(300), rnd.randrange(220)
        d.rectangle([x, y, x + rnd.randrange(20, 120), y + rnd.randrange(20, 120)], fill=tuple(rnd.randrange(256) for _ in range(3)))
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=85)
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()


def _shift(client, tg, day, before, after, area=5):
    uid = str(uuid.uuid4())
    client.post("/api/shifts/start", json={"client_uid": uid, "object_id": 731, "zone_code": "mural",
                                           "started_at": f"2026-11-{day:02d}T09:00:00+05:00", "photo_before": before}, headers=hdr(tg))
    r = client.post("/api/shifts/finish", json={"client_uid": uid, "ended_at": f"2026-11-{day:02d}T19:00:00+05:00", "area_m2": area,
                                                "work_done": "Фон левой стены", "photo_after": after}, headers=hdr(tg))
    assert r.status_code == 200, r.text
    return r.json()["id"]


def _ripe(video=False):
    """Смены «закончили» 20 минут назад — таймер их берёт; свежими (30 дней) считаем по submitted_at.
    video=False — здесь проверяем только фото: видео «до/после» (test_shiftvideo) не требуем."""
    with db.pool.connection() as c:
        c.execute("UPDATE shifts SET submitted_at = now() - interval '20 minutes'" + ("" if video else ", video_req = false"))


def _check(sid):
    with db.pool.connection() as c:
        return c.execute("SELECT * FROM shift_photo_checks WHERE shift_id=%s", (sid,)).fetchone()


def _setup(monkeypatch, answer=None):
    monkeypatch.setattr(photocheck, "load_bytes", lambda did: FakeDrive.store[did]["data"])
    monkeypatch.setattr(settings, "anthropic_key", "k" if answer is not None else "")
    calls = []
    if answer is not None:
        def ask(s, title, imgs):
            calls.append([lbl for lbl, _ in imgs])
            return answer(s) if callable(answer) else answer
        monkeypatch.setattr(photocheck, "_ask", ask)
    return calls


OK = {"photos_ok": True, "photos_issue": "", "same_place": "yes", "place_note": "", "work_visible": "yes", "work_note": "",
      "matches_report": "yes", "report_note": "", "area_seen_m2": 5}


def test_duplicate_photo_flagged_without_claude(client, team, monkeypatch):  # noqa: F811
    _setup(monkeypatch)
    a = _shift(client, 2000, 5, _jpeg(1), _jpeg(2))
    b = _shift(client, 5000, 6, _jpeg(3), _jpeg(2))          # «после» — то же фото, что у саппорта вчера
    c = _shift(client, 2000, 7, _jpeg(2), _jpeg(4))          # вчерашнее «после» = сегодняшнее «до» — так и надо
    _ripe()
    r = photocheck.run()
    assert r["warn"] >= 1, r
    fb = _check(b)
    assert fb["status"] == "warn" and fb["model"] is None
    assert any("совпадает с фото смены P2000" in f["text"] for f in fb["flags"]), fb["flags"]
    assert not any("«до»" in f["text"] for f in _check(c)["flags"]), _check(c)["flags"]
    assert _check(a)["status"] == "ok"                       # первую (оригинал) не помечаем — помечаем того, кто повторил
    # повторный проход ничего не трогает
    assert photocheck.run()["ok"] + photocheck.run()["warn"] == 0


def test_claude_flags_and_bulk_skips_warn(client, team, monkeypatch):  # noqa: F811
    calls = _setup(monkeypatch, lambda s: {**OK, "area_seen_m2": 3} if float(s["area_m2"]) > 10 else OK)
    good = _shift(client, 5000, 8, _jpeg(11), _jpeg(12))
    big = _shift(client, 5000, 9, _jpeg(12), _jpeg(13), area=20)
    _ripe()
    photocheck.run()
    assert _check(good)["status"] == "ok" and _check(good)["model"] == "claude-haiku-5-5"
    fl = _check(big)["flags"]
    assert _check(big)["status"] == "warn" and fl[0]["code"] == "area" and "20 м²" in fl[0]["text"], fl
    assert any("прошлой смены" in lbl for lbl in calls[-1])   # второй смене дали фото прошлой для сравнения места
    # HEAD видит ⚠ в «Ждут оценки»
    rv = client.get("/api/review", headers=hdr(1000)).json()["shifts"]
    pc = {x["id"]: x["photo_check"] for x in rv}
    assert pc[good]["status"] == "ok" and pc[big]["status"] == "warn" and "20 м²" in pc[big]["flags"][0]
    # куратор оценил обе на 5★ — «Утвердить все» берёт только без ⚠
    with db.pool.connection() as c:
        c.execute("UPDATE shifts SET cur_stars=5, cur_at=now() WHERE id IN (%s,%s)", (good, big))
    assert client.post("/api/review/bulk", json={"min_stars": 4}, headers=hdr(1000)).json()["approved"] == 1
    with db.pool.connection() as c:
        st = {r["id"]: r["status"] for r in c.execute("SELECT id, status FROM shifts WHERE id IN (%s,%s)", (good, big)).fetchall()}
    assert st == {good: "approved", big: "submitted"}


def test_extra_photo_rechecks(client, team, monkeypatch):  # noqa: F811
    calls = _setup(monkeypatch, OK)
    sid = _shift(client, 5000, 10, _jpeg(21), _jpeg(22))
    _ripe()
    photocheck.run()
    assert _check(sid)["status"] == "ok" and len(calls) == 1
    uid = client.get("/api/my", headers=hdr(5000)).json()["shifts"][0]["client_uid"]
    assert client.post(f"/api/shifts/by-uid/{uid}/photos", json={"client_uid": str(uuid.uuid4()), "photo": _jpeg(23)},
                       headers=hdr(5000)).status_code == 200
    assert _check(sid)["status"] == "redo"
    photocheck.run()
    assert _check(sid)["status"] == "ok" and len(calls) == 2 and sum("доп. фото" in x.lower() for x in calls[-1]) == 1


def test_claude_down_retries(client, team, monkeypatch):  # noqa: F811
    _setup(monkeypatch, OK)

    def boom(*a):
        raise RuntimeError("overloaded")
    monkeypatch.setattr(photocheck, "_ask", boom)
    sid = _shift(client, 5000, 12, _jpeg(31), _jpeg(32))
    _ripe()
    assert photocheck.run()["error"] == 1
    assert _check(sid)["status"] == "error" and _check(sid)["tries"] == 1
    monkeypatch.setattr(photocheck, "_ask", lambda *a: OK)
    photocheck.run()
    assert _check(sid)["status"] == "ok"


def test_broken_file_flagged(client, team, monkeypatch):  # noqa: F811
    _setup(monkeypatch, OK)
    sid = _shift(client, 5000, 14, _jpeg(41), _jpeg(42))
    with db.pool.connection() as c:
        did = c.execute("SELECT f.drive_id FROM shifts s JOIN files f ON f.id=s.photo_after WHERE s.id=%s", (sid,)).fetchone()["drive_id"]
    FakeDrive.store[did]["data"] = b"not a jpeg"
    _ripe()
    photocheck.run()
    assert _check(sid)["status"] == "warn" and any("«после» не открывается" in f["text"] for f in _check(sid)["flags"])


def test_walls_labeled_and_second_opinion(client, team, monkeypatch):  # noqa: F811
    """HEAD 05.12 «каждый раз ошибается»: стена 2 «до» пустая, «после» расписана — проверка писала «другой зал».
    Фото подписаны по стенам парами; нашла проблему — второе мнение (Sonnet), верим ему."""
    seen = []

    def ask(s, title, imgs, strict=False):
        seen.append((strict, [lbl for lbl, _ in imgs]))
        return OK if strict else {**OK, "same_place": "no", "place_note": "другой зал"}
    monkeypatch.setattr(photocheck, "load_bytes", lambda did: FakeDrive.store[did]["data"])
    monkeypatch.setattr(settings, "anthropic_key", "k")
    monkeypatch.setattr(photocheck, "_ask", ask)
    sid = _shift(client, 5000, 16, _jpeg(61), _jpeg(62))
    uid = client.get("/api/my", headers=hdr(5000)).json()["shifts"][0]["client_uid"]
    for tag, n in (("before", 63), ("after", 64)):
        assert client.post(f"/api/shifts/by-uid/{uid}/wall-photo", json={"client_uid": str(uuid.uuid4()), "wall": 2, "tag": tag, "photo": _jpeg(n)},
                           headers=hdr(5000)).status_code == 200
    assert client.post(f"/api/shifts/by-uid/{uid}/photos", json={"client_uid": str(uuid.uuid4()), "photo": _jpeg(65), "tag": "after"},
                       headers=hdr(5000)).status_code == 200
    _ripe()
    photocheck.run()
    assert [x[0] for x in seen] == [False, True]
    assert seen[0][1][:5] == ["Стена 1 — «до» этой смены:", "Стена 1 — «после» этой смены:", "Стена 2 — «до» этой смены:",
                              "Стена 2 — «после» этой смены:", "Доп. фото «после» этой смены (детали, процесс):"], seen[0][1]
    ch = _check(sid)
    assert ch["status"] == "ok" and ch["model"] == "claude-sonnet-5-5", ch
