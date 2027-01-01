"""«Продакшн» (HEAD 08.11): Главный художник, Художник-Про и Мастер настенной печати загружают материал с объекта —
фото, видео, готовые рилс. Всё ложится в папку сделки «МЕДИА / Отчёты». HEAD утверждает лучшее → копия в «МЕДИА / Продакшн»;
утверждённый рилс идёт в ФОТ месяца: pay.reels за штуку, не больше pay.reels.max в месяц (лист «Значения»).

Загрузка — как у больших файлов (files.start_upload с kind=media): телефон грузит прямо в Google, сервер сверяет.
"""
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from . import db, drive
from .files import PROD, can_prod, links
from .work import active

router = APIRouter(prefix="/api")
TYPES = {"photo": "Фото", "video": "Видео", "reels": "Рилс"}
LIBRARY = {"lead_designer", "marketer", "head"}   # медиатека для монтажа рилс (HEAD 10.11); маркетинг — для контент-плана (HEAD 14.11)

SQL = """SELECT f.*, pe.full_name AS by, o.title AS object_title, o.city AS object_city
         FROM files f JOIN people pe ON pe.id=f.uploaded_by JOIN objects o ON o.id=f.object_id
         WHERE f.kind IN ({kinds}) AND f.status='ready' AND {cond} ORDER BY {order} LIMIT {limit}"""


# HEAD 14.12: «в продакшн должны попадать только готовые фото, фото "до" не должны попадать». Не готовое — автометка
# до / процесс / брак (нет автометки — «до» в имени файла), фото «до» смены (shifts.photo_before) и кадры стен с меткой before.
# HEAD 29.12 (Владимир Грузков, 1825: «загружаю, а оно слетает»): автометка приняла готовую роспись тонкими линиями за «процесс» и сняла
# 23 файла из 24. Что человек сам загрузил в «Продакшн» или выбрал куратор (BY_HUMAN), ИИ больше не снимает и не прячет:
# только сомнение на плитке, решает HEAD. Подбор самого Claude ИИ отсеивает, как раньше.
AI_BAD = "coalesce(f.ai_tags->>'stage', '') IN ('до', 'процесс', 'брак')"
BY_HUMAN = """(f.review='pending' AND ((f.kind='media' AND coalesce(f.review_note, '') NOT LIKE 'Предложил%%')
    OR coalesce(f.review_note, '') LIKE 'Выбрал(а) куратор %%'))"""
BEFORE = f"""((f.name ~* '(^|[^а-яё])до([^а-яё]|$)' AND (f.ai_tags->>'stage' IS NULL OR {AI_BAD}))
    OR EXISTS (SELECT 1 FROM shifts s WHERE s.photo_before=f.id)
    OR EXISTS (SELECT 1 FROM shift_photos x WHERE x.file_id=f.id AND x.tag='before')
    OR EXISTS (SELECT 1 FROM shift_videos x WHERE x.file_id=f.id AND x.tag='before'))"""   # точно «до»: так снято в смене или так назван файл
NOT_READY = f"({BEFORE} OR ({AI_BAD} AND NOT {BY_HUMAN}))"
KEEP_NOTE = "Оставить в отчётах"


def not_ready(conn, file_id: int, gip: bool = False) -> bool:
    """gip — выбирает куратор ГИП объекта: метка ИИ ему не указ, нельзя только точное «до»."""
    return bool(conn.execute(f"SELECT 1 FROM files f WHERE f.id=%s AND {BEFORE if gip else NOT_READY}", (file_id,)).fetchone())


def mtype(f: dict) -> str:
    """Тип для «Продакшн»: у кадров из отчётов смен (kind photo) media_type нет — по mime."""
    return f.get("media_type") or ("video" if (f.get("mime") or "").startswith("video/") else "photo")


def _out(f: dict) -> dict:
    return {**links(f), "media_type": mtype(f), "from_shift": f.get("kind") == "photo", "object_title": f["object_title"], "object_city": f["object_city"], "reviewed_at": f["reviewed_at"],
            "ai_desc": (f.get("ai_tags") or {}).get("desc"), "ai_stage": (f.get("ai_tags") or {}).get("stage")}


@router.get("/media")
def media_list(scope: str = "mine", object_id: int | None = None, type: str | None = None, best: bool = False, p: dict = Depends(active)):
    """mine — своё (с отметками HEAD); review — ждёт решения HEAD; object — утверждённое по объекту (карточка проекта);
    object + type=video — все видео объекта (вкладка «Видео», HEAD 09.11): и ждущие HEAD, кроме возвращённых."""
    head = p["role_code"] == "head"
    if scope == "mine":
        cond, args = "f.uploaded_by=%s", [p["id"]]
    elif scope == "review":
        if not head:
            raise HTTPException(403, "только HEAD")
        cond, args = f"f.review='pending' AND NOT {NOT_READY} AND NOT {QUEUED}", []   # HEAD 14.12: «до» в ленту не идёт
        if object_id:   # HEAD 14.12: открывается проектом — файлы одного проекта
            cond, args = cond + " AND f.object_id=%s", [object_id]
    elif scope == "object" and object_id and type == "video":
        cond, args = ("f.object_id=%s AND f.media_type IN ('video', 'reels')" + ("" if head or can_prod(p) else " AND f.review <> 'rejected'")), [object_id]
    elif scope == "object" and object_id:
        cond, args = ("f.object_id=%s" + ("" if head or can_prod(p) else " AND f.review='approved'")), [object_id]
    elif scope == "library":   # HEAD 10.11: Главный дизайнер монтирует рилс — весь материал всех объектов, кроме возвращённого
        if p["role_code"] not in LIBRARY:
            raise HTTPException(403, "медиатека — у Главного дизайнера, маркетинга и HEAD")
        cond, args = ("f.review='approved'" if best else "f.review IS DISTINCT FROM 'rejected'"), []   # best — только утверждённое HEAD («Продакшн»)
        if type in TYPES:
            cond, args = cond + " AND coalesce(f.media_type, 'photo')=%s", [type]
        if object_id:
            cond, args = cond + " AND f.object_id=%s", args + [object_id]
    else:
        raise HTTPException(400, "bad scope")
    with db.pool.connection() as conn:
        # очередь HEAD — целыми проектами (автоотбор кладёт сотни файлов разом, HEAD 04.12)
        order, limit = ("f.object_id DESC, f.media_type='video', (f.ai_tags->>'nice')::int DESC NULLS LAST, f.id", 600) if scope == "review" \
            else ("f.created_at DESC", 200)
        # HEAD 07.12: в ленту «В Продакшн» идут и кадры из отчётов смен (kind photo), предложенные бригадой или Claude
        kinds = "'media','photo'" if scope == "review" else "'media'"
        rows = conn.execute(SQL.format(cond=cond, order=order, limit=limit, kinds=kinds), args).fetchall()
        v = {}
        if scope == "mine":
            from . import constants as consts
            v = consts.latest(conn)
    out = {"items": [_out(f) for f in rows], "types": TYPES}
    if scope == "mine":   # своя ставка за рилс — только если человек сам снимает рилс
        out["reels"] = {"rate": v.get("pay.reels"), "max": v.get("pay.reels.max")} if can_prod(p) else None
    return out


# ---------- Автоотбор в «Продакшн» (HEAD 04.12: «сам выбери самое топовое, я быстро просмотрю и нажму») ----------
# Claude только предлагает: лучшие файлы проекта встают в очередь «Утверждение» (review='pending'); в «Продакшн» на Диске
# копирует по-прежнему только «Утверждаю» HEAD. Урок 14.11: в «Отчётах» бывают чужие кадры — поэтому берём только то,
# что автометка признала кадром объекта (project=true, ok=true), и HEAD смотрит глазами каждый файл. Рилс не берём:
# утверждённый рилс идёт автору в ФОТ.
PICK_TOTAL = 5      # сколько хотим видеть в «Продакшн» на проект
PICK_AFTER = 4      # лучших «после/готово» (HEAD 14.12: без «до» — место пары отдано ещё одному «после»)
AUTO_NOTE = "Предложил Claude"


def autopick_one(conn, oid: int) -> int:
    have = conn.execute("""SELECT count(*) FILTER (WHERE review='approved') AS ok, count(*) FILTER (WHERE review='pending') AS wait
                           FROM files WHERE object_id=%s AND kind IN ('media','photo') AND status='ready'""", (oid,)).fetchone()
    need = PICK_TOTAL - have["ok"] - have["wait"]
    if need <= 0:
        return 0
    rows = conn.execute(f"""SELECT id, media_type, mime, ai_tags FROM files f
                           WHERE object_id=%s AND kind IN ('media','photo') AND status='ready' AND review IS NULL AND drive_id IS NOT NULL
                             AND coalesce(media_type,'photo') IN ('photo','video')   -- HEAD 07.12: и лучшее из отчётов смен
                             AND (ai_tags->>'project')='true' AND (ai_tags->>'ok')='true' AND coalesce((ai_tags->>'nice')::int,0) >= 3
                             AND NOT {NOT_READY}
                           ORDER BY (ai_tags->>'nice')::int DESC, created_at DESC, id""", (oid,)).fetchall()
    st = lambda r: (r["ai_tags"] or {}).get("stage")
    photos = [r for r in rows if mtype(r) == "photo"]
    after = [r for r in photos if st(r) in ("после", "готово") and int(r["ai_tags"]["nice"]) >= 4]
    pick, shots = [], set()
    for r in after:                      # разные ракурсы: сначала по одному на тип кадра
        if len(pick) < PICK_AFTER and r["ai_tags"].get("shot") not in shots:
            pick.append(r); shots.add(r["ai_tags"].get("shot"))
    pick += [r for r in after if r not in pick][:PICK_AFTER - len(pick)]
    # HEAD 14.12: «до» для пары больше не берём — в «Продакшн» только готовое; видео — тоже не «до» и не процесс
    video = next((r for r in rows if mtype(r) == "video" and int(r["ai_tags"]["nice"]) >= 4 and st(r) in ("после", "готово")), None)
    if video:
        pick.append(video)
    pick = pick[:need]
    for r in pick:
        conn.execute("UPDATE files SET review='pending', review_note=%s WHERE id=%s AND review IS NULL", (AUTO_NOTE, r["id"]))
    if pick:
        db.audit(conn, None, "media_autopick", "objects", oid, {"files": [r["id"] for r in pick]})
    return len(pick)


@router.post("/media/autopick")
def media_autopick(p: dict = Depends(active)):
    """HEAD: «Подобрать лучшее» — по каждому проекту, где в «Продакшн» меньше PICK_TOTAL, лучшие кадры встают на утверждение."""
    if p["role_code"] != "head":
        raise HTTPException(403, "только HEAD")
    n, objs = 0, 0
    with db.pool.connection() as conn:
        ids = [r["id"] for r in conn.execute("""SELECT DISTINCT object_id AS id FROM files
                                                WHERE kind IN ('media','photo') AND status='ready' AND review IS NULL AND object_id > 0""").fetchall()]
    for oid in ids:
        with db.pool.connection() as conn, conn.transaction():
            k = autopick_one(conn, oid)
        n += k; objs += bool(k)
    return {"files": n, "objects": objs}


# HEAD 27.12: «одной кнопкой самое крутое — в Продакшн». Нажатие HEAD и есть утверждение: по каждому проекту
# отправляем лучшие кадры из того, что ждёт в ленте. Из отчётов сами не добираем (урок 14.11: чужие фото) — для этого «Подобрать».
# Рилс не трогаем (это деньги автору), неотобранное остаётся в ленте, отправленное видно плитками и возвращается одним нажатием.
BEST_NICE = 4       # автометка «насколько кадр годится на обложку», 1–5
BEST_VIDEO = PICK_TOTAL - PICK_AFTER
BEST_JOB = "prod_best"


def best_of(conn, oid: int) -> list[int]:
    """Лучшее из ждущего HEAD по проекту: до PICK_AFTER готовых фото, сначала разные ракурсы, и видео. При равной оценке — выбор людей."""
    rows = conn.execute(f"""SELECT id, media_type, mime, ai_tags FROM files f
                            WHERE object_id=%s AND kind IN ('media','photo') AND status='ready' AND review='pending' AND drive_id IS NOT NULL
                              AND coalesce(media_type,'photo') <> 'reels' AND NOT {NOT_READY}
                              AND (ai_tags->>'project')='true' AND (ai_tags->>'ok')='true' AND ai_tags->>'stage' IN ('после','готово')
                              AND coalesce((ai_tags->>'nice')::int,0) >= %s
                            ORDER BY (ai_tags->>'nice')::int DESC, (review_note IS DISTINCT FROM %s) DESC, created_at DESC, id""",
                        (oid, BEST_NICE, AUTO_NOTE)).fetchall()
    photos, pick, shots = [r for r in rows if mtype(r) == "photo"], [], set()
    for r in photos:
        if len(pick) < PICK_AFTER and r["ai_tags"].get("shot") not in shots:
            pick.append(r); shots.add(r["ai_tags"].get("shot"))
    pick += [r for r in photos if r not in pick][:PICK_AFTER - len(pick)]
    return [r["id"] for r in pick + [r for r in rows if mtype(r) == "video"][:BEST_VIDEO]]


def pick_of(conn, oid: int) -> list[int]:
    """Что отмечено галочкой: лучшее по автометке и выбор куратора ГИП (HEAD 29.12: 19 из 27 застрявших выбрал куратор, видео смен
    автометка не смотрит). Забракованное автометкой не отмечаем — HEAD решит глазами."""
    best = best_of(conn, oid)
    cur = conn.execute(f"""SELECT f.id FROM files f WHERE f.object_id=%s AND f.kind IN ('media','photo') AND f.status='ready' AND f.review='pending' AND f.drive_id IS NOT NULL
                             AND coalesce(f.media_type,'') <> 'reels' AND NOT {NOT_READY} AND NOT {AI_BAD} AND f.review_note LIKE %s
                             AND coalesce(f.ai_tags->>'ok','true')='true' AND coalesce(f.ai_tags->>'project','true')='true'
                           ORDER BY (f.ai_tags->>'nice')::int DESC NULLS LAST, f.id""", (oid, CURATOR + "%")).fetchall()
    return best + [r["id"] for r in cur if r["id"] not in best]


# Очередь отправки (HEAD 29.12: «утверждение продакшн опять неудобно»): HEAD листает проекты быстро, копия на Диске — до полуминуты
# на файл. Отмеченное встаёт в очередь и сразу пропадает из ленты; работает один фоновый поток. Не скопировалось — файл снова в ленте.
QUEUE = "prod_queue"
QUEUED = f"f.id IN (SELECT (jsonb_array_elements(value::jsonb->'ids'))::bigint FROM mkt_settings WHERE key='{QUEUE}')"


def _queue(conn, change=None) -> dict:
    """{ids, by}. change(ids) → новый список; под замком строки — пишут и экран, и фоновый поток."""
    import json
    if change:
        conn.execute("INSERT INTO mkt_settings (key, value) VALUES (%s, %s) ON CONFLICT (key) DO NOTHING", (QUEUE, '{"ids": []}'))
    r = conn.execute("SELECT value FROM mkt_settings WHERE key=%s" + (" FOR UPDATE" if change else ""), (QUEUE,)).fetchone()
    q = json.loads(r["value"]) if r else {"ids": []}
    if change:
        q = {**q, "ids": change(q["ids"])}
        conn.execute("UPDATE mkt_settings SET value=%s WHERE key=%s", (json.dumps(q), QUEUE))
    return q


def _enqueue(conn, p: dict, ids: list[int]) -> None:
    import json
    q = _queue(conn, lambda old: old + [i for i in ids if i not in old])
    conn.execute("UPDATE mkt_settings SET value=%s WHERE key=%s", (json.dumps({**q, "by": p["id"]}), QUEUE))


def send_queue(step=lambda **kw: None) -> dict:
    """Фоновый поток. Каждый файл — своей транзакцией: обрыв или сбой Диска не теряет уже отправленное."""
    sent, objs, bad = 0, set(), 0
    while True:
        with db.pool.connection() as conn:
            q = _queue(conn)
        if not q["ids"]:
            return {"files": sent, "objects": len(objs), "failed": bad}
        i = q["ids"][0]
        step(n=sent + bad + 1, total=sent + bad + len(q["ids"]))
        try:
            with db.pool.connection() as conn, conn.transaction():
                f = conn.execute("SELECT * FROM files WHERE id=%s AND status='ready' AND review='pending' FOR UPDATE", (i,)).fetchone()
                if f:   # нет — решили руками, пока шла отправка
                    approve(conn, f, {"id": q["by"]}, via="best")
                    sent += 1; objs.add(f["object_id"])
        except Exception as ex:  # noqa: BLE001 — один файл не копируется: остальные идут дальше, он возвращается в ленту
            bad += 1
            print(f"prod_best {i}: {getattr(ex, 'detail', ex)}")
        with db.pool.connection() as conn, conn.transaction():
            _queue(conn, lambda old: [x for x in old if x != i])


def run_queue() -> dict | None:
    """Запустить отправку, если есть что; уже идёт — она сама заберёт добавленное. Зовут экран и старт сервера (после выкладки)."""
    from datetime import datetime, timezone

    from . import bgjob
    with db.pool.connection() as conn:
        some = _queue(conn)["ids"]
    if not some:
        return bgjob.get(BEST_JOB)

    def step(**kw):   # отметка времени каждый файл — долгая отправка не считается зависшей
        bgjob._put(BEST_JOB, {"status": "running", "at": datetime.now(timezone.utc).isoformat(), **kw})
    return bgjob.start(BEST_JOB, lambda: send_queue(step))


def _head(p: dict, write: bool = True) -> None:
    if p["role_code"] != "head" or (write and p.get("_view_as")):
        raise HTTPException(403, "только HEAD")


@router.post("/media/best")
def media_best(p: dict = Depends(active)):
    """HEAD: «Отправить всё отмеченное сразу» — по всем проектам, без просмотра."""
    _head(p)
    with db.pool.connection() as conn, conn.transaction():
        oids = [r["id"] for r in conn.execute(f"""SELECT DISTINCT f.object_id AS id FROM files f WHERE f.kind IN ('media','photo') AND f.status='ready'
                                                   AND f.review='pending' AND f.object_id > 0 AND NOT {QUEUED} ORDER BY 1 DESC""").fetchall()]
        _enqueue(conn, p, [i for oid in oids for i in pick_of(conn, oid)])
    return _best_out(run_queue())


@router.get("/media/best/plan")
def media_best_plan(p: dict = Depends(active)):
    """Разбор по проектам: всё, что ждёт HEAD (без рилс — это оплата автору, решаются в списке), лучшее отмечено pick."""
    _head(p, write=False)
    with db.pool.connection() as conn:
        rows = conn.execute(SQL.format(kinds="'media','photo'", limit=2000, order="f.object_id DESC, (f.ai_tags->>'nice')::int DESC NULLS LAST, f.id",
                                       cond=f"f.review='pending' AND f.object_id > 0 AND coalesce(f.media_type,'') <> 'reels' AND NOT {NOT_READY} AND NOT {QUEUED}")).fetchall()
        by = {}
        for f in rows:
            by.setdefault(f["object_id"], []).append(f)
        out = []
        for oid, fs in by.items():
            best = pick_of(conn, oid)
            fs.sort(key=lambda f: best.index(f["id"]) if f["id"] in best else len(best))   # лучшее — первым
            out.append({"id": oid, "title": fs[0]["object_title"], "city": fs[0]["object_city"], "items": [{**_out(f), "pick": f["id"] in best, "doubt": _doubt(f)} for f in fs]})
    return {"objects": out}


def _doubt(f: dict) -> str | None:
    """Почему Claude не отметил кадр — коротко, на плитке."""
    t = f.get("ai_tags") or {}
    if t.get("project") is False:
        return "похоже, не этот объект"
    if t.get("stage") in ("до", "процесс"):
        return f"ИИ думает, что это «{t['stage']}»"
    return (t.get("issue") or "есть замечание") if t.get("ok") is False else None


class TakeIn(BaseModel):
    ok: list[int] = Field(default=[], max_length=1000)     # в «Продакшн»
    keep: list[int] = Field(default=[], max_length=1000)   # остальное показанное — в отчёты


@router.post("/media/best/take")
def media_best_take(b: TakeIn, p: dict = Depends(active)):
    """Решение по проекту одним нажатием. Файлы, что пришли, пока HEAD смотрел, экран не присылает — они останутся в ленте."""
    _head(p)
    if set(b.ok) & set(b.keep):
        raise HTTPException(400, "файл и там, и там")
    if b.ok:
        with db.pool.connection() as conn, conn.transaction():
            ids = [r["id"] for r in conn.execute(f"""SELECT f.id FROM files f WHERE f.id = ANY(%s) AND f.kind IN ('media','photo') AND f.status='ready'
                      AND f.review='pending' AND coalesce(f.media_type,'') <> 'reels' AND NOT {NOT_READY}""", (b.ok,)).fetchall()]
            _enqueue(conn, p, [i for i in b.ok if i in ids])
    if b.keep:
        review_keep(KeepIn(ids=b.keep), p)
    run_queue()
    return {"ok": True}


SENT = """SELECT 1 FROM audit_log a WHERE a.action='media_review' AND a.entity='files' AND a.entity_id=f.id::text
          AND a.data->>'via'='best' AND a.at > now() - interval '7 days'"""


def _best_out(j: dict | None) -> dict:
    """Итог — с плитками: что ушло за неделю и ещё в «Продакшн» (возвращённое пропадает)."""
    with db.pool.connection() as conn:
        rows = conn.execute(SQL.format(kinds="'media','photo'", limit=600, order="f.reviewed_at DESC, f.id", cond=f"f.review='approved' AND EXISTS ({SENT})")).fetchall()
        left = len(_queue(conn)["ids"])
    return {**(j or {"status": "none"}), "items": [_out(f) for f in rows], "left": left}


@router.post("/media/best/{file_id}/back")
def media_best_back(file_id: int, p: dict = Depends(active)):
    """Вернуть из «Продакшн» в отчёты: копия уходит в корзину Диска, оригинал на месте; Claude его больше не предложит."""
    if p["role_code"] != "head" or p.get("_view_as"):
        raise HTTPException(403, "только HEAD")
    from .closing import unprod
    with db.pool.connection() as conn, conn.transaction():
        f = conn.execute("SELECT * FROM files WHERE id=%s AND status='ready' FOR UPDATE", (file_id,)).fetchone()
        if not f or not conn.execute(f"SELECT 1 FROM files f WHERE f.id=%s AND EXISTS ({SENT})", (file_id,)).fetchone():
            raise HTTPException(404, "нет такого файла")
        if f["review"] != "approved":   # второе нажатие
            return {"ok": True}
        if conn.execute("SELECT 1 FROM deal_close WHERE deal_id=%s AND status='closed'", (f["object_id"],)).fetchone():
            raise HTTPException(409, "Сделка закрыта — паспорт уже сохранён")
        unprod(conn, f, p, via="best_back")
        conn.execute("UPDATE files SET review='rejected', reviewed_by=%s, reviewed_at=now(), review_note=%s WHERE id=%s", (p["id"], KEEP_NOTE, file_id))
    return {"ok": True}


@router.get("/media/best")
def media_best_state(p: dict = Depends(active)):
    _head(p, write=False)
    return _best_out(run_queue())


@router.get("/media/review/objects")
def review_objects(p: dict = Depends(active)):
    """HEAD 14.12: «чтобы открывалось проектом — фото и видео на проекте может быть очень много». Список проектов, где что-то
    ждёт решения: сколько фото/видео, обложка — лучший кадр. Файлы проекта — /media?scope=review&object_id=."""
    if p["role_code"] != "head":
        raise HTTPException(403, "только HEAD")
    with db.pool.connection() as conn:
        rows = conn.execute(f"""SELECT f.object_id AS id, o.title, o.city, count(*) AS n,
                   count(*) FILTER (WHERE coalesce(f.media_type, CASE WHEN f.mime LIKE 'video/%%' THEN 'video' ELSE 'photo' END)='photo') AS photo,
                   count(*) FILTER (WHERE coalesce(f.media_type, CASE WHEN f.mime LIKE 'video/%%' THEN 'video' END)='video') AS video,
                   count(*) FILTER (WHERE f.media_type='reels') AS reels,
                   count(*) FILTER (WHERE f.review_note='{AUTO_NOTE}') AS ai,
                   (array_agg(f.id ORDER BY (f.mime LIKE 'image/%%') DESC, (f.ai_tags->>'nice')::int DESC NULLS LAST, f.id))[1] AS cover_id
                FROM files f JOIN objects o ON o.id=f.object_id
                WHERE f.kind IN ('media','photo') AND f.status='ready' AND f.review='pending' AND NOT {NOT_READY} AND NOT {QUEUED}
                GROUP BY f.object_id, o.title, o.city ORDER BY f.object_id DESC""").fetchall()
        covers = {r["id"]: r for r in conn.execute("SELECT * FROM files WHERE id = ANY(%s)", ([r["cover_id"] for r in rows],)).fetchall()}
    out = []
    for r in rows:
        c = covers.get(r["cover_id"])
        l = links(c) if c else {}
        out.append({k: r[k] for k in ("id", "title", "city", "n", "photo", "video", "reels", "ai")} | {"cover": l.get("thumb") or l.get("poster")})
    return {"objects": out, "total": sum(r["n"] for r in rows)}


class KeepIn(BaseModel):
    ids: list[int] = Field(min_length=1, max_length=1000)


@router.post("/media/review/keep")
def review_keep(b: KeepIn, p: dict = Depends(active)):
    """HEAD 14.12: «Оставить в отчётах» — файл (или все оставшиеся по проекту) уходит из ленты «В Продакшн», остаётся в отчётах
    на Диске, Claude его больше не предложит. Ничего не удаляется: review='rejected' с пометкой."""
    if p["role_code"] != "head" or p.get("_view_as"):
        raise HTTPException(403, "только HEAD")
    with db.pool.connection() as conn, conn.transaction():
        rows = conn.execute("""UPDATE files SET review='rejected', reviewed_by=%s, reviewed_at=now(), review_note=%s
                               WHERE id = ANY(%s) AND kind IN ('media','photo') AND review='pending' RETURNING id, object_id""",
                            (p["id"], KEEP_NOTE, b.ids)).fetchall()
        objs = sorted({r["object_id"] for r in rows if r["object_id"]})
        if rows:
            db.audit(conn, p["id"], "media_keep_reports", "files", rows[0]["id"], {"files": [r["id"] for r in rows], "objects": objs})
        from . import prodladder
        for oid in objs:   # убрали выбор куратора — продакшна может не остаться, лестница снова идёт
            prodladder.recheck(conn, oid)
    return {"ok": True, "kept": len(rows)}


class ReviewIn(BaseModel):
    approve: bool
    note: str | None = Field(default=None, max_length=500)


def approve(conn, f: dict, p: dict, via: str = "review", in_prod: bool = False) -> str | None:
    """В «Продакшн»: копия в «МЕДИА / Продакшн / Фото|Видео» (рилс уже лежит в «МЕДИА / Рилс» — второй копии нет),
    review=approved; продакшн пришёл — лестница куратору стоп. Звать внутри транзакции, f — строка files FOR UPDATE.
    in_prod — файл уже загружен прямо в «Продакшн» (своё HEAD, files.own_prod): копии нет."""
    if f["review"] == "approved":
        return f.get("prod_drive_id")
    mt = mtype(f)
    if mt == "reels" or in_prod:
        prod_id = f["drive_id"]
    else:
        obj = conn.execute("SELECT * FROM objects WHERE id=%s", (f["object_id"],)).fetchone()
        try:
            d = drive.Drive()
            prod_id = d.copy(f["drive_id"], drive.folder_of(conn, obj, "prod", d, mt), drive.with_ext(f["name"], f["mime"]))
        except Exception as ex:
            raise drive.fail(ex)
    conn.execute("""UPDATE files SET review='approved', reviewed_by=%s, reviewed_at=now(), prod_drive_id=%s WHERE id=%s""",
                 (p["id"], prod_id, f["id"]))
    db.audit(conn, p["id"], "media_review", "files", f["id"], {"approve": True, "type": mt, "via": via})
    from . import prodladder
    prodladder.arrived(conn, f["object_id"])
    return prod_id


@router.post("/media/{file_id}/review")
def media_review(file_id: int, b: ReviewIn, p: dict = Depends(active)):
    if p["role_code"] != "head":
        raise HTTPException(403, "утверждает только HEAD")
    if not b.approve and not (b.note or "").strip():
        raise HTTPException(400, "reason required")
    with db.pool.connection() as conn, conn.transaction():
        f = conn.execute("SELECT * FROM files WHERE id=%s AND kind IN ('media','photo') AND status='ready' FOR UPDATE", (file_id,)).fetchone()
        if not f:
            raise HTTPException(404)
        if f["review"] != "pending":
            raise HTTPException(409, "уже решено")
        if b.approve:
            approve(conn, f, p)
            if b.note:
                conn.execute("UPDATE files SET review_note=%s WHERE id=%s", (b.note, file_id))
        else:
            # кадр из отчёта смены «Нет» — просто не в Продакшн (в отчёте остаётся); загрузку в «Продакшн» — «вернул»
            conn.execute("""UPDATE files SET review=%s, reviewed_by=%s, reviewed_at=now(), review_note=%s WHERE id=%s""",
                         ("rejected", p["id"], b.note, file_id))
            db.audit(conn, p["id"], "media_review", "files", file_id, {"approve": False, "type": mtype(f), "note": b.note})
            if f["object_id"]:   # 06.12: HEAD вернул, и продакшна не осталось — лестница куратору снова идёт
                from . import prodladder
                prodladder.recheck(conn, f["object_id"])
    return {"ok": True}


@router.post("/files/{file_id}/to-prod")
def to_prod(file_id: int, p: dict = Depends(active)):
    """HEAD 07.12 «что-то из отчётов может пойти в продакшн — где утверждать?»: ★ на любом фото или видео объекта
    (отчёты смен, видео, загрузки). HEAD — сразу в «Продакшн»; Главный, Про, Мастер печати, куратор ГИП объекта —
    «Предложил …» в ленту «В Продакшн» у HEAD в «Проверке»."""
    with db.pool.connection() as conn, conn.transaction():
        f = conn.execute("""SELECT * FROM files WHERE id=%s AND kind IN ('media','photo') AND status='ready' AND drive_id IS NOT NULL
                            AND (coalesce(mime,'') LIKE 'image/%%' OR coalesce(mime,'') LIKE 'video/%%' OR kind='media') FOR UPDATE""",
                         (file_id,)).fetchone()
        if not f:
            raise HTTPException(404, "нет такого фото или видео")
        if p["role_code"] == "head" and not p.get("_view_as"):
            approve(conn, f, p, via="star")
            return {"ok": True, "review": "approved"}
        gip = db.is_gip(conn, f["object_id"], p["id"])
        if not (can_prod(p) or gip) or p.get("_view_as"):
            raise HTTPException(403, "предлагают в Продакшн Главный, Про, Мастер печати и куратор ГИП объекта")
        if f["review"] is None and not_ready(conn, file_id, gip):   # HEAD 14.12: в Продакшн только готовое
            raise HTTPException(409, "Фото «до» и процесс остаются в отчётах — в Продакшн только готовое")
        if f["review"] in ("approved", "rejected") or (f["review"] == "pending" and not (gip and f["kind"] == "photo")):   # возвращённое HEAD — не снова
            return {"ok": True, "review": f["review"]}
        # HEAD 10.12: за продакшн отвечает куратор ГИП — он сам выбирает кадры из отчётов ребят, и они сразу идут в норму.
        # HEAD видит выбранное в «Проверке» → «В Продакшн» и может вернуть («Нет») — тогда лестница куратору снова.
        note = f"{CURATOR}{p['full_name']}" if gip else f"Предложил(а) {p['full_name']}"
        conn.execute("UPDATE files SET review='pending', review_note=%s, reviewed_by=NULL, reviewed_at=NULL WHERE id=%s", (note, file_id))
        db.audit(conn, p["id"], "prod_pick" if gip else "prod_suggest", "files", file_id, {"object": f["object_id"]})
        if gip:
            from . import prodladder
            prodladder.arrived(conn, f["object_id"])
    return {"ok": True, "review": "pending", "curator": gip}


CURATOR = "Выбрал(а) куратор "


@router.post("/files/{file_id}/to-prod/off")
def to_prod_off(file_id: int, p: dict = Depends(active)):
    """Куратор ГИП передумал: убрать свой выбор из отчёта (пока HEAD не утвердил)."""
    with db.pool.connection() as conn, conn.transaction():
        f = conn.execute("SELECT * FROM files WHERE id=%s AND kind='photo' FOR UPDATE", (file_id,)).fetchone()
        if not f:
            raise HTTPException(404, "нет такого файла")
        if p.get("_view_as") or not (p["role_code"] == "head" or db.is_gip(conn, f["object_id"], p["id"])):
            raise HTTPException(403, "убирает куратор ГИП объекта или HEAD")
        if f["review"] != "pending":
            raise HTTPException(409, "уже решено HEAD" if f["review"] else "не выбран")
        conn.execute("UPDATE files SET review=NULL, review_note=NULL WHERE id=%s", (file_id,))
        db.audit(conn, p["id"], "prod_unpick", "files", file_id, {"object": f["object_id"]})
        from . import prodladder
        prodladder.recheck(conn, f["object_id"])
    return {"ok": True, "review": None}


@router.get("/objects/{oid}/report-pick")
def report_pick(oid: int, p: dict = Depends(active)):
    """HEAD 10.12: куратор ГИП выбирает в «Продакшн» кадры из отчётов смен — по стенам, с нормой."""
    from .files import links
    from . import prodladder
    with db.pool.connection() as conn:
        if not (p["role_code"] == "head" or db.is_gip(conn, oid, p["id"])):
            raise HTTPException(403, "выбирает куратор ГИП объекта или HEAD")
        rows = conn.execute(f"""SELECT f.*, pe.full_name AS by,
                 coalesce(v.wall, sp.wall, CASE WHEN s1.id IS NOT NULL THEN 1 END) AS wall,
                 coalesce(v.tag, sp.tag, CASE WHEN s1.photo_after=f.id THEN 'after' WHEN s1.id IS NOT NULL THEN 'before' END) AS tag,
                 {BEFORE} AS not_ready
               FROM files f JOIN people pe ON pe.id=f.uploaded_by
               LEFT JOIN LATERAL (SELECT x.wall, x.tag FROM shift_videos x JOIN shifts s ON s.id=x.shift_id
                                  WHERE x.file_id=f.id AND s.status<>'cancelled' LIMIT 1) v ON true
               LEFT JOIN LATERAL (SELECT x.wall, x.tag FROM shift_photos x JOIN shifts s ON s.id=x.shift_id
                                  WHERE x.file_id=f.id AND s.status<>'cancelled' LIMIT 1) sp ON true
               LEFT JOIN LATERAL (SELECT s.id, s.photo_after FROM shifts s WHERE (s.photo_before=f.id OR s.photo_after=f.id)
                                  AND s.status<>'cancelled' LIMIT 1) s1 ON true
               WHERE f.object_id=%s AND f.kind='photo' AND f.status='ready' AND f.drive_id IS NOT NULL
                 AND (v.wall IS NOT NULL OR sp.wall IS NOT NULL OR s1.id IS NOT NULL OR sp.tag IS NULL)
               ORDER BY f.created_at DESC LIMIT 400""", (oid,)).fetchall()
        items = [{**links(f), "media_type": mtype(f), "wall": f["wall"], "tag": f["tag"], "not_ready": f["not_ready"],
                  "picked": f["review"] == "approved" or (f["review"] == "pending" and (f["review_note"] or "").startswith(CURATOR))}
                 for f in rows]
        return {"items": items, "norm": prodladder.norm(conn, oid)}


def reels_accruals(conn, v: dict, t0, t1) -> tuple[dict, list[str]]:
    """Утверждённые за месяц рилс по людям: {person_id: (сумма, описание, ссылки)}. Ставки — только из «Значений»."""
    rate, cap = v.get("pay.reels"), v.get("pay.reels.max")
    rows = conn.execute("""SELECT uploaded_by, array_agg(id ORDER BY reviewed_at) AS ids FROM files
                           WHERE kind='media' AND media_type='reels' AND review='approved' AND reviewed_at >= %s AND reviewed_at < %s
                           GROUP BY uploaded_by""", (t0, t1)).fetchall()
    out, warn = {}, []
    if rows and not rate:
        warn.append("рилс утверждены, но ставки pay.reels в «Значениях» нет — не начислено")
        return out, warn
    for r in rows:
        n = len(r["ids"])
        paid = min(n, int(cap)) if cap else n
        detail = f"рилс {paid} × {rate:,.0f} ₸".replace(",", " ") + (f" (утверждено {n}, в месяц до {int(cap)})" if paid < n else "")
        out[r["uploaded_by"]] = (paid * rate, detail, ",".join(str(i) for i in r["ids"][:paid]))
    return out, warn
