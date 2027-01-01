"""Быстрая проверка смен (HEAD 27.12): что утверждается пачкой, что смотреть по одной; одна оценка на пачку."""
from psycopg.types.json import Jsonb

from artgame import db
from conftest import hdr
from test_finance import setup, uid


def _shift(client, tg, day, hours=10):
    r = client.post("/api/shifts", json={"client_uid": uid(), "object_id": 731, "zone_code": "mural", "started_at": f"2026-11-{day:02d}T06:00:00+05:00",
                                         "ended_at": f"2026-11-{day:02d}T{6 + hours:02d}:00:00+05:00"}, headers=hdr(tg))
    assert r.status_code == 200, r.text
    return r.json()["id"]


def _checked(sid, *codes):
    with db.pool.connection() as c:
        c.execute("""INSERT INTO shift_photo_checks (shift_id, status, flags, checked_at) VALUES (%s,%s,%s,now())
                     ON CONFLICT (shift_id) DO UPDATE SET status=excluded.status, flags=excluded.flags""",
                  (sid, "warn" if codes else "ok", Jsonb([{"code": k, "text": f"текст {k}"} for k in codes])))


def _quick(client):
    return {x["id"]: x["quick"] for x in client.get("/api/review", headers=hdr(1000)).json()["shifts"]}


def _row(sid):
    with db.pool.connection() as c:
        return c.execute("SELECT status, cur_stars, cur_by, cur_note FROM shifts WHERE id=%s", (sid,)).fetchone()


def test_split_and_pack(client, monkeypatch):
    setup(client, monkeypatch)   # 3000 — Главный (его смены сразу у HEAD), 2000 — младший
    ok, novideo, dup, long_, fresh = [_shift(client, 3000, d, h) for d, h in ((3, 10), (4, 10), (5, 10), (6, 13), (7, 10))]
    junior, rated, low = [_shift(client, 2000, d) for d in (3, 4, 5)]
    _checked(ok)
    _checked(novideo, "video")
    _checked(dup, "dup", "video")
    for s in (long_, junior, rated, low):
        _checked(s)
    with db.pool.connection() as c:
        c.execute("UPDATE shifts SET time_edited=true WHERE id=%s", (ok,))
        c.execute("UPDATE shifts SET cur_at=now(), cur_stars=5, cur_note='чисто' WHERE id=%s", (rated,))
        c.execute("UPDATE shifts SET cur_at=now(), cur_stars=3 WHERE id=%s", (low,))
    q = _quick(client)
    assert q[ok] == {"pack": True, "why": [], "notes": ["время поправлено"]}
    assert q[novideo]["pack"] and q[novideo]["notes"] == ["нет видео"]
    assert q[dup]["why"] == ["Фото: текст dup"]
    assert q[long_]["why"] == ["Смена дольше 12 ч: 13 ч"]
    assert q[fresh]["why"] == ["Фото ещё не проверены"]
    assert q[junior] is None                                   # сотрудника сначала оценивает куратор
    assert q[rated]["pack"] and q[low]["why"] == ["Куратор поставил 3★"]

    every = [ok, novideo, dup, long_, fresh, junior, rated, low]
    send = lambda tg, **b: client.post("/api/review/shifts/pack", json=b, headers=hdr(tg))  # noqa: E731
    assert send(3000, ids=every, stars=4).status_code == 403
    assert send(1000, ids=every).status_code == 400            # Главному звёзды обязательны
    assert send(1000, ids=every, stars=2).status_code == 422   # 1–2★ — по одной, с комментарием
    assert _row(ok)["status"] == "submitted"
    r = send(1000, ids=every, stars=4).json()
    assert r["approved"] == 3 and r["left"] == 5               # лишнее, что прислали, осталось на проверке
    assert _row(ok)["status"] == "approved" and _row(ok)["cur_stars"] == 4 and _row(ok)["cur_by"]
    assert _row(rated)["cur_stars"] == 5 and _row(rated)["cur_note"] == "чисто"   # оценка куратора цела
    assert {_row(s)["status"] for s in (dup, long_, fresh, junior, low)} == {"submitted"}
    assert send(1000, ids=[ok], stars=5).json()["approved"] == 0 and _row(ok)["cur_stars"] == 4


def test_curator_does_not_see_split(client, monkeypatch):
    setup(client, monkeypatch)
    s = _shift(client, 2000, 3)
    rows = client.get("/api/review", headers=hdr(3000)).json()["shifts"]
    assert [x["id"] for x in rows] == [s] and "quick" not in rows[0]
