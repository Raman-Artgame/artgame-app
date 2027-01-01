"""HEAD 14.11: смена «Прошлой смены» записана не на тот объект — HEAD переносит смену и её фото (база и Диск), ничего не удаляя."""
import uuid
from datetime import timedelta

from artgame import db
from artgame.config import settings
from conftest import hdr
from test_backfill import _today
from test_files import JPEG, FakeDrive
from test_production import Copying, team  # noqa: F401


class Moving(Copying):
    def move(self, fid, parent):
        FakeDrive.store[fid]["parents"] = [parent]


def test_move_shift(client, team, monkeypatch):  # noqa: F811
    from artgame import drive
    monkeypatch.setattr(drive, "Drive", Moving)
    y = _today() - timedelta(days=1)
    monkeypatch.setattr(settings, "backfill_from", (y - timedelta(days=5)).isoformat())
    monkeypatch.setattr(settings, "backfill_until", _today().isoformat())
    with db.pool.connection() as c:
        c.execute("INSERT INTO objects (id, title, city, bitrix_stage, status) VALUES (733, 'Енот', 'Астана', 'UC_AV00QK', 'active')")
    body = {"client_uid": str(uuid.uuid4()), "object_id": 731, "zone_code": "mural", "day": y.isoformat(), "hours": 8, "work_done": "Енот"}
    s = client.post("/api/shifts/past", json={**body, "photo_after": JPEG}, headers=hdr(5000)).json()
    client.post(f"/api/shifts/{s['id']}/photos", json={"client_uid": str(uuid.uuid4()), "photo": JPEG}, headers=hdr(5000))
    assert client.post(f"/api/shifts/{s['id']}/move", json={"object_id": 733}, headers=hdr(5000)).status_code == 403
    assert client.post(f"/api/shifts/{s['id']}/move", json={"object_id": 731}, headers=hdr(1000)).status_code == 400
    r = client.post(f"/api/shifts/{s['id']}/move", json={"object_id": 733}, headers=hdr(1000)).json()
    assert r["ok"] and r["files"] == 2
    with db.pool.connection() as c:
        assert c.execute("SELECT object_id FROM shifts WHERE id=%s", (s["id"],)).fetchone()["object_id"] == 733
        fs = c.execute("SELECT object_id, drive_id FROM files WHERE kind='photo' AND object_id IN (731, 733)").fetchall()
        assert {f["object_id"] for f in fs} == {733}
        assert c.execute("SELECT count(*) AS n FROM audit_log WHERE action='shift_move'").fetchone()["n"] == 1
    assert all("deal-733" in FakeDrive.store[f["drive_id"]]["parents"][0] for f in fs)
    with db.pool.connection() as c:   # HEAD 15.11: в списке только «Выполнение» и оплаты, закрытых (WON) нет
        c.execute("INSERT INTO objects (id, title, city, bitrix_stage, status) VALUES (735, 'Старый', 'Астана', 'WON', 'done')")
    ids = [o["id"] for o in client.get("/api/head/move-targets", headers=hdr(1000)).json()]
    assert 733 in ids and 735 not in ids
    # HEAD 15.11 (Асель): работала не на объекте — «Без объекта / Мастерская»; на Диске фото остаются, где были
    assert client.get("/api/head/move-targets", headers=hdr(1000)).json()[0] == {"id": 0, "title": "Без объекта / Мастерская", "city": None}
    r = client.post(f"/api/shifts/{s['id']}/move", json={"object_id": 0}, headers=hdr(1000)).json()
    assert r["object_title"] == "Без объекта / Мастерская"
    with db.pool.connection() as c:
        assert c.execute("SELECT object_id, trip FROM shifts WHERE id=%s", (s["id"],)).fetchone() == {"object_id": 0, "trip": False}
    assert client.post(f"/api/shifts/{s['id']}/move", json={"object_id": 733}, headers=hdr(1000)).json()["object_id"] == 733


def test_move_loose_photos(client, team, monkeypatch):  # noqa: F811
    from artgame import drive
    monkeypatch.setattr(drive, "Drive", Moving)
    with db.pool.connection() as c:
        c.execute("INSERT INTO objects (id, title, city, bitrix_stage, status) VALUES (734, 'Дастархан', 'Астана', 'UC_AV00QK', 'active')")
    ids = [client.post("/api/objects/731/photos", json={"client_uid": str(uuid.uuid4()), "data": JPEG}, headers=hdr(5000)).json()["id"] for _ in range(3)]
    assert client.post(f"/api/files/{ids[0]}/move", json={"object_id": 734}, headers=hdr(5000)).status_code == 403
    r = client.post(f"/api/files/{ids[0]}/move", json={"object_id": 734, "same_day": True}, headers=hdr(1000)).json()
    assert r["files"] == 3
    with db.pool.connection() as c:
        assert {x["object_id"] for x in c.execute("SELECT object_id FROM files WHERE id = ANY(%s)", (ids,)).fetchall()} == {734}


def test_cancelled_shift_photos_hidden(client, team, monkeypatch):  # noqa: F811
    """HEAD 14.11: смену внесли не на тот объект и отменили — её фото не остаются в галерее объекта."""
    from artgame import drive
    monkeypatch.setattr(drive, "Drive", Moving)
    y = _today() - timedelta(days=1)
    monkeypatch.setattr(settings, "backfill_from", (y - timedelta(days=5)).isoformat())
    monkeypatch.setattr(settings, "backfill_until", _today().isoformat())
    body = {"client_uid": str(uuid.uuid4()), "object_id": 731, "zone_code": "mural", "day": y.isoformat(), "hours": 8, "work_done": "Не тот объект"}
    s = client.post("/api/shifts/past", json={**body, "photo_after": JPEG}, headers=hdr(5000)).json()
    assert len(client.get("/api/objects/731/files?kind=photo", headers=hdr(1000)).json()) == 1
    assert client.post(f"/api/shift/{s['id']}/cancel", headers=hdr(5000)).status_code == 200
    assert client.get("/api/objects/731/files?kind=photo", headers=hdr(1000)).json() == []


def test_move_expense(client, team, monkeypatch):  # noqa: F811
    """HEAD 08.12 (Маликов): расход записан не на тот проект — HEAD кнопкой переносит расход и чек; история — кто, когда, откуда, куда.
    По обращению «ошибка в расходе» — тоже: обращение показывает новый проект, после ✓ расход остаётся на нём."""
    from artgame import drive
    monkeypatch.setattr(drive, "Drive", Moving)
    with db.pool.connection() as c:
        c.execute("INSERT INTO objects (id, title, city, bitrix_stage, status) VALUES (1711, 'Школа Косшы', 'Косшы', 'UC_AV00QK', 'active')")
        c.execute("INSERT INTO objects (id, title, city, bitrix_stage, status, closed_at) VALUES (736, 'Закрытый', 'Астана', 'WON', 'done', now())")
    e = client.post("/api/expenses", json={"client_uid": str(uuid.uuid4()), "object_id": 731, "zone_code": "mural", "category": "paint",
                                           "amount": 3640, "paid_by": "own", "receipt": JPEG, "note": "краска"}, headers=hdr(5000)).json()
    assert client.post(f"/api/expenses/{e['id']}/move", json={"object_id": 1711}, headers=hdr(5000)).status_code == 403   # только HEAD
    assert client.post(f"/api/expenses/{e['id']}/move", json={"object_id": 731}, headers=hdr(1000)).status_code == 400
    assert client.post(f"/api/expenses/{e['id']}/move", json={"object_id": 736}, headers=hdr(1000)).status_code == 409
    rv = client.get("/api/review", headers=hdr(1000)).json()["expenses"]
    assert rv[0]["movable"] and rv[0]["moves"] == []
    with db.pool.connection() as c:   # чек лежит в «РАСХОДЫ ЧЕКИ» старой сделки
        drv = c.execute("SELECT f.drive_id FROM files f JOIN expenses e ON e.receipt_file_id=f.id WHERE e.id=%s", (e["id"],)).fetchone()["drive_id"]
    FakeDrive.store[drv] = {"parents": ["deal-731-receipt"]}
    r = client.post(f"/api/expenses/{e['id']}/move", json={"object_id": 1711}, headers=hdr(1000)).json()
    assert r["object_title"] == "Школа Косшы" and r["moves"][0]["from"] == 731 and r["moves"][0]["to_title"] == "Школа Косшы"
    assert r["moves"][0]["by"] == "HEAD"
    with db.pool.connection() as c:
        x = c.execute("SELECT object_id, amount, status, receipt_file_id FROM expenses WHERE id=%s", (e["id"],)).fetchone()
        assert x["object_id"] == 1711 and float(x["amount"]) == 3640 and x["status"] == "submitted"
        f = c.execute("SELECT object_id, drive_id FROM files WHERE id=%s", (x["receipt_file_id"],)).fetchone()
        assert f["object_id"] == 1711
    assert "deal-1711" in FakeDrive.store[f["drive_id"]]["parents"][0]
    rv = client.get("/api/review", headers=hdr(1000)).json()["expenses"]
    assert rv[0]["object_title"] == "Школа Косшы" and rv[0]["moves"][0]["from_title"] == "Кафе"
    h = client.get("/api/objects/1711/history", headers=hdr(1000)).json()
    assert h["expenses"][0]["moves"][0]["from"] == 731

    # отклонённый расход + обращение «ошибка в расходе» (как у Маликова): HEAD переносит прямо из обращения, потом ✓
    client.post(f"/api/expense/{e['id']}/review", json={"approve": False, "reason": "не тот объект"}, headers=hdr(1000))
    a = client.post("/api/appeals", json={"client_uid": str(uuid.uuid4()), "kind": "expense_fix", "target_id": e["id"],
                                          "why": "выбралась не та, расход на другой"}, headers=hdr(5000)).json()
    assert client.post(f"/api/appeals/{a['id']}/move", json={"object_id": 731}, headers=hdr(5000)).status_code == 403
    client.post(f"/api/appeals/{a['id']}/move", json={"object_id": 731}, headers=hdr(1000))
    ap = [y for y in client.get("/api/review", headers=hdr(1000)).json()["appeals"] if y["id"] == a["id"]][0]
    assert ap["object_title"] == "Кафе" and len(ap["moves"]) == 2
    assert client.post(f"/api/appeals/{a['id']}/decide", json={"approve": True}, headers=hdr(1000)).json()["ok"]
    with db.pool.connection() as c:
        x = c.execute("SELECT object_id, status FROM expenses WHERE id=%s", (e["id"],)).fetchone()
        assert x == {"object_id": 731, "status": "approved"}
        assert c.execute("SELECT count(*) AS n FROM audit_log WHERE action='expense_move'").fetchone()["n"] == 2

    # «не внёс расход»: расхода ещё нет — переносим обращение, расход появится сразу на нужном проекте
    b = client.post("/api/appeals", json={"client_uid": str(uuid.uuid4()), "kind": "expense_late", "day": _today().isoformat(), "object_id": 731,
                                          "zone_code": "mural", "category": "paint", "amount": 500, "receipt": JPEG, "note": "кисти",
                                          "why": "забыл внести вовремя"}, headers=hdr(5000)).json()
    client.post(f"/api/appeals/{b['id']}/move", json={"object_id": 1711}, headers=hdr(1000))
    ap = [y for y in client.get("/api/review", headers=hdr(1000)).json()["appeals"] if y["id"] == b["id"]][0]
    assert ap["object_title"] == "Школа Косшы" and ap["moves"][0]["from_title"] == "Кафе"
    r = client.post(f"/api/appeals/{b['id']}/decide", json={"approve": True}, headers=hdr(1000)).json()
    with db.pool.connection() as c:
        assert c.execute("SELECT object_id FROM expenses WHERE id=%s", (r["result_id"],)).fetchone()["object_id"] == 1711


def test_appeal_fix_object(client, team, monkeypatch):  # noqa: F811
    """HEAD 21.12 (Кай: смена записана на «Школу Косшы», а была в Экибастузе): в «Ошибке в смене» сотрудник сам выбирает
    верный объект; после ✓ HEAD смена и её фото переезжают. HEAD может и сам перенести кнопкой у обращения."""
    from artgame import drive
    monkeypatch.setattr(drive, "Drive", Moving)
    y = _today() - timedelta(days=1)
    monkeypatch.setattr(settings, "backfill_from", (y - timedelta(days=5)).isoformat())
    monkeypatch.setattr(settings, "backfill_until", _today().isoformat())
    with db.pool.connection() as c:
        c.execute("INSERT INTO objects (id, title, city, bitrix_stage, status) VALUES (733, 'Экибастуз', 'Астана', 'UC_AV00QK', 'active')")
        c.execute("INSERT INTO objects (id, title, city, bitrix_stage, status) VALUES (734, 'Третий', 'Астана', 'UC_AV00QK', 'active')")
    body = {"client_uid": str(uuid.uuid4()), "object_id": 731, "zone_code": "mural", "day": y.isoformat(), "hours": 8, "work_done": "Стена"}
    s = client.post("/api/shifts/past", json={**body, "photo_after": JPEG}, headers=hdr(5000)).json()
    fix = {"client_uid": str(uuid.uuid4()), "kind": "shift_fix", "target_id": s["id"], "why": "Не тот объект нажал"}
    # только объект, остальное как было — этого достаточно для обращения
    a = client.post("/api/appeals", json={**fix, "to_object_id": 733, "work_done": "Стена"}, headers=hdr(5000)).json()
    assert a["old"]["object_id"] == 731 and a["data"]["object_id"] == 733
    assert a["object_titles"] == {"731": "№731 · " + a["object_title"], "733": "№733 · Экибастуз"}
    # пока HEAD не утвердил — смена на старом объекте
    with db.pool.connection() as c:
        assert c.execute("SELECT object_id FROM shifts WHERE id=%s", (s["id"],)).fetchone()["object_id"] == 731
    r = client.post(f"/api/appeals/{a['id']}/decide", json={"approve": True}, headers=hdr(1000))
    assert r.status_code == 200, r.text
    with db.pool.connection() as c:
        assert c.execute("SELECT object_id, status FROM shifts WHERE id=%s", (s["id"],)).fetchone() == {"object_id": 733, "status": "approved"}
        assert {f["object_id"] for f in c.execute("SELECT object_id FROM files WHERE kind='photo'").fetchall()} == {733}
        assert c.execute("SELECT count(*) AS n FROM audit_log WHERE action='shift_move'").fetchone()["n"] == 1
    # закрытый объект выбрать нельзя
    with db.pool.connection() as c:
        c.execute("UPDATE objects SET closed_at=now() WHERE id=734")
    bad = client.post("/api/appeals", json={**fix, "client_uid": str(uuid.uuid4()), "to_object_id": 734}, headers=hdr(5000))
    assert bad.status_code == 400
    with db.pool.connection() as c:
        c.execute("UPDATE objects SET closed_at=NULL WHERE id=734")
    # HEAD сам переносит смену прямо из обращения (сотрудник объект не менял)
    b = client.post("/api/appeals", json={**fix, "client_uid": str(uuid.uuid4()), "hours": 4}, headers=hdr(5000)).json()
    assert client.post(f"/api/appeals/{b['id']}/move", json={"object_id": 734}, headers=hdr(5000)).status_code == 403
    r = client.post(f"/api/appeals/{b['id']}/move", json={"object_id": 734}, headers=hdr(1000)).json()
    assert r["object_title"] == "Третий"
    rv = [x for x in client.get("/api/review", headers=hdr(1000)).json()["appeals"] if x["id"] == b["id"]][0]
    assert rv["object_title"] == "Третий" and rv["moves"][-1]["from"] == 733 and rv["moves"][-1]["to"] == 734
    # «не внёс смену» — HEAD переносит обращение, фото переезжают сразу
    late = {"client_uid": str(uuid.uuid4()), "kind": "shift_late", "why": "Не было связи", "day": (y - timedelta(days=1)).isoformat(),
            "object_id": 731, "zone_code": "mural", "start_time": "09:00", "hours": 6, "work_done": "Фон", "photos": [JPEG]}
    c2 = client.post("/api/appeals", json=late, headers=hdr(5000)).json()
    r = client.post(f"/api/appeals/{c2['id']}/move", json={"object_id": 733}, headers=hdr(1000))
    assert r.status_code == 200, r.text
    with db.pool.connection() as c:
        fid = c.execute("SELECT data FROM appeals WHERE id=%s", (c2["id"],)).fetchone()["data"]["photo_id"]
        assert c.execute("SELECT object_id FROM files WHERE id=%s", (fid,)).fetchone()["object_id"] == 733
