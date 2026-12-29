"""«Сводка недели» HEAD (29.12): МОП с фактами и рекомендациями, объекты, одно сообщение в понедельник."""
from datetime import date, datetime, timedelta

import pytest

from artgame import bx, db, digest, leads, notify, salesdesk
from artgame.config import settings
from conftest import hdr
from test_bx import bxc  # noqa: F401

TZ = notify.TZ
WEEK = date(2026, 12, 21)


def week(**kw):
    return {"leads": 5, "deals": 2, "won": 0, "won_sum": 0, "lost": 0, "lost_sum": 0, "calls": 9, "missed": 0, "lost_items": [], "waits": 0,
            "answered": 0, "slow": 0, "reply_med": None, "kp": 0, "kp_sum": 0.0, "outside": 0, **kw}


def mop(w=None, name="Ануар Минкеев", **now):
    return {"name": name, "week": week(**(w or {})), "prev": week(), "now": {"fail": [], "wait": [], "empty": [], **now}}


def row(i, text, tag="продажи"):
    return {"entity": "deal", "id": i, "title": "Кафе", "text": text, "tag": tag}


def test_last_week():
    assert digest.last_week(date(2026, 12, 28)) == WEEK == digest.last_week(date(2027, 1, 3))
    assert digest.last_week(date(2027, 1, 4)) == date(2026, 12, 28)


def test_advice_from_facts_only():
    assert digest.advise(mop(), 30, 24) == []                                        # всё ровно — советов нет
    none = {k: None for k in ("leads", "deals", "won", "lost", "calls", "missed")}
    assert digest.advise(mop(none), 30, 24) == []                                    # Битрикс не ответил — не додумываем
    a = digest.advise(mop({"waits": 6, "slow": 2, "reply_med": 48, "leads": 7, "calls": 3, "deals": 0},
                          fail=[row(1, "клиент ждёт ответа в WhatsApp · 30 ч"), row(2, "обещал вернуться 20.12 — не вернулся"), row(3, "эскиз просрочен", "дизайн")]), 30, 24)
    assert a[0]["level"] == "bad" and "1 клиент ждёт дольше 24 ч" in a[0]["why"] and [x["id"] for x in a[0]["items"]] == [1]
    why = " | ".join(x["why"] for x in a)
    assert "1 обещание просрочено" in why and "2 из 6 клиентов, обычно 48 мин" in why
    assert "новых лидов 7, исходящих звонков 3" in why and "новых сделок ни одной" in why
    lost = [{"entity": "deal", "id": 5, "title": "Школа", "amount": 300000, "reason": "", "cause": "mop"},
            {"entity": "deal", "id": 6, "title": "Гараж", "amount": 100000, "reason": "Дорого", "cause": None}]
    a = digest.advise(mop({"lost": 2, "lost_items": lost}), 30, 24)
    assert [(x["level"], x["items"][0]["id"]) for x in a] == [("bad", 5), ("warn", 6)] and "300 000 ₸" in a[0]["why"]


def test_team_advice():
    busy = mop(fail=[row(i, "клиент ждёт") for i in range(6)])
    assert "Новые лиды на время перевести на другого менеджера (Анна)" in digest._team([busy, mop(name="Анна Тарапата")])[0]["do"]
    assert digest._team([busy]) == []                                                # один менеджер — сравнивать не с кем


@pytest.fixture
def world(bxc, monkeypatch):  # noqa: F811
    c, ids = bxc
    c.post(f"/api/people/{ids[6000]}", json={"bitrix_user_id": 4565}, headers=hdr(1000))
    monkeypatch.setattr(settings, "head_tg_id", 1000)
    asked = []

    def read_all(m, p, fresh=False):
        f = p["filter"]
        asked.append((m, f))
        cur = any(str(x).startswith("2026-12-21") for k, x in f.items() if k.startswith(">="))
        if m == "crm.lead.list":
            return [{"ID": str(i), "ASSIGNED_BY_ID": "4565", "STATUS_ID": "VAC" if i == 1 else "NEW"} for i in range(1, 7 if cur else 3)]
        if m == "crm.activity.list":
            return [{"ID": "1", "RESPONSIBLE_ID": "4565", "DIRECTION": "2"}, {"ID": "2", "RESPONSIBLE_ID": "4565", "DIRECTION": "1", "SETTINGS": {"MISSED_CALL": True}}]
        if f.get("STAGE_SEMANTIC_ID") == "S":
            return [{"ID": "900", "TITLE": "900 · Кафе", "OPPORTUNITY": "500000", "ASSIGNED_BY_ID": "4565"}] if cur else []
        if f.get("STAGE_SEMANTIC_ID") == "F":
            return [{"ID": "901", "TITLE": "901 · Гараж", "OPPORTUNITY": "200000", "ASSIGNED_BY_ID": "4565"},
                    {"ID": "902", "TITLE": "902 · Чужая", "OPPORTUNITY": "200000", "ASSIGNED_BY_ID": "77"}]
        return []
    monkeypatch.setattr(bx, "read_all", read_all)
    monkeypatch.setattr(leads, "statuses", lambda: {"VAC": {"name": "Вакансии Астана"}, "NEW": {"name": "Новый"}})
    monkeypatch.setattr(bx, "users", lambda: [{"id": 4565, "name": "Ануар Минкеев"}])
    monkeypatch.setattr(bx, "month", lambda p: {"managers": [{"id": 4565, "count": 1, "net": 431034, "step": 0, "next": {"step": 1, "from": 2000000, "left": 1568966}}]})
    monkeypatch.setattr(salesdesk, "build", lambda p, ym=None: {"fail": [{**row(1749, "клиент ждёт ответа в WhatsApp · 26 ч"), "mop": "Ануар Минкеев", "side": ""}],
                                                               "wait": [], "empty": [], "fail_hours": 24, "warn": ""})
    monkeypatch.setattr(digest, "last_week", lambda today=None: WEEK)
    t = lambda h, m=0: datetime(2026, 12, 22, h, m, tzinfo=TZ)  # noqa: E731
    with db.pool.connection() as conn:
        for sid, a, b, by in ((1, t(12), t(12, 10), "Ануар"), (2, t(13), t(14), "Ануар"), (3, t(13), t(13, 5), "диалог закрыт")):
            conn.execute("INSERT INTO hot_waits (session_id, entity, entity_id, bx_user, since, opened_at, answered_at, answered_by) VALUES (%s,'lead',%s,4565,%s,%s,%s,%s)",
                         (sid, sid, a, a, b, by))
    return c, ids, asked


def test_digest_api_and_store(world):
    c, ids, asked = world
    assert c.get("/api/head/digest", headers=hdr(6000)).status_code == 403          # МОП оценок не видит
    d = c.get("/api/head/digest", headers=hdr(1000)).json()
    assert d["span"] == "21.12–27.12" and d["warn"] == ""
    m = next(x for x in d["mops"] if x["id"] == 4565)
    w = m["week"]
    assert (w["leads"], m["prev"]["leads"]) == (5, 1)                                # соискатель не считается
    assert (w["won"], w["won_sum"], w["lost"], w["lost_sum"], w["calls"], w["missed"]) == (1, 500000, 1, 200000, 1, 1)
    assert (w["waits"], w["answered"], w["slow"], w["reply_med"]) == (2, 2, 1, 35)    # закрытый диалог не в счёт
    assert m["verdict"] == "нужен разговор" and m["advice"][0]["items"][0]["id"] == 1749 and m["month"]["next"]["left"] == 1568966
    n = len(asked)
    assert c.get("/api/head/digest", headers=hdr(1000)).json()["mops"] == d["mops"] and len(asked) == n   # второй раз — из базы
    assert c.get("/api/head/digest?fresh=1", headers=hdr(1000)).status_code == 200 and len(asked) > n
    assert c.get("/api/head/digest?week=2026-12-22", headers=hdr(1000)).status_code == 400
    assert c.get("/api/head/digest?week=2026-12-14", headers=hdr(1000)).status_code == 404


def test_source_down_not_zero_and_not_stored(world, monkeypatch):
    c, ids, asked = world
    ok = bx.read_all
    monkeypatch.setattr(bx, "read_all", lambda m, p, fresh=False: (_ for _ in ()).throw(RuntimeError("down")) if m == "crm.lead.list" else ok(m, p))
    d = c.get("/api/head/digest", headers=hdr(1000)).json()
    assert d["warn"] == "лиды" and d["mops"][0]["week"]["leads"] is None and d["mops"][0]["week"]["won"] == 1
    with db.pool.connection() as conn:
        assert conn.execute("SELECT count(*) AS n FROM head_digests").fetchone()["n"] == 0


def test_monday_bot_once_owner_only(world):
    c, ids, asked = world
    out = []
    send = lambda tg, text, rows=None: out.append((tg, text, rows))  # noqa: E731
    mon = datetime(2026, 12, 28, 9, 5, tzinfo=TZ)
    assert digest.remind(send, mon.replace(hour=8)) == 0 and digest.remind(send, mon + timedelta(days=1)) == 0
    assert digest.remind(send, mon) == 1 and digest.remind(send, mon.replace(hour=11)) == 0
    tg, text, rows = out[0]
    assert len(out) == 1 and tg == 1000 and rows[0][0]["web_app"]["url"].endswith("/?go=digest")
    assert "Сводка недели 21.12–27.12" in text and "нужен разговор" in text and "Объекты" in text and len(text) < 4096


def test_objects_section(world):
    c, ids, asked = world
    with db.pool.connection() as conn:
        o = digest.objects(conn)
    assert set(o) == {"over", "handover", "prod", "staff", "sales_expenses"}
