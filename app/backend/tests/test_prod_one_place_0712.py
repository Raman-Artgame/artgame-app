"""HEAD 07.12 «утверждение продакшна — удобно; что-то из отчётов может пойти в продакшн, где мне это утверждать?»:
своё HEAD — сразу в «Продакшн»; ★ на кадре из отчёта смены: HEAD — сразу, Главный — предложение в ленту HEAD «В Продакшн»."""
import uuid

from artgame import db
from conftest import hdr
from test_production import FakeDrive, team, upload  # noqa: F401


def _shift_file(by: int, mime="image/jpeg") -> int:
    fid = f"drvS{uuid.uuid4().hex[:8]}"
    FakeDrive.store[fid] = {"parents": ["deal-731/МЕДИА/Отчёты"], "size": "5", "mimeType": mime, "data": b"12345"}
    with db.pool.connection() as c:
        return c.execute("""INSERT INTO files (client_uid, object_id, kind, name, mime, size, drive_id, status, uploaded_by)
                            VALUES (%s, 731, 'photo', 'после смены.jpg', %s, 5, %s, 'ready', %s) RETURNING id""",
                         (str(uuid.uuid4()), mime, fid, by)).fetchone()["id"]


def test_head_upload_goes_straight_to_prod(client, team):  # noqa: F811
    n0 = len(FakeDrive.store)
    r = upload(client, 1000, "video").json()
    assert r["review"] == "approved"
    assert sum(v["parents"] == ["deal-731/МЕДИА/Продакшн/Видео"] for v in FakeDrive.store.values()) == 1
    # HEAD 18.12: своё грузится прямо в «Продакшн» — без копии из «Отчётов» (на Диске один файл, ждать копию не надо)
    assert len(FakeDrive.store) == n0 + 1
    with db.pool.connection() as c:
        f = c.execute("SELECT drive_id, prod_drive_id FROM files WHERE id=%s", (r["id"],)).fetchone()
    assert f["prod_drive_id"] == f["drive_id"]
    assert r["id"] not in {x["id"] for x in client.get("/api/media?scope=review", headers=hdr(1000)).json()["items"]}


def test_star_from_shift_report(client, team):  # noqa: F811
    a, b, v = _shift_file(team[2000]), _shift_file(team[2000]), _shift_file(team[2000], "video/mp4")
    assert client.post(f"/api/files/{a}/to-prod", headers=hdr(5000)).status_code == 403          # художник — нет
    # Главный предлагает — у HEAD в ленте «В Продакшн», это ещё не продакшн
    assert client.post(f"/api/files/{b}/to-prod", headers=hdr(3000)).json()["review"] == "pending"
    assert client.post(f"/api/files/{v}/to-prod", headers=hdr(3000)).json()["review"] == "pending"
    feed = {x["id"]: x for x in client.get("/api/media?scope=review", headers=hdr(1000)).json()["items"]}
    assert set(feed) == {b, v} and feed[b]["from_shift"] and feed[v]["media_type"] == "video" and "P3000" in feed[b]["review_note"]
    with db.pool.connection() as c:
        from artgame import prodladder
        assert not prodladder.has(c, 731)
    # HEAD: ★ на кадре — сразу; в ленте — «В Продакшн» / «Нет»
    assert client.post(f"/api/files/{a}/to-prod", headers=hdr(1000)).json()["review"] == "approved"
    assert client.post(f"/api/media/{b}/review", json={"approve": True}, headers=hdr(1000)).json()["ok"]
    assert client.post(f"/api/media/{v}/review", json={"approve": False, "note": "трясётся"}, headers=hdr(1000)).json()["ok"]
    assert sum(x["parents"] == ["deal-731/МЕДИА/Продакшн/Фото"] for x in FakeDrive.store.values()) == 2
    with db.pool.connection() as c:
        from artgame import prodladder
        from artgame.closing import prod_state
        assert prodladder.has(c, 731) and prod_state(c, 731)["photo"] == 2 and prod_state(c, 731)["video"] == 0
    assert client.get("/api/media?scope=review", headers=hdr(1000)).json()["items"] == []
