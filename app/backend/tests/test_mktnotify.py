"""Уведомления маркетингу в бот (HEAD 03.12): HEAD — «Утверждаю» кнопкой, автору — решение, утром — что выходит и сданные объекты."""
from datetime import datetime, timezone

from conftest import hdr

from artgame import db, mktnotify, mktsrc, notify


def test_bot(client, monkeypatch):
    out = []
    monkeypatch.setattr(notify, "SEND", lambda tg, text, rows=None: out.append((tg, text, rows)))
    client.post("/api/register", json={"full_name": "Раман Холопов"}, headers=hdr(1000))
    i = client.post("/api/register", json={"full_name": "Айгерим SMM"}, headers=hdr(2000)).json()["id"]
    client.post(f"/api/people/{i}", json={"role_code": "marketer", "zones": ["marketing"], "mkt_job": "smm"}, headers=hdr(1000))
    r = client.post("/api/mkt/posts", json={"title": "Кафе до/после", "plan_date": "2026-12-04", "caption": "Было серо", "code": "КАФЕ"},
                    headers=hdr(2000)).json()
    assert client.post(f"/api/mkt/posts/{r['id']}/submit", headers=hdr(2000)).json()["status"] == "pending"
    tg, text, rows = out[-1]
    assert tg == 1000 and "На утверждение: «Кафе до/после»" in text and rows[0][0]["callback_data"] == f"mp_ok_{r['id']}"
    assert mktnotify.on_button(2000, f"mp_ok_{r['id']}")[0] == "Утверждает только HEAD"
    assert mktnotify.on_button(1000, f"mp_ok_{r['id']}")[0] == "Утверждено ✅"
    assert out[-1][0] == 2000 and "Утверждено: «Кафе до/после»" in out[-1][1] and "Раман Холопов" in out[-1][1]
    assert mktnotify.on_button(1000, f"mp_ok_{r['id']}")[0] == "Утверждено ✅"
    with db.pool.connection() as c:
        mktsrc.attribute(c, {"entity": "lead", "eid": 77}, [{"who": "client", "text": "кафе"}], "instagram")
    assert out[-1][0] == 2000 and "По слову «КАФЕ» пришла заявка" in out[-1][1]
    with db.pool.connection() as c:
        c.execute("INSERT INTO objects (id, title, city, done_on) VALUES (881, 'Школа', 'Астана', '2026-12-04') ON CONFLICT DO NOTHING")
        head = c.execute("SELECT id FROM people WHERE tg_id=1000").fetchone()["id"]
        c.execute("INSERT INTO mkt_posts (title, channel, kind, plan_date, status, agent, author_id) "
                  "VALUES ('Пост агента', 'threads', 'post', '2026-12-04', 'approved', 'threads', %s)", (head,))
    n0 = len(out)
    at = datetime(2026, 12, 4, 5, 0, tzinfo=timezone.utc)                       # 10:00 Астаны
    assert mktnotify.daily(at) >= 2
    texts = [t for _, t, _ in out[n0:]]
    assert any("Сегодня выходит: «Кафе до/после»" in t for t in texts) and any("№881 Школа" in t for t in texts)
    assert not any("Пост агента" in t for t in texts)                             # HEAD 29.12: посты агентов выходят сами — не пишем
    assert not any(tg == 1000 and "Сегодня выходит" in t for tg, t, _ in out[n0:])
    assert mktnotify.daily(at) == 0                                               # один раз в день


def test_returns_batched(client, monkeypatch):
    """HEAD 07.12 «зачем мне столько сообщений»: HEAD о своих возвратах не получает ничего; автору — одно сообщение на пачку;
    «фотки стрем» у поста агента — кадры больше не берём."""
    out = []
    monkeypatch.setattr(notify, "SEND", lambda tg, text, rows=None: out.append((tg, text, rows)))
    client.post("/api/register", json={"full_name": "Раман Холопов"}, headers=hdr(1000))
    i = client.post("/api/register", json={"full_name": "Айгерим SMM"}, headers=hdr(2001)).json()["id"]
    client.post(f"/api/people/{i}", json={"role_code": "marketer", "zones": ["marketing"], "mkt_job": "smm"}, headers=hdr(1000))
    ids = []
    for t in ("Раз", "Два"):
        r = client.post("/api/mkt/posts", json={"title": t, "plan_date": "2026-12-09", "caption": "текст"}, headers=hdr(2001)).json()
        client.post(f"/api/mkt/posts/{r['id']}/submit", headers=hdr(2001))
        ids.append(r["id"])
    with db.pool.connection() as c:                      # пост агента Threads: автор — HEAD, с кадром
        hid = c.execute("SELECT id FROM people WHERE tg_id=1000").fetchone()["id"]
        c.execute("INSERT INTO objects (id, title, city) VALUES (882, 'Кафе', 'Астана') ON CONFLICT DO NOTHING")
        fid = c.execute("""INSERT INTO files (client_uid, object_id, kind, name, mime, size, drive_id, uploaded_by, status, ai_tags)
                           VALUES (gen_random_uuid(), 882, 'media', 'x.jpg', 'image/jpeg', 1, 'dx', %s, 'ready', '{"beauty": 9}') RETURNING id""", (hid,)).fetchone()["id"]
        ag = c.execute("""INSERT INTO mkt_posts (title, channel, kind, plan_date, caption, agent, status, author_id, file_ids)
                          VALUES ('Агент', 'threads', 'post', '2026-12-09', 'т', 'threads', 'pending', %s, %s) RETURNING id""", (hid, [fid])).fetchone()["id"]
    n0 = len(out)
    for pid, note in ((ids[0], "Нейрослоп"), (ids[1], "Не тот объект"), (ag, "Фотки стрем")):
        assert client.post(f"/api/mkt/posts/{pid}/review", json={"approve": False, "note": note}, headers=hdr(1000)).json()["status"] == "rejected"
    assert len(out) == n0                                 # сразу — ничего, ни HEAD, ни автору
    assert mktnotify.flush_returns(3) == 0                # HEAD ещё разбирает
    assert mktnotify.flush_returns(0) == 1
    tg, text, _ = out[-1]
    assert tg == 2001 and "Вернули 2 публикации" in text and "Раман Холопов: Нейрослоп" in text and "Нейрослоп" in text and "Не тот объект" in text
    assert not any(x[0] == 1000 for x in out[n0:])
    with db.pool.connection() as c:
        assert c.execute("SELECT ai_tags->>'beauty' AS b FROM files WHERE id=%s", (fid,)).fetchone()["b"] == "0"


def test_team_sees_own_pool(client, monkeypatch):
    """HEAD 07.12: Threads и TikTok команду HANTSO не касаются — в контент-плане их нет (если HEAD не дал площадку)."""
    monkeypatch.setattr(notify, "SEND", lambda *a, **k: None)
    client.post("/api/register", json={"full_name": "Раман Холопов"}, headers=hdr(1000))
    i = client.post("/api/register", json={"full_name": "Лиана"}, headers=hdr(2003)).json()["id"]
    client.post(f"/api/people/{i}", json={"role_code": "marketer", "zones": ["marketing"], "mkt_job": "lead"}, headers=hdr(1000))
    with db.pool.connection() as c:
        hid = c.execute("SELECT id FROM people WHERE tg_id=1000").fetchone()["id"]
        for ch in ("instagram", "threads", "tiktok"):
            c.execute("INSERT INTO mkt_posts (title, channel, kind, plan_date, status, author_id) VALUES (%s, %s, 'post', '2026-12-10', 'pending', %s)",
                      ("Пул " + ch, ch, hid))
    mine = {x["channel"] for x in client.get("/api/mkt/posts?ym=2026-12", headers=hdr(2003)).json()["items"] if x["title"].startswith("Пул")}
    assert mine == {"instagram"}
    assert {x["channel"] for x in client.get("/api/mkt/posts?status=pending", headers=hdr(2003)).json()["items"] if x["title"].startswith("Пул")} == {"instagram"}
    head = {x["channel"] for x in client.get("/api/mkt/posts?ym=2026-12", headers=hdr(1000)).json()["items"] if x["title"].startswith("Пул")}
    assert head == {"instagram", "threads", "tiktok"}


def test_marketer_link_join_needs_nda(client, monkeypatch):
    """HEAD 07.12: маркетолог пришёл по общей ссылке, HEAD дал роль в «Команде» — сначала соглашение о неразглашении и ИС."""
    monkeypatch.setattr(notify, "SEND", lambda *a, **k: None)
    client.post("/api/register", json={"full_name": "Раман Холопов"}, headers=hdr(1000))
    i = client.post("/api/register", json={"full_name": "Кристина"}, headers=hdr(2004)).json()["id"]
    client.post(f"/api/people/{i}", json={"role_code": "marketer", "zones": ["marketing"]}, headers=hdr(1000))
    me = client.get("/api/me", headers=hdr(2004)).json()
    assert me["role_code"] == "marketer" and [x if isinstance(x, str) else x["doc"] for x in me["onboard"]] == ["nda"]


def test_marketer_no_party_banner(client):
    """HEAD 07.12: баннер корпоратива — только своей команде, маркетингу (HANTSO) не показываем."""
    with db.pool.connection() as c:
        c.execute("UPDATE team_party SET status='cancelled'")  # настоящий ДР 15.12 из миграции 163 ближе — тест не зависит от даты
        c.execute("""INSERT INTO team_party (title, starts_at, address_open_at, hide_at)
                     VALUES ('ДР', now() + interval '3 days', now() + interval '2 days', now() + interval '4 days')""")
    client.post("/api/register", json={"full_name": "Раман Холопов"}, headers=hdr(1000))
    i = client.post("/api/register", json={"full_name": "Лиана SMM"}, headers=hdr(2100)).json()["id"]
    client.post(f"/api/people/{i}", json={"role_code": "marketer", "zones": ["marketing"], "mkt_job": "smm"}, headers=hdr(1000))
    assert client.get("/api/party", headers=hdr(2100)).json() is None
    assert client.get("/api/party", headers=hdr(1000)).json()["title"] == "ДР"
