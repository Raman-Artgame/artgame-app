import uuid

import pytest

from artgame import db, drive
from conftest import hdr
from test_work import setup_people

JPEG = "data:image/jpeg;base64,/9j/AA=="


class FakeDrive:
    """Диск в памяти: папки и файлы, без сети."""
    store = {}
    n = 0

    def __init__(self):
        pass

    def _id(self):
        FakeDrive.n += 1
        return f"drv{FakeDrive.n:08d}"

    def project_folder(self, obj):
        return "deal-" + str(obj["id"])

    def child(self, parent, name):
        return f"{parent}/{name}"

    def ls(self, parent):
        return FakeDrive.tree.get(parent, [])

    tree = {}

    def upload(self, parent, name, data, mime):
        i = self._id()
        FakeDrive.store[i] = {"parents": [parent], "size": str(len(data)), "mimeType": mime, "data": data}
        return i

    def resumable(self, parent, name, mime, size, origin):
        FakeDrive.pending = (parent, size, mime)
        return "https://upload.example/session"

    def meta(self, fid):
        return FakeDrive.store[fid]

    def move(self, fid, parent, name=None):
        FakeDrive.store[fid]["parents"] = [parent]
        if name:
            FakeDrive.store[fid]["name"] = name

    def stream(self, fid, rng=None):
        d = FakeDrive.store[fid]["data"]
        if rng:
            a, b = map(int, rng.split("=")[1].split("-"))
            d = d[a:b + 1]
        yield d

    def thumbnail(self, fid):
        return b"thumb"


@pytest.fixture
def fake(monkeypatch):
    FakeDrive.store = {}
    monkeypatch.setattr(drive, "Drive", FakeDrive)
    return FakeDrive


def test_photo_upload_view_and_folders(client, fake, monkeypatch, tmp_path):
    from artgame import files as files_mod
    monkeypatch.setattr(files_mod, "THUMBS", tmp_path)
    ids = setup_people(client)
    body = {"client_uid": str(uuid.uuid4()), "data": JPEG, "note": "стена до"}
    f = client.post("/api/objects/731/photos", json=body, headers=hdr(2000)).json()
    assert f["kind"] == "photo" and f["url"] and f["thumb"]
    # повтор из очереди — тот же файл, на Диск второй раз не грузится
    assert client.post("/api/objects/731/photos", json=body, headers=hdr(2000)).json()["id"] == f["id"]
    assert len(fake.store) == 1
    # подпапки созданы и запомнены
    with db.pool.connection() as c:
        o = c.execute("SELECT drive_folder, folders FROM objects WHERE id=731").fetchone()
    assert o["drive_folder"] == "deal-731" and o["folders"]["report"] == "deal-731/МЕДИА/Отчёты"
    assert set(o["folders"]) == {"v", "report", "prod_photo", "prod_video", "reels", "design", "design_ok", "site", "receipt", "doc", "income"}
    assert o["folders"]["site"] == "deal-731/ДИЗАЙН/Фото объекта" and o["folders"]["receipt"] == "deal-731/РАСХОДЫ ЧЕКИ" and o["folders"]["income"] == "deal-731/ПРИХОДЫ ЧЕКИ"
    # другой художник видит фото в приложении
    lst = client.get("/api/objects/731/files?kind=photo", headers=hdr(5000)).json()
    assert [x["id"] for x in lst] == [f["id"]] and lst[0]["by"] == "P2000"
    # просмотр по подписанной ссылке; подделка — нет
    assert client.get(f["url"]).content == b"\xff\xd8\xff\x00"
    assert client.get(f["thumb"]).content == b"thumb"
    # HEAD 16.11 «приложение зависает»: второй раз миниатюра — с диска сервера, без Диска
    calls = []
    monkeypatch.setattr(FakeDrive, "thumbnail", lambda self, fid: calls.append(fid) or b"other")
    assert client.get(f["thumb"]).content == b"thumb" and not calls
    assert client.get(f["url"].replace("sig=", "sig=0")).status_code == 403
    objs = client.get("/api/objects", headers=hdr(2000)).json()
    assert {o["id"]: o["photos"] for o in objs}[731] == 1


def test_design_big_upload_direct(client, fake):
    setup_people(client)
    with db.pool.connection() as c:
        pid = c.execute("SELECT id FROM people WHERE tg_id=2000").fetchone()["id"]
    req = {"client_uid": str(uuid.uuid4()), "kind": "design", "name": "Эскиз.psd", "mime": "image/vnd.adobe.photoshop", "size": 5}
    # художник без зоны «Дизайн» не грузит дизайн
    assert client.post("/api/objects/731/uploads", json=req, headers=hdr(2000)).status_code == 403
    client.post(f"/api/people/{pid}", json={"zones": ["mural", "design"]}, headers=hdr(1000))
    r = client.post("/api/objects/731/uploads", json=req, headers=hdr(2000)).json()
    assert r["upload_url"] == "https://upload.example/session"
    # пока не загружено — в ленте нет
    assert client.get("/api/objects/731/files?kind=design", headers=hdr(5000)).json() == []
    # телефон загрузил в Google, сервер сверяет папку и размер
    fake.store["drvBIGFILE01"] = {"parents": ["deal-731/ДИЗАЙН"], "size": "5", "mimeType": "image/vnd.adobe.photoshop", "data": b"12345"}
    fake.store["drvWRONG0001"] = {"parents": ["elsewhere"], "size": "5", "mimeType": "x", "data": b"12345"}
    assert client.post(f"/api/files/{r['file_id']}/done", json={"drive_id": "drvWRONG0001"}, headers=hdr(2000)).status_code == 400
    done = client.post(f"/api/files/{r['file_id']}/done", json={"drive_id": "drvBIGFILE01"}, headers=hdr(2000)).json()
    assert done["status"] == "ready" and done["url"]
    assert [x["name"] for x in client.get("/api/objects/731/files?kind=design", headers=hdr(5000)).json()] == ["Эскиз.psd"]
    # убрать из ленты может автор, чужой — нет
    assert client.post(f"/api/files/{r['file_id']}/archive", headers=hdr(5000)).status_code == 403
    assert client.post(f"/api/files/{r['file_id']}/archive", headers=hdr(2000)).json()["ok"]
    assert client.get("/api/objects/731/files?kind=design", headers=hdr(5000)).json() == []


def test_docs_only_for_leads(client, fake):
    setup_people(client)
    assert client.get("/api/objects/731/files?kind=doc", headers=hdr(2000)).status_code == 403
    assert client.get("/api/objects/731/files?kind=doc", headers=hdr(3000)).json() == []
    assert client.get("/api/objects/731/files?kind=receipt", headers=hdr(1000)).status_code == 403


def test_objects_from_bitrix(client, fake):
    from artgame import sync_objects
    deals = [{"ID": "812", "TITLE": "Кафе Самал ", "STAGE_ID": "FINAL_INVOICE", "CATEGORY_ID": "0"},
             {"ID": "640", "TITLE": "Школа", "STAGE_ID": "WON", "CATEGORY_ID": "0", "UF_CRM_ARTGAME_PROJECT_FOLDER_ID": "fold640"}]
    with db.pool.connection() as c:
        assert sync_objects.upsert(c, deals) == [812, 640]
        assert sync_objects.upsert(c, deals) == []
        o = c.execute("SELECT * FROM objects WHERE id=812").fetchone()
        assert o["title"] == "Кафе Самал" and o["status"] == "active"
    assert sync_objects.split_title("525", "525 · РЕСТОРАН ВОК ШЫМПЛАЗА — ШЫМКЕНТ") == ("РЕСТОРАН ВОК ШЫМПЛАЗА", "ШЫМКЕНТ")
    assert sync_objects.split_title("1213", "1213 · AKNUR - НОВОГОДНЯЯ РОСПИСЬ ОКОН — АСТАНА") == ("AKNUR - НОВОГОДНЯЯ РОСПИСЬ ОКОН", "АСТАНА")
    with db.pool.connection() as c:
        o640 = c.execute("SELECT status, drive_folder FROM objects WHERE id=640").fetchone()
        assert o640["status"] == "done" and o640["drive_folder"] == "fold640"
        o = c.execute("SELECT * FROM objects WHERE id=812").fetchone()
        drive.ensure_folders(c, o)
        assert c.execute("SELECT folders FROM objects WHERE id=812").fetchone()["folders"]["design"] == "deal-812/ДИЗАЙН"


def test_gateway_client(monkeypatch):
    """Шлюз отвечает SSE, сессия передаётся в заголовке, страницы идут по next."""
    import json as _j

    import httpx

    from artgame import sync_objects
    seen = []

    def post(url, json, headers, timeout):
        seen.append((json["method"], headers.get("Mcp-Session-Id")))
        req = httpx.Request("POST", url)
        if json["method"] == "initialize":
            return httpx.Response(200, json={"jsonrpc": "2.0", "id": json["id"], "result": {}}, headers={"mcp-session-id": "S1"}, request=req)
        if "id" not in json:
            return httpx.Response(202, request=req)
        start = json["params"]["arguments"]["params"]["start"]
        page = {"result": [{"ID": str(100 + start), "TITLE": "T", "STAGE_ID": "UC_AV00QK", "CATEGORY_ID": "0"}],
                "next": 50 if start == 0 else None}
        res = {"content": [{"type": "text", "text": _j.dumps(page)}]}
        body = "event: message\ndata: " + _j.dumps({"jsonrpc": "2.0", "id": json["id"], "result": res}) + "\n\n"
        return httpx.Response(200, text=body, headers={"content-type": "text/event-stream"}, request=req)

    monkeypatch.setattr(sync_objects.httpx, "post", post)
    monkeypatch.setattr(sync_objects.settings, "gateway_url", "http://127.0.0.1:9/mcp")
    deals = sync_objects.fetch_deals()
    assert [d["ID"] for d in deals] == ["100", "150"]
    assert seen[0] == ("initialize", None) and seen[-1] == ("tools/call", "S1")


def test_office_has_no_files(client, fake):
    """«Офис / без объекта» — только для трат: в «Объектах» не виден, файлы к нему не принимаются."""
    setup_people(client)
    assert 0 not in [o["id"] for o in client.get("/api/objects", headers=hdr(2000)).json()]
    body = {"client_uid": str(uuid.uuid4()), "data": "data:image/jpeg;base64,/9j/AA=="}
    assert client.post("/api/objects/0/photos", json=body, headers=hdr(2000)).status_code == 400


def test_deal_without_number_gets_title_city_geo(client, fake, monkeypatch):
    """HEAD 13.11: «ШКОЛА КОСШЫ» (1711) заведена прямо в Битриксе — без номера, без города в названии, вместо адреса ссылка 2ГИС."""
    from artgame import bx, bxw, sync_objects
    from artgame.promo import parse_geo
    calls = []
    monkeypatch.setattr(sync_objects.settings, "bitrix_webhook", "https://example/rest/1/x/")
    monkeypatch.setattr(bxw, "CALL", lambda m, p: calls.append((m, p)) or {"result": True})
    monkeypatch.setattr(bx, "city_name", lambda v: "Астана (Нур-Султан)" if str(v) == "12077" else "")
    url = "https://2gis.kz/astana/geo/70030077198628630/71.376512,50.990932|0;0|1975"
    deals = [{"ID": "1711", "TITLE": "ШКОЛА КОСШЫ", "STAGE_ID": "UC_AV00QK", "CATEGORY_ID": "0", "UF_CRM_6881101914D8D": "12077",
              "UF_CRM_ARTGAME_OBJECT": "Школа Косшы", "UF_CRM_1755520919823": url},
             {"ID": "1693", "TITLE": "1693 · АКАДЕМИЯ БОЛАШАК — КАРАГАНДА", "STAGE_ID": "UC_AV00QK", "CATEGORY_ID": "0"},
             {"ID": "640", "TITLE": "Школа", "STAGE_ID": "WON", "CATEGORY_ID": "0"}]
    assert sync_objects.number_titles(deals) == [1711]   # с номером и закрытые не трогаем
    assert calls == [("crm.deal.update", {"id": 1711, "fields": {"TITLE": "1711 · ШКОЛА КОСШЫ — АСТАНА"}})]
    with db.pool.connection() as c:
        sync_objects.upsert(c, deals)
        o = c.execute("SELECT title, city, address, geo FROM objects WHERE id=1711").fetchone()
    assert (o["title"], o["city"], o["address"], o["geo"]) == ("ШКОЛА КОСШЫ", "АСТАНА", None, "50.990932;71.376512")
    assert parse_geo("Караганда Ерубаева 16/6|;|1969") is None and parse_geo("x|0;0|1") is None
    assert parse_geo("ул|42.31;69.58|1") == "42.31;69.58"


def test_photo_upload_does_not_hold_db(client, fake, monkeypatch):
    """HEAD 16.11 «приложение зависает»: пока фото и чек идут к Google, соединение с базой свободно —
    иначе 20 одновременных отправок занимали весь пул, и остальные экраны ждали очереди."""
    setup_people(client)
    seen = []
    up = FakeDrive.upload

    def watch(self, parent, name, data, mime):
        seen.append(db.pool.get_stats().get("pool_size", 0) - db.pool.get_stats().get("pool_available", 0))
        return up(self, parent, name, data, mime)
    monkeypatch.setattr(FakeDrive, "upload", watch)
    r = client.post("/api/objects/731/photos", json={"client_uid": str(uuid.uuid4()), "data": JPEG}, headers=hdr(2000))
    assert r.status_code == 200 and r.json()["status"] == "ready"
    e = client.post("/api/expenses", json={"client_uid": str(uuid.uuid4()), "object_id": 731, "zone_code": "mural", "category": "paint",
                                           "amount": 1200, "receipt": JPEG}, headers=hdr(2000))
    assert e.status_code == 200 and e.json()["receipt_file_id"]
    assert seen == [0, 0]   # во время загрузки ни одно соединение не занято
    # повтор того же фото из очереди телефона — на Диск второй раз не идёт
    uid = str(uuid.uuid4())
    client.post("/api/objects/731/photos", json={"client_uid": uid, "data": JPEG}, headers=hdr(2000))
    client.post("/api/objects/731/photos", json={"client_uid": uid, "data": JPEG}, headers=hdr(2000))
    assert len(seen) == 3


def test_own_thumb_when_drive_has_none(client, fake, monkeypatch, tmp_path):
    """HEAD 22.11: PNG эскизов в карточке проекта — значок «?»: Диск не дал миниатюру. Делаем сами; слишком большой — честный 404."""
    import base64
    from io import BytesIO

    from PIL import Image
    from artgame import files as files_mod
    monkeypatch.setattr(files_mod, "THUMBS", tmp_path)
    monkeypatch.setattr(FakeDrive, "thumbnail", lambda self, fid: None)
    setup_people(client)
    buf = BytesIO()
    Image.new("RGBA", (1600, 900), (230, 0, 65, 0)).save(buf, "PNG")   # прозрачный PNG, как эскиз
    png = "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()
    f = client.post("/api/objects/731/photos", json={"client_uid": str(uuid.uuid4()), "data": png}, headers=hdr(2000)).json()
    r = client.get(f["thumb"])
    assert r.status_code == 200 and r.headers["content-type"] == "image/jpeg"
    im = Image.open(BytesIO(r.content))
    assert im.size == (480, 270) and im.getpixel((5, 5))[0] > 240   # уменьшено, прозрачное — на белом
    # огромный PNG (120 млн точек, как «@100x» от дизайнеров): делается отдельным процессом, без гигабайтов памяти
    import pyvips
    big = pyvips.Image.black(12000, 10000, bands=3).new_from_image([230, 0, 65]).cast("uchar").copy(interpretation="srgb").pngsave_buffer()
    f3 = client.post("/api/objects/731/photos", json={"client_uid": str(uuid.uuid4()),
                                                      "data": "data:image/png;base64," + base64.b64encode(big).decode()}, headers=hdr(2000)).json()
    r3 = client.get(f3["thumb"])
    assert r3.status_code == 200 and Image.open(BytesIO(r3.content)).size == (480, 400)
    # битый файл — миниатюры нет, экран покажет значок; отказ запомнен: второй показ файл с Диска не качает
    bad = "data:image/png;base64," + base64.b64encode(b"\x89PNG\r\n\x1a\n" + b"junk" * 20).decode()
    f2 = client.post("/api/objects/731/photos", json={"client_uid": str(uuid.uuid4()), "data": bad}, headers=hdr(2000)).json()
    assert client.get(f2["thumb"]).status_code == 404
    calls = []
    monkeypatch.setattr(FakeDrive, "stream", lambda self, fid, rng=None: calls.append(fid) or iter([b""]))
    assert client.get(f2["thumb"]).status_code == 404 and not calls


def test_thumb_worker_memory_cap_2312(tmp_path):
    """23.12: чересстрочный PNG держится в памяти целиком и ронял сервис. Не влез в потолок — ошибка в отдельном процессе."""
    import subprocess
    import sys
    from pathlib import Path
    import pyvips
    src, dst = tmp_path / "i.png", tmp_path / "o.jpg"
    pyvips.Image.black(16000, 16000, bands=4).cast("uchar").copy(interpretation="srgb").pngsave(str(src), interlace=True)   # ~1 ГБ в памяти
    r = subprocess.run([sys.executable, "-m", "artgame.thumb_worker", str(src), str(dst)], capture_output=True, timeout=60,
                       cwd=str(Path(__file__).resolve().parent.parent))
    assert r.returncode != 0 and not (dst.exists() and dst.stat().st_size)


def test_own_turn_across_processes_2312(tmp_path, monkeypatch):
    """Очередь на тяжёлую картинку общая для обоих процессов сервиса: второй ждёт недолго и отдаёт значок."""
    from artgame import files as files_mod
    monkeypatch.setattr(files_mod, "THUMBS", tmp_path)
    with files_mod._own_turn(0) as a:
        with files_mod._own_turn(0.2) as b:
            assert a and not b
    with files_mod._own_turn(0) as c:
        assert c


def test_design_dup_and_archive_1012(client, fake):
    """Малика 10.12: один эскиз добавила несколько раз — второй раз тот же файл не добавляется; лишний дизайнер убирает сам."""
    setup_people(client)
    with db.pool.connection() as c:
        pid = c.execute("SELECT id FROM people WHERE tg_id=2000").fetchone()["id"]
    client.post(f"/api/people/{pid}", json={"zones": ["mural", "design"]}, headers=hdr(1000))
    def up(name, size=5, drv="drvBIGFILE01"):
        r = client.post("/api/objects/731/uploads", json={"client_uid": str(uuid.uuid4()), "kind": "design", "name": name,
                        "mime": "image/png", "size": size}, headers=hdr(2000)).json()
        if r.get("done"):
            return r
        fake.store[drv] = {"parents": ["deal-731/ДИЗАЙН"], "size": str(size), "mimeType": "image/png", "data": b"12345"[:size]}
        client.post(f"/api/files/{r['file_id']}/done", json={"drive_id": drv}, headers=hdr(2000))
        return r
    a = up("Эскиз.png")
    dup = up("Эскиз.png")
    assert dup["done"] and dup["dup"] and dup["file_id"] == a["file_id"]
    b = up("Эскиз.png", size=4, drv="drvBIGFILE02")   # другой файл с тем же именем — добавляется
    assert not b.get("dup")
    files = client.get("/api/objects/731/files?kind=design", headers=hdr(2000)).json()
    assert len(files) == 2 and all(f["uploaded_by"] == pid for f in files)
    # эскиз «В работу» не убрать, пока не сняли
    with db.pool.connection() as c:
        c.execute("UPDATE files SET approved_at=now() WHERE id=%s", (b["file_id"],))
    r = client.post(f"/api/files/{b['file_id']}/archive", headers=hdr(2000))
    assert r.status_code == 409 and "Снять" in r.json()["detail"]
    assert client.post(f"/api/files/{a['file_id']}/archive", headers=hdr(2000)).json()["ok"]
    assert [f["id"] for f in client.get("/api/objects/731/files?kind=design", headers=hdr(2000)).json()] == [b["file_id"]]
    with db.pool.connection() as c:   # не удалён — в архиве
        assert c.execute("SELECT status FROM files WHERE id=%s", (a["file_id"],)).fetchone()["status"] == "archived"
