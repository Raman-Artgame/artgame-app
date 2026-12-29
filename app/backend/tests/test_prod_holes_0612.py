"""HEAD 06.12 «кабинет производства — сначала проверить на дыры и починить»: лестница продакшна после снятой сдачи и возврата
продакшна, «Мои объекты» куратора после ухода сделки со стадии работ, повтор после этапа «Сдача», «сам вышел на объект»."""
import uuid
from datetime import datetime, timedelta, timezone

from psycopg.types.json import Jsonb

from artgame import db, notify, prodladder, prodnudge
from conftest import hdr
from test_prod_remind import KEYS, _consts, _media
from test_production import JPEG, team  # noqa: F401

SEND = []


def _send(tg, text, *a):
    SEND.append((tg, text))


def _today():
    return datetime.now(notify.TZ).date().isoformat()


def test_undo_done_stops_ladder(client, team):  # noqa: F811
    """Сдачу отметили по ошибке и сняли — лестница не гонит куратора и заморозка снята; отметили снова — лестница с начала."""
    _consts(KEYS)
    SEND.clear()
    client.post("/api/objects/731/gip", json={"person_id": team[3000]}, headers=hdr(1000))
    client.post("/api/objects/731/done", json={"day": _today()}, headers=hdr(3000))
    with db.pool.connection() as c:
        due = c.execute("SELECT prod_due_at FROM objects WHERE id=731").fetchone()["prod_due_at"]
    prodladder.run(_send, lambda o: "№ 731", due + timedelta(hours=73))
    with db.pool.connection() as c:
        assert c.execute("SELECT prod_frozen_at FROM objects WHERE id=731").fetchone()["prod_frozen_at"]
    assert client.post("/api/objects/731/done", json={"day": None}, headers=hdr(3000)).status_code == 200
    with db.pool.connection() as c:
        o = c.execute("SELECT prod_due_at, prod_frozen_at FROM objects WHERE id=731").fetchone()
    assert not o["prod_due_at"] and not o["prod_frozen_at"]
    n = len(SEND)
    assert prodladder.run(_send, lambda o: "№ 731", due + timedelta(hours=100)) == 0 and len(SEND) == n
    # отметили снова — первое напоминание приходит заново (шаги считаются от новой сдачи)
    client.post("/api/objects/731/done", json={"day": _today()}, headers=hdr(3000))
    with db.pool.connection() as c:
        due2 = c.execute("SELECT prod_due_at FROM objects WHERE id=731").fetchone()["prod_due_at"]
    assert prodladder.run(_send, lambda o: "№ 731", due2 + timedelta(hours=1)) == 1 and "загрузите продакшн" in SEND[-1][1]


def test_rejected_production_restarts_ladder(client, team):  # noqa: F811
    """HEAD вернул единственный продакшн — проект снова ждёт его, бонус бригаде за «быстрый» продакшн отменён."""
    _consts(KEYS)
    client.post("/api/objects/731/gip", json={"person_id": team[3000]}, headers=hdr(1000))
    fid = _media(731, team[3000])
    client.post("/api/objects/731/done", json={"day": _today()}, headers=hdr(3000))
    with db.pool.connection() as c:
        assert c.execute("SELECT prod_got_at FROM objects WHERE id=731").fetchone()["prod_got_at"]
        assert c.execute("SELECT count(*) AS n FROM prod_bonus WHERE object_id=731 AND status='recorded'").fetchone()["n"]
    assert client.post(f"/api/media/{fid}/review", json={"approve": False, "note": "темно"}, headers=hdr(1000)).status_code == 200
    with db.pool.connection() as c:
        o = c.execute("SELECT prod_got_at, prod_due_at FROM objects WHERE id=731").fetchone()
        assert not o["prod_got_at"] and o["prod_due_at"]
        assert c.execute("SELECT count(*) AS n FROM prod_bonus WHERE object_id=731 AND status='recorded'").fetchone()["n"] == 0
        assert prodladder.state(c, 731)["waiting"]
    SEND.clear()
    assert prodladder.run(_send, lambda o: "№ 731", o["prod_due_at"] + timedelta(hours=1)) == 1 and "загрузите продакшн" in SEND[-1][1]


def test_reports_upload_does_not_stop_ladder(client, team):  # noqa: F811
    """Файл, который ещё ждёт куратора (или подобран Claude), лестницу не останавливает."""
    _consts(KEYS)
    client.post("/api/objects/731/gip", json={"person_id": team[3000]}, headers=hdr(1000))
    client.post("/api/objects/731/done", json={"day": _today()}, headers=hdr(3000))
    _media(731, team[2000], gip_ok=False)
    with db.pool.connection() as c:
        assert prodladder.arrived(c, 731) == 0
        assert not c.execute("SELECT prod_got_at FROM objects WHERE id=731").fetchone()["prod_got_at"]


def test_gip_today_keeps_object_after_stage(client, team):  # noqa: F811
    """Сделку перевели дальше «Выполнения проекта» — объект у куратора остаётся, пока ждёт продакшн."""
    client.post("/api/objects/731/gip", json={"person_id": team[3000]}, headers=hdr(1000))
    client.post("/api/objects/731/done", json={"day": _today()}, headers=hdr(3000))
    with db.pool.connection() as c:
        c.execute("UPDATE objects SET bitrix_stage='UC_PAY', status='active' WHERE id=731")
    d = client.get("/api/gip/today", headers=hdr(3000)).json()
    o = next(x for x in d["objects"] if x["id"] == 731)
    assert any(t["key"] == "prod" for t in o["todo"]) and not any(t["key"] == "crew" for t in o["todo"])
    with db.pool.connection() as c:   # продакшн пришёл — дел нет, объект уходит из списка
        c.execute("UPDATE objects SET prod_got_at=now() WHERE id=731")
    assert all(x["id"] != 731 for x in client.get("/api/gip/today", headers=hdr(3000)).json()["objects"])


def _handover_shift(pid, hours_ago):
    with db.pool.connection() as c:
        c.execute("""INSERT INTO shifts (client_uid, person_id, object_id, zone_code, started_at, ended_at, status, role_code, stage)
                     VALUES (%s, %s, 731, 'mural', now() - %s * interval '1 hour' - interval '8 hours', now() - %s * interval '1 hour',
                             'submitted', 'artist', 'detail,handover')""", (str(uuid.uuid4()), pid, hours_ago, hours_ago))


def test_handover_without_done_repeats(client, team):  # noqa: F811
    """Этап «Сдача» закрыт, «Работы сданы» нет: в «Моих объектах» — горит; через сутки — повтор куратору, через двое — HEAD."""
    _consts(KEYS)
    client.post("/api/objects/731/gip", json={"person_id": team[3000]}, headers=hdr(1000))
    _handover_shift(team[5000], 1)
    o = next(x for x in client.get("/api/gip/today", headers=hdr(3000)).json()["objects"] if x["id"] == 731)
    assert any(t["key"] == "done" and t["hot"] for t in o["todo"])
    SEND.clear()
    now = datetime.now(timezone.utc)
    assert prodnudge.handover_wait(_send, now) == 0
    assert prodnudge.handover_wait(_send, now + timedelta(hours=24)) == 1 and SEND[-1][0] == 3000 and "не отмечено" in SEND[-1][1]
    assert prodnudge.handover_wait(_send, now + timedelta(hours=30)) == 0                  # повтор — один раз
    n = len(SEND)
    assert prodnudge.handover_wait(_send, now + timedelta(hours=48)) == 0 and len(SEND) == n   # HEAD — в «Сводке недели» (29.12)
    client.post("/api/objects/731/done", json={"day": _today()}, headers=hdr(3000))
    assert prodnudge.handover_wait(_send, now + timedelta(hours=100)) == 0


def test_self_join_tells_curator_and_head_over_limit(client, team):  # noqa: F811
    """Художник сам вышел на объект — куратору."""
    with db.pool.connection() as c:
        c.execute("INSERT INTO kp_agreed (deal_id, total, data, agreed_by) VALUES (731, 1, %s, %s)", (Jsonb({"crew": 1}), team[3000]))
    client.post("/api/objects/731/gip", json={"person_id": team[3000]}, headers=hdr(1000))
    start = {"client_uid": str(uuid.uuid4()), "object_id": 731, "zone_code": "mural",
             "started_at": datetime.now(timezone.utc).isoformat(), "photo_before": JPEG}
    assert client.post("/api/shifts/start", json=start, headers=hdr(5000)).status_code == 200
    SEND.clear()
    assert prodnudge.crew_self(_send) == 1
    assert {tg for tg, _ in SEND} == {3000}   # HEAD — в «Сводке недели» (29.12)
    assert any(tg == 3000 and "P5000 сам вышел" in t and "в команде 2 из 1" in t for tg, t in SEND)
    assert prodnudge.crew_self(_send) == 0   # один раз
