"""ГИП проекта (HEAD 09.11): назначают HEAD/МОП, ГИП видит всю историю проекта и принимает его смены."""
import uuid

from artgame import db, sync_objects
from conftest import hdr
from test_dual_role import _shift
from test_files import JPEG
from test_production import VALS, Copying, team  # noqa: F401


def test_gip_assign_and_history(client, team):  # noqa: F811
    lead = team[3000]
    assert client.post("/api/objects/731/gip", json={"person_id": lead}, headers=hdr(5000)).status_code == 403   # художник не назначает
    assert client.post("/api/objects/731/gip", json={"person_id": team[5000]}, headers=hdr(1000)).status_code == 400   # художник не ГИП
    assert {c["id"] for c in client.get("/api/gip/candidates", headers=hdr(1000)).json()} == {lead}
    assert client.get("/api/objects/731/history", headers=hdr(3000)).status_code == 403
    assert client.post("/api/objects/731/gip", json={"person_id": lead}, headers=hdr(1000)).json()["gip_id"] == lead
    _shift(client, 5000, "mural", 3)
    _shift(client, 2000, "mural", 4)
    client.post("/api/expenses", json={"client_uid": str(uuid.uuid4()), "object_id": 731, "zone_code": "mural", "category": "transport",
                                       "amount": 2000, "receipt": JPEG}, headers=hdr(5000))
    h = client.get("/api/objects/731/history", headers=hdr(3000)).json()
    assert len(h["shifts"]) == 2 and h["shifts"][0]["work_done"] and len(h["expenses"]) == 1 and h["spent"] == 2000
    assert {x["name"] for x in h["people"]} == {"P2000", "P5000"} and all(x["hours"] == 10 for x in h["people"])
    assert client.get("/api/objects/731/history", headers=hdr(5000)).status_code == 403
    # ГИП принимает смены своего объекта
    assert len(client.get("/api/review", headers=hdr(3000)).json()["shifts"]) == 2
    client.post("/api/objects/731/gip", json={"person_id": 0}, headers=hdr(1000))
    assert client.get("/api/objects/731/history", headers=hdr(3000)).status_code == 403


def test_second_gip_same_rights(client, team):  # noqa: F811
    """Второй куратор ГИП (HEAD 28.11): права те же — история, «Проверка», команда; снять первого — второй становится первым."""
    lead = team[3000]
    pm = client.post("/api/register", json={"full_name": "Мастер"}, headers=hdr(6000)).json()["id"]
    client.post(f"/api/people/{pm}", json={"role_code": "print_master", "zones": ["print"]}, headers=hdr(1000))
    assert client.post("/api/objects/731/gip", json={"person_id": pm, "slot": 2}, headers=hdr(1000)).status_code == 400   # сначала первый
    client.post("/api/objects/731/gip", json={"person_id": lead}, headers=hdr(1000))
    assert client.post("/api/objects/731/gip", json={"person_id": lead, "slot": 2}, headers=hdr(1000)).status_code == 400   # тот же человек
    r = client.post("/api/objects/731/gip", json={"person_id": pm, "slot": 2}, headers=hdr(1000)).json()
    assert (r["gip_id"], r["gip2_id"], r["gip2_name"]) == (lead, pm, "Мастер")
    _shift(client, 5000, "mural", 3)
    for tg in (3000, 6000):
        assert client.get("/api/objects/731/history", headers=hdr(tg)).status_code == 200
        assert len(client.get("/api/review", headers=hdr(tg)).json()["shifts"]) == 1
        assert client.get("/api/objects/731/crew", headers=hdr(tg)).json()["can_edit"]
    # сняли первого — второй остаётся единственным куратором
    r = client.post("/api/objects/731/gip", json={"person_id": 0}, headers=hdr(1000)).json()
    assert (r["gip_id"], r["gip2_id"]) == (pm, None)
    assert client.get("/api/objects/731/history", headers=hdr(3000)).status_code == 403
    assert client.get("/api/objects/731/history", headers=hdr(6000)).status_code == 200


def test_can_gip_checkbox_mop_and_head(client, team):  # noqa: F811
    """HEAD 05.12: куратором ГИП можно поставить HEAD и МОП с галочкой «Может быть куратором ГИП» — права как у куратора."""
    head_id = client.get("/api/me", headers=hdr(1000)).json()["id"]
    mop = client.post("/api/register", json={"full_name": "Анна Тарапата"}, headers=hdr(7000)).json()["id"]
    client.post(f"/api/people/{mop}", json={"role_code": "mop"}, headers=hdr(1000))
    assert client.post("/api/objects/731/gip", json={"person_id": mop}, headers=hdr(1000)).status_code == 400   # без галочки нельзя
    assert client.post(f"/api/people/{mop}", json={"can_gip": True}, headers=hdr(1000)).json()["can_gip"]
    assert client.post(f"/api/people/{head_id}", json={"can_gip": True}, headers=hdr(1000)).json()["can_gip"]
    ids = [c["id"] for c in client.get("/api/gip/candidates", headers=hdr(1000)).json()]
    assert ids[0] == team[3000] and set(ids) == {team[3000], mop, head_id}   # художники первыми
    r = client.post("/api/objects/731/gip", json={"person_id": mop}, headers=hdr(1000)).json()
    assert r["gip_id"] == mop
    assert client.post("/api/objects/731/gip", json={"person_id": head_id, "slot": 2}, headers=hdr(1000)).json()["gip2_id"] == head_id
    assert client.get("/api/me", headers=hdr(7000)).json()["can_gip"]
    _shift(client, 5000, "mural", 3)
    assert client.get("/api/objects/731/history", headers=hdr(7000)).status_code == 200
    rv = client.get("/api/review", headers=hdr(7000)).json()
    assert len(rv["shifts"]) == 1 and rv["curator"]   # МОП-куратор оценивает, утверждает HEAD
    assert client.get("/api/objects/731/crew", headers=hdr(7000)).json()["can_edit"]
    with db.pool.connection() as c:
        c.execute("UPDATE objects SET bitrix_stage=%s WHERE id=731", (sync_objects.WORK,))
    assert [o["id"] for o in client.get("/api/gip/today", headers=hdr(7000)).json()["objects"]] == [731]
    # сняли галочку — в списке её нет, назначить заново нельзя
    client.post(f"/api/people/{mop}", json={"can_gip": False}, headers=hdr(1000))
    assert mop not in {c["id"] for c in client.get("/api/gip/candidates", headers=hdr(1000)).json()}
