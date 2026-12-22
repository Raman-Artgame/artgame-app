"""Маркетинг: рубрики и поиск в «Медиа», исходники в рубрику, сценарий → утверждение HEAD → «Съёмка» с папкой (HEAD 24.11).

Рубрики — те же папки Диска «06 МАРКЕТИНГ / 02 КОНТЕНТ»; у материала с объектов — метки («До/после», «Отзывы», «Готовые работы»).
Исходники агентство грузит из приложения: «02 КОНТЕНТ / <рубрика> / Исходники / ГГГГ-ММ-ДД Название» — доступ к Диску им не нужен.
Сценарий живёт только в приложении; при «В съёмку» в папку съёмки кладётся его копия файлом.
"""
import json
import re
from datetime import date, datetime, timedelta, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from . import bx, db, drive
from .config import settings
from .files import MAX_BIG, links
from .marketing import IDEA_JOBS, SHOOT_JOBS, _job, _mkt
from .work import active

router = APIRouter(prefix="/api")
CONTENT_ID = "1EZ0NkwjOkQbb7fDzshqnZPNxHVubDF75"       # Диск: 06 МАРКЕТИНГ / 02 КОНТЕНТ
TYPES = ("photo", "video", "reels")
PAGE = 300                                               # «Медиа»: файлов за раз


def _n(s: str) -> str:
    return re.sub(r"[^a-zа-я0-9]+", " ", (s or "").lower().replace("ё", "е")).strip()


def _safe(s: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r'[\\/:*?"<>|]+', " ", s)).strip()[:80] or "Без названия"


def same_rubric(title: str, folder: str) -> bool:
    """Папка Диска — это рубрика? Номер впереди и «и» не в счёт: «09 Акции, события и коллаборации» = «Акции, события, коллаборации»."""
    want = set(_n(title).split()) - {"и"}
    return bool(want) and want <= set(_n(folder).split())


def rubric_folder(d, title: str) -> str:
    """Папка рубрики в «02 КОНТЕНТ»: у папок на Диске бывают номера впереди («01 Процесс росписи») — ищем по названию."""
    for f in d.ls(CONTENT_ID):
        if f.get("mimeType") == drive.FOLDER and same_rubric(title, f["name"]):
            return f["id"]
    return d.child(CONTENT_ID, title)


def src_folder(d, rubric: str, name: str) -> str:
    return d.child(d.child(rubric_folder(d, rubric), "Исходники"), name)


# Только кадры самого объекта (HEAD 03.12: «в проектах только фотографии проекта, желательно красивые»): автометка
# project=false (скрин, чек, такси, документ) и «экран или документ» не показываем; PNG без метки — почти всегда скриншот.
PROJECT_ONLY = ("coalesce(f.ai_tags->>'project', 'true') <> 'false' AND coalesce(f.ai_tags->>'shot', '') <> 'экран или документ' "
                "AND NOT (f.mime = 'image/png' AND (f.ai_tags IS NULL OR f.ai_tags ? 'none'))")


def cover_sql(obj: str = "o.id") -> str:
    """Подзапрос: лучшее фото объекта на обложку — красивое (nice), годное, готовая стена, с объекта; не скрин и не чек."""
    return f"""(SELECT f.id FROM files f WHERE f.object_id={obj} AND f.status='ready'
                AND (f.mime LIKE 'image/%%' OR (f.mime LIKE 'video/%%' AND f.kind='media'))   -- нет фото — кадр видео
                AND f.kind IN ('media','photo') AND f.review IS DISTINCT FROM 'rejected' AND {PROJECT_ONLY}
                ORDER BY f.mime LIKE 'image/%%' DESC, coalesce((f.ai_tags->>'nice')::int, CASE WHEN f.ai_tags->>'ok'='true' THEN 3 WHEN f.ai_tags->>'ok'='false' THEN 1 ELSE 2 END) DESC,
                         (f.ai_tags->>'stage') IN ('после','готово') DESC, f.kind='media' DESC, f.created_at DESC LIMIT 1)"""


def rubrics(conn) -> list[dict]:
    return conn.execute("SELECT id, title, project, pillar FROM mkt_rubrics ORDER BY sort, id").fetchall()


@router.get("/mkt/rubrics")
def rubrics_get(p: dict = Depends(active)):
    _mkt(p)
    with db.pool.connection() as conn:
        return rubrics(conn)


# ---------- «Медиа»: поиск, фильтры, метки ----------
CAT, SUB = "UF_CRM_ARTGAME_PROJECT_CATEGORY", "UF_CRM_ARTGAME_PROJECT_SUBCATEGORY"


def categories() -> list[dict]:
    """Утверждённые категории проекта (поле сделки, по ним делаются каталоги; HEAD 25.11) с подкатегориями.
    Подкатегория «4.2. Школы и вузы» относится к 4-й категории по порядку списка Битрикса."""
    try:
        cats = list(bx.enum_map(CAT).items())
        subs = list(bx.enum_map(SUB).items())
    except Exception:
        return []
    out = [{"id": k, "name": v, "subs": []} for k, v in cats]
    for k, v in subs:
        m = re.match(r"\s*(\d+)\.", v)
        if m and 0 < int(m.group(1)) <= len(out):
            out[int(m.group(1)) - 1]["subs"].append({"id": k, "name": v})
    return out


def deals_in(field: str, value: str) -> list[int]:
    """ID сделок с этой категорией/подкатегорией (папка сделки = objects.id). Кэш как у остальных чтений Битрикса."""
    rows = bx.read_all("crm.deal.list", {"filter": {field: value}, "select": ["ID"], "order": {"ID": "ASC"}})
    return [int(r["ID"]) for r in rows if str(r.get("ID", "")).isdigit()]


# Статус материала (HEAD 26.11): «вышло» — в вышедшей публикации; «в работе» — в публикации, которая ещё идёт; иначе свободно.
_USED = "f.id = ANY(m.src_ids) OR f.id = ANY(m.file_ids) OR f.id = ANY(m.draft_ids)"
STATE = f"""CASE WHEN EXISTS (SELECT 1 FROM mkt_posts m WHERE m.status='published' AND ({_USED})) THEN 'out'
                 WHEN EXISTS (SELECT 1 FROM mkt_posts m WHERE m.status NOT IN ('published','cancelled') AND ({_USED})) THEN 'work'
                 ELSE 'free' END"""
# откуда материал (HEAD 03.12, «Медиа» галереей): проекты · рубрики 02 · вышло 03 · бренд 01
SRC = {"proj": "f.kind='media'", "rub": "f.kind='src' AND coalesce(f.src_folder,'') NOT LIKE '01 БРЕНД%%'",
       "out": "f.kind='pub'", "brand": "f.kind='src' AND f.src_folder LIKE '01 БРЕНД%%'", "shift": "f.kind='photo'"}
# HEAD 07.12 «отдельная история с отчётами — там больше всего живого материала для сторис»: фото и видео смен — только в «Живое со смен»,
# в остальные разделы, обложки и Threads не попадают. Отменённые смены (не тот объект) не показываем.
LIVE = """f.kind='photo' AND f.object_id<>0 AND NOT EXISTS (SELECT 1 FROM shifts s LEFT JOIN shift_photos sp ON sp.shift_id=s.id
          WHERE s.status='cancelled' AND (s.photo_before=f.id OR s.photo_after=f.id OR sp.file_id=f.id))
          AND NOT EXISTS (SELECT 1 FROM shift_videos sv JOIN shifts s ON s.id=sv.shift_id WHERE sv.file_id=f.id AND s.status='cancelled')"""
ALL_KINDS = "f.kind IN ('src','pub','media','photo')"
MTYPE = "coalesce(f.media_type, CASE WHEN f.mime LIKE 'video/%%' THEN 'video' ELSE 'photo' END)"
VID = "CASE WHEN f.kind='pub' OR f.media_type='reels' THEN 'ready' ELSE 'raw' END"   # сырое / готовое


@router.get("/mkt/library")
def library(type: str | None = None, best: bool = False, q: str | None = None, year: int | None = None, city: str | None = None,
            tag: int | None = None, object_id: int | None = None, cat: str | None = None, sub: str | None = None,
            state: str | None = None, vid: str | None = None, src: str | None = None, stage: str | None = None, offset: int = 0,
            p: dict = Depends(active)):
    """Весь материал: с объектов (кроме возвращённого HEAD), исходники рубрик и готовое из публикаций.
    Поиск — по названию файла, проекту, городу, папке. state: free | work | out; vid: raw | ready."""
    if p["role_code"] not in ("marketer", "head", "lead_designer"):
        raise HTTPException(403, "медиатека — у Главного дизайнера, маркетинга и HEAD")
    hidden = src == "hidden" and p["role_code"] == "head"
    cond, args = ["f.status='ready'", LIVE if src == "shift" else ALL_KINDS if hidden else
                  "(f.kind IN ('src','pub') OR (f.kind='media' AND f.review IS DISTINCT FROM 'rejected'))",
                  "f.mkt_hidden_at IS NOT NULL" if hidden else "f.mkt_hidden_at IS NULL"], []
    if src in SRC:
        cond.append(SRC[src])
    if state in ("free", "work", "out"):
        cond.append(f"({STATE})=%s"); args.append(state)
    if vid in ("raw", "ready"):
        cond.append(f"({VID})=%s"); args.append(vid)
    if best:
        cond.append("f.review='approved'")
    if type in TYPES:
        cond.append(f"{MTYPE}=%s"); args.append(type)
    if year:
        cond.append("extract(year FROM f.created_at AT TIME ZONE 'Asia/Almaty')=%s"); args.append(year)
    if city:
        cond.append("o.city=%s"); args.append(city)
    if object_id:
        cond.append("f.object_id=%s"); args.append(object_id)
    if sub or cat:   # категория проекта из сделки — только материал с объектов, исходники рубрик сюда не попадают
        ids = deals_in(SUB, sub) if sub else deals_in(CAT, cat)
        cond.append("f.kind IN ('media','photo') AND f.object_id = ANY(%s)"); args.append(ids)
    if tag:
        cond.append("EXISTS (SELECT 1 FROM file_tags t WHERE t.file_id=f.id AND t.rubric_id=%s)"); args.append(tag)
    if stage in ("до", "процесс", "после", "готово", "брак"):     # автометки Haiku (HEAD 03.12)
        if stage == "брак":        # брак и всё, что не про объект (скрины, чеки) — только здесь
            cond.append(f"((f.ai_tags->>'ok')='false' OR NOT ({PROJECT_ONLY}))")
        else:
            cond.append("f.ai_tags->>'stage'=%s"); args.append(stage)
    if stage != "брак":
        cond.append(PROJECT_ONLY)
    for w in _n(q or "").split()[:5]:
        cond.append("lower(f.name || ' ' || coalesce(o.title,'') || ' ' || coalesce(o.city,'') || ' ' || coalesce(f.src_folder,'') || ' ' || coalesce(f.ai_tags->>'desc','') || ' ' || f.object_id::text) LIKE %s")
        args.append(f"%{w}%")
    with db.pool.connection() as conn:
        rows = conn.execute(f"""SELECT f.*, pe.full_name AS by, o.title AS object_title, o.city AS object_city, {STATE} AS state, {VID} AS vid,
                                       (SELECT coalesce(array_agg(t.rubric_id), '{{}}') FROM file_tags t WHERE t.file_id=f.id) AS tags
                                FROM files f JOIN people pe ON pe.id=f.uploaded_by JOIN objects o ON o.id=f.object_id
                                WHERE {' AND '.join(cond)} ORDER BY f.created_at DESC, f.id DESC LIMIT %s OFFSET %s""", [*args, PAGE + 1, max(0, offset)]).fetchall()
        more = len(rows) > PAGE   # HEAD 01.12: после подтяжки Диска файлов больше тысячи — «Показать ещё»
        rows = rows[:PAGE]
        fac = conn.execute("""SELECT array_agg(DISTINCT extract(year FROM f.created_at AT TIME ZONE 'Asia/Almaty')::int) AS years,
                                     array_agg(DISTINCT o.city) FILTER (WHERE o.city IS NOT NULL AND o.city <> '' AND f.kind='media') AS cities
                              FROM files f JOIN objects o ON o.id=f.object_id WHERE f.status='ready' AND f.kind IN ('media','src','pub')""").fetchone()
        rub = rubrics(conn)
        base = "f.status='ready' AND f.mkt_hidden_at IS NULL AND (f.kind IN ('src','pub') OR (f.kind='media' AND f.review IS DISTINCT FROM 'rejected'))"
        cnt = dict(conn.execute(f"SELECT {', '.join(f'count(*) FILTER (WHERE {c}) AS {k}' for k, c in SRC.items() if k != 'shift')}, count(*) AS total "
                                f"FROM files f WHERE {base}").fetchone())
        cnt["shift"] = conn.execute(f"SELECT count(*) AS n FROM files f WHERE f.status='ready' AND f.mkt_hidden_at IS NULL AND {LIVE}").fetchone()["n"]
        if p["role_code"] == "head":
            cnt["hidden"] = conn.execute(f"SELECT count(*) AS n FROM files f WHERE f.status='ready' AND f.mkt_hidden_at IS NOT NULL AND {ALL_KINDS}").fetchone()["n"]
        last = conn.execute("SELECT value FROM mkt_settings WHERE key='media_sync'").fetchone()
    return {"items": [{**links(f), "object_title": f["object_title"] if f["kind"] in ("media", "photo") else None, "object_city": f["object_city"],
                       "tags": f["tags"], "src_folder": f["src_folder"], "state": f["state"], "vid": f["vid"],
                       "ai": f["ai_tags"] if f.get("ai_tags") and not f["ai_tags"].get("none") else None,
                       "drive_url": f"https://drive.google.com/file/d/{f['drive_id']}/view" if f.get("drive_id") else None} for f in rows],
            "counts": cnt, "last_sync": json.loads(last["value"]) if last else None,
            "years": sorted(fac["years"] or [], reverse=True), "cities": sorted(fac["cities"] or []), "rubrics": rub,
            "cats": categories(), "can_tag": p["role_code"] in ("marketer", "head"), "can_hide": p["role_code"] == "head", "more": more}


class HideIn(BaseModel):
    ids: list[int] = Field(min_length=1, max_length=500)
    hide: bool = True


@router.post("/mkt/files/hide")
def files_hide(b: HideIn, p: dict = Depends(active)):
    """HEAD 07.12: скрыть хлам из «Медиа» (и вернуть). Файл на Диске и в проекте остаётся, подтяжка его не возвращает."""
    if p["role_code"] != "head":
        raise HTTPException(403, "скрывает HEAD")
    with db.pool.connection() as conn, conn.transaction():
        n = conn.execute(f"""UPDATE files f SET mkt_hidden_at = CASE WHEN %s THEN now() END, mkt_hidden_by = CASE WHEN %s THEN %s::bigint END
                             WHERE f.id = ANY(%s) AND {ALL_KINDS}""", (b.hide, b.hide, p["id"], b.ids)).rowcount
        db.audit(conn, p["id"], "mkt_files_hide" if b.hide else "mkt_files_unhide", "files", None, {"ids": b.ids[:50], "n": n})
    return {"n": n}


class TagsIn(BaseModel):
    rubric_ids: list[int] = Field(max_length=12)


@router.post("/mkt/files/{file_id}/tags")
def tags_set(file_id: int, b: TagsIn, p: dict = Depends(active)):
    _mkt(p)
    with db.pool.connection() as conn, conn.transaction():
        if not conn.execute("SELECT 1 FROM files WHERE id=%s AND kind IN ('media','src','pub')", (file_id,)).fetchone():
            raise HTTPException(404)
        ok = [r["id"] for r in conn.execute("SELECT id FROM mkt_rubrics WHERE id = ANY(%s)", (b.rubric_ids,)).fetchall()]
        conn.execute("DELETE FROM file_tags WHERE file_id=%s AND NOT (rubric_id = ANY(%s))", (file_id, ok))
        for r in ok:
            conn.execute("INSERT INTO file_tags (file_id, rubric_id, set_by) VALUES (%s,%s,%s) ON CONFLICT DO NOTHING", (file_id, r, p["id"]))
        db.audit(conn, p["id"], "file_tags", "files", file_id, {"rubrics": ok})
    return {"tags": ok}


# ---------- исходники прямо в рубрику ----------
class SrcIn(BaseModel):
    client_uid: UUID
    name: str = Field(min_length=1, max_length=200)
    mime: str = Field(max_length=100)
    size: int = Field(gt=0, le=MAX_BIG)
    rubric_id: int | None = None
    title: str | None = Field(default=None, max_length=80)     # что снимали: имя папки после даты
    shoot_id: int | None = None                                # или в папку съёмки


def _src_target(conn, d, b: SrcIn, when: date) -> tuple[str, str, int]:
    """Куда ляжет исходник: (id папки, её имя, рубрика)."""
    if b.shoot_id:
        s = conn.execute("SELECT * FROM mkt_shoots WHERE id=%s", (b.shoot_id,)).fetchone()
        if not s or not s["rubric_id"]:
            raise HTTPException(400, "у съёмки нет рубрики")
        rub = conn.execute("SELECT title FROM mkt_rubrics WHERE id=%s", (s["rubric_id"],)).fetchone()["title"]
        name = s["folder_name"] or f"{s['shoot_date']} {_safe(s['title'])}"
        fid = s["drive_folder"] or src_folder(d, rub, name)
        if not s["drive_folder"]:
            conn.execute("UPDATE mkt_shoots SET drive_folder=%s, folder_name=%s WHERE id=%s", (fid, name, s["id"]))
        return fid, name, s["rubric_id"]
    r = conn.execute("SELECT * FROM mkt_rubrics WHERE id=%s AND NOT project", (b.rubric_id,)).fetchone()
    if not r:
        raise HTTPException(400, "выбери рубрику")
    if not (b.title or "").strip():
        raise HTTPException(400, "напиши, что снимали")
    name = f"{when} {_safe(b.title)}"
    return src_folder(d, r["title"], name), name, r["id"]


def shot_done(conn, folder: str | None, by: int):
    """HEAD 07.12 «без механических действий»: первый исходник в папке съёмки — съёмка «снято», сценарий — в журнал «Отснято»."""
    if not folder:
        return
    s = conn.execute("""UPDATE mkt_shoots SET status='done', updated_at=now() WHERE drive_folder=%s AND status IN ('proposed','planned')
                        RETURNING id, idea_id""", (folder,)).fetchone()
    if s and s["idea_id"]:
        conn.execute("UPDATE mkt_ideas SET status='done', updated_at=now() WHERE id=%s AND status IN ('approved','work')", (s["idea_id"],))
        db.audit(conn, by, "mkt_idea_shot", "mkt_ideas", s["idea_id"], {"shoot": s["id"]})


@router.post("/mkt/src/uploads")
def src_start(b: SrcIn, request: Request, p: dict = Depends(active)):
    """Телефон грузит исходник прямо в Google, в папку рубрики. Только видео, фото и звук."""
    _mkt(p)
    if not b.mime.startswith(("video/", "image/", "audio/")):
        raise HTTPException(400, "нужно видео, фото или звук")
    origin = request.headers.get("origin") or settings.public_origin
    with db.pool.connection() as conn, conn.transaction():
        f = conn.execute("SELECT * FROM files WHERE client_uid=%s AND uploaded_by=%s AND kind='src'", (b.client_uid, p["id"])).fetchone()
        if f and f["status"] == "ready":
            return {"file_id": f["id"], "done": True}
        when = (datetime.now(timezone.utc) + timedelta(hours=5)).date()
        try:
            d = drive.Drive()
            folder, name, rub = _src_target(conn, d, b, when)
            url = d.resumable(folder, b.name, b.mime, b.size, origin)
        except HTTPException:
            raise
        except Exception as ex:
            raise drive.fail(ex)
        if not f:
            f = conn.execute("""INSERT INTO files (client_uid, object_id, kind, name, mime, size, status, uploaded_by, media_type, src_folder, note)
                                VALUES (%s, 0, 'src', %s, %s, %s, 'uploading', %s, %s, %s, %s) RETURNING *""",
                             (b.client_uid, b.name, b.mime, b.size, p["id"], "photo" if b.mime.startswith("image/") else "video", name, folder)).fetchone()
            conn.execute("INSERT INTO file_tags (file_id, rubric_id, set_by) VALUES (%s,%s,%s) ON CONFLICT DO NOTHING", (f["id"], rub, p["id"]))
        return {"file_id": f["id"], "upload_url": url, "folder": name}


class SrcDone(BaseModel):
    drive_id: str = Field(min_length=10, max_length=100)


@router.post("/mkt/src/uploads/{file_id}/done")
def src_done(file_id: int, b: SrcDone, p: dict = Depends(active)):
    _mkt(p)
    with db.pool.connection() as conn, conn.transaction():
        f = conn.execute("SELECT * FROM files WHERE id=%s AND uploaded_by=%s AND kind='src'", (file_id, p["id"])).fetchone()
        if not f:
            raise HTTPException(404)
        if f["status"] != "ready":
            try:
                m = drive.Drive().meta(b.drive_id)
            except Exception as ex:
                raise drive.fail(ex)
            if f["note"] not in m.get("parents", []) or int(m.get("size", -1)) != f["size"]:     # note — id папки, куда выдавали ссылку
                raise HTTPException(400, "file mismatch")
            folder = f["note"]
            f = conn.execute("UPDATE files SET drive_id=%s, status='ready', mime=%s, note=NULL WHERE id=%s RETURNING *",
                             (b.drive_id, m.get("mimeType") or f["mime"], file_id)).fetchone()
            shot_done(conn, folder, p["id"])
            db.audit(conn, p["id"], "file_add", "files", file_id, {"kind": "src", "folder": f["src_folder"]})
        return links({**f, "by": p["full_name"]})


# ---------- сценарий: на утверждение → HEAD → в съёмку ----------
def _idea(conn, idea_id: int) -> dict:
    r = conn.execute("SELECT * FROM mkt_ideas WHERE id=%s FOR UPDATE", (idea_id,)).fetchone()
    if not r:
        raise HTTPException(404)
    return r


@router.post("/mkt/ideas/{idea_id}/submit")
def idea_submit(idea_id: int, p: dict = Depends(active)):
    _job(p, IDEA_JOBS, "идеи")
    with db.pool.connection() as conn, conn.transaction():
        r = _idea(conn, idea_id)
        if r["status"] not in ("new", "rejected", "dropped"):
            raise HTTPException(409, "идея уже отправлена")
        if not (r["text"] or "").strip() and not r.get("doc_url"):
            raise HTTPException(400, "напиши сценарий или приложи ссылку на ТЗ")
        if not r["rubric_id"] and r["series_id"]:      # HEAD 07.12: из постоянной рубрики — папка Диска по умолчанию, без лишнего выбора
            rid = conn.execute("SELECT rubric_id FROM mkt_series WHERE id=%s", (r["series_id"],)).fetchone()
            if rid and rid["rubric_id"]:
                conn.execute("UPDATE mkt_ideas SET rubric_id=%s WHERE id=%s", (rid["rubric_id"], idea_id))
                r = {**r, "rubric_id": rid["rubric_id"]}
        if not r["rubric_id"] and not r.get("shoot_id"):     # сценарий к съёмке на объекте — рубрика не нужна (HEAD 22.12)
            raise HTTPException(400, "выбери рубрику")
        head = p["role_code"] == "head"       # своё HEAD утверждает сразу
        conn.execute("UPDATE mkt_ideas SET status=%s, reviewed_by=%s, reviewed_at=%s, review_note=NULL, updated_at=now() WHERE id=%s",
                     ("approved" if head else "pending", p["id"] if head else None, datetime.now(timezone.utc) if head else None, idea_id))
        db.audit(conn, p["id"], "mkt_idea_submit", "mkt_ideas", idea_id, {"title": r["title"]})
    if not head:   # HEAD 22.12: сценарий агентства ждёт HEAD — сообщение в бот, решение в «На утверждение»
        from . import mktnotify
        mktnotify.on_idea(idea_id, "pending", p)
    return {"status": "approved" if head else "pending"}


class ReviewIn(BaseModel):
    approve: bool
    note: str | None = Field(default=None, max_length=500)


@router.post("/mkt/ideas/{idea_id}/review")
def idea_review(idea_id: int, b: ReviewIn, p: dict = Depends(active)):
    if p["role_code"] != "head":
        raise HTTPException(403, "утверждает только HEAD")
    if not b.approve and not (b.note or "").strip():
        raise HTTPException(400, "напиши, что поправить")
    with db.pool.connection() as conn, conn.transaction():
        r = _idea(conn, idea_id)
        if r["status"] != "pending":
            raise HTTPException(409, "уже решено")
        st = "approved" if b.approve else "rejected"
        conn.execute("UPDATE mkt_ideas SET status=%s, reviewed_by=%s, reviewed_at=now(), review_note=%s, updated_at=now() WHERE id=%s",
                     (st, p["id"], b.note, idea_id))
        db.audit(conn, p["id"], "mkt_idea_review", "mkt_ideas", idea_id, {"approve": b.approve, "note": b.note})
    from . import mktnotify
    mktnotify.on_idea(idea_id, st, p, b.note)
    return {"status": st}


class ToShootIn(BaseModel):
    shoot_date: date
    at_time: str | None = Field(default=None, max_length=40)
    place: str | None = Field(default=None, max_length=200)


@router.post("/mkt/ideas/{idea_id}/shoot")
def idea_to_shoot(idea_id: int, b: ToShootIn, p: dict = Depends(active)):
    """Утверждённый сценарий → съёмка с датой и папка исходников со сценарием внутри. Диск не ответил — съёмка всё равно стоит,
    папка создастся при первой загрузке исходника."""
    _job(p, SHOOT_JOBS, "съёмки")
    with db.pool.connection() as conn, conn.transaction():
        r = _idea(conn, idea_id)
        if r["status"] != "approved":
            raise HTTPException(409, "в съёмку идёт только утверждённый HEAD сценарий")
        rub = conn.execute("SELECT title FROM mkt_rubrics WHERE id=%s", (r["rubric_id"],)).fetchone()
        name = f"{b.shoot_date} {_safe(r['title'])}"
        # HEAD 22.12: съёмку на объекте подтверждает Куратор ГИП (как «Предложить съёмку» в карточке проекта); HEAD ставит сразу
        st = "proposed" if r["object_id"] and p["role_code"] != "head" else "planned"
        s = conn.execute("""INSERT INTO mkt_shoots (title, shoot_date, at_time, object_id, place, idea_id, note, status, author_id, rubric_id, folder_name)
                            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id""",
                         (r["title"], b.shoot_date, b.at_time, r["object_id"], b.place, idea_id, None, st, p["id"], r["rubric_id"], name)).fetchone()
        if st == "proposed":
            from .projcard import ask_gip
            o = conn.execute("SELECT id, title, gip_person_id, gip2_person_id FROM objects WHERE id=%s", (r["object_id"],)).fetchone()
            if o:
                ask_gip(conn, o, p, r["title"], b.shoot_date, b.at_time)
        conn.execute("UPDATE mkt_ideas SET status='work', updated_at=now() WHERE id=%s", (idea_id,))
        db.audit(conn, p["id"], "mkt_idea_shoot", "mkt_shoots", s["id"], {"idea": idea_id, "date": str(b.shoot_date)})
    warn = ""
    try:
        d = drive.Drive()
        folder = src_folder(d, rub["title"], name)
        if not any(f["name"] == "Сценарий.txt" for f in d.ls(folder)):
            d.upload(folder, "Сценарий.txt", (r["title"] + "\n\n" + (r["text"] or "")).encode(), "text/plain")
        with db.pool.connection() as conn:
            conn.execute("UPDATE mkt_shoots SET drive_folder=%s WHERE id=%s", (folder, s["id"]))
    except Exception:  # noqa: BLE001
        warn = "Съёмка поставлена. Папку на Диске создать не удалось — она появится при первой загрузке исходника."
    return {"shoot_id": s["id"], "folder": f"{rub['title']} / Исходники / {name}", "warn": warn, "status": st}


# ---------- «Уже выходило»: готовый ролик с Диска → вышедшая публикация (HEAD 01.12: «папкой Вышло заняться полноценно») ----------
# В «03 ВЫШЛО / Готовые ролики (проверить, выходили ли)» и «13 ПРО ВИДЕО» ~110 роликов до приложения: что выходило — неизвестно.
# SMM открывает ролик в «Медиа», жмёт «Уже выходило» и выбирает пост из Instagram (ночной сбор Meta, mkt_ig_media) или вставляет ссылку.
# Приложение заводит вышедшую публикацию (статус «Вышло», ссылка, дата, рубрика ролика) — она попадает в «Итоги»,
# а файл тем же правилом, что после «Утверждаю», переезжает в «03 ВЫШЛО / ГГГГ / ММ МЕСЯЦ» с именем «БН_дата_Рилс_название».
IG_KIND = {"REELS": "reels", "FEED": "post", "STORY": "stories"}


@router.get("/mkt/ig/unlinked")
def ig_unlinked(p: dict = Depends(active)):
    """Посты Instagram (последние 400 дней), к которым ещё не привязана публикация приложения — новые сверху."""
    from .marketing import POST_JOBS
    from .mktstats import ig_code
    _job(p, POST_JOBS, "публикации")
    with db.pool.connection() as conn:
        used = {ig_code(r["url"]) for r in conn.execute("SELECT url FROM mkt_posts WHERE url IS NOT NULL AND status <> 'cancelled'")}
        rows = conn.execute("""SELECT id, kind, media_type, permalink, caption, posted_at, views, likes FROM mkt_ig_media
                               WHERE kind <> 'STORY' AND posted_at > now() - interval '400 days' ORDER BY posted_at DESC LIMIT 300""").fetchall()
    return [{**r, "caption": (r["caption"] or "")[:140]} for r in rows if ig_code(r["permalink"]) not in used][:120]


class WasOut(BaseModel):
    ig_id: str | None = Field(default=None, max_length=60)
    url: str | None = Field(default=None, max_length=500)
    when: date | None = None
    title: str | None = Field(default=None, max_length=120)


@router.post("/mkt/files/{file_id}/was_published")
def was_published(file_id: int, b: WasOut, p: dict = Depends(active)):
    from .marketing import POST_JOBS, file_finals
    from .mktstats import ig_code
    _job(p, POST_JOBS, "публикации")
    with db.pool.connection() as conn, conn.transaction():
        f = conn.execute("SELECT * FROM files WHERE id=%s AND kind='pub' AND status='ready'", (file_id,)).fetchone()
        if not f:
            raise HTTPException(404, "готовый ролик не найден")
        if conn.execute("SELECT 1 FROM mkt_posts WHERE %s = ANY(file_ids) AND status <> 'cancelled'", (file_id,)).fetchone():
            raise HTTPException(409, "этот ролик уже в публикации")
        ig = conn.execute("SELECT * FROM mkt_ig_media WHERE id=%s", (b.ig_id,)).fetchone() if b.ig_id else None
        url = ig["permalink"] if ig else (b.url or "").strip()
        if not ig_code(url):
            raise HTTPException(400, "выбери пост из списка или вставь ссылку на пост Instagram")
        if any(ig_code(r["url"]) == ig_code(url) for r in conn.execute("SELECT url FROM mkt_posts WHERE url IS NOT NULL AND status <> 'cancelled'")):
            raise HTTPException(409, "этот пост уже привязан к другой публикации")
        when = ig["posted_at"].astimezone(timezone(timedelta(hours=5))).date() if ig and ig["posted_at"] else b.when
        if not when:
            raise HTTPException(400, "укажи дату выхода")
        first = re.split(r"[\n.!?]", (ig["caption"] if ig else "") or "")[0].strip()
        title = (b.title or "").strip() or first[:60] or f["name"].rsplit(".", 1)[0][:60]
        kind = IG_KIND.get((ig or {}).get("kind") or "", "reels")
        if ig and ig.get("media_type") == "CAROUSEL_ALBUM":
            kind = "carousel"
        rub = conn.execute("SELECT t.rubric_id FROM file_tags t JOIN mkt_rubrics r ON r.id=t.rubric_id WHERE t.file_id=%s AND NOT r.project LIMIT 1",
                           (file_id,)).fetchone()
        post = conn.execute("""INSERT INTO mkt_posts (title, channel, kind, plan_date, file_ids, rubric_id, author_id, status, url, published_at,
                                                      reviewed_by, reviewed_at, review_note)
                               VALUES (%s, 'instagram', %s, %s, %s, %s, %s, 'published', %s, %s, %s, now(), 'вышло до приложения')
                               RETURNING id""",
                            (title, kind, when, [file_id], rub["rubric_id"] if rub else None, p["id"], url,
                             ig["posted_at"] if ig else datetime.combine(when, datetime.min.time(), timezone(timedelta(hours=5))),
                             p["id"] if p["role_code"] == "head" else None)).fetchone()
        db.audit(conn, p["id"], "mkt_was_published", "mkt_posts", post["id"], {"file": file_id, "url": url})
    saved = file_finals(post["id"])
    return {"post_id": post["id"], "saved": saved, "title": title, "when": str(when)}
