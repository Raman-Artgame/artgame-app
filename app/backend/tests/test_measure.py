"""HEAD 18.12: замер на объекте в приложении (идея Ануара — «анкета для встречи»)."""
import uuid

from artgame import bx, db, drive
from conftest import hdr
from test_cabinets import dz  # noqa: F401

PNG = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="


def test_measure(client, dz, monkeypatch):  # noqa: F811
    ids, calls = dz
    up = []
    monkeypatch.setattr(drive, "save_photo", lambda conn, obj, name, data, kind="photo": up.append((name, kind)) or "drv-m")
    mop = client.post("/api/register", json={"full_name": "МОП"}, headers=hdr(6000)).json()["id"]
    client.post(f"/api/people/{mop}", json={"role_code": "mop", "zones": ["sales"], "bitrix_user_id": 4565}, headers=hdr(1000))
    other = client.post("/api/register", json={"full_name": "Другой МОП"}, headers=hdr(6100)).json()["id"]
    client.post(f"/api/people/{other}", json={"role_code": "mop", "zones": ["sales"], "bitrix_user_id": 9999}, headers=hdr(1000))
    bx._cache.clear()

    # пустой замер — не сохраняем; чужой МОП и художник не пишут
    assert client.post("/api/bx/deals/1601/measure", json={"data": {"junk": 1}}, headers=hdr(6000)).status_code == 400
    body = {"data": {
        "org": "Детский сад «Солнышко»", "service": ["Роспись", "Ракета"], "place": "Внутри", "budget": "1–3 млн",
        "material": ["Гипсокартон", "Бетон"], "height": ["3–5 м: стремянка / вышка"], "start": "2027-01-10", "deadline": "плохо",
        "walls": [{"room": "Холл", "w": "4,5", "h": 3, "n": 1, "minus": 1.5, "note": "дверь посередине"},
                  {"room": "Коридор", "w": 10, "h": 2.8, "n": 2}, {"room": "", "w": "", "h": ""}, "x"]}}
    assert client.post("/api/bx/deals/1601/measure", json=body, headers=hdr(6100)).status_code == 403
    assert client.post("/api/bx/deals/1601/measure", json=body, headers=hdr(2000)).status_code == 403
    r = client.post("/api/bx/deals/1601/measure", json=body, headers=hdr(6000)).json()
    d = r["data"]
    assert d["service"] == ["Роспись"] and d["place"] == "Внутри" and d["height"] == "3–5 м: стремянка / вышка"
    assert "deadline" not in d and d["start"] == "2027-01-10"
    assert [w["area"] for w in d["walls"]] == [12.0, 56.0] and r["area"] == 68.0 and r["by"] == "МОП"

    # дизайнер дополняет (любую сделку); в Битрикс замер сам не пишет
    n = len(calls)
    body["data"]["idea"] = "Космос, без красного"
    assert client.post("/api/bx/deals/1601/measure", json=body, headers=hdr(7100)).json()["data"]["idea"] == "Космос, без красного"
    assert len(calls) == n

    # фото стены → «ДИЗАЙН / Фото объекта» (kind brief), повтор из очереди — без дубля; художник видит замер
    uid = str(uuid.uuid4())
    p = {"client_uid": uid, "data": PNG, "wall": 2, "room": "Коридор"}
    assert client.post("/api/bx/deals/1601/measure/photo", json=p, headers=hdr(6000)).json()["n"] == 1
    assert client.post("/api/bx/deals/1601/measure/photo", json=p, headers=hdr(6000)).json()["dup"]
    assert client.post("/api/bx/deals/1601/measure/photo", json={**p, "client_uid": str(uuid.uuid4())}, headers=hdr(6000)).json()["n"] == 2
    assert client.post("/api/bx/deals/1601/measure/photo", json={**p, "data": "data:text/plain;base64,eA=="}, headers=hdr(6000)).status_code == 400
    assert len(up) == 2 and up[0] == ("1601 Замер стена 2 Коридор (1)", "brief")
    g = client.get("/api/objects/1601/measure", headers=hdr(2000)).json()
    assert g["area"] == 68.0 and [x["wall"] for x in g["photos"]] == [2, 2]
    # фото замера — среди материалов дизайна
    assert len(client.get("/api/objects/1601/files?kind=brief", headers=hdr(7100)).json()) == 2
    with db.pool.connection() as c:
        assert c.execute("SELECT count(*) AS n FROM audit_log WHERE action='measure_save'").fetchone()["n"] == 2
    # нет замера — пустой ответ
    assert client.get("/api/objects/1777/measure", headers=hdr(6000)).json()["data"] == {}
