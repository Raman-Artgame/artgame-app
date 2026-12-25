"""«Вышло» само по Instagram (HEAD 03.12.2026: «всё утверждаем»).

Ночной сбор Meta (meta.sync) кладёт посты и рилс в mkt_ig_media. После него сверяем утверждённые публикации плана
(Instagram, рилс/пост/карусель, дата ±2 дня) с вышедшими постами того же формата:
  • в подписи поста есть кодовое слово публикации → это она;
  • иначе, если в окне ровно один пост этого формата и ровно одна публикация → она;
  • иначе — совпадение начала подписи (первые слова текста публикации).
Нашли → статус «Вышло», ссылка на пост, дата выхода; цифры в «Итогах» подтянутся сами. Не нашли — ничего не трогаем,
SMM жмёт «Вышло» руками, как раньше. Сторис API отдаёт только 24 часа — их не сверяем.
"""
import re
from datetime import date, timedelta, timezone

TZ5 = timezone(timedelta(hours=5))

from . import db

KIND = {("REELS", "VIDEO"): "reels", ("FEED", "CAROUSEL_ALBUM"): "carousel", ("FEED", "IMAGE"): "post", ("FEED", "VIDEO"): "reels"}
WIN = 2


def _kind(m: dict) -> str | None:
    return KIND.get(((m.get("kind") or "").upper(), (m.get("media_type") or "").upper())) or \
        ("reels" if (m.get("kind") or "").upper() == "REELS" else None)


def _words(s: str | None, n: int = 4) -> str:
    return " ".join(re.findall(r"[\wёЁ]+", (s or "").lower())[:n])


def link(today: date | None = None) -> list[int]:
    today = today or date.today()
    done = []
    with db.pool.connection() as conn, conn.transaction():
        posts = conn.execute("""SELECT id, title, kind, plan_date, caption, code FROM mkt_posts
                                WHERE status='approved' AND channel='instagram' AND kind IN ('reels','post','carousel')
                                  AND plan_date BETWEEN %s AND %s FOR UPDATE""", (today - timedelta(days=10), today + timedelta(days=1))).fetchall()
        if not posts:
            return done
        used = {r["url"] for r in conn.execute("SELECT url FROM mkt_posts WHERE url IS NOT NULL AND status='published'")}
        media = [m for m in conn.execute("""SELECT id, kind, media_type, permalink, caption, posted_at FROM mkt_ig_media
                                            WHERE posted_at >= %s AND coalesce(kind,'') <> 'STORY'""", (today - timedelta(days=14),)).fetchall()
                 if m["permalink"] and m["permalink"] not in used]
        taken: set = set()

        def near(p, m):
            return _kind(m) == p["kind"] and abs((m["posted_at"].date() - p["plan_date"]).days) <= WIN and m["id"] not in taken

        pairs = []
        for p in posts:   # 1. кодовое слово в подписи
            if p["code"]:
                m = next((m for m in media if near(p, m) and re.search(rf"\b{re.escape(p['code'].lower())}\b", (m["caption"] or "").lower())), None)
                if m:
                    pairs.append((p, m)); taken.add(m["id"])
        rest = [p for p in posts if p["id"] not in {x[0]["id"] for x in pairs}]
        for p in rest:    # 2. начало подписи
            w = _words(p["caption"])
            if len(w) >= 8:
                m = next((m for m in media if near(p, m) and _words(m["caption"]) == w), None)
                if m:
                    pairs.append((p, m)); taken.add(m["id"])
        rest = [p for p in rest if p["id"] not in {x[0]["id"] for x in pairs}]
        for p in rest:    # 3. единственный кандидат с обеих сторон
            cand = [m for m in media if near(p, m)]
            rivals = [q for q in rest if q["kind"] == p["kind"] and abs((q["plan_date"] - p["plan_date"]).days) <= 2 * WIN]
            if len(cand) == 1 and len(rivals) == 1:
                pairs.append((p, cand[0])); taken.add(cand[0]["id"])
        for p, m in pairs:
            conn.execute("UPDATE mkt_posts SET status='published', url=%s, published_at=%s, updated_at=now() WHERE id=%s AND status='approved'",
                         (m["permalink"], m["posted_at"], p["id"]))
            db.audit(conn, None, "mkt_post_auto_published", "mkt_posts", p["id"], {"ig": m["id"]})
            done.append(p["id"])
    for pid in done:
        try:
            from . import mktnotify
            mktnotify.on_move(pid, "published", {"id": None})
        except Exception as ex:  # noqa: BLE001
            print("mktauto notify:", str(ex)[:120])
    return done


def import_ig(today: date | None = None) -> list[int]:
    """HEAD 07.12 «чёткая картина месяца»: посты и рилс Instagram с начала месяца, которых нет в плане, встают в него сами
    как «Вышло» (пометка «из Instagram, само»). Не трогаем пост, к которому рядом (±2 дня) есть своя утверждённая или
    ждущая публикация того же формата — её свяжет link(). Сторис API за прошлые дни не отдаёт — их вносят «+ Уже вышло»."""
    from .mktstats import ig_code
    today = today or date.today()
    since = today.replace(day=1) if today.day > 3 else (today.replace(day=1) - timedelta(days=1)).replace(day=1)
    added = []
    with db.pool.connection() as conn, conn.transaction():
        conn.execute("SELECT pg_advisory_xact_lock(hashtext('mkt_import_ig'))")
        used = {ig_code(r["url"]) for r in conn.execute("SELECT url FROM mkt_posts WHERE url IS NOT NULL AND status <> 'cancelled'")}
        open_posts = conn.execute("""SELECT kind, plan_date FROM mkt_posts WHERE channel='instagram' AND status IN ('approved','pending','check')
                                     AND plan_date >= %s""", (since - timedelta(days=WIN),)).fetchall()
        head = conn.execute("SELECT id FROM people WHERE role_code='head' AND status='active' ORDER BY id LIMIT 1").fetchone()
        if not head:
            return added
        for m in conn.execute("""SELECT id, kind, media_type, permalink, caption, posted_at FROM mkt_ig_media
                                 WHERE posted_at >= %s AND coalesce(kind,'') <> 'STORY' ORDER BY posted_at""", (since,)).fetchall():
            k = _kind(m)
            if not k or not m["permalink"] or ig_code(m["permalink"]) in used:
                continue
            day = m["posted_at"].astimezone(TZ5).date()
            if any(o["kind"] == k and abs((o["plan_date"] - day).days) <= WIN for o in open_posts):
                continue
            first = re.split(r"[\n.!?]", m["caption"] or "")[0].strip()[:80] or {"reels": "Рилс", "post": "Пост", "carousel": "Карусель"}[k]
            r = conn.execute("""INSERT INTO mkt_posts (title, channel, kind, plan_date, caption, status, url, published_at, author_id, review_note)
                                VALUES (%s,'instagram',%s,%s,%s,'published',%s,%s,%s,'из Instagram, само') RETURNING id""",
                             (first, k, day, m["caption"], m["permalink"], m["posted_at"], head["id"])).fetchone()
            used.add(ig_code(m["permalink"]))
            added.append(r["id"])
        if added:
            db.audit(conn, None, "mkt_import_ig", "mkt_posts", None, {"n": len(added)})
    return added
