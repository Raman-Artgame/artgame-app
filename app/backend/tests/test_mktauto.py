"""«Вышло» само по Instagram (HEAD 03.12): кодовое слово в подписи или единственный кандидат того же формата и даты."""
from datetime import date, datetime, timezone

from conftest import hdr

from artgame import db, mktauto


def test_link(client):
    client.post("/api/register", json={"full_name": "Раман Холопов"}, headers=hdr(1000))
    mk = lambda t, k, d, code=None: client.post("/api/mkt/posts", json={"title": t, "kind": k, "plan_date": d, "code": code, "caption": t},  # noqa: E731
                                                  headers=hdr(1000)).json()["id"]
    a, b, c, e = mk("Кафе", "reels", "2026-12-03", "КАФЕ"), mk("Школа", "reels", "2026-12-03"), mk("Карусель кейс", "carousel", "2026-12-02"), mk("Пост", "post", "2026-12-03")
    with db.pool.connection() as conn:
        conn.execute("UPDATE mkt_posts SET status='approved' WHERE id = ANY(%s)", ([a, b, c, e],))
        at = datetime(2026, 12, 3, 12, tzinfo=timezone.utc)
        for i, (k, t, cap) in enumerate([("REELS", "VIDEO", "Было серо. Пишите «КАФЕ»"), ("REELS", "VIDEO", "Другой рилс"),
                                          ("FEED", "CAROUSEL_ALBUM", "Кейс"), ("REELS", "VIDEO", "Третий рилс")]):
            conn.execute("""INSERT INTO mkt_ig_media (id, kind, media_type, permalink, caption, posted_at) VALUES (%s,%s,%s,%s,%s,%s)""",
                         (f"ig{i}", k, t, f"https://www.instagram.com/reel/c{i}/", cap, at))
    got = mktauto.link(date(2026, 12, 3))
    assert a in got and c in got and b not in got and e not in got          # «Школа»: два рилс-кандидата — не угадываем; поста нет
    with db.pool.connection() as conn:
        r = {x["id"]: x for x in conn.execute("SELECT id, status, url FROM mkt_posts WHERE id = ANY(%s)", ([a, b, c],))}
    assert r[a]["status"] == "published" and r[a]["url"].endswith("/c0/") and r[c]["url"].endswith("/c2/") and r[b]["status"] == "approved"
    assert mktauto.link(date(2026, 12, 3)) == []
    # HEAD 07.12: остальное вышедшее с 1-го числа — в план само; рядом со «Школой» (ждёт сверки) — не трогаем
    with db.pool.connection() as conn:
        conn.execute("""INSERT INTO mkt_ig_media (id, kind, media_type, permalink, caption, posted_at) VALUES
                        ('ig9', 'FEED', 'IMAGE', 'https://www.instagram.com/p/c9/', 'Новый офис. Роспись за 2 дня', '2026-12-06 09:00+00'),
                        ('igS', 'STORY', 'IMAGE', 'https://www.instagram.com/stories/x/1/', '', '2026-12-02 09:00+00'),
                        ('igN', 'FEED', 'IMAGE', 'https://www.instagram.com/p/old/', 'Ноябрь', '2026-11-20 09:00+00')""")
    new = mktauto.import_ig(date(2026, 12, 7))
    with db.pool.connection() as conn:
        rows = conn.execute("SELECT title, kind, plan_date, url, status, review_note FROM mkt_posts WHERE id = ANY(%s)", (new,)).fetchall()
    assert [(x["title"], x["kind"], str(x["plan_date"]), x["status"], x["review_note"]) for x in rows] == [("Новый офис", "post", "2026-12-06", "published", "из Instagram, само")]
    assert mktauto.import_ig(date(2026, 12, 7)) == []          # второй раз — не дублирует


def test_post_out(client):
    """«+ Уже вышло»: задним числом, сразу «Вышло», без утверждения; дата из будущего и дубль ссылки — нельзя."""
    client.post("/api/register", json={"full_name": "Раман Холопов"}, headers=hdr(1000))
    body = {"title": "Сторис: процесс кафе", "kind": "stories", "plan_date": "2026-12-02", "out": True, "url": "https://www.instagram.com/stories/artgame.kz/1/"}
    r = client.post("/api/mkt/posts", json=body, headers=hdr(1000)).json()
    assert r["status"] == "published" and r["url"].endswith("/1/")
    assert client.post("/api/mkt/posts", json=body, headers=hdr(1000)).status_code == 409
    assert client.post("/api/mkt/posts", json={**body, "url": None, "plan_date": "2099-01-01"}, headers=hdr(1000)).status_code == 400
    with db.pool.connection() as conn:
        assert conn.execute("SELECT review_note FROM mkt_posts WHERE id=%s", (r["id"],)).fetchone()["review_note"] == "внесено задним числом"
