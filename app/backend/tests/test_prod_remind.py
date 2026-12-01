"""HEAD 30.11 «какие рычаги давления для кураторов ГИП, которые вовремя не скидывают продакшн… Давай попробуем такую механику»:
сдачу отмечают и без продакшна, дальше лестница куратору ГИП (сразу → повтор, плашка у МОП → HEAD → заморозка его смен на объекте),
загрузку бригады подтверждает куратор, быстрый продакшн — бонус бригаде (запись)."""
import uuid
from datetime import datetime, timedelta, timezone

from psycopg.types.json import Jsonb

from artgame import db, finance, notify, prodladder
from conftest import hdr
from test_production import VALS, Copying, team  # noqa: F401

KEYS = {"prod.remind.repeat_h": 24, "prod.remind.head_h": 48, "prod.freeze_h": 72, "prod.bonus.hours": 24, "prod.bonus.caps": 50}


def _consts(extra: dict):
    with db.pool.connection() as c:
        c.execute("INSERT INTO constants_versions (checksum, values) VALUES (%s, %s)",
                  ("p", Jsonb({k: {"value": str(v), "status": "Утверждено", "who": "head"} for k, v in {**VALS, **extra}.items()})))


def _media(oid: int, by: int, gip_ok=None) -> int:
    with db.pool.connection() as c:
        return c.execute("""INSERT INTO files (client_uid, object_id, kind, name, mime, drive_id, status, uploaded_by, media_type, review, gip_ok)
                            VALUES (%s, %s, 'media', 'после.jpg', 'image/jpeg', 'drv', 'ready', %s, 'photo', 'pending', %s) RETURNING id""",
                         (str(uuid.uuid4()), oid, by, gip_ok)).fetchone()["id"]


def test_ladder_freeze_and_crew_upload(client, team, monkeypatch):  # noqa: F811
    _consts(KEYS)
    sent = []
    send = lambda tg, text, *a: sent.append((tg, text))  # noqa: E731
    title = lambda o: f"№ {o['id']}"  # noqa: E731
    client.post("/api/objects/731/gip", json={"person_id": team[3000]}, headers=hdr(1000))
    client.post("/api/objects/731/crew", json={"person_id": team[2000]}, headers=hdr(3000))
    # у куратора смена на объекте, HEAD её утвердил
    with db.pool.connection() as c:
        c.execute("""INSERT INTO shifts (client_uid, person_id, object_id, zone_code, started_at, ended_at, status, role_code)
                     VALUES (%s, %s, 731, 'mural', now() - interval '1 day 10 hours', now() - interval '1 day', 'approved', 'lead_artist')""",
                  (str(uuid.uuid4()), team[3000]))
    # шаг «Сдано» подсказывает, что делать; сдачу ГИП отмечает и без продакшна (меняет 24.11)
    step = next(s for s in client.get("/api/deals/731/path", headers=hdr(1000)).json()["steps"] if s["key"] == "handed")
    assert "любой из бригады" in step["detail"]
    today = datetime.now(notify.TZ).date().isoformat()
    assert client.post("/api/objects/731/done", json={"day": today}, headers=hdr(3000)).status_code == 200
    with db.pool.connection() as c:
        due = c.execute("SELECT prod_due_at FROM objects WHERE id=731").fetchone()["prod_due_at"]
    assert due
    assert prodladder.run(send, title, due + timedelta(hours=1)) == 1 and sent[-1][0] == 3000 and "загрузите продакшн" in sent[-1][1]
    assert "Как снять: " in sent[-1][1]   # подсказка, как делать продакшн (HEAD 30.11)
    assert prodladder.run(send, title, due + timedelta(hours=2)) == 0          # тот же шаг второй раз не шлём
    with db.pool.connection() as c:
        assert not prodladder.state(c, 731, due + timedelta(hours=2))["late"]
        assert prodladder.state(c, 731, due + timedelta(hours=25))["late"]   # МОП видит «ждём продакшн от …»
    prodladder.run(send, title, due + timedelta(hours=25))
    assert "МОП видит" in sent[-1][1]
    prodladder.run(send, title, due + timedelta(hours=49))
    assert any(tg == 1000 and "48 ч после сдачи" in t for tg, t in sent)    # HEAD
    prodladder.run(send, title, due + timedelta(hours=73))
    assert "заморожены" in sent[-1][1]
    ym = (datetime.now(notify.TZ) - timedelta(days=1, hours=10)).strftime("%Y-%m")   # месяц смены куратора (1-го числа — прошлый)

    def lines(pid):
        with db.pool.connection() as c:
            finance.compute(c, ym, {"id": team[3000]})
            return {(r["kind"], r["status"]) for r in c.execute(
                """SELECT a.kind, a.status FROM fin_accruals a JOIN fin_payees f ON f.id=a.payee_id
                   WHERE a.period=%s AND f.person_id=%s AND a.status IN ('active','pending')""", (ym, pid)).fetchall()}
    got = lines(team[3000])
    assert ("prod_hold", "pending") in got and ("piece", "active") not in got   # смена куратора заморожена
    # саппорт из бригады загрузил фото — ждёт куратора; закрытие лестницы — только после «Подтвердить»
    fid = _media(731, team[2000], gip_ok=False)
    prodladder.run(send, title, due + timedelta(hours=74))
    with db.pool.connection() as c:
        assert prodladder.state(c, 731)["waiting"] and prodladder.state(c, 731)["wait_gip"] == 1
    assert client.post(f"/api/files/{fid}/gip-ok", headers=hdr(2000)).status_code == 403
    with db.pool.connection() as c:   # «Подтвердить» жмут по-настоящему сейчас — сдвигаем сдачу на 74 ч назад
        c.execute("UPDATE objects SET prod_due_at = prod_due_at - interval '74 hours' WHERE id=731")
    r = client.post(f"/api/files/{fid}/gip-ok", headers=hdr(3000)).json()
    assert r["ok"] and r["bonus"] == 0                                         # позже 24 ч — бонуса нет
    with db.pool.connection() as c:
        o = c.execute("SELECT prod_got_at, prod_frozen_at FROM objects WHERE id=731").fetchone()
    assert o["prod_got_at"] and not o["prod_frozen_at"]
    got = lines(team[3000])
    assert ("piece", "active") in got and ("prod_hold", "pending") not in got


def test_fast_production_bonus_to_crew(client, team):  # noqa: F811
    _consts(KEYS)
    client.post("/api/objects/731/gip", json={"person_id": team[3000]}, headers=hdr(1000))
    client.post("/api/objects/731/crew", json={"person_id": team[2000]}, headers=hdr(3000))
    _media(731, team[3000])                                                    # куратор загрузил ещё до сдачи
    today = datetime.now(notify.TZ).date().isoformat()
    client.post("/api/objects/731/done", json={"day": today}, headers=hdr(3000))
    with db.pool.connection() as c:
        rows = c.execute("SELECT person_id, caps FROM prod_bonus WHERE object_id=731 ORDER BY person_id").fetchall()
        assert {r["person_id"] for r in rows} == {team[3000], team[2000]} and all(float(r["caps"]) == 50 for r in rows)
        assert not prodladder.state(c, 731)["waiting"]


def test_no_keys_only_first_reminder(client, team):  # noqa: F811
    """Ключей в «Значениях» нет — только первое напоминание, ни плашки, ни HEAD, ни заморозки (константы не вшиваем)."""
    sent = []
    client.post("/api/objects/731/gip", json={"person_id": team[3000]}, headers=hdr(1000))
    client.post("/api/objects/731/done", json={"day": datetime.now(notify.TZ).date().isoformat()}, headers=hdr(3000))
    due = datetime.now(timezone.utc)
    for h in (1, 30, 60, 100):
        prodladder.run(lambda tg, t, *a: sent.append((tg, t)), lambda o: "x", due + timedelta(hours=h))
    assert len(sent) == 1
    with db.pool.connection() as c:
        assert not c.execute("SELECT prod_frozen_at FROM objects WHERE id=731").fetchone()["prod_frozen_at"]
        assert not prodladder.state(c, 731, due + timedelta(hours=100))["late"]
    assert notify.prod_remind(datetime(2026, 11, 30, 23, 0, tzinfo=notify.TZ)) == 0   # ночью не пишем


def test_no_curator_reminds_mop_and_head(client, team):  # noqa: F811
    """HEAD 01.12 (сделка 1671): куратора ГИП нет — про продакшн напоминаем МОП сделки и HEAD, а не в пустоту."""
    _consts(KEYS)
    mop = client.post("/api/register", json={"full_name": "МОП"}, headers=hdr(7100)).json()["id"]
    client.post(f"/api/people/{mop}", json={"role_code": "mop"}, headers=hdr(1000))
    with db.pool.connection() as c:
        c.execute("UPDATE people SET bitrix_user_id=77 WHERE id=%s", (mop,))
        c.execute("UPDATE objects SET mop_bx_id=77, gip_person_id=NULL, gip2_person_id=NULL, prod_due_at=now() WHERE id=731")
    sent = []
    due = datetime.now(timezone.utc)
    for h in (1, 30):
        prodladder.run(lambda tg, t, *a: sent.append((tg, t)), lambda o: "№ 731", due + timedelta(hours=h))
    assert sorted(tg for tg, _ in sent) == [1000, 1000, 7100, 7100] and all("куратора ГИП на объекте нет" in t for _, t in sent)
