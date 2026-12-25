"""«Написать обращение» (HEAD 08.11): любой сотрудник пишет HEAD — баг, доработка, вопрос. HEAD видит в «Пульте»,
отвечает и закрывает; ответ приходит человеку в «Кабинет» и сообщением бота. Ничего не удаляется.
Скриншоты и фото (Ануар, «да» HEAD 03.12): до 5 файлов, лежат в chat_files, ссылки подписаны, как у вложений чатов.
HEAD 20.12: новое обращение сразу приходит всем HEAD в бот с кнопками «Беру» / «Открыть», человеку — «Принято, №N».
«Передать Claude» (/feedback/{id}/claude) собирает пакет для починки: кто, где, когда, текст, файлы, устройство,
что человек делал в приложении за 30 минут до обращения и ошибки отправки с телефона; статус «У Claude»."""
import uuid
from datetime import timedelta
from html import escape
from typing import Any, Literal
from zoneinfo import ZoneInfo

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from . import chatfiles, db
from .config import settings
from .deps import require_head   # HEAD 11.11: обращения видят ВСЕ HEAD
from .work import active

router = APIRouter(prefix="/api")
KIND = {"bug": "🐞 Ошибка", "idea": "💡 Доработка", "question": "❓ Вопрос", "other": "✉️ Другое"}
MAX_FILES = 5
STATUS = {"new": "новое", "work": "в работе", "claude": "у Claude", "done": "готово"}
TZ = ZoneInfo("Asia/Almaty")


def _send(tg_id, text: str, rows: list | None = None) -> None:
    if not (tg_id and settings.bot_token):
        return
    try:
        from . import notify
        notify.SEND(tg_id, text, rows) if rows else notify.SEND(tg_id, text)
    except Exception as e:  # noqa: BLE001
        print("feedback notify:", e)


def _open_btn(fid: int) -> dict:
    return {"text": "Открыть", "web_app": {"url": settings.public_origin.rstrip("/") + f"/?go=fb:{fid}"}}


def _tell_heads(heads: list, row: dict, who: dict) -> None:
    """HEAD 20.12: обращение сразу в бот всем HEAD, «Беру» — взять в работу, «Открыть» — Пульт с этим обращением."""
    files = len(row.get("att_ids") or [])
    text = (f"{KIND[row['kind']]} · обращение <b>№{row['id']}</b>\n<b>{escape(who['full_name'] or '')}</b>"
            + (f" · {escape(row['place'])}" if row.get("place") else "")
            + f"\n{escape(row['text'][:700])}" + ("…" if len(row["text"]) > 700 else "")
            + (f"\n📎 файлов: {files}" if files else ""))
    kb = [[{"text": "✋ Беру", "callback_data": f"fb_take_{row['id']}"}, _open_btn(row["id"])]]
    for h in heads:
        _send(h["tg_id"], text, kb)


class FeedbackIn(BaseModel):
    kind: Literal["bug", "idea", "question", "other"]
    text: str = Field(min_length=3, max_length=4000)
    place: str | None = Field(default=None, max_length=60)
    files: list[chatfiles.FileIn] = Field(default_factory=list, max_length=MAX_FILES)
    client_uid: uuid.UUID | None = None   # повтор отправки (плохая сеть) не создаёт второе обращение
    screen: str | None = Field(default=None, max_length=40)   # размер экрана, «390×844»
    errors: list[dict[str, Any]] = Field(default_factory=list, max_length=10)   # что телефон не смог отправить (очередь)


def with_files(conn, rows: list[dict]) -> list[dict]:
    """К каждой строке обращения — files: [{name, mime, size, url, thumb}] по att_ids."""
    ids = sorted({i for r in rows for i in (r.get("att_ids") or [])})
    got = {}
    if ids:
        for a in conn.execute(f"SELECT {chatfiles.COLS} FROM chat_files cf WHERE cf.id = ANY(%s)", (ids,)).fetchall():
            got[a["att_id"]] = chatfiles.pack(a)["file"]
    out = []
    for r in rows:
        r = dict(r)
        r["files"] = [got[i] for i in (r.pop("att_ids", None) or []) if i in got]
        out.append(r)
    return out


def _clip(e: dict) -> dict:
    return {k: str(e.get(k))[:200] for k in ("path", "error", "at", "note", "amount") if e.get(k) not in (None, "")}


@router.post("/feedback")
def send_feedback(b: FeedbackIn, request: Request, bg: BackgroundTasks, p: dict = Depends(active)):
    from psycopg.types.json import Jsonb
    uid = b.client_uid or uuid.uuid4()
    device = " · ".join(x for x in ((request.headers.get("user-agent") or "")[:300], (b.screen or "").strip()) if x) or None
    with db.pool.connection() as conn, conn.transaction():
        dup = conn.execute("SELECT * FROM feedback WHERE client_uid=%s", (uid,)).fetchone()
        if dup:
            return with_files(conn, [dup])[0]
        att = [chatfiles.save(conn, p, f, uuid.uuid5(uid, str(i)))[0] for i, f in enumerate(b.files)]
        row = conn.execute("""INSERT INTO feedback (person_id, role_code, kind, text, place, att_ids, client_uid, device, client_log)
                              VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING *""",
                           (p["id"], p["role_code"], b.kind, b.text.strip(), (b.place or "").strip() or None, att, uid,
                            device, Jsonb([_clip(e) for e in b.errors]) if b.errors else None)).fetchone()
        db.audit(conn, p["id"], "feedback_add", "feedback", row["id"], {"kind": b.kind, "files": len(att)})
        # HEAD 20.12 (раньше, 11.11, — только Пульт): обращение сразу всем HEAD в бот, автору — «Принято, №N»
        heads = conn.execute("""SELECT tg_id FROM people WHERE status='active' AND role_code='head' AND tg_id IS NOT NULL
                                AND tg_id > 0 AND id<>%s""", (p["id"],)).fetchall()
        out = with_files(conn, [row])[0]
    bg.add_task(_tell_heads, heads, dict(row), p)
    if p.get("tg_id") and p["tg_id"] > 0 and p.get("role_code") != "head":
        bg.add_task(_send, p["tg_id"], f"✅ Обращение №{row['id']} принято. HEAD видит его, ответ придёт сюда.")
    return out


@router.get("/feedback/my")
def my_feedback(p: dict = Depends(active)):
    with db.pool.connection() as conn:
        return {"items": with_files(conn, conn.execute("SELECT * FROM feedback WHERE person_id=%s ORDER BY created_at DESC LIMIT 30", (p["id"],)).fetchall())}


@router.get("/feedback")
def all_feedback(status: str | None = None, p: dict = Depends(require_head)):
    with db.pool.connection() as conn:
        return {"items": with_files(conn, conn.execute(
            """SELECT f.*, pe.full_name, r.title AS role_title FROM feedback f JOIN people pe ON pe.id=f.person_id
               LEFT JOIN roles r ON r.code=f.role_code WHERE (%s::text IS NULL OR f.status=%s)
               ORDER BY f.status='done', f.created_at DESC LIMIT 100""", (status, status)).fetchall())}


def take(fid: int, me: dict) -> tuple[str, dict | None]:
    """«Беру» (бот или Пульт): новое → «в работе», человеку — что HEAD взял. Уже взятое не перехватываем."""
    with db.pool.connection() as conn, conn.transaction():
        f = conn.execute("""SELECT f.*, pe.tg_id, t.full_name AS taker FROM feedback f JOIN people pe ON pe.id=f.person_id
                            LEFT JOIN people t ON t.id=f.taken_by WHERE f.id=%s""", (fid,)).fetchone()
        if not f:
            return ("Нет такого обращения", None)
        if f["status"] != "new":
            return (f"№{fid} уже {STATUS[f['status']]}" + (f" · взял {f['taker']}" if f["taker"] else ""), None)
        conn.execute("UPDATE feedback SET status='work', taken_by=%s, taken_at=now() WHERE id=%s", (me["id"], fid))
        db.audit(conn, me["id"], "feedback_take", "feedback", fid)
    if f["tg_id"] and f["tg_id"] > 0:
        _send(f["tg_id"], f"🛠 HEAD взял в работу обращение №{fid}: «{f['text'][:60]}»")
    return (f"Взял №{fid}. Пакет для Claude — кнопка «Передать Claude» в Пульте", dict(f))


def on_button(chat_id: int, data: str):
    """Кнопка бота HEAD: fb_take_<id>."""
    if not (data or "").startswith("fb_take_") or not data[8:].isdigit():
        return None
    with db.pool.connection() as conn:
        me = conn.execute("SELECT * FROM people WHERE tg_id=%s AND status='active'", (chat_id,)).fetchone()
    if not me or me["role_code"] != "head":
        return ("Берёт только HEAD", None)
    return take(int(data[8:]), me)


@router.post("/feedback/{fid}/take")
def api_take(fid: int, p: dict = Depends(require_head)):
    msg, _ = take(fid, p)
    return {"ok": True, "msg": msg}


def _t(d) -> str:
    return d.astimezone(TZ).strftime("%d.%m %H:%M") if d else ""


def pack(conn, fid: int, origin: str) -> dict:
    """Пакет для Claude: всё, что нужно для починки, одним текстом + файлы."""
    f = conn.execute("""SELECT f.*, pe.full_name, pe.tg_id, pe.bitrix_user_id, r.title AS role_title FROM feedback f
                        JOIN people pe ON pe.id=f.person_id LEFT JOIN roles r ON r.code=f.role_code WHERE f.id=%s""", (fid,)).fetchone()
    if not f:
        raise HTTPException(404, "нет обращения")
    f = with_files(conn, [f])[0]
    acts = conn.execute("""SELECT at, action, entity, entity_id, data FROM audit_log WHERE person_id=%s
                           AND at BETWEEN %s AND %s AND action<>'feedback_add' ORDER BY at DESC LIMIT 25""",
                        (f["person_id"], f["created_at"] - timedelta(minutes=30), f["created_at"] + timedelta(minutes=1))).fetchall()
    base = origin.rstrip("/")
    lines = [f"Обращение №{f['id']} из приложения ARTGAME · {KIND[f['kind']]} · {_t(f['created_at'])} (Алматы)",
             f"Кто: {f['full_name']} · {f['role_title'] or f['role_code'] or '—'} · people.id {f['person_id']}"
             + (f" · Битрикс {f['bitrix_user_id']}" if f.get("bitrix_user_id") else ""),
             f"Где: {f['place'] or 'не указал'}",
             f"Статус: {STATUS[f['status']]}" + (f" · ответ HEAD: {f['answer']}" if f.get("answer") else ""),
             "", "Текст:", f["text"], ""]
    if f["files"]:
        lines.append(f"Файлы ({len(f['files'])}, ссылки живут 12 ч):")
        lines += [f"- {x['name']}: {base}{x['url']}" for x in f["files"]]
        lines.append("")
    lines.append(f"Устройство: {f.get('device') or 'не записано (обращение до 20.12)'}")
    errs = f.get("client_log") or []
    if errs:
        lines.append("Не ушло с телефона (очередь):")
        lines += ["- " + " · ".join(str(e[k]) for k in ("path", "error", "note", "amount") if e.get(k)) for e in errs]
    if acts:
        lines.append("Что делал в приложении за 30 мин до (новое сверху):")
        for a in acts:
            d = a["data"] or {}
            extra = ", ".join(f"{k}={str(v)[:40]}" for k, v in list(d.items())[:4]) if isinstance(d, dict) else ""
            lines.append(f"- {_t(a['at'])} {a['action']}" + (f" {a['entity']}#{a['entity_id']}" if a["entity"] else "")
                         + (f" ({extra})" if extra else ""))
    else:
        lines.append("Действий в журнале за 30 мин до — нет.")
    lines += ["", "Задача: найти причину и починить (репо Raman-Artgame/artgame-app, таблица feedback, id выше)."]
    return {"id": f["id"], "text": "\n".join(lines), "files": f["files"]}


@router.post("/feedback/{fid}/claude")
def to_claude(fid: int, p: dict = Depends(require_head)):
    """«Передать Claude» (HEAD 20.12): пакет для чата проекта + статус «У Claude»."""
    with db.pool.connection() as conn, conn.transaction():
        conn.execute("""UPDATE feedback SET status=CASE WHEN status='done' THEN status ELSE 'claude' END, claude_at=now(),
                        taken_by=coalesce(taken_by, %s), taken_at=coalesce(taken_at, now()) WHERE id=%s""", (p["id"], fid))
        out = pack(conn, fid, settings.public_origin)
        db.audit(conn, p["id"], "feedback_claude", "feedback", fid)
    return out


class AnswerIn(BaseModel):
    status: Literal["new", "work", "claude", "done"] | None = None
    answer: str | None = Field(default=None, max_length=4000)


@router.post("/feedback/{fid}")
def answer_feedback(fid: int, b: AnswerIn, p: dict = Depends(require_head)):
    with db.pool.connection() as conn, conn.transaction():
        f = conn.execute("SELECT f.*, pe.tg_id FROM feedback f JOIN people pe ON pe.id=f.person_id WHERE f.id=%s", (fid,)).fetchone()
        if not f:
            raise HTTPException(404, "нет обращения")
        ans = (b.answer or "").strip() or None
        row = conn.execute("""UPDATE feedback SET status=coalesce(%s, status), answer=coalesce(%s, answer),
                              answered_by=CASE WHEN %s::text IS NOT NULL THEN %s ELSE answered_by END,
                              answered_at=CASE WHEN %s::text IS NOT NULL THEN now() ELSE answered_at END
                              WHERE id=%s RETURNING *""", (b.status, ans, ans, p["id"], ans, fid)).fetchone()
        row = with_files(conn, [row])[0]
        db.audit(conn, p["id"], "feedback_answer", "feedback", fid, b.model_dump(exclude_none=True))
    if ans or b.status == "done":
        _send(f["tg_id"] if f["tg_id"] and f["tg_id"] > 0 else None,
              f"Ответ на обращение «{f['text'][:60]}»: {ans or 'сделано'}" + (" · готово" if row["status"] == "done" else ""))
    return row
