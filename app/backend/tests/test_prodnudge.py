"""HEAD 01.12 «Да все добавляем»: производство не молчит — забытая смена, неоценённые смены, этап «Сдача», сумма за смену."""
import uuid
from datetime import datetime, timedelta, timezone

from psycopg.types.json import Jsonb

from artgame import db, notify, prodnudge
from conftest import hdr
from test_files import JPEG
from test_production import VALS, team  # noqa: F401


def _consts(extra: dict):
    with db.pool.connection() as c:
        c.execute("INSERT INTO constants_versions (checksum, values) VALUES (%s, %s)",
                  ("n", Jsonb({k: {"value": str(v), "status": "Утверждено", "who": "head"} for k, v in {**VALS, **extra}.items()})))


def _start(client, tg, at):
    uid = str(uuid.uuid4())
    r = client.post("/api/shifts/start", json={"client_uid": uid, "object_id": 731, "zone_code": "mural", "started_at": at.isoformat(), "photo_before": JPEG}, headers=hdr(tg))
    assert r.status_code == 200, r.text
    return uid


def test_open_shift_rate_wait_handover_and_pay(client, team, monkeypatch):  # noqa: F811
    sent = []
    monkeypatch.setattr(notify, "SEND", lambda tg, text, *a: sent.append((tg, text)))
    client.post("/api/objects/731/gip", json={"person_id": team[3000]}, headers=hdr(1000))
    now = datetime.now(timezone.utc)
    uid = _start(client, 5000, now - timedelta(hours=15))
    send = lambda tg, text, *a: sent.append((tg, text))  # noqa: E731
    # 1. ключа в «Значениях» нет — не напоминаем; есть — один раз
    assert prodnudge.open_shifts(send, notify._title, now) == 0
    _consts({prodnudge.K_OPEN: 14, "pay.artist.shift": 15000})
    assert prodnudge.open_shifts(send, notify._title, now) == 1 and prodnudge.open_shifts(send, notify._title, now) == 0
    assert sent[-1][0] == 5000 and "идёт уже 15 ч" in sent[-1][1]
    # 3. закрыл этап «Сдача» — куратору «объект сдан?», один раз
    r = client.post("/api/shifts/finish", json={"client_uid": uid, "ended_at": now.isoformat(), "area_m2": 5, "work_done": "Сдали стену",
                                                 "photo_after": JPEG, "stages": ["handover", "paint"]}, headers=hdr(5000))
    assert r.status_code == 200, r.text
    with db.pool.connection() as c:   # несколько этапов за смену (Грузков 03.12): по порядку работ, через запятую
        assert c.execute("SELECT stage FROM shifts WHERE client_uid=%s", (uid,)).fetchone()["stage"] == "paint,handover"
        from artgame import promo
        st = {x["key"]: x["done"] for x in promo.progress(c, 731, None)["stages"]}
        assert st["paint"] and st["handover"] and st["prep"]   # прогресс объекта видит оба, ранние — тоже закрыты
    assert sent[-1][0] == 3000 and "закрыл этап «Сдача»" in sent[-1][1] and "Работы сданы" in sent[-1][1]
    # 2. вечером куратору — «ждут оценки», раз в день; днём — нет
    day = datetime(2026, 12, 1, 12, 0, tzinfo=notify.TZ)
    assert prodnudge.rate_wait(send, day) == 0
    eve = day.replace(hour=19, minute=30)
    assert prodnudge.rate_wait(send, eve) == 1 and prodnudge.rate_wait(send, eve) == 0
    assert sent[-1][0] == 3000 and "смен 1" in sent[-1][1]
    # 4. принятая смена — в «Мои смены» сумма, как в ФОТ
    my = client.get("/api/my", headers=hdr(5000)).json()
    assert "pay" not in my["shifts"][0]
    sid = my["shifts"][0]["id"]
    with db.pool.connection() as c:
        c.execute("UPDATE shifts SET status='approved' WHERE id=%s", (sid,))
    my = client.get("/api/my", headers=hdr(5000)).json()
    assert my["shifts"][0]["pay"] > 0 and my["weekly"] is False
