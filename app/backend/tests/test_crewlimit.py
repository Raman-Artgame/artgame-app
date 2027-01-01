"""Лимит людей на объекте (HEAD 30.11): лимит из согласованного КП, сверх — «Нужно больше» и решение HEAD."""
import pytest
from psycopg.types.json import Jsonb

from artgame import db
from conftest import hdr
from test_dual_role import _shift
from test_production import VALS, Copying, team  # noqa: F401


def _kp(crew, shifts, head_id):
    with db.pool.connection() as conn:
        conn.execute("INSERT INTO kp_agreed (deal_id, total, data, agreed_by) VALUES (731, 500000, %s, %s)",
                     (Jsonb({"crew": crew, "shifts": shifts}), head_id))


def test_crew_limit_and_more(client, team, monkeypatch):  # noqa: F811
    lead, a, b = team[3000], team[5000], team[2000]
    c = client.post("/api/register", json={"full_name": "Третий"}, headers=hdr(7600)).json()["id"]
    client.post(f"/api/people/{c}", json={"role_code": "artist", "zones": ["mural"]}, headers=hdr(1000))
    client.post("/api/objects/731/gip", json={"person_id": lead}, headers=hdr(1000))
    put = lambda who, tg=3000: client.post("/api/objects/731/crew", json={"person_id": who}, headers=hdr(tg))  # noqa: E731
    # нормы нет — лимита нет, ничего не блокируем
    assert client.get("/api/objects/731/crew", headers=hdr(3000)).json()["limit"]["limit"] is None
    assert put(a).status_code == 200
    _kp(2, 1, lead)
    assert put(b).json()["limit"] == {**put(b).json()["limit"], "limit": 2, "used": 2, "free": 0}
    assert put(b).status_code == 200                                  # уже стоит — повтор не считается
    r = put(c)
    assert r.status_code == 409 and "Лимит людей на объекте: 2" in r.json()["detail"]
    # «Нужно больше»: причина обязательна, один запрос за раз, художник не просит
    more = lambda body, tg=3000: client.post("/api/objects/731/crew-more", json=body, headers=hdr(tg))  # noqa: E731
    assert more({"n": 1, "reason": "да"}).status_code == 422
    assert more({"n": 1, "reason": "Срок сдвинули на два дня раньше"}, 5000).status_code == 403
    mid = more({"n": 1, "reason": "Срок сдвинули на два дня раньше"}).json()["id"]
    assert more({"n": 1, "reason": "Ещё раз то же самое"}).status_code == 409
    p = client.get("/api/head/pulse", headers=hdr(1000)).json()
    assert [(x["object_id"], x["n"], x["limit"], x["used"]) for x in p["crew_more"]] == [(731, 1, 2, 2)]
    assert client.get("/api/objects/731/crew", headers=hdr(3000)).json()["limit"]["ask"]["n"] == 1
    # решает только HEAD; отказ — с причиной
    dec = lambda body, tg=1000: client.post(f"/api/crew-more/{mid}/decide", json=body, headers=hdr(tg))  # noqa: E731
    assert dec({"approve": True}, 3000).status_code == 403
    assert dec({"approve": False}).status_code == 400
    assert dec({"approve": True}).json()["limit"]["limit"] == 3
    assert dec({"approve": True}).status_code == 409
    assert put(c).json()["limit"]["free"] == 0
    assert client.get("/api/head/pulse", headers=hdr(1000)).json()["crew_more"] == []
    # HEAD ставит без лимита
    extra = client.post("/api/register", json={"full_name": "Пятый"}, headers=hdr(7700)).json()["id"]
    client.post(f"/api/people/{extra}", json={"role_code": "artist", "zones": ["mural"]}, headers=hdr(1000))
    assert put(extra).status_code == 409 and put(extra, 1000).status_code == 200
    # перерасход смен: норма 1, отработано 2 — строка на Пульте, смены не блокируются
    from datetime import date, timedelta   # не 3–4 ноября: перерасход смотрит смены за 30 дней (тест упал 04.12)
    _shift(client, 5000, "mural", date.today() - timedelta(days=3))
    _shift(client, 2000, "mural", date.today() - timedelta(days=2))
    # отменённая смена — не работа: в перерасход не входит (HEAD 01.01.2027, YAKUZA 9,2 вместо 4,4)
    _shift(client, 2000, "mural", date.today() - timedelta(days=4))
    from artgame import db
    with db.pool.connection() as conn:
        conn.execute("UPDATE shifts SET status='cancelled' WHERE id=(SELECT max(id) FROM shifts WHERE object_id=731)")
    over = client.get("/api/head/pulse", headers=hdr(1000)).json()["shifts_over"]
    assert [x["id"] for x in over] == [731] and "смен 2 из 1" in over[0]["title"]
    assert client.get("/api/objects/731/crew", headers=hdr(3000)).json()["limit"]["shifts"] == {"norm": 1.0, "done": 2, "hours": 20.0, "per": 10.0, "over": True}
    # HEAD 01.12: решение прямо на Пульте — спросить куратора ГИП или принять перерасход
    assert (over[0]["norm"], over[0]["done"], over[0]["over"], over[0]["gips"]) == (1.0, 2, 1.0, ["P3000"])
    from artgame import gip as gipmod
    asked = []
    monkeypatch.setattr(gipmod, "_send", lambda tg, text: asked.append((tg, text)))
    assert client.post("/api/objects/731/shifts-over", json={"action": "ask"}, headers=hdr(3000)).status_code == 403
    assert client.post("/api/objects/731/shifts-over", json={"action": "ask"}, headers=hdr(1000)).json()["sent"] == 1
    assert asked[-1][0] == 3000 and "смен 2 (20 ч) при норме 1" in asked[-1][1]
    assert client.get("/api/head/pulse", headers=hdr(1000)).json()["shifts_over"][0]["asked_at"]
    assert client.post("/api/objects/731/shifts-over", json={"action": "accept"}, headers=hdr(1000)).status_code == 200
    assert client.get("/api/head/pulse", headers=hdr(1000)).json()["shifts_over"] == []
    assert client.post("/api/objects/731/shifts-over", json={"action": "accept"}, headers=hdr(1000)).status_code == 409


def test_support_only_where_assigned_and_auto_crew(client, team, monkeypatch):  # noqa: F811
    """HEAD 30.11: саппорт начинает смену только там, куда его поставили; остальные, выйдя на объект, сами попадают в команду."""
    import uuid
    from datetime import datetime, timezone
    from artgame import notify
    from test_files import JPEG
    lead = team[3000]
    sup = client.post("/api/register", json={"full_name": "Саппорт"}, headers=hdr(7800)).json()["id"]
    client.post(f"/api/people/{sup}", json={"role_code": "support", "zones": ["mural"]}, headers=hdr(1000))
    client.post("/api/objects/731/gip", json={"person_id": lead}, headers=hdr(1000))
    with db.pool.connection() as conn:
        conn.execute("UPDATE objects SET bitrix_stage='UC_AV00QK' WHERE id=731")
        conn.execute("DELETE FROM object_crew WHERE object_id=731")
    start = lambda tg: client.post("/api/shifts/start", json={"client_uid": str(uuid.uuid4()), "object_id": 731, "zone_code": "mural",  # noqa: E731
                                                              "started_at": datetime.now(timezone.utc).isoformat(), "photo_before": JPEG}, headers=hdr(tg))
    # команда пустая — HEAD видит на Пульте, куратору уходит напоминание раз в день
    assert [x["id"] for x in client.get("/api/head/pulse", headers=hdr(1000)).json()["no_crew"]] == [731]
    sent = []
    monkeypatch.setattr(notify, "SEND", lambda tg, text: sent.append((tg, text)))
    noon = datetime(2026, 11, 30, 7, 0, tzinfo=timezone.utc)
    assert notify.crew_empty(noon) == 1 and notify.crew_empty(noon) == 0
    assert sent[0][0] == 3000 and "команда не набрана" in sent[0][1]
    # саппорта не поставили — объекта в списке нет, смену не начать
    d = client.get("/api/work/dict", headers=hdr(7800)).json()
    assert d["crew_only"] and [o["id"] for o in d["objects"] if o["id"]] == []
    r = start(7800)
    assert r.status_code == 403 and "не поставили на этот объект" in r.json()["detail"] and "P3000" in r.json()["detail"]
    # куратор поставил — объект появился, смена началась
    assert client.post("/api/objects/731/crew", json={"person_id": sup}, headers=hdr(3000)).status_code == 200
    assert [o["id"] for o in client.get("/api/work/dict", headers=hdr(7800)).json()["objects"] if o["id"]] == [731]
    assert start(7800).status_code == 200
    # художник вышел сам — попал в команду
    assert start(5000).status_code == 200
    crew = {c["id"] for c in client.get("/api/objects/731/crew", headers=hdr(3000)).json()["crew"]}
    assert crew == {sup, team[5000]}
    assert client.get("/api/head/pulse", headers=hdr(1000)).json()["no_crew"] == []


def test_artists_start_anywhere(client, team):  # noqa: F811
    """HEAD 01.12 «это только саппортов касается»: художник начинает смену на любом объекте и сам попадает в команду;
    саппорт — только куда поставили; куратор ГИП выходит на свой объект; печать — без ограничения."""
    import uuid
    from datetime import datetime, timezone
    from test_files import JPEG
    lead = team[3000]
    pr = client.post("/api/register", json={"full_name": "Печать"}, headers=hdr(7900)).json()["id"]
    client.post(f"/api/people/{pr}", json={"role_code": "print_operator", "zones": ["print"]}, headers=hdr(1000))
    client.post("/api/objects/731/gip", json={"person_id": lead}, headers=hdr(1000))
    with db.pool.connection() as conn:
        conn.execute("UPDATE objects SET bitrix_stage='UC_AV00QK' WHERE id=731")
        conn.execute("DELETE FROM object_crew WHERE object_id=731")
    start = lambda tg, z="mural": client.post("/api/shifts/start", json={"client_uid": str(uuid.uuid4()), "object_id": 731, "zone_code": z,  # noqa: E731
                                                                        "started_at": datetime.now(timezone.utc).isoformat(), "photo_before": JPEG}, headers=hdr(tg))
    d = client.get("/api/work/dict", headers=hdr(5000)).json()
    assert not d["crew_only"] and 731 in [o["id"] for o in d["objects"]]
    # куратор ГИП — свой объект виден и смена начинается без команды
    g = client.get("/api/work/dict", headers=hdr(3000)).json()
    assert [(o["id"], o["mine"]) for o in g["objects"] if o["id"]] == [(731, True)]
    assert start(3000).status_code == 200
    # художник без команды: вышел сам и попал в команду
    assert start(5000).status_code == 200
    with db.pool.connection() as conn:
        assert conn.execute("SELECT 1 FROM object_crew WHERE object_id=731 AND person_id=%s", (team[5000],)).fetchone()
    # печать — как раньше: вышел сам и попал в команду
    assert not client.get("/api/work/dict", headers=hdr(7900)).json()["crew_only"]
    assert start(7900, "print").status_code == 200


def test_gip_today(client, team):  # noqa: F811
    """HEAD 01.12: «Мои объекты» куратора ГИП — по своему объекту в работе список дел: люди, смены, сдача."""
    lead = team[3000]
    client.post("/api/objects/731/gip", json={"person_id": lead}, headers=hdr(1000))
    with db.pool.connection() as conn:
        conn.execute("UPDATE objects SET bitrix_stage='UC_AV00QK' WHERE id=731")
        conn.execute("DELETE FROM object_crew WHERE object_id=731")
    d = client.get("/api/gip/today", headers=hdr(3000)).json()
    assert [o["id"] for o in d["objects"]] == [731]
    assert [t["key"] for t in d["objects"][0]["todo"]] == ["crew"]
    client.post("/api/objects/731/crew", json={"person_id": team[5000]}, headers=hdr(3000))
    assert client.get("/api/gip/today", headers=hdr(3000)).json()["objects"][0]["todo"] == []
    assert client.get("/api/gip/today", headers=hdr(5000)).json()["objects"] == []   # не куратор — пусто


def test_norm_shifts_min_one():
    """HEAD 01.12 «да»: норма смен на объект — не меньше 1, выезд есть всегда; нет нормы — 0."""
    from artgame import bx
    assert (bx.norm_shifts("0.3"), bx.norm_shifts(None), bx.norm_shifts(""), bx.norm_shifts("2.5")) == (1.0, 0.0, 0.0, 2.5)
