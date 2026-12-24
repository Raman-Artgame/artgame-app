"""Рабочее место маркетинга (HEAD 14.11): контент-план с утверждением HEAD каждой публикации.

Маркетолог (и HEAD) ставит публикацию в план: что, где, когда, текст и материал из «Медиа» (фото/видео/рилс с объектов).
Черновик → «Отправить HEAD» → HEAD «Утверждаю» или «Вернуть» с причиной → после выхода — «Опубликовано» со ссылкой.
Неутверждённую публикацию отметить вышедшей нельзя. Ничего не удаляем: «Отменить» = status cancelled.
"""
import re
from datetime import date, datetime, time, timedelta, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request
from psycopg.types.json import Jsonb
from pydantic import BaseModel, Field

from . import db, drive
from .config import settings
from .files import MAX_BIG, links, sign
from .work import active

router = APIRouter(prefix="/api")
MKT = {"marketer", "head"}
CHANNELS = {"instagram": "Instagram", "threads": "Threads", "tiktok": "TikTok", "youtube": "YouTube", "2gis": "2ГИС", "olx": "OLX", "site": "Сайт", "other": "Другое"}
BOT_CHANNELS = ("threads", "tiktok")   # HEAD 07.12: эти площадки ведут агент Threads и бот TikTok, не команда
KINDS = {"reels": "Рилс", "post": "Пост", "carousel": "Карусель", "stories": "Сторис", "ad": "Реклама"}
EDITABLE = ("draft", "rejected")
# Задача человека в отделе (HEAD 14.11): руководитель видит всё и проверяет первой; остальные делают своё.
JOBS = {"lead": "Руководитель", "smm": "Контент и публикации", "stories": "Сторис и баннеры", "target": "Таргет", "video": "Съёмка"}
POST_JOBS = {None, "lead", "smm", "stories", "target"}   # кто ставит публикации в план; таргетолог — только формат «Реклама»
ALL_POSTS = {None, "lead", "smm"}                   # кто правит и чужие публикации; сторис-мейкер — только свои
IDEA_JOBS = {None, "lead", "smm", "stories", "video"}
SHOOT_JOBS = {None, "lead", "smm", "video"}


def _job(p: dict, allowed: set, what: str):
    """HEAD можно всё; маркетологу — по его задаче в отделе."""
    _mkt(p)
    if p["role_code"] != "head" and p.get("mkt_job") not in allowed:
        raise HTTPException(403, f"{what} — не твоя задача в отделе")
    return p


def _own(p: dict, r: dict):
    if p["role_code"] != "head" and p.get("mkt_job") not in ALL_POSTS and r["author_id"] != p["id"]:
        raise HTTPException(403, "это публикация коллеги")


def _mkt(p: dict) -> dict:
    if p["role_code"] not in MKT:
        raise HTTPException(403, "контент-план — у маркетинга и HEAD")
    return p


def _files(conn, ids: list[int]) -> list[dict]:
    if not ids:
        return []
    rows = conn.execute("""SELECT f.*, pe.full_name AS by FROM files f JOIN people pe ON pe.id=f.uploaded_by
                           WHERE f.id = ANY(%s) AND f.kind IN ('media','photo','pub','src')""", (ids,)).fetchall()
    by = {r["id"]: r for r in rows}
    return [links(by[i]) for i in ids if i in by]


def _out(conn, r: dict) -> dict:
    return {**{k: r[k] for k in ("id", "title", "channel", "kind", "plan_date", "caption", "object_id", "status", "author_id",
                                 "submitted_at", "reviewed_at", "review_note", "url", "published_at", "created_at",
                                 "result", "result_note", "views", "leads", "checked_at")},
            "rubric_id": r.get("rubric_id"), "rubric": r.get("rubric"),
            "pillar": r.get("pillar"), "pillar_auto": r.get("rb_pillar"), "code": r.get("code"), "person_id": r.get("person_id"), "person": r.get("person"), "code_leads": r.get("code_leads") or 0, "author": r.get("author"), "checked": r.get("checked"), "reviewer": r.get("reviewer"), "object_title": r.get("object_title"), "files": _files(conn, list(r["file_ids"] or [])),
            "srcs": _files(conn, list(r.get("src_ids") or [])), "drafts": _files(conn, list(r.get("draft_ids") or [])), "out_saved": r.get("out_saved"),
            "ad_brief": r.get("ad_brief"), "ad_review": r.get("ad_review"), "ad_ids": list(r.get("ad_ids") or [])}


SQL = """SELECT m.*, pe.full_name AS author, ps.full_name AS person, o.title AS object_title, ck.full_name AS checked, rb.title AS rubric, rb.pillar AS rb_pillar,
                (SELECT count(*) FROM mkt_lead_src s WHERE s.post_id=m.id) AS code_leads,
                CASE WHEN rv.role_code='head' THEN 'HEAD' ELSE rv.full_name END AS reviewer
         FROM mkt_posts m JOIN people pe ON pe.id=m.author_id LEFT JOIN objects o ON o.id=m.object_id
         LEFT JOIN people ck ON ck.id=m.checked_by LEFT JOIN people rv ON rv.id=m.reviewed_by LEFT JOIN mkt_rubrics rb ON rb.id=m.rubric_id
         LEFT JOIN people ps ON ps.id=m.person_id"""


def _get(conn, post_id: int, lock: bool = False) -> dict:
    r = conn.execute(SQL + " WHERE m.id=%s" + (" FOR UPDATE OF m" if lock else ""), (post_id,)).fetchone()
    if not r:
        raise HTTPException(404)
    return r


@router.get("/mkt/dict")
def mkt_dict(p: dict = Depends(active)):
    _mkt(p)
    return {"channels": CHANNELS, "kinds": KINDS, "jobs": JOBS}


def _norms(conn, t0: date, t1: date) -> list[dict]:
    """Объём месяца по договору: сколько положено, сколько в плане и сколько вышло. Карусель считается постом.
    «Ролики видеографа» — в плане съёмки месяца, сделано — готовые видео (финалы публикаций), загруженные видеографом.
    «Отчёт Instagram» — недельные выводы агентства в «Итогах» (mkt_reports)."""
    got = {r["k"]: r for r in conn.execute(
        """SELECT CASE WHEN kind='carousel' THEN 'post' ELSE kind END AS k, count(*) AS planned,
                  count(*) FILTER (WHERE status='published') AS done
           FROM mkt_posts WHERE status<>'cancelled' AND plan_date >= %s AND plan_date < %s GROUP BY 1""", (t0, t1)).fetchall()}
    sh = conn.execute("SELECT count(*) AS n FROM mkt_shoots WHERE status<>'cancelled' AND shoot_date >= %s AND shoot_date < %s", (t0, t1)).fetchone()["n"]
    vid = conn.execute("""SELECT count(*) AS n FROM files f JOIN people pe ON pe.id=f.uploaded_by
                          WHERE f.kind='pub' AND f.status='ready' AND f.mime LIKE 'video/%%' AND pe.mkt_job='video'
                            AND f.created_at >= %s AND f.created_at < %s""", (t0, t1)).fetchone()["n"]
    rep = conn.execute("SELECT count(*) AS n FROM mkt_reports WHERE week >= %s AND week < %s", (t0, t1)).fetchone()["n"]
    got["video"] = {"planned": sh, "done": vid}
    got["ig_report"] = {"planned": rep, "done": rep}
    today = date.today()
    late = t0 <= today < t1 and today.day >= 20       # договор агентства (HEAD 24.11): к 20-му должно выйти две трети объёма
    return [{"kind": n["kind"], "title": n["title"], "per_month": n["per_month"],
             "planned": got.get(n["kind"], {}).get("planned", 0), "done": got.get(n["kind"], {}).get("done", 0),
             "behind": bool(late and got.get(n["kind"], {}).get("done", 0) * 3 < n["per_month"] * 2)}
            for n in conn.execute("SELECT * FROM mkt_norms WHERE per_month > 0 ORDER BY sort").fetchall()]


def _pillars(conn, t0: date, t1: date, plan: int = 0) -> dict:
    """Сетка столпов месяца (Книга бренда): доля каждого столпа от публикаций месяца (кроме рекламы) — сколько надо и сколько
    стоит в плане. Столп публикации — свой или по рубрике. Кого не хватает — подсветка «добавить».
    Сторис и реклама не считаются: сторис — ежедневный поток, сетка — для ленты и рилс."""
    got = {r["p"]: r for r in conn.execute(
        """SELECT coalesce(m.pillar, rb.pillar) AS p, count(*) AS planned, count(*) FILTER (WHERE m.status='published') AS done
           FROM mkt_posts m LEFT JOIN mkt_rubrics rb ON rb.id=m.rubric_id
           WHERE m.status<>'cancelled' AND m.kind NOT IN ('ad', 'stories') AND m.plan_date >= %s AND m.plan_date < %s GROUP BY 1""", (t0, t1)).fetchall()}
    total = sum(r["planned"] for r in got.values())
    base = max(total, plan)        # от объёма месяца по договору, если план ещё не набран
    items = []
    for x in conn.execute("SELECT * FROM mkt_pillars ORDER BY sort").fetchall():
        g = got.get(x["title"], {})
        need = round(base * x["share"] / 100)
        items.append({"title": x["title"], "share": x["share"], "about": x["about"], "planned": g.get("planned", 0),
                      "done": g.get("done", 0), "need": need, "short": max(need - g.get("planned", 0), 0)})
    return {"items": items, "total": total, "base": base, "none": got.get(None, {}).get("planned", 0)}


class NormIn(BaseModel):
    kind: str
    per_month: int = Field(ge=0, le=1000)


@router.post("/mkt/norms")
def norm_set(b: NormIn, p: dict = Depends(active)):
    if p["role_code"] != "head":
        raise HTTPException(403, "объём по договору правит HEAD")
    with db.pool.connection() as conn, conn.transaction():
        r = conn.execute("UPDATE mkt_norms SET per_month=%s, updated_by=%s, updated_at=now() WHERE kind=%s RETURNING kind",
                         (b.per_month, p["id"], b.kind)).fetchone()
        if not r:
            raise HTTPException(404)
        db.audit(conn, p["id"], "mkt_norm", "mkt_norms", None, b.model_dump())
    return {"ok": True}


@router.get("/mkt/posts")
def posts(ym: str | None = None, status: str | None = None, p: dict = Depends(active)):
    """Месяц плана (ym=ГГГГ-ММ) — плюс без даты; status=pending — всё, что ждёт HEAD, за любой месяц."""
    _mkt(p)
    norms, pillars = [], None
    # HEAD 07.12: Threads и TikTok ведут агент и бот — команде HANTSO их не показываем (только тем, кому HEAD дал площадку)
    hide = [] if p["role_code"] == "head" else [c for c in BOT_CHANNELS if c not in (p.get("mkt_places") or [])]
    own = " AND NOT (m.channel = ANY(%s))" if hide else ""
    with db.pool.connection() as conn:
        if status:
            rows = conn.execute(SQL + " WHERE m.status=%s AND coalesce(m.agent, '') <> 'threads_hunt'" + own + " ORDER BY m.plan_date NULLS LAST, m.id",
                                (status, *([hide] if hide else []))).fetchall()
        else:
            y, mo = map(int, (ym or date.today().strftime("%Y-%m")).split("-"))
            t0, t1 = date(y, mo, 1), date(y + mo // 12, mo % 12 + 1, 1)
            rows = conn.execute(SQL + """ WHERE m.status<>'cancelled' AND coalesce(m.agent, '') <> 'threads_hunt' AND (m.plan_date IS NULL OR (m.plan_date >= %s AND m.plan_date < %s))"""
                                + own + " ORDER BY m.plan_date NULLS FIRST, m.id", (t0, t1, *([hide] if hide else []))).fetchall()
            norms = _norms(conn, t0, t1)
            pillars = _pillars(conn, t0, t1, sum(n["per_month"] for n in norms if n["kind"] not in ("video", "ig_report", "ad", "stories")))
        items = [_out(conn, r) for r in rows]
        recs, gap_days = [], []
        if not status:
            from . import mktcal
            recs = mktcal.recs(items, norms, pillars, t0, t1)
            gap_days = [(a + timedelta(days=i)).isoformat() for a, b in mktcal.gaps(items, t0, t1, date.today()) for i in range((b - a).days + 1)]
        to_check = conn.execute("SELECT count(*) AS n FROM mkt_posts WHERE status='check'").fetchone()["n"]
        shoots = [] if status else conn.execute(   # HEAD 07.12: «всё должно попадать в контент-план, и съёмки» — один общий календарь
            """SELECT s.id, s.shoot_date, s.at_time, s.title, s.status, s.object_id, o.title AS object_title
               FROM mkt_shoots s LEFT JOIN objects o ON o.id=s.object_id
               WHERE s.status<>'cancelled' AND s.shoot_date >= %s AND s.shoot_date < %s ORDER BY s.shoot_date, s.at_time NULLS LAST, s.id""",
            (t0, t1)).fetchall()
    n = {s: sum(1 for x in items if x["status"] == s) for s in ("draft", "check", "pending", "approved", "rejected", "published")}
    return {"items": items, "shoots": shoots, "counts": n, "channels": CHANNELS, "kinds": KINDS, "norms": norms, "pillars": pillars, "recs": recs, "gaps": gap_days, "to_check": to_check}


class PostIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    channel: str = "instagram"
    kind: str = "reels"
    plan_date: date | None = None
    caption: str | None = Field(default=None, max_length=4000)
    file_ids: list[int] = Field(default_factory=list, max_length=20)     # финал: что выходит
    src_ids: list[int] = Field(default_factory=list, max_length=60)      # исходники из «Медиа» (HEAD 26.11): помечаются «в работе» / «вышло»
    draft_ids: list[int] = Field(default_factory=list, max_length=20)    # монтаж: черновые версии
    object_id: int | None = None
    rubric_id: int | None = None                                          # рубрика (HEAD 26.11) — для статистики «что залетело»
    pillar: str | None = None                                             # столп контента (Книга бренда); пусто — по рубрике
    code: str | None = Field(default=None, max_length=30)                 # кодовое слово для заявок («Напишите «ЛОФТ»», mktsrc)
    person_id: int | None = None                                          # кто в кадре (HEAD 03.12)
    out: bool = False                                                     # «+ Уже вышло» (HEAD 07.12): внести задним числом, сразу «Вышло»
    url: str | None = Field(default=None, max_length=500)                 # ссылка на вышедший пост (для «Уже вышло»)
    ad_brief: dict | None = None                                          # реклама (HEAD 07.12): аудитория, бюджет в день $, дней, цель


def _check(conn, b: PostIn, p: dict | None = None, own: int | None = None):
    if b.channel not in CHANNELS or b.kind not in KINDS:
        raise HTTPException(400, "bad channel/kind")
    if b.rubric_id and not conn.execute("SELECT 1 FROM mkt_rubrics WHERE id=%s", (b.rubric_id,)).fetchone():
        raise HTTPException(400, "нет такой рубрики")
    if b.person_id and not conn.execute("SELECT 1 FROM people WHERE id=%s", (b.person_id,)).fetchone():
        raise HTTPException(400, "нет такого человека")
    if b.pillar and not conn.execute("SELECT 1 FROM mkt_pillars WHERE title=%s", (b.pillar,)).fetchone():
        raise HTTPException(400, "нет такого столпа")
    if b.code and b.code.strip():
        from .mktsrc import norm
        c = norm(b.code)
        if not c:
            raise HTTPException(400, "кодовое слово — одно слово из 3–20 букв или цифр")
        if conn.execute("SELECT 1 FROM mkt_posts WHERE lower(code)=lower(%s) AND status<>'cancelled' AND id IS DISTINCT FROM %s",
                        (c, own)).fetchone():
            raise HTTPException(409, f"слово «{c}» уже у другой публикации — придумай другое")
        b.code = c
    else:
        b.code = None
    if b.kind == "ad" and b.ad_brief:
        a = b.ad_brief
        try:
            bud = float(a.get("budget_day")) if a.get("budget_day") not in (None, "") else None
            days = int(a.get("days")) if a.get("days") not in (None, "") else None
        except (TypeError, ValueError):
            raise HTTPException(400, "бюджет и дни — числами")
        if bud is not None and not 0 < bud <= 10000 or days is not None and not 0 < days <= 365:
            raise HTTPException(400, "бюджет в день — от 1 $, дней — от 1 до 365")
        b.ad_brief = {"audience": str(a.get("audience") or "")[:500], "budget_day": bud, "days": days, "goal": str(a.get("goal") or "")[:200]}
    elif b.kind != "ad":
        b.ad_brief = None
    if p and p["role_code"] != "head" and p.get("mkt_job") == "target" and b.kind != "ad":
        raise HTTPException(403, "таргетолог ставит только рекламу")
    for ids in (b.file_ids, b.src_ids, b.draft_ids):
        if ids:
            ok = conn.execute("SELECT count(*) AS n FROM files WHERE id = ANY(%s) AND kind IN ('media','pub','src') AND status='ready'", (ids,)).fetchone()["n"]
            if ok != len(set(ids)):
                raise HTTPException(400, "материал не найден в «Медиа»")


@router.post("/mkt/posts")
def post_add(b: PostIn, p: dict = Depends(active)):
    _job(p, POST_JOBS, "публикации")
    if b.out:
        return _post_out(b, p)
    with db.pool.connection() as conn, conn.transaction():
        _check(conn, b, p)
        r = conn.execute("""INSERT INTO mkt_posts (title, channel, kind, plan_date, caption, file_ids, src_ids, draft_ids, object_id, rubric_id, pillar, code, person_id, author_id, ad_brief)
                            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id""",
                         (b.title.strip(), b.channel, b.kind, b.plan_date, b.caption, b.file_ids, b.src_ids, b.draft_ids, b.object_id, b.rubric_id,
                          b.pillar or None, b.code, b.person_id, p["id"], Jsonb(b.ad_brief) if b.ad_brief else None)).fetchone()
        db.audit(conn, p["id"], "mkt_post_add", "mkt_posts", r["id"], {"title": b.title})
        return _out(conn, _get(conn, r["id"]))


def _post_out(b: PostIn, p: dict) -> dict:
    """«+ Уже вышло» (HEAD 07.12: «чёткая картина месяца с 1 декабря»): то, что уже выложили, вносится задним числом —
    сразу «Вышло», без утверждения, с пометкой. Файлы, загруженные тут, ложатся в «03 ВЫШЛО / ГГГГ / ММ» тем же правилом."""
    from .mktstats import ig_code
    if not b.plan_date or b.plan_date > date.today():
        raise HTTPException(400, "укажи, когда вышло (сегодня или раньше)")
    url = (b.url or "").strip() or None
    if url and not url.startswith(("http://", "https://")):
        raise HTTPException(400, "ссылка должна начинаться с https://")
    with db.pool.connection() as conn, conn.transaction():
        _check(conn, b, p)
        key = lambda u: ig_code(u) or (u or "").rstrip("/").lower()   # noqa: E731 — у сторис нет кода поста, сверяем ссылку целиком
        if url and any(key(r["url"]) == key(url) for r in conn.execute(
                "SELECT url FROM mkt_posts WHERE url IS NOT NULL AND status <> 'cancelled'")):
            raise HTTPException(409, "этот пост уже есть в плане")
        r = conn.execute("""INSERT INTO mkt_posts (title, channel, kind, plan_date, caption, file_ids, src_ids, draft_ids, object_id, rubric_id, pillar,
                                                   code, person_id, author_id, status, url, published_at, review_note)
                            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,'published',%s,%s,'внесено задним числом') RETURNING id""",
                         (b.title.strip(), b.channel, b.kind, b.plan_date, b.caption, b.file_ids, b.src_ids, b.draft_ids, b.object_id, b.rubric_id,
                          b.pillar or None, b.code, b.person_id, p["id"], url,
                          datetime.combine(b.plan_date, time(12), timezone(timedelta(hours=5))))).fetchone()
        db.audit(conn, p["id"], "mkt_post_out", "mkt_posts", r["id"], {"title": b.title, "date": str(b.plan_date)})
    if b.file_ids:
        file_finals(r["id"])
    with db.pool.connection() as conn:
        return _out(conn, _get(conn, r["id"]))


@router.post("/mkt/posts/{post_id}")
def post_edit(post_id: int, b: PostIn, p: dict = Depends(active)):
    """Править можно черновик и возвращённое; возвращённое после правки снова черновик."""
    _job(p, POST_JOBS, "публикации")
    with db.pool.connection() as conn, conn.transaction():
        r = _get(conn, post_id, lock=True)
        _own(p, r)
        if r["status"] not in EDITABLE:
            raise HTTPException(409, "править можно черновик или возвращённое")
        _check(conn, b, p, own=post_id)
        conn.execute("""UPDATE mkt_posts SET title=%s, channel=%s, kind=%s, plan_date=%s, caption=%s, file_ids=%s, src_ids=%s, draft_ids=%s,
                        object_id=%s, rubric_id=%s, pillar=%s, code=%s, person_id=%s, ad_brief=%s, ad_review=CASE WHEN file_ids=%s::bigint[] AND caption IS NOT DISTINCT FROM %s
                        AND ad_brief IS NOT DISTINCT FROM %s THEN ad_review END, status='draft', updated_at=now() WHERE id=%s""",
                     (b.title.strip(), b.channel, b.kind, b.plan_date, b.caption, b.file_ids, b.src_ids, b.draft_ids, b.object_id, b.rubric_id,
                      b.pillar or None, b.code, b.person_id, Jsonb(b.ad_brief) if b.ad_brief else None, b.file_ids, b.caption,
                      Jsonb(b.ad_brief) if b.ad_brief else None, post_id))
        return _out(conn, _get(conn, post_id))


def _move(post_id: int, p: dict, frm: tuple, to: str, sets: str = "", args: tuple = (), action: str = "", data: dict | None = None, own: bool = False):
    with db.pool.connection() as conn, conn.transaction():
        r = _get(conn, post_id, lock=True)
        if own:
            _own(p, r)
        if r["status"] == to and to != "pending":   # HEAD 08.12: уже утверждено (в боте или с другого экрана) — не ошибка
            return {**_out(conn, r), "already": True}
        if r["status"] not in frm:
            raise HTTPException(409, f"Публикация уже не ждёт этого шага: сейчас «{STATUS_RU.get(r['status'], r['status'])}». Список обновлён.")
        conn.execute(f"UPDATE mkt_posts SET status=%s, updated_at=now(){sets} WHERE id=%s", (to, *args, post_id))
        db.audit(conn, p["id"], action or f"mkt_post_{to}", "mkt_posts", post_id, data or {})
        out = _out(conn, _get(conn, post_id))
    try:   # уведомления в бот (HEAD 03.12): HEAD — карточка «Утверждаю», автору — решение, руководителю — проверка
        from . import mktnotify
        mktnotify.on_move(post_id, to, p, (data or {}).get("note"))
    except Exception as ex:  # noqa: BLE001
        print("mktnotify:", str(ex)[:120])
    return out


@router.post("/mkt/posts/{post_id}/submit")
def post_submit(post_id: int, p: dict = Depends(active)):
    """Исполнитель отправляет руководителю отдела; руководитель и HEAD (или когда руководителя нет) — сразу HEAD."""
    _job(p, POST_JOBS, "публикации")
    with db.pool.connection() as conn:
        r = _get(conn, post_id)
        _own(p, r)
        lead = conn.execute("SELECT 1 FROM people WHERE status='active' AND role_code='marketer' AND mkt_job='lead' LIMIT 1").fetchone()
    if not r["plan_date"]:
        raise HTTPException(400, "поставь дату выхода")
    if not r["file_ids"] and not (r["caption"] or "").strip():
        raise HTTPException(400, "добавь материал или текст — HEAD должен видеть, что выйдет")
    if r["kind"] == "ad":    # HEAD 07.12: креатив до запуска разбирает ИИ по Книге бренда — утверждающий видит оценку
        b = r.get("ad_brief") or {}
        if not (b.get("audience") and b.get("budget_day")):
            raise HTTPException(400, "заполни бриф рекламы: аудитория и бюджет в день")
        if not r.get("ad_review"):
            from . import adcreative
            try:
                adcreative.review_bg(post_id, p["id"])
            except Exception as ex:  # noqa: BLE001 — разбор не мешает отправке
                print("ad_review:", str(ex)[:120])
    if p["role_code"] == "head" or p.get("mkt_job") == "lead" or not lead:
        return _move(post_id, p, EDITABLE, "pending", ", submitted_at=now(), review_note=NULL, checked_by=NULL, checked_at=NULL", own=True)
    return _move(post_id, p, EDITABLE, "check", ", submitted_at=now(), review_note=NULL, checked_by=NULL, checked_at=NULL", own=True)


class ReviewIn(BaseModel):
    approve: bool
    note: str | None = Field(default=None, max_length=500)


@router.post("/mkt/posts/{post_id}/check")
def post_check(post_id: int, b: ReviewIn, p: dict = Depends(active)):
    """Первая проверка руководителем отдела: «Проверено» — уходит HEAD, «Вернуть» — автору с причиной."""
    _job(p, {"lead"}, "первая проверка")
    if not b.approve and not (b.note or "").strip():
        raise HTTPException(400, "reason required")
    if b.approve:
        return _move(post_id, p, ("check",), "pending", ", checked_by=%s, checked_at=now()", (p["id"],), "mkt_post_check", {"approve": True})
    return _move(post_id, p, ("check",), "rejected", ", reviewed_by=%s, reviewed_at=now(), review_note=%s", (p["id"], b.note),
                 "mkt_post_check", {"approve": False, "note": b.note})


@router.post("/mkt/posts/{post_id}/review")
def post_review(post_id: int, b: ReviewIn, p: dict = Depends(active)):
    if p["role_code"] != "head":
        raise HTTPException(403, "утверждает только HEAD")
    if not b.approve and not (b.note or "").strip():
        raise HTTPException(400, "reason required")
    out = _move(post_id, p, ("pending",), "approved" if b.approve else "rejected",
                ", reviewed_by=%s, reviewed_at=now(), review_note=%s", (p["id"], b.note), "mkt_post_review", {"approve": b.approve, "note": b.note})
    if out.get("already"):
        return out
    if b.approve and out.get("kind") == "ad":
        out["ad_saved"] = save_ad_creatives(post_id)
    if b.approve:
        out["out_saved"] = file_finals(post_id)
        if out.get("channel") == "instagram" and out.get("kind") == "reels":
            try:   # HEAD 04.12: утвердил рилс для Instagram — сразу и в TikTok (иначе подхватит таймер TikTok-агента)
                from . import mktclips
                mktclips.mirror()
            except Exception as ex:  # noqa: BLE001
                print("tiktok mirror:", str(ex)[:120])
    return out


def final_name(r: dict, f: dict, n: int, total: int) -> str:
    """Имя финала в «03 ВЫШЛО» (HEAD 26.11: всё по местам, без IMG_1234): «1137_2026-11-28_Рилс_Кафе до-после_02.mp4».
    Сделка — номер, без проекта «БН»; номер по порядку — только когда файлов несколько."""
    ext = ("." + f["name"].rsplit(".", 1)[1].lower()) if "." in f["name"] else ""
    when = r["plan_date"] or date.today()
    title = re.sub(r"\s+", " ", re.sub(r'[\\/:*?"<>|]+', " ", r["title"])).strip()[:60] or "Без названия"
    parts = [str(r["object_id"]) if r["object_id"] else "БН", when.isoformat(), KINDS.get(r["kind"], r["kind"]), title]
    return "_".join(parts) + (f"_{n:02d}" if total > 1 else "") + ext


def file_finals(post_id: int) -> str | None:
    """Утверждено HEAD: финалы, загруженные в приложении, переезжают из «02 КОНТЕНТ / 00 В работе» в «03 ВЫШЛО / ГГГГ / ММ»
    и получают имя по правилу. Материал, выбранный из «Медиа» (объекты, исходники), остаётся на своём месте.
    Диск не ответил — утверждение остаётся, в публикации видно, что файл не лёг (повтор — тем же вызовом)."""
    with db.pool.connection() as conn:
        r = conn.execute("SELECT * FROM mkt_posts WHERE id=%s", (post_id,)).fetchone()
        fs = conn.execute("SELECT * FROM files WHERE id = ANY(%s) AND kind='pub' AND status='ready' AND drive_id IS NOT NULL",
                          (r["file_ids"],)).fetchall()
    if not fs:
        return None
    order = {i: k for k, i in enumerate(r["file_ids"])}
    fs.sort(key=lambda f: order.get(f["id"], 0))
    when = r["plan_date"] or date.today()
    try:
        d = drive.Drive()
        folder = _ready_folder(d, when)
        for n, f in enumerate(fs, 1):
            name = final_name(r, f, n, len(fs))
            if folder not in (d.meta(f["drive_id"]).get("parents") or []) or f["name"] != name:
                d.move(f["drive_id"], folder, name)
            with db.pool.connection() as conn:
                conn.execute("UPDATE files SET name=%s, note='final' WHERE id=%s", (name, f["id"]))
        res = f"03 ВЫШЛО / {when.year} / {when.month:02d} {drive.MONTHS[when.month - 1]}"
    except Exception as ex:  # noqa: BLE001
        res = f"не перенесено на Диск: {type(ex).__name__}"
    with db.pool.connection() as conn:
        conn.execute("UPDATE mkt_posts SET out_saved=%s WHERE id=%s", (res, post_id))
    return res


def save_ad_creatives(post_id: int) -> str | None:
    """Реклама утверждена HEAD: копии креативов — в «Реклама / ГГГГ-ММ» рядом с вышедшими публикациями (HEAD 24.11).
    Диск не ответил — утверждение остаётся, в публикации видно, что копия не легла."""
    with db.pool.connection() as conn:
        r = conn.execute("SELECT * FROM mkt_posts WHERE id=%s", (post_id,)).fetchone()
        fs = conn.execute("SELECT id, name, drive_id FROM files WHERE id = ANY(%s) AND status='ready' AND drive_id IS NOT NULL", (r["file_ids"],)).fetchall()
    if not fs:
        return None
    when = r["plan_date"] or date.today()
    name = f"{when.year}-{when.month:02d}"
    try:
        d = drive.Drive()
        folder = d.child(d.child(drive.MKT_READY_ID, "Реклама"), name)
        have = {f["name"] for f in d.ls(folder)}
        for f in fs:
            if f["name"] not in have:
                d.copy(f["drive_id"], folder, f["name"])
        res = f"Реклама / {name}"
    except Exception as ex:  # noqa: BLE001
        res = f"не сохранено на Диск: {type(ex).__name__}"
    with db.pool.connection() as conn:
        conn.execute("UPDATE mkt_posts SET ad_saved=%s WHERE id=%s", (res, post_id))
    return res


class PublishedIn(BaseModel):
    url: str | None = Field(default=None, max_length=500)


@router.post("/mkt/posts/{post_id}/published")
def post_published(post_id: int, b: PublishedIn, p: dict = Depends(active)):
    _job(p, POST_JOBS, "публикации")
    url = (b.url or "").strip() or None
    if url and not url.startswith(("http://", "https://")):
        raise HTTPException(400, "ссылка должна начинаться с https://")
    return _move(post_id, p, ("approved",), "published", ", url=%s, published_at=now()", (url,))


@router.post("/mkt/posts/{post_id}/cancel")
def post_cancel(post_id: int, p: dict = Depends(active)):
    _job(p, POST_JOBS, "публикации")
    return _move(post_id, p, ("draft", "check", "pending", "approved", "rejected"), "cancelled", own=True)


class DayIn(BaseModel):
    plan_date: date


@router.post("/mkt/review_day")
def review_day(b: DayIn, p: dict = Depends(active)):
    """HEAD: «Утвердить все на день» — всё, что ждёт решения с этой датой выхода."""
    if p["role_code"] != "head":
        raise HTTPException(403, "утверждает только HEAD")
    with db.pool.connection() as conn, conn.transaction():
        rows = conn.execute("""UPDATE mkt_posts SET status='approved', reviewed_by=%s, reviewed_at=now(), review_note=NULL, updated_at=now()
                               WHERE status='pending' AND plan_date=%s RETURNING id, kind""", (p["id"], b.plan_date)).fetchall()
        for r in rows:
            db.audit(conn, p["id"], "mkt_post_review", "mkt_posts", r["id"], {"approve": True, "day": str(b.plan_date)})
    for r in rows:
        if r["kind"] == "ad":
            save_ad_creatives(r["id"])
        file_finals(r["id"])
    return {"approved": len(rows)}


# ---------- «Загрузить готовое»: рилс / сторис / баннер от агентства — прямо в публикацию (HEAD 14.11) ----------

def _ready_folder(d, when) -> str:
    """«06 МАРКЕТИНГ / 03 ВЫШЛО / ГГГГ / ММ МЕСЯЦ» — по дате выхода; сюда финал попадает только после «Утверждаю» HEAD."""
    return d.child(d.child(drive.MKT_READY_ID, str(when.year)), f"{when.month:02d} {drive.MONTHS[when.month - 1]}")


def _work_folder(d, when) -> str:
    """«06 МАРКЕТИНГ / 02 КОНТЕНТ / 00 В работе / ГГГГ-ММ» — монтаж и финал до утверждения (HEAD 26.11)."""
    return d.child(d.child(drive.MKT_CONTENT_ID, "00 В работе"), f"{when.year}-{when.month:02d}")


class UpIn(BaseModel):
    client_uid: UUID
    name: str = Field(min_length=1, max_length=200)
    mime: str = Field(max_length=100)
    size: int = Field(gt=0, le=MAX_BIG)


@router.post("/mkt/uploads")
def upload_start(b: UpIn, request: Request, p: dict = Depends(active)):
    """Телефон грузит файл прямо в Google; сервер выдаёт ссылку. Только видео и картинки."""
    _job(p, POST_JOBS, "публикации")
    if not b.mime.startswith(("video/", "image/")):
        raise HTTPException(400, "нужно видео или картинка")
    origin = request.headers.get("origin") or settings.public_origin
    with db.pool.connection() as conn, conn.transaction():
        f = conn.execute("""INSERT INTO files (client_uid, object_id, kind, name, mime, size, status, uploaded_by, media_type)
                            VALUES (%s, 0, 'pub', %s, %s, %s, 'uploading', %s, %s) ON CONFLICT (client_uid) DO NOTHING RETURNING *""",
                         (b.client_uid, b.name, b.mime, b.size, p["id"], "reels" if b.mime.startswith("video/") else "photo")).fetchone()
        if not f:
            f = conn.execute("SELECT * FROM files WHERE client_uid=%s AND uploaded_by=%s AND kind='pub'", (b.client_uid, p["id"])).fetchone()
            if not f:
                raise HTTPException(409, "повтори загрузку")
            if f["status"] == "ready":
                return {"file_id": f["id"], "done": True, "file": links({**f, "by": p["full_name"]})}
        try:
            d = drive.Drive()
            url = d.resumable(_work_folder(d, f["created_at"]), b.name, b.mime, b.size, origin)
        except Exception as ex:
            raise drive.fail(ex)
        return {"file_id": f["id"], "upload_url": url}


class UpDone(BaseModel):
    drive_id: str = Field(min_length=10, max_length=100)


@router.post("/mkt/uploads/{file_id}/done")
def upload_done(file_id: int, b: UpDone, p: dict = Depends(active)):
    """Загрузка закончена: сервер сверяет папку и размер, только потом файл можно ставить в публикацию."""
    _mkt(p)
    with db.pool.connection() as conn, conn.transaction():
        f = conn.execute("SELECT * FROM files WHERE id=%s AND uploaded_by=%s AND kind='pub'", (file_id, p["id"])).fetchone()
        if not f:
            raise HTTPException(404)
        if f["status"] != "ready":
            try:
                d = drive.Drive()
                m = d.meta(b.drive_id)
                folders = {_work_folder(d, f["created_at"]), _ready_folder(d, f["created_at"])}   # до 26.11 грузили сразу в «Вышло»
            except Exception as ex:
                raise drive.fail(ex)
            if not folders & set(m.get("parents", [])) or int(m.get("size", -1)) != f["size"]:
                raise HTTPException(400, "file mismatch")
            f = conn.execute("UPDATE files SET drive_id=%s, status='ready', mime=%s WHERE id=%s RETURNING *",
                             (b.drive_id, m.get("mimeType") or f["mime"], file_id)).fetchone()
            db.audit(conn, p["id"], "file_add", "files", file_id, {"kind": "pub"})
        return links({**f, "by": p["full_name"]})


# ---------- итог публикации, выгрузка плана (HEAD 14.11: «что выполнено, что даёт результат, а что нет») ----------

class ResultIn(BaseModel):
    result: str = Field(pattern="^(good|weak)$")
    views: int | None = Field(default=None, ge=0)
    leads: int | None = Field(default=None, ge=0)
    note: str | None = Field(default=None, max_length=500)


@router.post("/mkt/posts/{post_id}/result")
def post_result(post_id: int, b: ResultIn, p: dict = Depends(active)):
    _job(p, ALL_POSTS | {"target"}, "итог публикации")
    with db.pool.connection() as conn, conn.transaction():
        r = _get(conn, post_id, lock=True)
        if r["status"] != "published":
            raise HTTPException(409, "итог — после выхода")
        conn.execute("UPDATE mkt_posts SET result=%s, views=%s, leads=%s, result_note=%s, updated_at=now() WHERE id=%s",
                     (b.result, b.views, b.leads, b.note, post_id))
        db.audit(conn, p["id"], "mkt_post_result", "mkt_posts", post_id, b.model_dump())
        return _out(conn, _get(conn, post_id))


STATUS_RU = {"draft": "черновик", "check": "на проверке", "pending": "у HEAD", "approved": "утверждено", "rejected": "вернул", "published": "вышло"}


@router.get("/mkt/posts.csv")
def posts_csv(ym: str, p: dict = Depends(active)):
    """Выгрузка контент-плана месяца (откроется в Excel / Google Таблицах)."""
    import csv
    import io
    from fastapi.responses import Response
    d = posts(ym=ym, p=p)
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=";")
    w.writerow(["Дата", "Где", "Формат", "Что", "Проект", "Статус", "Ссылка", "Итог", "Просмотры", "Заявки", "Текст", "Автор"])
    for x in d["items"]:
        w.writerow([x["plan_date"] or "", CHANNELS[x["channel"]], KINDS[x["kind"]], x["title"], x["object_title"] or "",
                    STATUS_RU.get(x["status"], x["status"]), x["url"] or "",
                    {"good": "дала результат", "weak": "без результата"}.get(x["result"] or "", ""), x["views"] or "", x["leads"] or "",
                    x["caption"] or "", x["author"]])
    return Response("﻿" + buf.getvalue(), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f"attachment; filename=content-plan-{ym}.csv"})


# ---------- идеи и сценарии ----------

IDEA_ST = {"new": "черновик", "pending": "у HEAD", "approved": "утверждено", "rejected": "вернул", "work": "в съёмке", "done": "снято", "dropped": "отложено"}


class IdeaIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    text: str | None = Field(default=None, max_length=8000)
    kind: str = "reels"
    object_id: int | None = None
    rubric_id: int | None = None
    series_id: int | None = None      # постоянная рубрика «Идей» (HEAD 03.12)
    person_id: int | None = None      # кого снимаем
    status: str | None = Field(default=None, pattern="^(new|work|done|dropped)$")   # None — не менять
    doc_url: str | None = Field(default=None, max_length=500, pattern=r"^(https://\S+)?$")   # ТЗ агентства (Google Doc), HEAD 22.12


@router.get("/mkt/ideas")
def ideas(p: dict = Depends(active)):
    _mkt(p)
    with db.pool.connection() as conn:
        rows = conn.execute("""SELECT i.*, pe.full_name AS author, o.title AS object_title, r.title AS rubric,
                                      se.title AS series, who.full_name AS person,
                                      (SELECT json_build_object('id', x.id, 'date', x.shoot_date, 'time', x.at_time, 'status', x.status)
                                       FROM mkt_shoots x WHERE x.id=i.shoot_id) AS for_shoot,
                                      sh.id AS shoot_id, sh.shoot_date, sh.status AS shoot_status, sh.drive_folder,
                                      (SELECT string_agg(c.full_name, ', ') FROM people c WHERE c.id = ANY(sh.on_cam)) AS on_cam,
                                      (SELECT count(*) FROM files f WHERE f.kind='src' AND f.status='ready' AND sh.folder_name IS NOT NULL
                                              AND f.src_folder=sh.folder_name) AS shot_files
                               FROM mkt_ideas i
                               LEFT JOIN LATERAL (SELECT * FROM mkt_shoots s WHERE s.idea_id=i.id AND s.status<>'cancelled'
                                                  ORDER BY s.shoot_date DESC, s.id DESC LIMIT 1) sh ON true
                               JOIN people pe ON pe.id=i.author_id LEFT JOIN objects o ON o.id=i.object_id LEFT JOIN mkt_rubrics r ON r.id=i.rubric_id
                               LEFT JOIN mkt_series se ON se.id=i.series_id LEFT JOIN people who ON who.id=i.person_id
                               ORDER BY i.status IN ('done','dropped'), i.status<>'pending', i.updated_at DESC LIMIT 300""").fetchall()
        rub = conn.execute("SELECT id, title FROM mkt_rubrics WHERE NOT project ORDER BY sort").fetchall()
    return {"items": rows, "statuses": IDEA_ST, "kinds": KINDS, "rubrics": rub, "head": p["role_code"] == "head",
            "can_shoot": p["role_code"] == "head" or p.get("mkt_job") in SHOOT_JOBS}


@router.post("/mkt/ideas")
@router.post("/mkt/ideas/{idea_id}")
def idea_save(b: IdeaIn, idea_id: int | None = None, p: dict = Depends(active)):
    _job(p, IDEA_JOBS, "идеи")
    if b.kind not in KINDS:
        raise HTTPException(400, "bad kind")
    with db.pool.connection() as conn, conn.transaction():
        if idea_id:
            cur = conn.execute("SELECT * FROM mkt_ideas WHERE id=%s FOR UPDATE", (idea_id,)).fetchone()
            if not cur:
                raise HTTPException(404)
            st = b.status or cur["status"]
            # сценарий поменяли после отправки или утверждения — снова черновик: HEAD утверждает то, что реально снимут
            if cur["status"] in ("pending", "approved") and p["role_code"] != "head" and (
                    (b.text or "") != (cur["text"] or "") or (b.doc_url or "") != (cur.get("doc_url") or "")):
                st = "new"
            elif cur["status"] in ("pending", "approved") and b.status in (None, "new", "work", "done"):
                st = cur["status"]      # утверждение не снимается сменой статуса; «в съёмке» ставит кнопка «В съёмку»
            r = conn.execute("""UPDATE mkt_ideas SET title=%s, text=%s, kind=%s, object_id=%s, rubric_id=%s, series_id=%s, person_id=%s,
                                       status=%s, doc_url=%s, updated_at=now() WHERE id=%s RETURNING id""",
                             (b.title.strip(), b.text, b.kind, b.object_id, b.rubric_id, b.series_id, b.person_id, st, b.doc_url or None, idea_id)).fetchone()
        else:
            r = conn.execute("""INSERT INTO mkt_ideas (title, text, kind, object_id, rubric_id, series_id, person_id, status, author_id, doc_url)
                                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id""",
                             (b.title.strip(), b.text, b.kind, b.object_id, b.rubric_id, b.series_id, b.person_id, b.status or "new", p["id"],
                              b.doc_url or None)).fetchone()
        db.audit(conn, p["id"], "mkt_idea_save", "mkt_ideas", r["id"], {"title": b.title, "status": b.status})
    return {"id": r["id"]}


# ---------- графики съёмок ----------

class ShootIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    shoot_date: date
    at_time: str | None = Field(default=None, max_length=40)
    object_id: int | None = None
    place: str | None = Field(default=None, max_length=200)
    crew: list[int] = Field(default_factory=list, max_length=20)
    idea_id: int | None = None
    note: str | None = Field(default=None, max_length=2000)
    status: str = Field(default="planned", pattern="^(planned|done|cancelled)$")
    on_cam: list[int] = Field(default_factory=list, max_length=10)      # кого снимаем (HEAD 03.12)
    place_kind: str | None = Field(default=None, pattern="^(object|studio|workshop|street|photostudio|other)$")


@router.get("/mkt/shoots")
def shoots(ym: str | None = None, p: dict = Depends(active)):
    _mkt(p)
    y, mo = map(int, (ym or date.today().strftime("%Y-%m")).split("-"))
    t0, t1 = date(y, mo, 1), date(y + mo // 12, mo % 12 + 1, 1)
    with db.pool.connection() as conn:
        rows = conn.execute("""SELECT s.*, o.title AS object_title, o.city AS object_city, o.address AS object_address,
                                      i.title AS idea_title, i.text AS idea_text,
                                      (SELECT array_agg(full_name ORDER BY full_name) FROM people WHERE id = ANY(s.crew)) AS crew_names,
                                      (SELECT coalesce(json_agg(json_build_object('id', id, 'name', full_name, 'answer', s.cam_answers->>(id::text))
                                                                ORDER BY full_name), '[]') FROM people WHERE id = ANY(s.on_cam)) AS cam
                               FROM mkt_shoots s LEFT JOIN objects o ON o.id=s.object_id LEFT JOIN mkt_ideas i ON i.id=s.idea_id
                               WHERE s.status<>'cancelled' AND s.shoot_date >= %s AND s.shoot_date < %s
                               ORDER BY s.shoot_date, s.at_time NULLS LAST, s.id""", (t0, t1)).fetchall()
        team = conn.execute("""SELECT id, full_name, role_code FROM people WHERE status='active'
                               AND (role_code IN ('marketer','head','lead_designer') OR reels) ORDER BY role_code<>'marketer', full_name""").fetchall()
        faces = conn.execute("""SELECT id, full_name, on_camera FROM people WHERE status='active'
                                ORDER BY on_camera IS NULL, full_name""").fetchall()
    return {"items": rows, "team": team, "faces": faces, "places": PLACES}


PLACES = {"object": "Объект", "studio": "Студия", "workshop": "Мастерская", "street": "Улица", "photostudio": "Фотостудия", "other": "Другое"}
# HEAD 07.12: «все проекты по месяцам, и завершённые, и в процессе, с подсказками, что именно там снять».
HINTS = {"before": ("Скоро старт", "«До»: общий план пустой стены, детали, пространство с людьми. Сними эскиз на фоне стены, потом склеим «эскиз → стена»."),
         "start": ("Только начали", "Первые линии и разметка по эскизу, команда у стены, художник коротко рассказывает, что будет."),
         "process": ("Идёт работа", "Процесс: руки и кисть крупно, краска, таймлапс с одной точки, художник за работой, пара слов на камеру."),
         "pause": ("Пауза в сменах", "Сними, что уже готово, детали крупно. Спроси ГИП, когда следующая смена, и приезжай на процесс."),
         "final": ("Только сдали", "«После»: общий план и детали, сравнение с эскизом и с «до», отзыв клиента, люди в пространстве."),
         "after": ("Сдан", "Вернуться: как живёт стена, гости и сотрудники в пространстве, отзыв клиента спустя время, рилс «до / после».")}
STAGE_GROUP = {"before": "before", "start": "work", "process": "work", "pause": "work", "final": "done", "after": "done"}


def shoot_stage(done_on, shifts: int, first, last, today: date) -> str:
    """Этап проекта для подсказки «что снять»: сдан → «после», нет смен → «до», иначе процесс по дате смен."""
    if done_on:
        return "final" if (today - done_on).days <= 14 else "after"
    if not shifts:
        return "before"
    if (today - first).days <= 3:
        return "start"
    return "process" if (today - last).days <= 7 else "pause"


def object_hint(conn, oid: int) -> dict | None:
    """Строка «что снять» в карточке проекта у маркетинга — та же логика, что на доске «Съёмки»."""
    r = conn.execute("""SELECT o.done_on, (SELECT count(*) FROM shifts s WHERE s.object_id=o.id AND s.kind='work' AND s.status<>'cancelled') AS n,
                               (SELECT min(started_at) FROM shifts s WHERE s.object_id=o.id AND s.kind='work' AND s.status<>'cancelled') AS first_at,
                               (SELECT max(started_at) FROM shifts s WHERE s.object_id=o.id AND s.kind='work' AND s.status<>'cancelled') AS last_at
                        FROM objects o WHERE o.id=%s""", (oid,)).fetchone()
    if not r:
        return None
    k = shoot_stage(r["done_on"], r["n"], r["first_at"] and r["first_at"].date(), r["last_at"] and r["last_at"].date(), date.today())
    return {"why": k, "label": HINTS[k][0], "what": HINTS[k][1]}


@router.get("/mkt/hints")
def shoot_hints(ym: str | None = None, city: str = "", stage: str = "", p: dict = Depends(active)):
    """Доска «Съёмки»: все проекты месяца (HEAD 07.12) — в работе и сданные, с подсказкой, что снять на этом этапе.

    Проект в месяце: была рабочая смена в этом месяце, или сдан в этом месяце, или (текущий месяц) сейчас на «Выполнении».
    Клиент запретил публикацию — карточка есть, но с пометкой и без кнопки. Уже стоящая съёмка показывается датой."""
    _mkt(p)
    from .mktlib import cover_sql
    from .sync_objects import WORK
    today = date.today()
    cur = today.strftime("%Y-%m")
    ym = ym if ym and re.fullmatch(r"\d{4}-\d{2}", ym) else cur
    t0 = date(int(ym[:4]), int(ym[5:]), 1)
    t1 = date(t0.year + (t0.month == 12), t0.month % 12 + 1, 1)
    with db.pool.connection() as conn:
        rows = conn.execute(
            f"""SELECT o.id, o.title, o.city, o.address, o.publish_ok, o.done_on, concat_ws(', ', g.full_name, g2.full_name) AS gip,
                      sh.first_at, sh.last_at, coalesce(sh.n, 0) AS shifts,
                      (SELECT count(*) FROM files f WHERE f.object_id=o.id AND f.kind='media' AND f.status='ready' AND f.mkt_hidden_at IS NULL) AS media,
                      (SELECT json_build_object('date', m.shoot_date, 'status', m.status) FROM mkt_shoots m WHERE m.object_id=o.id AND m.status<>'cancelled'
                       ORDER BY m.shoot_date DESC LIMIT 1) AS shoot,
                      {cover_sql()} AS cover_id
               FROM objects o LEFT JOIN people g ON g.id=o.gip_person_id LEFT JOIN people g2 ON g2.id=o.gip2_person_id
               LEFT JOIN LATERAL (SELECT min(started_at) AS first_at, max(started_at) AS last_at, count(*) AS n
                                  FROM shifts s WHERE s.object_id=o.id AND s.kind='work' AND s.status<>'cancelled') sh ON true
               WHERE o.id<>0 AND o.status IN ('active','done')
                 AND (EXISTS (SELECT 1 FROM shifts s WHERE s.object_id=o.id AND s.kind='work' AND s.status<>'cancelled'
                              AND s.started_at >= %(t0)s AND s.started_at < %(t1)s)
                      OR (o.done_on >= %(t0)s AND o.done_on < %(t1)s)
                      OR (%(cur)s AND o.status='active' AND o.bitrix_stage=%(work)s AND o.closed_at IS NULL AND o.done_on IS NULL))
               ORDER BY o.id DESC""", {"t0": t0, "t1": t1, "cur": ym == cur, "work": WORK}).fetchall()
        ideas = conn.execute("""SELECT i.id, i.title, i.kind FROM mkt_ideas i WHERE i.status='new'
                                AND NOT EXISTS (SELECT 1 FROM mkt_shoots m WHERE m.idea_id=i.id AND m.status<>'cancelled')
                                ORDER BY i.updated_at DESC LIMIT 5""").fetchall()
    out, cities, counts = [], set(), {"before": 0, "work": 0, "done": 0}
    for r in rows:
        k = shoot_stage(r["done_on"], r["shifts"], r["first_at"] and r["first_at"].date(), r["last_at"] and r["last_at"].date(), today)
        if r["city"]:
            cities.add(r["city"])
        if city and r["city"] != city:
            continue
        counts[STAGE_GROUP[k]] += 1
        if stage and STAGE_GROUP[k] != stage:
            continue
        out.append({"object_id": r["id"], "title": r["title"], "city": r["city"], "address": r["address"], "gip": r["gip"],
                    "why": k, "group": STAGE_GROUP[k], "label": HINTS[k][0], "what": HINTS[k][1], "media": r["media"],
                    "no_publish": r["publish_ok"] is False, "done_on": str(r["done_on"]) if r["done_on"] else None,
                    "shoot": r["shoot"], "cover": sign(r["cover_id"], "thumb") if r["cover_id"] else None})
    order = {"start": 0, "process": 1, "final": 2, "before": 3, "pause": 4, "after": 5}
    out.sort(key=lambda x: (x["no_publish"], order[x["why"]], x["media"]))
    return {"ym": ym, "items": out, "ideas": ideas, "cities": sorted(cities), "counts": counts}


@router.post("/mkt/shoots")
@router.post("/mkt/shoots/{shoot_id}")
def shoot_save(b: ShootIn, shoot_id: int | None = None, p: dict = Depends(active)):
    _job(p, SHOOT_JOBS, "съёмки")
    vals = (b.title.strip(), b.shoot_date, b.at_time, b.object_id, b.place, b.crew, b.idea_id, b.note, b.on_cam,
            b.place_kind or ("object" if b.object_id else None), b.status)
    with db.pool.connection() as conn, conn.transaction():
        if shoot_id:
            cur = conn.execute("SELECT status FROM mkt_shoots WHERE id=%s", (shoot_id,)).fetchone()
            if cur and cur["status"] == "proposed" and b.status != "cancelled":   # ждёт ГИП — подтверждают в карточке проекта (HEAD 14.11)
                vals = (*vals[:-1], "proposed")
            r = conn.execute("""UPDATE mkt_shoots SET title=%s, shoot_date=%s, at_time=%s, object_id=%s, place=%s, crew=%s, idea_id=%s,
                                note=%s, on_cam=%s, place_kind=%s, status=%s, updated_at=now() WHERE id=%s RETURNING id""", (*vals, shoot_id)).fetchone()
            if not r:
                raise HTTPException(404)
        else:
            r = conn.execute("""INSERT INTO mkt_shoots (title, shoot_date, at_time, object_id, place, crew, idea_id, note, on_cam, place_kind,
                                                        status, author_id)
                                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id""", (*vals, p["id"])).fetchone()
        if b.idea_id and b.status != "cancelled":   # идею взяли в съёмку — «в работе», сняли — «снято»
            conn.execute("UPDATE mkt_ideas SET status=%s, updated_at=now() WHERE id=%s AND status IN ('new','work')",
                         ("done" if b.status == "done" else "work", b.idea_id))
        db.audit(conn, p["id"], "mkt_shoot_save", "mkt_shoots", r["id"], {"title": b.title, "status": b.status})
    return {"id": r["id"]}


# ---------- сценарий человеку в бот (HEAD 03.12: «чтобы информация со сценарием приходила к человеку, которого снимаем») ----------
ANS = {"y": ("yes", "✅ Буду"), "l": ("later", "🔁 Другое время"), "n": ("no", "❌ Не хочу в кадр")}


def _dmy(d) -> str:
    return f"{d.day} {['янв', 'фев', 'мар', 'апр', 'мая', 'июн', 'июл', 'авг', 'сен', 'окт', 'ноя', 'дек'][d.month - 1]}"


def shoot_message(s: dict) -> str:
    import html
    e = lambda x: html.escape(str(x or ""))  # noqa: E731
    where = (f"№{s['object_id']} {e(s['object_title'])}" + (f", {e(s['object_address'])}" if s.get("object_address") else "")
             if s.get("object_id") else e(s.get("place") or PLACES.get(s.get("place_kind") or "", "")))
    t = [f"🎬 <b>Тебя снимаем {_dmy(s['shoot_date'])}{' в ' + e(s['at_time']) if s.get('at_time') else ''}</b>", where, "",
         f"<b>{e(s['title'])}</b>"]
    if s.get("idea_text"):
        t += ["", e(s["idea_text"])[:2500]]
    if s.get("note"):
        t += ["", e(s["note"])[:500]]
    t += ["", "👕 Форма ARTGAME. Ответь кнопкой ниже, чтобы мы знали."]
    return "\n".join(t)


@router.post("/mkt/shoots/{shoot_id}/send")
def shoot_send(shoot_id: int, p: dict = Depends(active)):
    """Сценарий и детали — каждому, кого снимаем, в бот с кнопками «Буду / Другое время / Не хочу в кадр»."""
    _job(p, SHOOT_JOBS, "съёмки")
    from . import notify
    with db.pool.connection() as conn:
        s = conn.execute("""SELECT s.*, o.title AS object_title, o.address AS object_address, i.text AS idea_text
                            FROM mkt_shoots s LEFT JOIN objects o ON o.id=s.object_id LEFT JOIN mkt_ideas i ON i.id=s.idea_id
                            WHERE s.id=%s""", (shoot_id,)).fetchone()
        if not s:
            raise HTTPException(404)
        if not s["on_cam"]:
            raise HTTPException(400, "Отметь, кого снимаем")
        if s["object_id"] and p["role_code"] != "head":   # HEAD 24.12: на объекте человека назначает Куратор ГИП
            raise HTTPException(400, "На объекте, кого снимаем, решает Куратор ГИП. Предложи съёмку в «Съёмки» → проект и напиши пожелание.")
        who = conn.execute("SELECT id, full_name, tg_id FROM people WHERE id = ANY(%s)", (s["on_cam"],)).fetchall()
    text, sent, miss = shoot_message(s), [], []
    for w in who:
        rows = [[{"text": t, "callback_data": f"sh_{k}_{shoot_id}"} for k, (_, t) in ANS.items()]]
        try:
            if not w["tg_id"]:
                raise RuntimeError("нет Telegram")
            notify.SEND(w["tg_id"], text, rows)
            sent.append(w["full_name"])
        except Exception:  # noqa: BLE001 — один не дошёл, остальным отправляем
            miss.append(w["full_name"])
    with db.pool.connection() as conn:
        if sent:
            conn.execute("UPDATE mkt_shoots SET sent_at=now() WHERE id=%s", (shoot_id,))
        db.audit(conn, p["id"], "mkt_shoot_send", "mkt_shoots", shoot_id, {"sent": sent, "miss": miss})
    return {"sent": sent, "miss": miss}


def on_button(chat_id: int, data: str):
    """Ответ из бота на съёмку. Автору съёмки — короткое сообщение с ответом."""
    if (data or "").startswith("sb_"):   # назначенный куратором ГИП: «Буду / Не смогу» (HEAD 24.12)
        from .shootroom import on_button as sb
        return sb(chat_id, data)
    m = re.fullmatch(r"sh_([yln])_(\d+)", data or "")
    if not m:
        return None
    from . import notify
    ans, label = ANS[m[1]]
    with db.pool.connection() as conn, conn.transaction():
        me = conn.execute("SELECT id, full_name FROM people WHERE tg_id=%s", (chat_id,)).fetchone()
        s = conn.execute("SELECT s.*, a.tg_id AS author_tg FROM mkt_shoots s JOIN people a ON a.id=s.author_id WHERE s.id=%s FOR UPDATE",
                         (int(m[2]),)).fetchone()
        if not me or not s or me["id"] not in s["on_cam"]:
            return ("Эта съёмка не ваша", None)
        if s["status"] == "cancelled":
            return ("Съёмку отменили", None)
        conn.execute("UPDATE mkt_shoots SET cam_answers = cam_answers || jsonb_build_object(%s::text, %s::text) WHERE id=%s",
                     (str(me["id"]), ans, s["id"]))
        db.audit(conn, me["id"], "mkt_shoot_answer", "mkt_shoots", s["id"], {"answer": ans})
    if s["author_tg"] and s["author_tg"] != chat_id:
        try:
            notify.SEND(s["author_tg"], f"{me['full_name']} — {label}: «{s['title']}», {_dmy(s['shoot_date'])}")
        except Exception:  # noqa: BLE001
            pass
    return ({"yes": "Отлично, ждём!", "later": "Передали: подберём другое время", "no": "Понятно, найдём другого"}[ans], None)
