"""ТЗ дизайнеру (HEAD 26.11 «все окей, давай начинаем работу»): вопрос дизайнера к МОП и бриф клиента по ссылке.

- «Вопрос МОП»: дизайнер пишет вопрос в задаче — она уходит в «Сбор информации», у МОП строка в «Сегодня».
  МОП отвечает в карточке сделки — задача возвращается в работу. Бот молчит.
- «Бриф клиенту ссылкой»: ссылку делает МОП (своей сделки) или дизайнер. Клиент открывает её без входа, отвечает кнопками
  (RU/ҚАЗ) и может приложить фото стены. Ответы ложатся в ту же задачу, фото — в «ДИЗАЙН / Фото объекта» сделки.
  По ссылке видно только название задачи; данных сделки, цен и условий оплаты там нет.
"""
import secrets
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Request
from psycopg.types.json import Jsonb
from pydantic import BaseModel, Field

from . import bx, db, drive
from .config import settings
from .design import ALL, need
from .designtasks import ASK, SQL, _bitrix, _out, ensure_object, mine
from .work import active

router = APIRouter(prefix="/api")

# Вопросы брифа клиента: ключ → сколько вариантов можно выбрать. Тексты и варианты — на странице (RU/ҚАЗ).
# Бриф-игра (HEAD 01.12): cat/sub — отрасль, как «Категория проекта» в сделке; likes/nos — стили из колоды; skip — «чего не надо».
# Старые ключи (place, style, colors, size, must, avoid) оставлены — по ним уже есть ответы.
CLIENT_Q = {"place": 1, "where": 1, "who": 7, "mood": 10, "style": 3, "colors": 3,
            "cat": 1, "sub": 1, "same": 1, "surf": 1, "obst": 7, "likes": 14, "nos": 14, "pal": 1, "subj": 12, "tlang": 1,
            "skip": 14, "budget": 1, "when": 1}
CLIENT_TEXT = ("size", "idea", "must", "avoid", "name", "phone", "ttext")
MAX_WALLS = 12
MAX_CLIENT_PHOTOS = 10
MAX_PHOTO = 8_000_000


class Text(BaseModel):
    text: str = Field(min_length=2, max_length=1000)


def _task(conn, tid: int, lock: bool = True) -> dict:
    t = conn.execute("SELECT * FROM design_tasks WHERE id=%s AND status='active'" + (" FOR UPDATE" if lock else ""), (tid,)).fetchone()
    if not t:
        raise HTTPException(404, "Нет такой задачи")
    return t


def _row(conn, tid: int, bitrix: bool = False) -> dict:
    r = conn.execute(SQL + " WHERE t.id=%s", (tid,)).fetchone()
    return {**_out(r), **({"bitrix": _bitrix(r["deal_id"])} if bitrix else {})}


@router.post("/design/tasks/{tid}/ask")
def ask(tid: int, b: Text, p: dict = Depends(active)):
    """Дизайнер спрашивает МОП: вопрос остаётся в задаче, задача — в «Сбор информации»."""
    need(p)
    with db.pool.connection() as conn, conn.transaction():
        t = _task(conn, tid)
        if p["role_code"] not in ALL and not mine(conn, t, p["id"]):
            raise HTTPException(403, "Это задача другого дизайнера")
        if t["stage"] == "done":
            raise HTTPException(400, "Задача уже утверждена")
        conn.execute("INSERT INTO design_task_msgs (task_id, person_id, kind, text) VALUES (%s,%s,'ask',%s)", (tid, p["id"], b.text.strip()))
        conn.execute("""UPDATE design_tasks SET stage='info', designer_id=coalesce(designer_id, %s), updated_at=now() WHERE id=%s""",
                     (p["id"] if p["role_code"] not in ALL else None, tid))
        db.audit(conn, p["id"], "design_task_ask", "design_tasks", tid, {"deal": t["deal_id"]})
        return _row(conn, tid, True)


@router.post("/bx/deals/{deal_id}/design-tasks/{tid}/answer")
def answer(deal_id: int, tid: int, b: Text, p: dict = Depends(active)):
    """МОП (или HEAD) отвечает дизайнеру из карточки сделки: задача возвращается в работу."""
    if p["role_code"] not in ASK:
        raise HTTPException(403, "Отвечают МОП и HEAD из карточки сделки")
    bx._deal(p, deal_id)
    with db.pool.connection() as conn, conn.transaction():
        t = _task(conn, tid)
        if t["deal_id"] != deal_id:
            raise HTTPException(404, "Нет такой задачи")
        conn.execute("INSERT INTO design_task_msgs (task_id, person_id, kind, text) VALUES (%s,%s,'answer',%s)", (tid, p["id"], b.text.strip()))
        if t["stage"] == "info":
            conn.execute("UPDATE design_tasks SET stage=%s, updated_at=now() WHERE id=%s", ("work" if t["designer_id"] else "new", tid))
        db.audit(conn, p["id"], "design_task_answer", "design_tasks", tid, {"deal": deal_id})
        return _row(conn, tid)


@router.post("/design/tasks/{tid}/brief-link")
def brief_link(tid: int, request: Request, p: dict = Depends(active)):
    """Ссылка на бриф для клиента: одна на задачу, повторный вызов отдаёт ту же. МОП — своей сделки, дизайнеры и HEAD — любой."""
    with db.pool.connection() as conn, conn.transaction():
        t = _task(conn, tid)
        if p["role_code"] in ASK:
            bx._deal(p, t["deal_id"])
        else:
            need(p)
        token = t["brief_token"]
        if not token:
            token = secrets.token_urlsafe(18)
            conn.execute("UPDATE design_tasks SET brief_token=%s, updated_at=now() WHERE id=%s", (token, tid))
            db.audit(conn, p["id"], "design_brief_link", "design_tasks", tid, {"deal": t["deal_id"]})
    origin = (request.headers.get("origin") or settings.public_origin).rstrip("/")
    return {"url": f"{origin}/?brief={token}"}


@router.post("/bx/deals/{deal_id}/brief-link")
def deal_brief_link(deal_id: int, request: Request, p: dict = Depends(active)):
    """«Бриф клиенту» прямо из сделки, без задания на дизайн (HEAD 01.12 «давай»). Есть открытое задание — ссылка его.
    Нет — заводится черновик задания (status='brief'): его не видит ни доска, ни «Сегодня»; когда клиент ответит,
    оно становится обычным заданием «Свежие заказы» со сроком по ответу клиента."""
    if p["role_code"] not in ASK:
        raise HTTPException(403, "Бриф из сделки отправляют МОП и HEAD")
    d = bx._deal(p, deal_id)
    with db.pool.connection() as conn, conn.transaction():
        t = conn.execute("""SELECT * FROM design_tasks WHERE deal_id=%s AND status IN ('active','brief') AND stage<>'done'
                            ORDER BY (status='active') DESC, (brief_token IS NOT NULL) DESC, id LIMIT 1 FOR UPDATE""", (deal_id,)).fetchone()
        if not t:
            t = conn.execute("""INSERT INTO design_tasks (deal_id, deal_title, city, title, stage, status, created_by)
                                VALUES (%s,%s,%s,'Бриф клиента','new','brief',%s) RETURNING *""",
                             (deal_id, d.get("TITLE") or "", bx.city_name(d.get(bx.CITY)) or None, p["id"])).fetchone()
        token = t["brief_token"]
        if not token:
            token = secrets.token_urlsafe(18)
            conn.execute("UPDATE design_tasks SET brief_token=%s, updated_at=now() WHERE id=%s", (token, t["id"]))
            db.audit(conn, p["id"], "design_brief_link", "design_tasks", t["id"], {"deal": deal_id, "from": "deal"})
    origin = (request.headers.get("origin") or settings.public_origin).rstrip("/")
    return {"url": f"{origin}/?brief={token}", "task_id": t["id"], "draft": t["status"] == "brief"}


# ---------- страница клиента: без входа, по токену ----------

def _by_token(conn, token: str, lock: bool = False) -> dict:
    if not (16 <= len(token) <= 64):
        raise HTTPException(404, "Ссылка не найдена")
    t = conn.execute("SELECT * FROM design_tasks WHERE brief_token=%s AND status IN ('active','brief')" + (" FOR UPDATE" if lock else ""), (token,)).fetchone()
    if not t:
        raise HTTPException(404, "Ссылка не найдена")
    return t


@router.get("/brief/{token}")
def brief_get(token: str):
    with db.pool.connection() as conn:
        t = _by_token(conn, token)
    return {"title": t["title"], "answers": t["client_brief"] or {}, "done": bool(t["client_brief_at"])}


class BriefIn(BaseModel):
    answers: dict
    lang: str = "ru"
    by: str | None = None   # "team" — заполнили за клиента МОП/дизайнер/HEAD из задания (HEAD 04.12)


def clean_client(a: dict) -> dict:
    """Только известные вопросы; варианты и текст обрезаются — страница открыта без входа."""
    out: dict = {}
    for k, n in CLIENT_Q.items():
        v = a.get(k)
        v = [v] if isinstance(v, str) else v if isinstance(v, list) else []
        v = [str(x).strip()[:60] for x in v if isinstance(x, str) and x.strip()][:n]
        if v:
            out[k] = v
    for k in CLIENT_TEXT:
        v = a.get(k)
        if isinstance(v, str) and v.strip():
            out[k] = v.strip()[:600]
    walls = a.get("walls")
    if isinstance(walls, list):
        w = [{f: str(x.get(f) or "").strip()[:40] for f in ("zone", "size")} for x in walls[:50] if isinstance(x, dict)]
        w = [x for x in w if x["zone"] or x["size"]][:MAX_WALLS]
        if w:
            out["walls"] = w
    return out


@router.post("/brief/{token}")
def brief_post(token: str, b: BriefIn):
    ans = clean_client(b.answers)
    if not ans:
        raise HTTPException(400, "Ответьте хотя бы на один вопрос")
    ans["lang"] = "kk" if b.lang == "kk" else "ru"
    if b.by == "team":
        ans["by"] = "team"
    with db.pool.connection() as conn, conn.transaction():
        t = _by_token(conn, token, lock=True)
        if t["stage"] == "done":
            raise HTTPException(409, "Эскиз уже утверждён — напишите менеджеру")
        conn.execute("UPDATE design_tasks SET client_brief=%s, client_brief_at=now(), updated_at=now() WHERE id=%s", (Jsonb(ans), t["id"]))
        if t["status"] == "brief":
            # черновик из сделки → обычное задание; срок — по ответу клиента «когда нужен эскиз», МОП может поправить
            urgent = "Срочно" in "".join(ans.get("when") or [])
            title = (ans.get("sub") or ans.get("cat") or ["Бриф клиента"])[0][:120]
            conn.execute("""UPDATE design_tasks SET status='active', stage=%s, title=%s,
                                   deadline=(now() AT TIME ZONE 'Asia/Almaty')::date + %s, note=coalesce(note, %s) WHERE id=%s""",
                         ("urgent" if urgent else "new", title, 3 if urgent else 7,
                          "Задание из брифа клиента. Срок поставлен по ответу клиента — МОП может поправить.", t["id"]))
        db.audit(conn, None, "design_brief_client", "design_tasks", t["id"], {"deal": t["deal_id"], "keys": sorted(ans)})
    return {"ok": True}


class PhotoIn(BaseModel):
    data: str = Field(max_length=MAX_PHOTO)


@router.post("/brief/{token}/photo")
def brief_photo(token: str, b: PhotoIn):
    """Фото стены от клиента: сжато на телефоне, ложится в «ДИЗАЙН / Фото объекта» сделки. Не больше десяти на задачу."""
    if not b.data.startswith(("data:image/jpeg;base64,", "data:image/png;base64,")):
        raise HTTPException(400, "Нужно фото (JPEG или PNG)")
    with db.pool.connection() as conn, conn.transaction():
        t = _by_token(conn, token, lock=True)
        n = conn.execute("SELECT count(*) AS n FROM files WHERE object_id=%s AND kind='brief' AND note='от клиента'", (t["deal_id"],)).fetchone()["n"]
        if n >= MAX_CLIENT_PHOTOS:
            raise HTTPException(400, f"Достаточно {MAX_CLIENT_PHOTOS} фото — остальные отправьте менеджеру")
        ensure_object(conn, t["deal_id"])
        obj = conn.execute("SELECT * FROM objects WHERE id=%s", (t["deal_id"],)).fetchone()
        data, mime = drive.decode_data_url(b.data)
        name = f"{t['deal_id']} Фото от клиента {n + 1}"
        try:
            drive_id = drive.save_photo(conn, obj, name, b.data, kind="brief")
        except Exception as ex:
            raise drive.fail(ex)
        conn.execute("""INSERT INTO files (client_uid, object_id, kind, name, mime, size, drive_id, note, uploaded_by)
                        VALUES (%s,%s,'brief',%s,%s,%s,%s,'от клиента',%s)""",
                     (uuid4(), t["deal_id"], name, mime, len(data), drive_id, t["created_by"]))
        db.audit(conn, None, "design_brief_photo", "design_tasks", t["id"], {"deal": t["deal_id"]})
    return {"ok": True, "n": n + 1}


# ---------- материалы дизайна: метка и «Убрать» (HEAD 04.12) ----------
# «Он не понял, что с одной картинки нужно просто взять логотип и работать на второй стенке» — у фото метка:
# Стена (на ней рисует ИИ), Логотип (переносит как есть), Пример (образец). «Нельзя удалить эти фотографии» — «Убрать»:
# файл уходит в архив (status='archived'), на Диске остаётся, из задания и из ИИ пропадает. Ничего не удаляем.
ROLES = {"wall", "logo", "ref"}


def _material(conn, fid: int, p: dict) -> dict:
    f = conn.execute("SELECT * FROM files WHERE id=%s AND kind='brief' AND status='ready' FOR UPDATE", (fid,)).fetchone()
    if not f:
        raise HTTPException(404, "Нет такого материала")
    if p["role_code"] in ASK:
        bx._deal(p, f["object_id"])   # МОП — только своей сделки
    elif f["uploaded_by"] != p["id"]:
        need(p)                        # дизайнеры — любой
    return f


class RoleIn(BaseModel):
    role: str | None = None


@router.post("/design/files/{fid}/role")
def material_role(fid: int, b: RoleIn, p: dict = Depends(active)):
    if b.role is not None and b.role not in ROLES:
        raise HTTPException(400, "Метка: стена, логотип или пример")
    with db.pool.connection() as conn, conn.transaction():
        f = _material(conn, fid, p)
        if b.role == "wall":   # стена одна — прежняя «Стена» сделки снимается
            conn.execute("UPDATE files SET brief_role=NULL WHERE object_id=%s AND kind='brief' AND brief_role='wall' AND id<>%s", (f["object_id"], fid))
        conn.execute("UPDATE files SET brief_role=%s WHERE id=%s", (b.role, fid))
        db.audit(conn, p["id"], "design_material_role", "files", fid, {"role": b.role, "was": f.get("brief_role")})
    return {"ok": True, "role": b.role}


@router.post("/design/files/{fid}/archive")
def material_archive(fid: int, p: dict = Depends(active)):
    with db.pool.connection() as conn, conn.transaction():
        f = _material(conn, fid, p)
        conn.execute("UPDATE files SET status='archived' WHERE id=%s", (fid,))
        db.audit(conn, p["id"], "design_material_archive", "files", fid, {"deal": f["object_id"], "name": f["name"]})
    return {"ok": True}
