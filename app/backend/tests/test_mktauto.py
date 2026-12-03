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
