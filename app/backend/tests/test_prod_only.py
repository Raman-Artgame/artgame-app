"""HEAD 06.12 (сделка 1389 показала 6 фото чужого «Покемона»): «Продакшн» — только утверждённое HEAD или загруженное
бригадой; «МЕДИА/Отчёты» и «Фото объекта» с Диска и предложенное Claude — не продакшн. Файл Диска, известный в другой
сделке, mediasync второй раз не заводит."""
from conftest import hdr

from artgame import db, mediasync, prodladder
from artgame.closing import prod_state


def _f(c, fid, oid, review, note=None, drive=None, gip_ok=None):
    c.execute("""INSERT INTO files (id, client_uid, object_id, kind, name, mime, size, drive_id, uploaded_by, status, media_type,
                                    review, review_note, gip_ok)
                 SELECT %s, gen_random_uuid(), %s, 'media', 'x.jpg', 'image/jpeg', 1, %s, id, 'ready', 'photo', %s, %s, %s
                   FROM people LIMIT 1""", (fid, oid, drive or f"d{fid}", review, note, gip_ok))


def test_reports_are_not_production(client):
    client.post("/api/register", json={"full_name": "Раман Холопов"}, headers=hdr(1000))
    with db.pool.connection() as c:
        c.execute("INSERT INTO objects (id, title, city) VALUES (1389, 'Ресторан', 'Шымкент'), (1325, 'Кафе Покемон', 'Шымкент')")
        _f(c, 9001, 1389, None)                          # МЕДИА/Отчёты с Диска
        _f(c, 9002, 1389, "pending", "Предложил Claude")  # предложение Claude
        _f(c, 9003, 1389, "pending", gip_ok=False)        # бригада, куратор ещё не подтвердил
        assert prod_state(c, 1389)["has"] is False and not prodladder.has(c, 1389)
        _f(c, 9004, 1389, "pending")                     # загружено в «Продакшн», ждёт HEAD
        _f(c, 9005, 1389, "approved")
        _f(c, 9006, 1389, "rejected")
        pr = prod_state(c, 1389)
        assert pr["photo"] == 2 and pr["approved"] == 1 and prodladder.has(c, 1389)
        # файл, перенесённый в свою сделку, при подтяжке старой папки не возвращается
        c.execute("UPDATE files SET object_id=1325 WHERE id=9001")
        obj = c.execute("SELECT * FROM objects WHERE id=1389").fetchone()
        found = [({"id": "d9001", "name": "p.jpg", "mimeType": "image/jpeg"}, "Отчёты", "photo", None),
                 ({"id": "new1", "name": "n.jpg", "mimeType": "image/jpeg"}, "Отчёты", "photo", None)]
        assert mediasync.sync_object(c, obj, found) == 1
        assert c.execute("SELECT count(*) AS n FROM files WHERE drive_id='d9001'").fetchone()["n"] == 1
