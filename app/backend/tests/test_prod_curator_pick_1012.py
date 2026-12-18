"""HEAD 10.12: за продакшн отвечает куратор ГИП — он выбирает кадры из отчётов смен, они сразу идут в норму;
HEAD видит выбор в «Проверке» и может вернуть — тогда лестница снова."""
from artgame import db, prodladder
from conftest import hdr
from test_production import FakeDrive, team  # noqa: F401
from test_prod_one_place_0712 import _shift_file
from test_prod_walls_0912 import _norm_keys


def test_curator_picks_from_reports(client, team):  # noqa: F811
    _norm_keys()   # 1 стена → 2 фото + 1 видео
    with db.pool.connection() as c:
        c.execute("UPDATE objects SET gip_person_id=%s, prod_due_at=now() - interval '2 hour' WHERE id=731", (team[5000],))
    a, b, v = _shift_file(team[2000]), _shift_file(team[2000]), _shift_file(team[2000], "video/mp4")
    assert client.get("/api/objects/731/report-pick", headers=hdr(2000)).status_code == 403
    d = client.get("/api/objects/731/report-pick", headers=hdr(5000)).json()
    assert {x["id"] for x in d["items"]} >= {a, b, v} and d["norm"]["need_photo"] == 2
    for f in (a, b):
        assert client.post(f"/api/files/{f}/to-prod", headers=hdr(5000)).json()["curator"]
    with db.pool.connection() as c:
        assert not prodladder.has(c, 731)            # видео ещё нет
    client.post(f"/api/files/{v}/to-prod", headers=hdr(5000))
    with db.pool.connection() as c:
        assert prodladder.has(c, 731)
        assert c.execute("SELECT prod_got_at FROM objects WHERE id=731").fetchone()["prod_got_at"] is not None
    feed = {x["id"]: x for x in client.get("/api/media?scope=review", headers=hdr(1000)).json()["items"]}
    assert feed[a]["review_note"].startswith("Выбрал(а) куратор")
    # HEAD вернул видео — нормы нет, лестница заново; куратор снова это же выбрать не может
    client.post(f"/api/media/{v}/review", json={"approve": False, "note": "трясётся"}, headers=hdr(1000))
    with db.pool.connection() as c:
        assert not prodladder.has(c, 731)
        assert c.execute("SELECT prod_got_at FROM objects WHERE id=731").fetchone()["prod_got_at"] is None
    assert client.post(f"/api/files/{v}/to-prod", headers=hdr(5000)).json()["review"] == "rejected"
    # передумал — убрал кадр
    assert client.post(f"/api/files/{a}/to-prod/off", headers=hdr(5000)).json()["review"] is None
    d = {x["id"]: x for x in client.get("/api/objects/731/report-pick", headers=hdr(5000)).json()["items"]}
    assert not d[a]["picked"] and d[b]["picked"]
