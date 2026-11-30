"""Лимит людей на объекте (HEAD 30.11): лимит из согласованного КП, сверх — «Нужно больше» и решение HEAD."""
from psycopg.types.json import Jsonb

from artgame import db
from conftest import hdr
from test_dual_role import _shift
from test_production import VALS, Copying, team  # noqa: F401


def _kp(crew, shifts, head_id):
    with db.pool.connection() as conn:
        conn.execute("INSERT INTO kp_agreed (deal_id, total, data, agreed_by) VALUES (731, 500000, %s, %s)",
                     (Jsonb({"crew": crew, "shifts": shifts}), head_id))


def test_crew_limit_and_more(client, team):  # noqa: F811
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
    _shift(client, 5000, "mural", 3)
    _shift(client, 2000, "mural", 4)
    over = client.get("/api/head/pulse", headers=hdr(1000)).json()["shifts_over"]
    assert [x["id"] for x in over] == [731] and "смен 2 из 1" in over[0]["title"]
    assert client.get("/api/objects/731/crew", headers=hdr(3000)).json()["limit"]["shifts"] == {"norm": 1.0, "done": 2, "over": True}
