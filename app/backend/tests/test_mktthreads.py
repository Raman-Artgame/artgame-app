"""Threads-агент (HEAD 03.12): план недели → черновики «у HEAD» → «Утвердить все» → публикация сама в своё время;
комментарии — черновик ответа по кнопке, заказ — МОП; статистика; отдельный бюджет 10 $."""
from datetime import date, datetime, timezone

import pytest

from conftest import hdr

from artgame import mktbeauty, db, mktbudget, mktthreads, notify


@pytest.fixture
def week0712(monkeypatch):
    """Экран Threads показывает неделю «сегодня» −7…+14 дней; тесты планируют неделю 07.12 — «сегодня» для экрана = 08.12."""
    monkeypatch.setattr(mktthreads, "_now", lambda: datetime(2026, 12, 8, 0, 1, tzinfo=mktthreads.TZ))


def test_agent(client, monkeypatch, week0712):
    out, calls = [], []
    monkeypatch.setattr(notify, "SEND", lambda tg, text, rows=None: out.append((tg, text, rows)))
    monkeypatch.setattr(mktthreads, "WAIT", 0)

    def ai(kind, system, user, schema, max_tokens=4000):
        if kind == "threads_plan":
            assert "Работы 35%" in user and "Нейрослоп" in system
            return {"posts": [{"day": 3, "slot": 0, "pillar": "Работы", "topic": "Стена за 5 ночей", "angle": "история"},
                              {"day": 4, "slot": 1, "pillar": "Вовлечение", "topic": "Роспись или печать?", "angle": "вопрос"}], "why": "баланс",
                    "_usd": 0.4, "_model": "claude-opus-5-5"}
        if kind == "threads_post":
            return {"texts": [{"n": 0, "text": "Пять ночей, одна стена."}, {"n": 1, "text": "Угадаете, где роспись?"}], "_usd": 0.05, "_model": "x"}
        return {"kind": "order" if "сколько" in user else "thanks", "draft": "Спасибо! Напишите нам в директ", "_usd": 0.001, "_model": "x"}
    monkeypatch.setattr(mktthreads, "AI", ai)

    def tapi(method, path, params=None):
        calls.append((method, path, params))
        if path == "me/threads":
            return {"id": "c1"}
        if path == "me/threads_publish":
            return {"id": "m1"}
        if path == "me":
            return {"username": "artgame.world"}
        if path.endswith("/replies"):
            return {"data": [{"id": "r1", "text": "Класс!", "username": "aru"}, {"id": "r2", "text": "сколько стоит такое?", "username": "bek"},
                             {"id": "r3", "text": "наш ответ", "username": "artgame.world"}]}
        if path.endswith("/insights"):
            return {"data": [{"name": "views", "values": [{"value": 1200}]}, {"name": "likes", "values": [{"value": 40}]}]}
        return {"permalink": "https://www.threads.com/@artgame.world/post/x"}
    monkeypatch.setattr(mktthreads, "TAPI", tapi)
    client.post("/api/register", json={"full_name": "Раман Холопов"}, headers=hdr(1000))
    m = client.post("/api/register", json={"full_name": "Дана МОП"}, headers=hdr(4000)).json()["id"]
    client.post(f"/api/people/{m}", json={"role_code": "mop"}, headers=hdr(1000))
    k = client.post("/api/register", json={"full_name": "Кристина"}, headers=hdr(2700)).json()["id"]
    client.post(f"/api/people/{k}", json={"role_code": "marketer", "zones": ["marketing"], "mkt_job": "lead"}, headers=hdr(1000))
    assert client.get("/api/mkt/threads", headers=hdr(2700)).status_code == 403
    client.post(f"/api/mkt/places/access/{k}", json={"places": ["threads"]}, headers=hdr(1000))
    r = mktthreads.plan_week(date(2026, 12, 7))                                  # понедельник
    assert r["n"] == 2 and mktthreads.plan_week(date(2026, 12, 7))["skip"]
    assert "план недели с 07.12 — 2 постов" in out[-1][1] and out[-1][2][0][0]["callback_data"] == "thr_all_20261207"
    d = client.get("/api/mkt/threads", headers=hdr(2700)).json()
    assert [x["status"] for x in d["posts"]] == ["pending", "pending"] and d["budget"]["budget"] == 10
    assert mktthreads.publish(datetime(2026, 12, 10, 12, tzinfo=timezone.utc)) == []          # не утверждено — не выходит
    assert mktthreads.on_button(2700, "thr_all_20261207")[0] == "Утверждает только HEAD"
    assert mktthreads.on_button(1000, "thr_all_20261207")[0].startswith("Утверждено: 2")
    assert mktthreads.publish(datetime(2026, 12, 10, 3, tzinfo=timezone.utc)) == []           # 08:00 Астаны — рано
    done = mktthreads.publish(datetime(2026, 12, 10, 8, tzinfo=timezone.utc))                 # 13:00 — пост на 12:30 выходит
    assert len(done) == 1 and calls[0][2]["text"] == "Пять ночей, одна стена."
    # комментарии: спасибо — черновик по кнопке; «сколько стоит» — МОП тоже; свои — пропускаем
    assert mktthreads.replies() == 2
    texts = [t for _, t, _ in out]
    assert any("Спрашивают про заказ" in t for t in texts) and any(tg == 4000 for tg, _, _ in out)
    assert mktthreads.on_button(2700, "thr_r_r1")[0] == "Ответ уйдёт в течение 10 минут"
    assert mktthreads.send_replies() == 1 and calls[-2][2]["reply_to_id"] == "r1"
    assert mktthreads.stats() == 1
    with db.pool.connection() as c:
        assert c.execute("SELECT views FROM mkt_threads_stats").fetchone()["views"] == 1200
        assert mktbudget.state(c, "threads")["spent"] > 0.4 and mktbudget.state(c)["spent"] == 0      # отдельный котёл


def test_connect_and_media(client, monkeypatch):
    """HEAD 04.12: ключи вставляет HEAD в «Площадках», вход кнопкой, токен продлевается сам; пост с фото/видео — с медиа."""
    import time
    from urllib.parse import parse_qs, urlparse
    client.post("/api/register", json={"full_name": "Раман Холопов"}, headers=hdr(1000))
    k = client.post("/api/register", json={"full_name": "Кристина"}, headers=hdr(2700)).json()["id"]
    client.post(f"/api/people/{k}", json={"role_code": "marketer", "zones": ["marketing"], "mkt_job": "lead"}, headers=hdr(1000))
    client.post(f"/api/mkt/places/access/{k}", json={"places": ["threads"]}, headers=hdr(1000))
    d = client.get("/api/mkt/threads", headers=hdr(1000)).json()
    assert not d["token"] and not d["keys"] and d["redirect"].endswith("/api/mkt/threads/callback")
    assert client.post("/api/mkt/threads/connect", headers=hdr(1000)).status_code == 409
    assert client.post("/api/mkt/threads/keys", json={"app_id": "123456789", "app_secret": "ab" * 16}, headers=hdr(2700)).status_code == 403
    assert client.post("/api/mkt/threads/keys", json={"app_id": "x", "app_secret": "y"}, headers=hdr(1000)).status_code == 422
    assert client.post("/api/mkt/threads/keys", json={"app_id": "123456789", "app_secret": "ab" * 16}, headers=hdr(1000)).json()["ok"]
    url = client.post("/api/mkt/threads/connect", headers=hdr(1000)).json()["url"]
    q = parse_qs(urlparse(url).query)
    assert url.startswith("https://threads.com/oauth/authorize") and q["client_id"] == ["123456789"] and "threads_content_publish" in q["scope"][0]
    http = []

    def fake(method, url, params):
        http.append((method, url, params))
        if url.endswith("/oauth/access_token"):
            assert params["client_secret"] == "ab" * 16 and params["code"] == "C0DE"
            return {"access_token": "short", "user_id": "u1"}
        if url.endswith("/access_token"):
            return {"access_token": "long1", "expires_in": 5184000}
        if url.endswith("/refresh_access_token"):
            return {"access_token": "long2", "expires_in": 5184000}
        if url.endswith("/me"):
            return {"username": "artgame.kz"}
        return {"id": "x"}
    monkeypatch.setattr(mktthreads, "HTTP", fake)
    assert "устарела" in client.get("/api/mkt/threads/callback", params={"code": "C0DE", "state": "чужой"}).text
    url = client.post("/api/mkt/threads/connect", headers=hdr(1000)).json()["url"]
    st = parse_qs(urlparse(url).query)["state"][0]
    assert "@artgame.kz подключён" in client.get("/api/mkt/threads/callback", params={"code": "C0DE#_", "state": st}).text
    assert "устарела" in client.get("/api/mkt/threads/callback", params={"code": "C0DE", "state": st}).text      # разовая
    d = client.get("/api/mkt/threads", headers=hdr(2700)).json()
    assert d["token"] and d["user"]["username"] == "artgame.kz" and "secret" not in str(d)
    assert mktthreads.token() == "long1"
    with db.pool.connection() as c:                                       # неделя прошла — продлит сам
        a = mktthreads._get(c, "threads_auth", None)
        mktthreads._put(c, "threads_auth", {**a, "at": time.time() - 8 * 86400})
    assert mktthreads.token() == "long2" and http[-1][1].endswith("/refresh_access_token")
    # пост с двумя фото — карусель; ссылки на файлы — полные и подписанные
    with db.pool.connection() as c:
        hid = c.execute("SELECT id FROM people WHERE tg_id=1000").fetchone()["id"]
        c.execute("INSERT INTO objects (id, title, city, status) VALUES (777, 'Стена', 'Алматы', 'active') ON CONFLICT (id) DO NOTHING")
        f = [c.execute("""INSERT INTO files (client_uid, object_id, kind, name, mime, size, drive_id, uploaded_by, status)
                          VALUES (gen_random_uuid(), 777, 'media', %s, %s, 1, %s, %s, 'ready') RETURNING id""",
                       (n, m, "drv" + n, hid)).fetchone()["id"] for n, m in (("a.jpg", "image/jpeg"), ("b.mp4", "video/mp4"))]
        c.execute("""INSERT INTO mkt_posts (title, channel, kind, plan_date, caption, status, author_id, file_ids)
                     VALUES ('Стена', 'threads', 'post', current_date - 1, 'Было — стало', 'approved', %s, %s)""", (hid, f))
    calls = []

    def tapi(method, path, params=None):
        calls.append((method, path, params))
        if path == "me/threads":
            return {"id": f"c{len(calls)}"}
        if path == "me/threads_publish":
            return {"id": "m1"}
        return {"status": "FINISHED", "permalink": "https://www.threads.com/@artgame.kz/post/y"}
    monkeypatch.setattr(mktthreads, "TAPI", tapi)
    monkeypatch.setattr(mktthreads, "WAIT", 0)
    noon = datetime.now(mktthreads.TZ).replace(hour=14, minute=0)          # опоздавший выходит днём
    assert len(mktthreads.publish(noon)) == 1
    posts = [p for _, path, p in calls if path == "me/threads"]
    assert posts[0]["media_type"] == "IMAGE" and posts[0]["is_carousel_item"] == "true" and "/api/files/" in posts[0]["image_url"] and "sig=" in posts[0]["image_url"]
    assert posts[1]["media_type"] == "VIDEO" and posts[1]["video_url"].startswith("http")
    assert posts[2]["media_type"] == "CAROUSEL" and posts[2]["text"] == "Было — стало" and posts[2]["children"].count(",") == 1


def test_plan_with_media(client, monkeypatch, week0712):
    """HEAD 04.12: посты Threads с фото — агент выбирает объект и формат, фото подбираются по автометкам; «Собрать заново»."""
    import json as _j
    from datetime import date as _d
    monkeypatch.setattr(notify, "SEND", lambda *a, **k: None)
    client.post("/api/register", json={"full_name": "Раман Холопов"}, headers=hdr(1000))
    with db.pool.connection() as c:
        hid = c.execute("SELECT id FROM people WHERE tg_id=1000").fetchone()["id"]
        c.execute("INSERT INTO objects (id, title, city, status, done_on) VALUES (901, 'Паркинг', 'Шымкент', 'active', current_date - 5), "
                  "(902, 'Колледж', 'Астана', 'active', current_date - 9) ON CONFLICT (id) DO NOTHING")
        def put(o, n, mime, tags):
            return c.execute("""INSERT INTO files (client_uid, object_id, kind, name, mime, size, drive_id, uploaded_by, status, ai_tags)
                                VALUES (gen_random_uuid(), %s, 'media', %s, %s, 1, %s, %s, 'ready', %s) RETURNING id""",
                             (o, n, mime, "d" + n, hid, _j.dumps(tags) if tags else None)).fetchone()["id"]
        # HEAD 07.12: в Threads — только красивые готовые работы (арт-директор mktbeauty), не эскизы, не процесс
        after = put(901, "a.jpg", "image/jpeg", {"project": True, "nice": 5, "stage": "после", "beauty": 9, "art_kind": "готовая работа"})
        proc = put(901, "p.jpg", "image/jpeg", {"project": True, "nice": 3, "stage": "процесс"})
        put(901, "b.jpg", "image/jpeg", {"project": True, "nice": 2, "stage": "до"})
        put(901, "taxi.png", "image/png", {"project": False, "shot": "экран или документ"})
        put(901, "u.jpg", "image/jpeg", {"project": True, "nice": 4, "stage": "после", "beauty": 5, "art_kind": "готовая работа"})   # некрасиво
        vid = put(901, "r.mp4", "video/mp4", {"project": True, "nice": 4})
        c902 = put(902, "c.jpg", "image/jpeg", {"project": True, "nice": 4, "stage": "после", "beauty": 8, "art_kind": "готовая работа"})
        put(902, "s.jpg", "image/jpeg", {"project": True, "nice": 5, "stage": "после", "shot": "эскиз"})                         # эскиз по автометке
        put(902, "m.jpg", "image/jpeg", {"project": True, "nice": 5, "stage": "после", "beauty": 9, "art_kind": "эскиз или макет"})  # макет
        c.execute("INSERT INTO objects (id, title, city, status) VALUES (903, 'Кафе', 'Алматы', 'active') ON CONFLICT (id) DO NOTHING")
        fresh = put(903, "f.jpg", "image/jpeg", {"project": True, "nice": 4, "stage": "после"})                                  # ещё без оценки
        from PIL import Image as _I
        import io as _io
        buf = _io.BytesIO(); _I.new("RGB", (8, 8), "red").save(buf, "JPEG")
        asked = []
        monkeypatch.setattr(mktbeauty, "THUMB", lambda f: buf.getvalue())
        monkeypatch.setattr(mktbeauty, "ASK", lambda img: asked.append(1) or {"art_kind": "готовая работа", "beauty": 9, "why": "ровно", "_usd": 0.003, "_model": "claude-sonnet-5-5"})
        assert mktthreads.pick_media(c, [901], "carousel") == [after]
        assert mktthreads.pick_media(c, [901], "photo") == [after]
        assert mktthreads.pick_media(c, [901], "video") == [vid]
        assert mktthreads.pick_media(c, [902], "video") == [c902]                     # видео нет — красивое фото
        assert set(mktthreads.pick_media(c, [902, 901], "carousel")) == {c902, after}
        assert mktthreads.pick_media(c, [901], "none") == [] and mktthreads.pick_media(c, [], "video") == []
        assert not asked
        # без объекта — архив: красивых двое, просим 4 → арт-директор досматривает новый кадр
        assert set(mktthreads.pick_media(c, [], "carousel")) == {after, c902, fresh} and len(asked) == 1
        assert c.execute("SELECT ai_tags->>'beauty' AS b FROM files WHERE id=%s", (fresh,)).fetchone()["b"] == "9"
        assert mktthreads.pick_media(c, [], "photo") in ([after], [c902], [fresh])
        assert set(mktthreads.pick_media(c, [], "carousel", {after})) == {c902, fresh}
        assert proc not in mktthreads.pick_media(c, [], "carousel")
        assert "№901 Паркинг, Шымкент (фото 4, красивых 1, видео 1)" in mktthreads.context(c, _d(2026, 12, 7))

    seen = {}
    def write(conn, week, bank=None):                     # HEAD 07.12: посты от фото-банка; чужой кадр в карусели отсекается
        seen["bank"] = [x["id"] for x in bank or []]
        return [{"day": 2, "slot": 0, "pillar": "Работы", "topic": "Паркинг", "angle": "", "objects": [901], "media": "carousel", "photos": [after, c902, 999], "text": "Было — стало"},
                {"day": 3, "slot": 1, "pillar": "Вовлечение", "topic": "Вопрос", "angle": "", "objects": [], "media": "none", "photos": [], "text": "Какую стену?"}]
    monkeypatch.setattr(mktthreads, "WRITE", write)
    checked = []
    monkeypatch.setattr(mktbeauty, "CHECK", lambda conn, text, fids: checked.append(fids) or {"match": True, "text": text})
    assert mktthreads.plan_week(_d(2026, 12, 7))["n"] == 2
    assert {after, c902} <= set(seen["bank"]) and checked == [[after]]
    d = client.get("/api/mkt/threads", headers=hdr(1000)).json()
    car = next(x for x in d["posts"] if x["caption"] == "Было — стало")
    assert [f["id"] for f in car["files"]] == [after] and car["files"][0]["thumb"]
    # «Отбор фото» у HEAD и «Не то»
    ph = client.get("/api/mkt/threads/photos", headers=hdr(1000)).json()["items"]
    assert ph and after not in [x["id"] for x in ph] and all(x["beauty"] >= 8 for x in ph)   # кадр недели не повторяется
    bad = ph[0]["id"]
    assert client.post(f"/api/mkt/threads/photos/{bad}/bad", headers=hdr(1000)).json()["ok"]
    assert bad not in [x["id"] for x in client.get("/api/mkt/threads/photos", headers=hdr(1000)).json()["items"]]
    with db.pool.connection() as c:
        assert c.execute("SELECT kind, object_id FROM mkt_posts WHERE caption='Было — стало'").fetchone() == {"kind": "post", "object_id": 901}   # в «карусели» один красивый кадр объекта — пост с фото
    assert mktthreads.plan_week(_d(2026, 12, 7))["skip"]
    assert mktthreads.plan_week(_d(2026, 12, 7), redo=True)["n"] == 2                   # пересобрал: старые — «отменено», не удалены
    with db.pool.connection() as c:
        assert c.execute("SELECT count(*) AS n FROM mkt_posts WHERE agent='threads' AND status='cancelled'").fetchone()["n"] == 2


def test_full_auto(client, monkeypatch, week0712):
    """HEAD 04.12: «полная автоматика» — план недели сразу утверждён и выходит сам; пост можно снять до выхода."""
    from datetime import date as _d
    out = []
    monkeypatch.setattr(notify, "SEND", lambda tg, text, rows=None: out.append(text))
    client.post("/api/register", json={"full_name": "Раман Холопов"}, headers=hdr(1000))
    k = client.post("/api/register", json={"full_name": "Кристина"}, headers=hdr(2700)).json()["id"]
    client.post(f"/api/people/{k}", json={"role_code": "marketer", "zones": ["marketing"], "mkt_job": "lead"}, headers=hdr(1000))
    assert client.post("/api/mkt/threads/auto", json={"on": True}, headers=hdr(2700)).status_code == 403
    assert client.post("/api/mkt/threads/auto", json={"on": True}, headers=hdr(1000)).json()["ok"]
    monkeypatch.setattr(mktthreads, "WRITE", lambda conn, week, bank=None: [
        {"day": 2, "slot": 0, "pillar": "Работы", "topic": "А", "angle": "", "objects": [], "media": "none", "text": "Раз"},
        {"day": 3, "slot": 1, "pillar": "Вовлечение", "topic": "Б", "angle": "", "objects": [], "media": "none", "text": "Два"}])
    assert mktthreads.plan_week(_d(2026, 12, 7))["n"] == 2
    assert "полная автоматика" in out[-1]
    d = client.get("/api/mkt/threads", headers=hdr(1000)).json()
    assert d["auto"] and {x["status"] for x in d["posts"]} == {"approved"}
    pid = d["posts"][0]["id"]
    assert client.post(f"/api/mkt/threads/posts/{pid}/hold", headers=hdr(1000)).json()["ok"]
    assert client.post(f"/api/mkt/threads/posts/{pid}/hold", headers=hdr(1000)).status_code == 409
    assert len(client.get("/api/mkt/threads", headers=hdr(1000)).json()["posts"]) == 1


def test_long_buttons_in_background(client, monkeypatch):
    """HEAD 07.12 «нажал, вышел — всё заново», «502»: неделя и отбор фото идут в фоне; пока идёт — повтор не запускает второй раз."""
    from artgame import bgjob, mktthreads
    client.post("/api/register", json={"full_name": "HEAD"}, headers=hdr(1000))
    calls = []
    monkeypatch.setattr(mktthreads, "plan_week", lambda **k: calls.append(k) or {"ok": True, "skip": "план недели уже есть"})
    r = client.post("/api/mkt/threads/run", json={}, headers=hdr(1000)).json()
    assert r["status"] == "done" and r["result"]["skip"] and calls == [{"by": calls[0]["by"], "redo": False}]
    assert client.get("/api/mkt/threads", headers=hdr(1000)).json()["job"]["result"]["skip"] == "план недели уже есть"
    monkeypatch.setattr(bgjob, "SYNC", False)
    bgjob._put("threads_run", {"status": "running", "at": __import__("datetime").datetime.now(__import__("datetime").timezone.utc).isoformat()})
    assert client.post("/api/mkt/threads/run", json={}, headers=hdr(1000)).json()["status"] == "running" and len(calls) == 1
    bgjob._put("threads_photos", {"status": "running", "at": __import__("datetime").datetime.now(__import__("datetime").timezone.utc).isoformat()})
    assert client.get("/api/mkt/threads/photos", headers=hdr(1000)).json() == {"status": "running", "error": None, "items": []}


def test_restart_marks_running_jobs(client):
    from artgame import bgjob
    bgjob._put("x", {"status": "running", "at": "2026-12-07T10:00:00+00:00"})
    bgjob._put("y", {"status": "done", "at": "2026-12-07T10:00:00+00:00"})
    bgjob.interrupted()
    assert bgjob.get("x")["status"] == "error" and "обновлялся" in bgjob.get("x")["error"] and bgjob.get("y")["status"] == "done"


def test_no_same_photos(client, monkeypatch, week0712):
    """HEAD 29.12: «Одинаковые фото. Такого не должно быть» — в посте, в неделе и против прошлых постов; тексты и правки пишет
    самая сильная модель, и она видит сами кадры."""
    import io
    import json as _j
    from PIL import Image, ImageDraw
    monkeypatch.setattr(notify, "SEND", lambda *a, **k: None)
    client.post("/api/register", json={"full_name": "Раман Холопов"}, headers=hdr(1000))

    def pic(seed, q=90):
        im = Image.new("RGB", (180, 160), "white")
        d = ImageDraw.Draw(im)
        for k in range(72):                                     # у каждого seed — свой узор
            if (seed * 2654435761 >> (k % 31)) & 1 ^ (k * seed % 3 == 0):
                d.rectangle([k % 9 * 20, k // 9 * 20, k % 9 * 20 + 19, k // 9 * 20 + 19], fill=(k * 3, 40, 90))
        b = io.BytesIO(); im.save(b, "JPEG", quality=q)
        return b.getvalue()
    data = {}
    monkeypatch.setattr(mktbeauty, "THUMB", lambda f: data[f["drive_id"]])
    with db.pool.connection() as c:
        hid = c.execute("SELECT id FROM people WHERE tg_id=1000").fetchone()["id"]
        c.execute("INSERT INTO objects (id, title, city, status) VALUES (391, 'ДШ', 'Астана', 'active'), (392, 'Кафе', 'Астана', 'active'), "
                  "(393, 'Офис', 'Астана', 'active') ON CONFLICT (id) DO NOTHING")

        def put(o, name, img, beauty=9):
            data["d" + name] = img
            return c.execute("""INSERT INTO files (client_uid, object_id, kind, name, mime, size, drive_id, uploaded_by, status, ai_tags)
                                VALUES (gen_random_uuid(), %s, 'media', %s, 'image/jpeg', 1, %s, %s, 'ready', %s) RETURNING id""",
                             (o, name, "d" + name, hid, _j.dumps({"project": True, "nice": 5, "stage": "после", "beauty": beauty,
                                                                  "art_kind": "готовая работа", "desc": name}))).fetchone()["id"]
        a = put(391, "a", pic(1), 10)
        a2 = put(391, "a2", pic(1, 40), 9)                        # та же картинка, пересжатая — ловит отпечаток
        b = put(391, "b", pic(5), 8)                              # та же стена с другого места — ловят глаза
        c1, c2 = put(392, "c1", pic(9), 10), put(392, "c2", pic(14), 9)
        old = put(393, "old", pic(21))
        put(393, "old_copy", pic(21, 40))                         # это фото уже было в Threads под другим файлом
        c.execute("""INSERT INTO mkt_posts (title, channel, kind, plan_date, caption, status, author_id, file_ids)
                     VALUES ('Было', 'threads', 'post', current_date - 100, 'x', 'published', %s, %s)""", (hid, [old]))
        eyes = []
        monkeypatch.setattr(mktbeauty, "DIFFER", lambda conn, imgs: eyes.append(len(imgs)) or ([0] if len(eyes) == 1 else [0, 1]))
        order = [x["id"] for x in mktbeauty.bank(c)]
        assert set(eyes) == {2} and a2 not in order and old not in order
        assert len(order) == 3 and set(order) <= {a, b, c1, c2}       # один объект — 1 кадр (серия), другой — 2 разных, копия старого — нет
        monkeypatch.setattr(mktbeauty, "DIFFER", lambda *x: 1 / 0)      # сравнить не вышло — одно фото, а не серия
        assert mktbeauty.distinct(c, [c1, c2]) == [c1]
        monkeypatch.setattr(mktbeauty, "DIFFER", lambda conn, imgs: [0, 0, 7, 1])
        assert mktbeauty.distinct(c, [c1, c2]) == [c1, c2]
        # HEAD удалил пост — его кадры не возвращаются; «Собрать заново» — возвращаются
        p = c.execute("""INSERT INTO mkt_posts (title, channel, kind, plan_date, caption, status, author_id, file_ids)
                         VALUES ('Удалён', 'threads', 'post', current_date, 'x', 'cancelled', %s, %s) RETURNING id""", (hid, [a])).fetchone()["id"]
        assert a not in [x["id"] for x in mktbeauty.bank(c)]
        c.execute("UPDATE mkt_posts SET review_note='пересобрано' WHERE id=%s", (p,))
        assert a in [x["id"] for x in mktbeauty.bank(c)]
    # неделя: второй пост с тем же объектом остаётся без фото; автор видит кадры; не совпало — переписывает он же
    calls = []

    def ai(kind, system, user, schema, max_tokens=4000):
        calls.append((kind, user))
        if kind == "threads_plan":
            return {"posts": [{"day": 2, "slot": 0, "pillar": "Работы", "topic": "Кафе", "angle": "", "objects": [], "media": "carousel", "photos": [c1, c2]},
                              {"day": 3, "slot": 0, "pillar": "Работы", "topic": "Опять кафе", "angle": "", "objects": [], "media": "photo", "photos": [c2]}], "why": ""}
        if "texts" in schema["properties"]:
            return {"texts": [{"n": 0, "drafts": [], "text": "Про фасад"}, {"n": 1, "drafts": [], "text": "Мысль"}]}
        return {"text": "Про кафе"}
    monkeypatch.setattr(mktthreads, "AI", ai)
    monkeypatch.setattr(mktbeauty, "CHECK", lambda conn, text, fids: {"match": False, "why": "на фото не фасад"})
    assert mktthreads.plan_week(date(2026, 12, 7))["n"] == 2
    posts = client.get("/api/mkt/threads", headers=hdr(1000)).json()["posts"]
    posts = {x["title"]: x for x in posts}
    assert [f["id"] for f in posts["Кафе"]["files"]] == [c1, c2] and posts["Кафе"]["caption"] == "Про кафе"
    assert posts["Опять кафе"]["files"] == [] and posts["Опять кафе"]["caption"] == "Мысль"
    assert [k for k, _ in calls] == ["threads_plan", "threads_post", "threads_post"]
    assert sum(b["type"] == "image" for b in calls[1][1]) == 2 and "не фасад" in calls[2][1][-1]["text"]


def test_late_posts_one_a_day(client):
    """29.12 четыре поста, утверждённые после своей даты, вышли разом. Теперь опоздавшие — по одному в день, сегодняшние — в своё время."""
    client.post("/api/register", json={"full_name": "Раман Холопов"}, headers=hdr(1000))
    at = lambda d, h, m=0: datetime(2026, 12, d, h, m, tzinfo=mktthreads.TZ)  # noqa: E731
    with db.pool.connection() as c:
        hid = c.execute("SELECT id FROM people WHERE tg_id=1000").fetchone()["id"]

        def put(d, t):
            return c.execute("""INSERT INTO mkt_posts (title, channel, kind, plan_date, at_time, caption, status, author_id)
                                VALUES ('x', 'threads', 'post', %s, %s, 'x', 'approved', %s) RETURNING id""", (date(2026, 12, d), t, hid)).fetchone()["id"]

        def due(now):
            return [r["id"] for r in mktthreads._due(c, now)]

        def out(pid, now):
            c.execute("UPDATE mkt_posts SET status='published', ext_id='e', published_at=%s WHERE id=%s", (now, pid))
        a, b, d_, today = put(21, "12:30"), put(25, "19:00"), put(26, "12:30"), put(29, "19:00")
        assert due(at(29, 3)) == [] and due(at(29, 22)) == [today]       # ночью опоздавшие не выходят
        assert due(at(29, 12, 40)) == [a]                                # старый первым и один
        out(a, at(29, 12, 40))
        assert due(at(29, 12, 50)) == [] and due(at(29, 18)) == []       # второй опоздавший сегодня — нет
        assert due(at(29, 19)) == [today]
        out(today, at(29, 19))
        morning = put(30, "12:30")
        assert due(at(30, 12, 30)) == [morning]                          # сначала сегодняшний
        out(morning, at(30, 12, 30))
        assert due(at(30, 15)) == [] and due(at(30, 16, 40)) == [b]      # опоздавший — через 4 часа
        out(b, at(30, 16, 40))
        put(31, "19:00")
        assert due(at(31, 16)) == [] and due(at(31, 13)) == [d_]         # впритык к вечернему не ставим
