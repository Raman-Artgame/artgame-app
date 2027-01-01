"""Рабочее место маркетинга (HEAD 14.11): роль «Маркетолог», «Медиа» из материала объектов, контент-план,
каждая публикация — через «Утверждаю» HEAD; без утверждения «Опубликовано» не поставить."""
import pytest

from artgame import db
from conftest import hdr


@pytest.fixture
def team(client):
    client.post("/api/register", json={"full_name": "HEAD"}, headers=hdr(1000))
    ids = {}
    for tg, role, zones in [(2000, "marketer", ["marketing"]), (3000, "artist", ["mural"])]:
        pid = client.post("/api/register", json={"full_name": f"P{tg}"}, headers=hdr(tg)).json()["id"]
        assert client.post(f"/api/people/{pid}", json={"role_code": role, "zones": zones}, headers=hdr(1000)).status_code == 200
        ids[tg] = pid
    with db.pool.connection() as c:
        c.execute("INSERT INTO objects (id, title, city, bitrix_stage) VALUES (731, 'Кафе', 'Астана', 'UC_AV00QK')")
        for i, (t, rv) in enumerate([("reels", "approved"), ("photo", "pending"), ("video", "rejected")], 1):
            c.execute("""INSERT INTO files (id, client_uid, object_id, kind, name, mime, size, status, drive_id, uploaded_by, media_type, review)
                         VALUES (%s, gen_random_uuid(), 731, 'media', %s, 'video/mp4', 1, 'ready', %s, %s, %s, %s)""",
                      (900 + i, f"f{i}", f"d{i}", ids[3000], t, rv))
    return ids


def test_library_for_marketer(client, team):
    assert client.get("/api/media?scope=library&type=reels", headers=hdr(2000)).json()["items"][0]["id"] == 901
    assert client.get("/api/media?scope=library&type=video", headers=hdr(2000)).json()["items"] == []     # возвращённое не видно
    assert [x["id"] for x in client.get("/api/media?scope=library&type=photo&best=1", headers=hdr(2000)).json()["items"]] == []
    assert client.get("/api/media?scope=library", headers=hdr(3000)).status_code == 403
    assert client.get("/api/mkt/posts", headers=hdr(3000)).status_code == 403


def test_post_needs_head_approval(client, team):
    p = client.post("/api/mkt/posts", json={"title": "Рилс Кафе", "file_ids": [901], "object_id": 731}, headers=hdr(2000)).json()
    assert p["status"] == "draft" and p["files"][0]["id"] == 901 and p["object_title"] == "Кафе"
    assert client.post(f"/api/mkt/posts/{p['id']}/submit", headers=hdr(2000)).status_code == 400            # нет даты
    p = client.post(f"/api/mkt/posts/{p['id']}", json={"title": "Рилс Кафе", "plan_date": "2026-11-20", "file_ids": [901],
                                                        "caption": "До/после"}, headers=hdr(2000)).json()
    assert client.post(f"/api/mkt/posts/{p['id']}/published", json={}, headers=hdr(2000)).status_code == 409  # без HEAD нельзя
    assert client.post(f"/api/mkt/posts/{p['id']}/submit", headers=hdr(2000)).json()["status"] == "pending"
    assert client.get("/api/head/pulse", headers=hdr(1000)).json()["posts"] == 1
    assert client.post(f"/api/mkt/posts/{p['id']}/review", json={"approve": True}, headers=hdr(2000)).status_code == 403
    assert client.post(f"/api/mkt/posts/{p['id']}/review", json={"approve": False}, headers=hdr(1000)).status_code == 400
    r = client.post(f"/api/mkt/posts/{p['id']}/review", json={"approve": False, "note": "другой трек"}, headers=hdr(1000)).json()
    assert r["status"] == "rejected" and r["review_note"] == "другой трек"
    client.post(f"/api/mkt/posts/{p['id']}/submit", headers=hdr(2000))
    assert client.post(f"/api/mkt/posts/{p['id']}/review", json={"approve": True}, headers=hdr(1000)).json()["status"] == "approved"
    assert client.post(f"/api/mkt/posts/{p['id']}", json={"title": "x"}, headers=hdr(2000)).status_code == 409   # утверждённое не правим
    again = client.post(f"/api/mkt/posts/{p['id']}/review", json={"approve": True}, headers=hdr(1000))   # HEAD 08.12: второе «Утверждаю» — не ошибка
    assert again.status_code == 200 and again.json()["status"] == "approved" and again.json()["already"]
    no = client.post(f"/api/mkt/posts/{p['id']}/review", json={"approve": False, "note": "x"}, headers=hdr(1000))
    assert no.status_code == 409 and "утверждено" in no.json()["detail"]
    assert client.post(f"/api/mkt/posts/{p['id']}/published", json={"url": "ftp://x"}, headers=hdr(2000)).status_code == 400
    d = client.post(f"/api/mkt/posts/{p['id']}/published", json={"url": "https://instagram.com/p/1"}, headers=hdr(2000)).json()
    assert d["status"] == "published" and d["url"].endswith("/p/1")
    plan = client.get("/api/mkt/posts?ym=2026-11", headers=hdr(2000)).json()
    assert plan["counts"]["published"] == 1 and plan["items"][0]["author"] == "P2000"
    assert client.get("/api/mkt/posts?ym=2026-12", headers=hdr(1000)).json()["items"] == []


def test_bad_media_and_cancel(client, team):
    assert client.post("/api/mkt/posts", json={"title": "x", "file_ids": [12345]}, headers=hdr(2000)).status_code == 400
    p = client.post("/api/mkt/posts", json={"title": "Сторис", "kind": "stories", "channel": "tiktok"}, headers=hdr(1000)).json()
    assert client.post(f"/api/mkt/posts/{p['id']}/cancel", headers=hdr(2000)).json()["status"] == "cancelled"
    assert client.get("/api/mkt/posts", headers=hdr(2000)).json()["items"] == []


def test_result_csv_ideas_shoots(client, team):
    p = client.post("/api/mkt/posts", json={"title": "Рилс", "plan_date": "2026-11-20", "caption": "т"}, headers=hdr(2000)).json()
    assert client.post(f"/api/mkt/posts/{p['id']}/result", json={"result": "good"}, headers=hdr(2000)).status_code == 409   # не вышла
    client.post(f"/api/mkt/posts/{p['id']}/submit", headers=hdr(2000))
    client.post(f"/api/mkt/posts/{p['id']}/review", json={"approve": True}, headers=hdr(1000))
    client.post(f"/api/mkt/posts/{p['id']}/published", json={}, headers=hdr(2000))
    r = client.post(f"/api/mkt/posts/{p['id']}/result", json={"result": "good", "views": 12000, "leads": 3}, headers=hdr(2000)).json()
    assert r["result"] == "good" and r["leads"] == 3
    csv = client.get("/api/mkt/posts.csv?ym=2026-11", headers=hdr(2000))
    assert csv.status_code == 200 and "дала результат" in csv.text and "12000" in csv.text
    i = client.post("/api/mkt/ideas", json={"title": "Говорящая голова: HEAD о бренде", "text": "1. Крупно…"}, headers=hdr(2000)).json()["id"]
    s = client.post("/api/mkt/shoots", json={"title": "Интервью", "shoot_date": "2026-11-18", "at_time": "11:00", "place": "Студия",
                                             "crew": [team[2000]], "idea_id": i}, headers=hdr(2000)).json()["id"]
    assert client.get("/api/mkt/ideas", headers=hdr(2000)).json()["items"][0]["status"] == "work"
    sh = client.get("/api/mkt/shoots?ym=2026-11", headers=hdr(1000)).json()
    assert sh["items"][0]["crew_names"] == ["P2000"] and sh["items"][0]["idea_title"].startswith("Говорящая")
    client.post(f"/api/mkt/shoots/{s}", json={"title": "Интервью", "shoot_date": "2026-11-18", "idea_id": i, "status": "done"}, headers=hdr(2000))
    assert client.get("/api/mkt/ideas", headers=hdr(2000)).json()["items"][0]["status"] == "done"
    assert client.get("/api/mkt/shoots", headers=hdr(3000)).status_code == 403


def test_ready_upload_and_review_day(client, team, monkeypatch):
    """Готовый рилс грузят прямо в публикацию (не в медиа объекта); HEAD утверждает все на день одной кнопкой."""
    from artgame import drive
    from test_files import FakeDrive
    FakeDrive.store = {}
    monkeypatch.setattr(drive, "Drive", FakeDrive)
    up = {"client_uid": "11111111-1111-4111-8111-111111111111", "name": "Сторис.mp4", "mime": "video/mp4", "size": 8}
    assert client.post("/api/mkt/uploads", json=up, headers=hdr(3000)).status_code == 403
    assert client.post("/api/mkt/uploads", json={**up, "mime": "application/pdf"}, headers=hdr(2000)).status_code == 400
    r = client.post("/api/mkt/uploads", json=up, headers=hdr(2000)).json()
    parent, size, mime = FakeDrive.pending
    assert parent.startswith(drive.MKT_CONTENT_ID + "/00 В работе/20")      # до утверждения — «02 КОНТЕНТ / 00 В работе / ГГГГ-ММ»
    assert client.post("/api/mkt/posts", json={"title": "x", "file_ids": [r["file_id"]]}, headers=hdr(2000)).status_code == 400   # ещё не долетел
    FakeDrive.store["drvREADY00001"] = {"parents": ["другая"], "size": "8", "mimeType": mime}
    assert client.post(f"/api/mkt/uploads/{r['file_id']}/done", json={"drive_id": "drvREADY00001"}, headers=hdr(2000)).status_code == 400
    FakeDrive.store["drvREADY00001"]["parents"] = [parent]
    f = client.post(f"/api/mkt/uploads/{r['file_id']}/done", json={"drive_id": "drvREADY00001"}, headers=hdr(2000)).json()
    assert f["kind"] == "pub" and f["url"]
    assert client.get("/api/media?scope=library&type=reels", headers=hdr(2000)).json()["items"][0]["id"] == 901   # в «Медиа» объектов не попал
    assert all(x["id"] != f["id"] for x in client.get("/api/media?scope=library&type=reels", headers=hdr(2000)).json()["items"])
    ids = []
    for t, day in [("Сторис 1", "2026-11-21"), ("Сторис 2", "2026-11-21"), ("Рилс", "2026-11-22")]:
        p = client.post("/api/mkt/posts", json={"title": t, "kind": "stories", "plan_date": day, "file_ids": [f["id"]]}, headers=hdr(2000)).json()
        assert p["files"][0]["id"] == f["id"]
        client.post(f"/api/mkt/posts/{p['id']}/submit", headers=hdr(2000))
        ids.append(p["id"])
    assert client.post("/api/mkt/review_day", json={"plan_date": "2026-11-21"}, headers=hdr(2000)).status_code == 403
    assert client.post("/api/mkt/review_day", json={"plan_date": "2026-11-21"}, headers=hdr(1000)).json() == {"approved": 2}
    assert [x["id"] for x in client.get("/api/mkt/posts?status=pending", headers=hdr(1000)).json()["items"]] == [ids[2]]
    # утверждено → финал в «03 ВЫШЛО / 2026 / 11 НОЯБРЬ» с именем по правилу (HEAD 26.11)
    st = FakeDrive.store["drvREADY00001"]
    assert st["parents"][0].startswith(drive.MKT_READY_ID + "/2026/11 ") and st["name"] == "БН_2026-11-21_Сторис_Сторис 2.mp4"


def test_jobs_lead_checks_first_and_norms(client, team):
    """Отдел: исполнитель → руководитель («Проверено») → HEAD; сторис-мейкер правит только своё; таргетолог план не трогает."""
    ids = {}
    for tg, job in [(2100, "lead"), (2200, "stories"), (2300, "target"), (2400, "video")]:
        pid = client.post("/api/register", json={"full_name": f"M{tg}"}, headers=hdr(tg)).json()["id"]
        r = client.post(f"/api/people/{pid}", json={"role_code": "marketer", "zones": ["marketing"], "mkt_job": job}, headers=hdr(1000))
        assert r.status_code == 200 and r.json()["mkt_job"] == job
        ids[tg] = pid
    assert client.post(f"/api/people/{ids[2400]}", json={"mkt_job": "boss"}, headers=hdr(1000)).status_code == 400
    assert client.get("/api/me", headers=hdr(2100)).json()["mkt_job"] == "lead"
    body = {"title": "Сторис утро", "kind": "stories", "plan_date": "2026-11-20", "caption": "т"}
    assert client.post("/api/mkt/posts", json=body, headers=hdr(2300)).status_code == 403      # таргетолог
    assert client.post("/api/mkt/posts", json=body, headers=hdr(2400)).status_code == 403      # видеограф
    assert client.post("/api/mkt/shoots", json={"title": "Объект", "shoot_date": "2026-11-18"}, headers=hdr(2400)).status_code == 200
    assert client.post("/api/mkt/shoots", json={"title": "Объект", "shoot_date": "2026-11-18"}, headers=hdr(2200)).status_code == 403
    p = client.post("/api/mkt/posts", json=body, headers=hdr(2200)).json()
    other = client.post("/api/mkt/posts", json={**body, "title": "Рилс"}, headers=hdr(2000)).json()
    assert client.post(f"/api/mkt/posts/{other['id']}", json=body, headers=hdr(2200)).status_code == 403   # чужое
    assert client.post(f"/api/mkt/posts/{p['id']}/submit", headers=hdr(2200)).json()["status"] == "check"
    assert client.get("/api/head/pulse", headers=hdr(1000)).json()["posts"] == 0                # до HEAD ещё не дошло
    assert client.post(f"/api/mkt/posts/{p['id']}/review", json={"approve": True}, headers=hdr(1000)).status_code == 409
    assert client.post(f"/api/mkt/posts/{p['id']}/check", json={"approve": True}, headers=hdr(2200)).status_code == 403
    r = client.post(f"/api/mkt/posts/{p['id']}/check", json={"approve": False, "note": "логотип мелко"}, headers=hdr(2100)).json()
    assert r["status"] == "rejected" and r["reviewer"] == "M2100"
    client.post(f"/api/mkt/posts/{p['id']}/submit", headers=hdr(2200))
    assert client.get("/api/mkt/posts?ym=2026-11", headers=hdr(2100)).json()["to_check"] == 1
    r = client.post(f"/api/mkt/posts/{p['id']}/check", json={"approve": True}, headers=hdr(2100)).json()
    assert r["status"] == "pending" and r["checked"] == "M2100"
    assert client.post(f"/api/mkt/posts/{p['id']}/review", json={"approve": True}, headers=hdr(1000)).json()["status"] == "approved"
    lead_post = client.post("/api/mkt/posts", json={**body, "title": "От руководителя"}, headers=hdr(2100)).json()
    assert client.post(f"/api/mkt/posts/{lead_post['id']}/submit", headers=hdr(2100)).json()["status"] == "pending"   # руководитель — сразу HEAD
    client.post(f"/api/mkt/posts/{p['id']}/published", json={}, headers=hdr(2200))
    norms = {n["kind"]: n for n in client.get("/api/mkt/posts?ym=2026-11", headers=hdr(2300)).json()["norms"]}
    assert {k: v for k, v in norms["stories"].items() if k != "behind"} == {"kind": "stories", "title": "Сторис", "per_month": 70, "planned": 3, "done": 1}
    assert norms["reels"]["per_month"] == 8 and norms["reels"]["planned"] == 0
    assert client.post("/api/mkt/norms", json={"kind": "stories", "per_month": 60}, headers=hdr(2100)).status_code == 403
    assert client.post("/api/mkt/norms", json={"kind": "stories", "per_month": 60}, headers=hdr(1000)).status_code == 200
    assert client.get("/api/mkt/posts?ym=2026-11", headers=hdr(1000)).json()["norms"][2]["per_month"] == 60


def test_shoot_hints(client, team):
    """Доска «Съёмки» (HEAD 07.12): все проекты месяца — в работе и сданные, с подсказкой по этапу; запрет клиента — с пометкой, в конце;
    стоящая съёмка — датой, проект не пропадает. Фильтры: город, этап; прошлый месяц — по сменам и дате сдачи."""
    from datetime import date
    today = date.today()
    with db.pool.connection() as c:
        c.execute("""INSERT INTO objects (id, title, city, bitrix_stage, publish_ok) VALUES (745, 'Школа', 'Шымкент', 'UC_AV00QK', true),
                     (750, 'Запрет', 'Астана', 'UC_AV00QK', false), (760, 'Счёт', 'Астана', 'FINAL_INVOICE', NULL)""")
        c.execute("INSERT INTO objects (id, title, city, bitrix_stage, status, done_on) VALUES (770, 'Кафе', 'Астана', 'WON', 'done', %s), (780, 'Старый', 'Астана', 'WON', 'done', '2025-03-10')", (today,))
        c.execute("""INSERT INTO shifts (client_uid, person_id, object_id, zone_code, started_at, ended_at)
                     VALUES (gen_random_uuid(), %s, 745, 'mural', now() - interval '1 day', now() - interval '20 hours'),
                            (gen_random_uuid(), %s, 780, 'mural', '2025-03-05 10:00+05', '2025-03-05 18:00+05')""", (team[3000], team[3000]))
    assert client.get("/api/mkt/hints", headers=hdr(3000)).status_code == 403
    d = client.get("/api/mkt/hints", headers=hdr(2000)).json()
    assert [(x["object_id"], x["why"]) for x in d["items"]] == [(745, "start"), (770, "final"), (731, "before"), (750, "before")]
    assert d["items"][-1]["no_publish"] and "«После»" in d["items"][1]["what"] and d["counts"] == {"before": 2, "work": 1, "done": 1}
    client.post("/api/mkt/shoots", json={"title": "Процесс", "shoot_date": str(today), "object_id": 745}, headers=hdr(2000))
    x = client.get("/api/mkt/hints", headers=hdr(2000)).json()["items"][0]
    assert x["object_id"] == 745 and x["shoot"]["date"] == str(today)
    assert [x["object_id"] for x in client.get("/api/mkt/hints?stage=done", headers=hdr(2000)).json()["items"]] == [770]
    assert [x["object_id"] for x in client.get("/api/mkt/hints?city=Шымкент", headers=hdr(2000)).json()["items"]] == [745]
    old = client.get("/api/mkt/hints?ym=2025-03", headers=hdr(2000)).json()["items"]
    assert [(x["object_id"], x["why"]) for x in old] == [(780, "after")] and "Вернуться" in old[0]["what"]
    i = client.post("/api/mkt/ideas", json={"title": "Говорящая голова"}, headers=hdr(2000)).json()["id"]
    assert client.get("/api/mkt/hints", headers=hdr(1000)).json()["ideas"][0]["id"] == i
    # в карточке проекта у маркетинга — та же подсказка
    assert client.get("/api/objects/770/shoots", headers=hdr(2000)).json()["hint"]["why"] == "final"


def test_brand_shelves(client, team, monkeypatch):
    """«Бренд»: полки по задачам; агентству — только готовые файлы, исходники и «Печать» — своим, «Служебное» — HEAD."""
    from artgame import brand, drive
    from test_files import FakeDrive
    F = drive.FOLDER
    logo = "11nFXvEyYdRgu5PHkW-ipAA1adozukx4q"
    FakeDrive.tree = {logo: [{"id": "fSUB", "name": "Лого Стилизация", "mimeType": F}, {"id": "logoPNG", "name": "logo.png", "mimeType": "image/png", "size": "3"},
                             {"id": "logoAI", "name": "logo.ai", "mimeType": "application/postscript", "size": "9"},
                             {"id": "gdoc", "name": "Заметки", "mimeType": "application/vnd.google-apps.document"}],
                      "fSUB": [{"id": "subPNG", "name": "neon.png", "mimeType": "image/png", "size": "3"}]}
    FakeDrive.store = {"logoPNG": {"name": "logo.png", "size": "3", "mimeType": "image/png", "data": b"png"},
                       "secret": {"name": "s", "size": "1", "mimeType": "text/plain", "data": b"x", "parents": ["other"]}}
    monkeypatch.setattr(drive, "Drive", FakeDrive)
    brand.PARENT.clear()
    assert client.get("/api/mkt/brand", headers=hdr(3000)).status_code == 403
    keys = [s["key"] for s in client.get("/api/mkt/brand", headers=hdr(2000)).json()["shelves"]]
    assert "logo" in keys and "print" not in keys and "inner" not in keys                      # агентство
    assert {"print", "inner"} <= {s["key"] for s in client.get("/api/mkt/brand", headers=hdr(1000)).json()["shelves"]}
    a = client.get("/api/mkt/brand?shelf=logo", headers=hdr(2000)).json()
    assert [f["name"] for f in a["files"]] == ["logo.png"] and a["hidden"] == 1 and [f["name"] for f in a["folders"]] == ["Лого Стилизация"]
    h = client.get("/api/mkt/brand?shelf=logo", headers=hdr(1000)).json()
    assert [(f["name"], f["source"]) for f in h["files"]] == [("logo.ai", True), ("logo.png", False)]
    sub = client.get("/api/mkt/brand?shelf=logo&folder=fSUB", headers=hdr(2000)).json()
    assert sub["path"] == [{"id": "fSUB", "name": "Лого Стилизация"}] and sub["files"][0]["thumb"]
    r = client.get(a["files"][0]["url"])
    assert r.status_code == 200 and r.content == b"png"
    assert "attachment" in client.get(a["files"][0]["url"] + "&dl=1").headers["content-disposition"]
    assert client.get(a["files"][0]["url"].replace("logoPNG", "secret")).status_code == 403    # подпись — только на показанное
    assert client.get("/api/mkt/brand?shelf=print", headers=hdr(2000)).status_code == 404       # полка не для агентства
    assert client.get("/api/mkt/brand?shelf=fonts&folder=fSUB", headers=hdr(2000)).status_code == 404   # папка с другой полки
    assert client.get("/api/mkt/brand?shelf=logo&folder=secret", headers=hdr(2000)).status_code == 404
    book = client.get("/api/mkt/brand", headers=hdr(2000)).json()["book"]
    assert len(book) == 8 and book[2]["shelves"] == ["logo", "fonts", "bg"] and book[0]["art"].startswith("t_stickers/")
    # новые элементы пака: картинки из папки Диска появляются сами, прочее не показываем
    FakeDrive.tree[brand.KIT_NEW_ID] = [{"id": "newSTAR", "name": "Звезда новая.png", "mimeType": "image/png", "size": "5"}, {"id": "newDOC", "name": "бриф.docx", "mimeType": "application/msword", "size": "9"}]
    new = client.get("/api/mkt/kit/new", headers=hdr(2000)).json()["items"]
    assert [(x["title"], x["g"]) for x in new] == [("Звезда новая", "new")] and "/brand/file/newSTAR" in new[0]["url"]
    assert client.get("/api/mkt/kit/new", headers=hdr(3000)).status_code == 403


def test_ads_kind_and_shoot_upload(client, team, monkeypatch):
    """Реклама утверждается как публикация; таргетолог ставит только её. Маркетинг кладёт снятое в папку сделки, но не «рилс в оплату»."""
    from artgame import drive
    from test_files import FakeDrive
    monkeypatch.setattr(drive, "Drive", FakeDrive)
    pid = client.post("/api/register", json={"full_name": "T"}, headers=hdr(2300)).json()["id"]
    client.post(f"/api/people/{pid}", json={"role_code": "marketer", "zones": ["marketing"], "mkt_job": "target"}, headers=hdr(1000))
    ad = {"title": "Кампания: роспись фасадов", "kind": "ad", "channel": "instagram", "plan_date": "2026-11-20", "caption": "Текст объявления"}
    assert client.post("/api/mkt/posts", json={**ad, "kind": "reels"}, headers=hdr(2300)).status_code == 403
    from artgame import adcreative
    monkeypatch.setattr(adcreative, "ASK", lambda imgs, text: {"score": 6, "verdict": "поправить", "strong": "понятный оффер",
                                                                "issues": ["первый кадр — логотип"], "fix": "начни с готовой стены", "_usd": 0.01})
    p = client.post("/api/mkt/posts", json=ad, headers=hdr(2300)).json()
    assert client.post(f"/api/mkt/posts/{p['id']}/submit", headers=hdr(2300)).status_code == 400          # HEAD 07.12: без брифа — нельзя
    p = client.post(f"/api/mkt/posts/{p['id']}", json={**ad, "ad_brief": {"audience": "владельцы кафе Астаны", "budget_day": "10", "days": 7, "goal": "переписки"}},
                    headers=hdr(2300)).json()
    assert p["ad_brief"] == {"audience": "владельцы кафе Астаны", "budget_day": 10.0, "days": 7, "goal": "переписки"}
    assert client.post(f"/api/mkt/posts/{p['id']}/submit", headers=hdr(2300)).json()["status"] == "pending"   # руководителя нет — сразу HEAD
    rv = client.get(f"/api/mkt/posts/{p['id']}/ad_review", headers=hdr(1000)).json()["review"]    # разбор креатива пришёл сам
    assert rv["score"] == 6 and rv["verdict"] == "поправить" and rv["issues"] == ["первый кадр — логотип"]
    norms = {n["kind"]: n for n in client.get("/api/mkt/posts?ym=2026-11", headers=hdr(2300)).json()["norms"]}
    assert norms["ad"]["per_month"] == 2 and norms["ad"]["planned"] == 1
    up = {"client_uid": "22222222-2222-4222-8222-222222222222", "kind": "media", "name": "Процесс.mp4", "mime": "video/mp4", "size": 9}
    assert client.post("/api/objects/731/uploads", json={**up, "media_type": "reels"}, headers=hdr(2000)).status_code == 400
    assert client.post("/api/objects/731/uploads", json={**up, "media_type": "video"}, headers=hdr(2000)).status_code == 200


def test_ads_channels_origin_report(client, team, monkeypatch):
    """«Реклама»: площадка лида — сама по фразе из ссылки или отметка МОП; отчёт: расход, заявки, сделки, цена заявки, «сливает»."""
    from artgame import ads, bx, chats
    leads = [{"ID": "101", "STATUS_ID": "CONVERTED"}, {"ID": "102", "STATUS_ID": "NEW"}, {"ID": "103", "STATUS_ID": "NEW"}, {"ID": "104", "STATUS_ID": "CONVERTED"}]
    deals = [{"ID": "9001", "LEAD_ID": "101", "OPPORTUNITY": "450000", "STAGE_SEMANTIC_ID": "S"},
             {"ID": "9002", "LEAD_ID": "104", "OPPORTUNITY": "200000", "STAGE_SEMANTIC_ID": "P"}]

    def read(method, params):
        if method == "crm.lead.list":
            return {"result": leads, "total": len(leads)}
        if method == "crm.deal.list":
            rows = [d for d in deals if int(d["LEAD_ID"]) in params["filter"]["LEAD_ID"]]
            return {"result": rows, "total": len(rows)}
        return {"result": []}
    monkeypatch.setattr(bx, "READ", read)
    mop = client.post("/api/register", json={"full_name": "МОП"}, headers=hdr(6000)).json()["id"]
    client.post(f"/api/people/{mop}", json={"role_code": "mop", "zones": ["sales"]}, headers=hdr(1000))
    ch = {c["title"]: c["id"] for c in client.get("/api/mkt/channels", headers=hdr(6000)).json()}
    assert {"OLX", "Таргет Instagram", "2ГИС"} <= set(ch)
    assert client.get("/api/mkt/channels", headers=hdr(3000)).status_code == 403
    # сама: первая фраза клиента из ссылки OLX
    hist = {"users": {"7": {"connector": True}}, "message": {"1": {"id": "1", "senderid": "7", "text": "Здравствуйте! Пишу с OLX. Сколько стоит?", "date": "2026-11-10T10:00:00+05:00"},
                                                              "2": {"id": "2", "senderid": "5", "text": "Добрый день", "date": "2026-11-10T10:05:00+05:00"}}}
    chats._origin(101, hist)
    chats._origin(102, {"users": {"7": {"connector": True}}, "message": {"1": {"id": "1", "senderid": "7", "text": "Привет", "date": "2026-11-10"}}})
    with db.pool.connection() as c:
        assert ads.origin_of(c, 101)["title"] == "OLX" and ads.origin_of(c, 101)["auto"] and ads.origin_of(c, 102) is None
    # МОП отмечает сам; маркетолог за МОП не отмечает
    assert client.post("/api/bx/leads/102/origin", json={"channel_id": ch["Таргет Instagram"]}, headers=hdr(2000)).status_code == 403
    r = client.post("/api/bx/leads/102/origin", json={"channel_id": ch["Таргет Instagram"]}, headers=hdr(6000)).json()
    assert r == {"channel_id": ch["Таргет Instagram"], "title": "Таргет Instagram", "auto": False}
    # расход: обычный маркетолог не вносит, HEAD вносит
    sp = {"channel_id": ch["OLX"], "ym": "2026-11", "amount": 30000}
    assert client.post("/api/mkt/spend", json=sp, headers=hdr(2000)).status_code == 403
    for title, amount in [("OLX", 30000), ("Таргет Instagram", 120000), ("2ГИС", 15000)]:
        assert client.post("/api/mkt/spend", json={"channel_id": ch[title], "ym": "2026-11", "amount": amount}, headers=hdr(1000)).status_code == 200
    d = client.get("/api/mkt/ads?ym=2026-11&fresh=1", headers=hdr(2000)).json()
    row = {x["title"]: x for x in d["items"]}
    assert (row["OLX"]["leads"], row["OLX"]["deals"], row["OLX"]["won"], row["OLX"]["won_sum"], row["OLX"]["cpl"], row["OLX"]["verdict"]) == (1, 1, 1, 450000.0, 30000, "works")
    assert (row["Таргет Instagram"]["leads"], row["Таргет Instagram"]["cpl"], row["Таргет Instagram"]["verdict"]) == (1, 120000, "weak")
    assert row["2ГИС"]["verdict"] == "burns" and row["2ГИС"]["leads"] == 0
    assert d["unknown"]["leads"] == 2 and d["unknown"]["deals"] == 1 and d["total"] == {"leads": 4, "spend": 165000.0, "spend_usd": None} and not d["can_edit"]
    # ссылки появляются после номера WhatsApp; площадку не удаляем, а выключаем; одинаковую фразу двум площадкам нельзя
    assert row["OLX"]["link"] is None
    assert client.post("/api/mkt/wa_phone", json={"phone": "+7 (705) 123-45-67"}, headers=hdr(1000)).json() == {"wa_phone": "77051234567"}
    d = client.get("/api/mkt/ads?ym=2026-11", headers=hdr(1000)).json()
    assert d["can_edit"] and [x for x in d["items"] if x["title"] == "OLX"][0]["link"].startswith("https://wa.me/77051234567?text=%D0%97")
    assert client.post("/api/mkt/channels", json={"title": "Крыша", "phrase": "здравствуйте пишу с olx"}, headers=hdr(1000)).status_code == 409
    new = client.post("/api/mkt/channels", json={"title": "Крыша", "phrase": "Пишу с Крыши"}, headers=hdr(1000)).json()["id"]
    assert client.post(f"/api/mkt/channels/{new}", json={"title": "Крыша", "active": False}, headers=hdr(1000)).status_code == 200
    assert "Крыша" not in [c["title"] for c in client.get("/api/mkt/channels", headers=hdr(6000)).json()]


def test_ad_labels(client, team):
    """Метка кампании: своя фраза WhatsApp и ссылка на сайт; заявка по фразе получает площадку и кампанию."""
    from artgame import ads
    ch = {c["title"]: c["id"] for c in client.get("/api/mkt/channels", headers=hdr(1000)).json()}
    client.post("/api/mkt/wa_phone", json={"phone": "77051234567"}, headers=hdr(1000))
    assert client.post("/api/mkt/labels", json={"channel_id": ch["Таргет Instagram"], "title": "Кафе, декабрь"}, headers=hdr(2000)).status_code == 403
    lb = client.post("/api/mkt/labels", json={"channel_id": ch["Таргет Instagram"], "title": "Кафе, декабрь"}, headers=hdr(1000)).json()[0]
    assert lb["phrase"] == f"Здравствуйте! Увидел вашу рекламу в Instagram. Реклама №{lb['id']}." and lb["wa_link"].startswith("https://wa.me/77051234567?text=")
    assert lb["site_link"] == f"https://artgame.kz/?utm_source=target_instagram&utm_medium=cpc&utm_campaign=ag{lb['id']}"
    ads.auto_origin(555, lb["phrase"] + " Сколько стоит?")
    ads.auto_origin(556, "Здравствуйте! Пишу с OLX.")
    with db.pool.connection() as c:
        o = c.execute("SELECT channel_id, label_id FROM lead_origin WHERE lead_id=555").fetchone()
        assert (o["channel_id"], o["label_id"]) == (ch["Таргет Instagram"], lb["id"])
        assert c.execute("SELECT label_id FROM lead_origin WHERE lead_id=556").fetchone()["label_id"] is None
    got = client.get(f"/api/mkt/labels?channel_id={ch['Таргет Instagram']}", headers=hdr(2000)).json()
    assert got[0]["leads"] == 1
    assert client.post(f"/api/mkt/labels/{lb['id']}", json={"active": False}, headers=hdr(1000)).json()[0]["active"] is False


def test_shoots_in_content_plan(client, team):
    """HEAD 07.12 «всё должно попадать в контент-план, и съёмки»: назначенные съёмки месяца приходят вместе с публикациями."""
    from datetime import date
    d = date.today()
    sid = client.post("/api/mkt/shoots", json={"title": "Студия: интервью", "shoot_date": str(d), "place_kind": "studio", "place": "Студия"}, headers=hdr(2000)).json()["id"]
    r = client.get(f"/api/mkt/posts?ym={d:%Y-%m}", headers=hdr(2000)).json()
    assert [(x["id"], x["title"], str(x["shoot_date"])) for x in r["shoots"]] == [(sid, "Студия: интервью", str(d))]
    assert client.get(f"/api/mkt/posts?ym=2020-01", headers=hdr(2000)).json()["shoots"] == []


def test_ads_live_link_and_verdict(client, team, monkeypatch):
    """После запуска: объявление Meta без утверждённого креатива — «без утверждения»; связали — согласовано. Вердикт по плану цены заявки."""
    from datetime import date, timedelta
    from psycopg.types.json import Jsonb
    from artgame import adrules
    today = adrules._today()
    pid = client.post("/api/mkt/posts", json={"title": "Фасады", "kind": "ad", "plan_date": str(today), "caption": "Текст",
                                              "ad_brief": {"audience": "бизнес", "budget_day": 10}}, headers=hdr(1000)).json()["id"]
    with db.pool.connection() as c:
        for d in range(3):
            c.execute("""INSERT INTO mkt_meta_ad_day (ad_id, day, account, ad_name, campaign_id, campaign_name, spend, currency, impressions, clicks, messages)
                         VALUES ('a1', %s, 'act_1', 'Рилс фасад', 'c1', 'Фасады', 4700, 'KZT', 1000, 20, 2)""", (today - timedelta(days=d),))
        c.execute("UPDATE mkt_meta_ad_day SET spend_src=10, currency_src='USD'")
        c.execute("INSERT INTO constants_versions (checksum, values) VALUES ('p', %s)", (Jsonb({"mkt.cpl_plan": {"value": "7", "status": "Утверждено", "who": "HEAD"}}),))
    live = client.get("/api/mkt/ads/live", headers=hdr(1000)).json()
    assert live["unapproved"] == 1 and live["items"][0]["spend"] == 30.0 and live["items"][0]["currency"] == "USD"
    assert client.post(f"/api/mkt/posts/{pid}/ad_link", json={"ad_ids": ["a1"]}, headers=hdr(1000)).status_code == 409   # ещё не утверждён
    with db.pool.connection() as c:
        c.execute("UPDATE mkt_posts SET status='approved' WHERE id=%s", (pid,))
    assert client.post(f"/api/mkt/posts/{pid}/ad_link", json={"ad_ids": ["a1"]}, headers=hdr(1000)).json()["ad_ids"] == ["a1"]
    assert client.get("/api/mkt/ads/live", headers=hdr(1000)).json()["unapproved"] == 0
    camp = client.get("/api/mkt/adstats?days=7", headers=hdr(1000)).json()["campaigns"][0]
    assert camp["spend"] == 30.0 and camp["results"] == 6 and camp["cpr"] == 5.0 and camp["verdict"]["key"] == "scale"
    assert camp["ads"][0]["approved"] is True and camp["unapproved"] == 0
