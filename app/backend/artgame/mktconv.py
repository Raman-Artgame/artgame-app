"""Конвейер «объект → контент» (HEAD 03.12.2026; Книга бренда, глава 6 «Конвейер одного объекта»).

Проект сдан (objects.done_on) — в «Контент-плане» появляется карточка объекта с набором публикаций из одной съёмки:
рилс до/после, рилс процесса, карусель-кейс, сторис, отзыв клиента, фото для сайта и 2ГИС. Рядом — сколько материала
уже есть («до», «после», видео — по автометкам «Медиа») и разрешил ли клиент показ (objects.publish_ok).
Без разрешения клиента в план не ставим (Книга бренда, тест публикации, п. 7). «В план» — черновик в контент-плане
с объектом, форматом и датой; «Не будем» — пункт скрыт. Объект уходит из конвейера, когда все пункты в плане или скрыты,
или через 60 дней после сдачи.
"""
from datetime import date, timedelta

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from . import db
from .files import sign
from .marketing import POST_JOBS, _job, _mkt
from .work import active

router = APIRouter(prefix="/api")
DAYS = 60
# пункт: (название, формат, площадка, через сколько дней после сдачи ставить, что нужно из материала, столп Книги бренда)
ITEMS = {
    "stories":  ("Сторис с объекта, 3–5 штук", "stories", "instagram", 1, "процесс и финал в моменте", "Закулисье"),
    "reels_ba": ("Рилс до/после с одной точки", "reels", "instagram", 3, "«до» и «после» с одной точки", "Работы"),
    "photos":   ("Фото для сайта, 2ГИС, OLX", "post", "2gis", 5, "8 фото: общий план, детали", "Работы"),
    "carousel": ("Карусель-кейс: задача → решение → цифры", "carousel", "instagram", 7, "8 фото + м², дни, город", "Работы"),
    "reels_tl": ("Рилс процесса: таймлапс или руки крупно", "reels", "instagram", 10, "таймлапс, клипы процесса", "Работы"),
    "review":   ("Отзыв клиента на видео", "reels", "instagram", 14, "видео-отзыв, если клиент согласен", "Продажа"),
}


def _material(conn, oid: int) -> dict:
    # HEAD 03.12 (№943 ФОК «0 фото»): фото отчётов смен лежат на Диске в «МЕДИА/Отчёты», но в базе это kind='photo' —
    # считаем и их. Этап — по автометке, пока её нет — по имени файла («… после …», «… до …»).
    r = conn.execute("""SELECT count(*) FILTER (WHERE coalesce(ai_tags->>'stage', CASE WHEN name ~* '(^|[^а-яё])до([^а-яё]|$)' THEN 'до' END)='до') AS before,
                               count(*) FILTER (WHERE coalesce(ai_tags->>'stage', CASE WHEN name ~* 'после' THEN 'после' END) IN ('после','готово')) AS after,
                               count(*) FILTER (WHERE ai_tags->>'stage'='процесс') AS process,
                               count(*) FILTER (WHERE mime LIKE 'video/%%' OR media_type IN ('video','reels')) AS video,
                               count(*) FILTER (WHERE mime LIKE 'image/%%') AS photos,
                               count(*) AS total
                        FROM files WHERE object_id=%s AND kind IN ('media','photo') AND status='ready'
                          AND (mime LIKE 'image/%%' OR mime LIKE 'video/%%')
                          AND review IS DISTINCT FROM 'rejected'""", (oid,)).fetchone()
    return dict(r)


@router.get("/mkt/conveyor")
def conveyor(p: dict = Depends(active)):
    _mkt(p)
    with db.pool.connection() as conn:
        from .mktlib import cover_sql
        objs = conn.execute(f"""SELECT o.id, o.title, o.city, o.done_on, o.publish_ok,
                                      {cover_sql()} AS cover_id
                               FROM objects o WHERE o.id<>0 AND o.done_on IS NOT NULL AND o.done_on >= current_date - %s
                                 AND o.publish_ok IS DISTINCT FROM false ORDER BY o.done_on DESC""", (DAYS,)).fetchall()
        out = []
        from . import mktreview
        rev = mktreview.for_objects(conn, [o["id"] for o in objs])
        for o in objs:
            posts = {r["conv_key"]: r for r in conn.execute(
                "SELECT id, conv_key, status, plan_date FROM mkt_posts WHERE object_id=%s AND conv_key IS NOT NULL AND status<>'cancelled'", (o["id"],))}
            skip = {r["conv_key"] for r in conn.execute("SELECT conv_key FROM mkt_conv_skip WHERE object_id=%s", (o["id"],))}
            items = [{"key": k, "title": t, "kind": kind, "channel": ch, "need": need,
                      "post": posts.get(k), "skip": k in skip} for k, (t, kind, ch, d, need, _pl) in ITEMS.items()]
            todo = [x for x in items if not x["post"] and not x["skip"]]
            if not todo:
                continue
            out.append({"id": o["id"], "title": o["title"], "city": o["city"], "done_on": o["done_on"], "publish_ok": o["publish_ok"],
                        "cover": sign(o["cover_id"], "thumb") if o["cover_id"] else None, "material": _material(conn, o["id"]),
                        "items": items, "todo": len(todo), "review": rev.get(o["id"])})
    return {"items": out, "can": p["role_code"] == "head" or p.get("mkt_job") in POST_JOBS}


class ConvIn(BaseModel):
    key: str


@router.post("/mkt/conveyor/{oid}/plan")
def to_plan(oid: int, b: ConvIn, p: dict = Depends(active)):
    _job(p, POST_JOBS, "контент-план")
    if b.key not in ITEMS:
        raise HTTPException(400, "нет такого пункта")
    t, kind, ch, d, need, pl = ITEMS[b.key]
    with db.pool.connection() as conn, conn.transaction():
        o = conn.execute("SELECT id, title, city, done_on, publish_ok FROM objects WHERE id=%s", (oid,)).fetchone()
        if not o:
            raise HTTPException(404)
        if o["publish_ok"] is False:   # HEAD 03.12: показ разрешён по умолчанию; «нельзя» HEAD отмечает сам
            raise HTTPException(409, "Клиент против показа этого объекта (отметка в карточке проекта)")
        had = conn.execute("SELECT id FROM mkt_posts WHERE object_id=%s AND conv_key=%s AND status<>'cancelled'", (oid, b.key)).fetchone()
        if had:
            return {"id": had["id"]}
        day = max((o["done_on"] or date.today()) + timedelta(days=d), date.today() + timedelta(days=1))
        if b.key == "stories":
            ids = story_pack(conn, o, day, p["id"])
            if ids:
                db.audit(conn, p["id"], "mkt_conv_stories", "mkt_posts", ids[0], {"object_id": oid, "n": len(ids)})
                return {"id": ids[0], "plan_date": day, "n": len(ids)}
        r = conn.execute("""INSERT INTO mkt_posts (title, channel, kind, plan_date, caption, object_id, author_id, conv_key, pillar)
                            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id""",
                         (f"{t.split(':')[0]} · {o['title']}", ch, kind, day, f"Нужно: {need}. Объект: {o['title']}, {o['city'] or ''}",
                          oid, p["id"], b.key, pl)).fetchone()
        db.audit(conn, p["id"], "mkt_conv_plan", "mkt_posts", r["id"], {"object_id": oid, "key": b.key})
    return {"id": r["id"], "plan_date": day}


# Сторис-пакет из объекта (HEAD 04.12): лучшие фото по автометкам — до → процесс → после → детали с призывом.
# Каждая сторис — черновик с фото-исходником и текстом поверх; SMM открывает в конструкторе сторис, правит и отправляет на «Утверждаю».
PACK = (("до", 1, "Было. {city} — смотрите, что будет дальше 👇"), ("процесс", 1, "В процессе: день за днём 🎨"),
        ("после", 2, "Стало ✨"), ("после", 1, "Хотите так же у себя? Напишите нам в директ 💬"))


def story_pack(conn, o: dict, day, author: int) -> list[int]:
    from .mktlib import PROJECT_ONLY
    got, used = [], set()
    for stage, n, text in PACK:
        stages = ("после", "готово") if stage == "после" else (stage,)
        rows = conn.execute(f"""SELECT f.id FROM files f WHERE f.object_id=%s AND f.status='ready' AND f.mime LIKE 'image/%%'
                                AND f.kind IN ('media','photo') AND f.review IS DISTINCT FROM 'rejected' AND {PROJECT_ONLY}
                                AND coalesce(f.ai_tags->>'ok', 'true') <> 'false'
                                AND coalesce(f.ai_tags->>'stage', CASE WHEN f.name ~* 'после' THEN 'после'
                                                                       WHEN f.name ~* '(^|[^а-яё])до([^а-яё]|$)' THEN 'до' END) = ANY(%s)
                                AND NOT (f.id = ANY(%s))
                                ORDER BY coalesce((f.ai_tags->>'nice')::int, 2) DESC, f.created_at DESC LIMIT %s""",
                            (o["id"], list(stages), list(used) or [0], n)).fetchall()
        for r in rows:
            used.add(r["id"])
            got.append((r["id"], text))
    if len(got) < 2:          # без материала пакет не собираем — обычный черновик «что нужно снять»
        return []
    ids = []
    for i, (fid, text) in enumerate(got, 1):
        ids.append(conn.execute("""INSERT INTO mkt_posts (title, channel, kind, plan_date, caption, object_id, author_id, conv_key, pillar, src_ids)
                                   VALUES (%s,'instagram','stories',%s,%s,%s,%s,'stories','Закулисье',%s) RETURNING id""",
                                (f"Сторис {i}/{len(got)} · {o['title']}", day, text.format(city=o["city"] or o["title"]),
                                 o["id"], author, [fid])).fetchone()["id"])
    return ids


@router.post("/mkt/conveyor/{oid}/skip")
def skip(oid: int, b: ConvIn, p: dict = Depends(active)):
    _job(p, POST_JOBS, "контент-план")
    if b.key not in ITEMS:
        raise HTTPException(400, "нет такого пункта")
    with db.pool.connection() as conn:
        conn.execute("INSERT INTO mkt_conv_skip (object_id, conv_key, by_id) VALUES (%s,%s,%s) ON CONFLICT DO NOTHING", (oid, b.key, p["id"]))
    return {"ok": True}
