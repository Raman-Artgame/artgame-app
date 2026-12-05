"""Доп. задания от HEAD (05.12): Глеб предлагает → HEAD ставит сумму → «Готово» с фото → «Принять» → строка в ФОТ месяца принятия."""
import uuid
from datetime import datetime

from conftest import hdr
from test_production import VALS, Copying, team  # noqa: F401

PNG = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="


def test_extra_task_flow(client, team):  # noqa: F811
    pid = client.post("/api/register", json={"full_name": "Глеб"}, headers=hdr(7300)).json()["id"]
    client.post(f"/api/people/{pid}", json={"role_code": "lead_designer", "zones": ["design"]}, headers=hdr(1000))
    body = {"title": "Вывеска для шоурума", "descr": "Как объяснил HEAD устно", "due": "2026-12-20", "client_uid": str(uuid.uuid4()),
            "files": [{"name": "ref.png", "data": PNG}]}
    assert client.post("/api/xtasks", json=body, headers=hdr(7300)).status_code == 403          # не включено
    client.post(f"/api/people/{pid}", json={"extra_tasks": True}, headers=hdr(1000))
    t = client.post("/api/xtasks", json=body, headers=hdr(7300)).json()
    assert t["status"] == "proposed" and len(t["files"]) == 1 and t["amount"] is None
    assert client.post("/api/xtasks", json=body, headers=hdr(7300)).json()["id"] == t["id"]   # повтор не дублирует
    assert client.post(f"/api/xtasks/{t['id']}/decide", json={"action": "take", "amount": 30000}, headers=hdr(7300)).status_code == 403
    assert client.post(f"/api/xtasks/{t['id']}/done", json={"note": "сделал"}, headers=hdr(7300)).status_code == 409   # ещё не взято
    w = client.post(f"/api/xtasks/{t['id']}/decide", json={"action": "take", "amount": 30000}, headers=hdr(1000)).json()
    assert w["status"] == "work" and w["amount"] == 30000
    d = client.post(f"/api/xtasks/{t['id']}/done", json={"note": "Макет готов, файлы в печать", "files": [{"name": "res.png", "data": PNG}]}, headers=hdr(7300)).json()
    assert d["status"] == "done" and len(d["done_files"]) == 1
    assert client.post(f"/api/xtasks/{t['id']}/decide", json={"action": "return"}, headers=hdr(1000)).status_code == 400   # без комментария
    r = client.post(f"/api/xtasks/{t['id']}/decide", json={"action": "return", "note": "Добавь размеры"}, headers=hdr(1000)).json()
    assert r["status"] == "work" and r["head_note"] == "Добавь размеры"
    client.post(f"/api/xtasks/{t['id']}/done", json={"note": "Размеры добавил"}, headers=hdr(7300))
    a = client.post(f"/api/xtasks/{t['id']}/decide", json={"action": "accept"}, headers=hdr(1000)).json()
    ym = datetime.now().strftime("%Y-%m")
    assert a["status"] == "accepted" and a["pay_ym"][:4] == ym[:4]
    assert [x["id"] for x in client.get("/api/xtasks", headers=hdr(1000)).json()["items"]] == []   # открытых нет
    row = next(x for x in client.post(f"/api/fin/payroll/{a['pay_ym']}/compute", headers=hdr(1000)).json()["rows"] if x["name"] == "Глеб")
    xt = [line for line in row["lines"] if line["kind"] == "extra_task"]
    assert len(xt) == 1 and float(xt[0]["amount"]) == 30000 and "Вывеска" in xt[0]["detail"]
    # HEAD даёт задание сам — сразу в работе; художнику без галочки — тоже можно (галочка — для предложений сотрудника)
    h = client.post("/api/xtasks", json={"title": "Обработать фото объекта", "person_id": pid, "amount": 10000}, headers=hdr(1000)).json()
    assert h["status"] == "work" and h["amount"] == 10000
    assert client.post("/api/xtasks", json={"title": "Без суммы", "person_id": pid}, headers=hdr(1000)).status_code == 400
    mine = client.get("/api/xtasks/my", headers=hdr(7300)).json()
    assert mine["on"] and [x["status"] for x in mine["items"]] == ["work", "accepted"]
