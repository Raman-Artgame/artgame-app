"""«Доп. задания от HEAD» (HEAD 05.12: «он не только дизайном занимается, а ещё прикладными задачами — задача, сроки,
описание, фото и сумма; после принятия сумма зачисляется; пусть сам заполнит, я ставлю сумму»). Пока только тем,
кому HEAD включил галочку в «Команде» (people.extra_tasks; 05.12 — Глеб).

Путь: сотрудник «Предложить» (proposed) → HEAD «Беру, сумма» (work) или «Не берём» (rejected) → сотрудник «Готово» с фото (done)
→ HEAD «Принять» (accepted: сумма в ФОТ месяца принятия, строка extra_task) или «Вернуть на доработку» (work, с комментарием).
HEAD может дать задание и сам — сразу «в работе» с суммой. Ничего не удаляется: отмена — статус cancelled.
Койны игры за задания — позже, с запуском игры.

HEAD 22.12: «он формирует задачу, потом она мне приходит, и я утверждаю и фиксирую оплату, после принятия оно должно
добавляться в оплату работы» — всем HEAD в бот приходят новая задача («Открыть» → Пульт) и готовая («Принять» прямо в боте);
после «Принять» строка сразу в ФОТ месяца (`_to_payroll`), не дожидаясь «Пересчитать». От «Смены» задания не зависят.
"""
import uuid
from datetime import date, datetime
from html import escape
from typing import Literal

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from pydantic import BaseModel, Field

from . import chatfiles, db
from .config import settings
from .deps import require_head
from .feedback import _send
from .work import active

router = APIRouter(prefix="/api/xtasks")
NAME = "Задачи от HEAD"   # имя раздела — только здесь: экран берёт его из /api/me (xt_name); утвердил HEAD 22.12
MAX_FILES = 5
ST = {"proposed": "ждёт HEAD", "work": "в работе", "done": "на приёмке", "accepted": "принято", "rejected": "не берём", "cancelled": "отменено"}


def _files(conn, ids: list[int]) -> list[dict]:
    if not ids:
        return []
    got = {a["att_id"]: chatfiles.pack(a)["file"] for a in conn.execute(
        f"SELECT {chatfiles.COLS} FROM chat_files cf WHERE cf.id = ANY(%s)", (list(ids),)).fetchall()}
    return [got[i] for i in ids if i in got]


def _out(conn, r: dict) -> dict:
    r = dict(r)
    r["files"], r["done_files"] = _files(conn, r.pop("att_ids") or []), _files(conn, r.pop("done_att") or [])
    r["status_title"] = ST.get(r["status"], r["status"])
    r["amount"] = float(r["amount"]) if r["amount"] is not None else None
    return r


def _row(conn, tid: int, lock: bool = False) -> dict:
    r = conn.execute("SELECT x.*, p.full_name, p.tg_id FROM extra_tasks x JOIN people p ON p.id=x.person_id WHERE x.id=%s" + (" FOR UPDATE OF x" if lock else ""), (tid,)).fetchone()
    if not r:
        raise HTTPException(404, "нет такого задания")
    return r


def _line(r: dict) -> str:
    """Строка начисления в ФОТ и «Моих выплатах»."""
    return f"{NAME}: {r['title']}"


def has(p: dict) -> bool:
    """Свой раздел в меню: HEAD включил галочку или осталась незакрытая задача."""
    if p["role_code"] == "head":
        return False
    if p.get("extra_tasks"):
        return True
    with db.pool.connection() as conn:
        return bool(conn.execute("SELECT 1 FROM extra_tasks WHERE person_id=%s AND status IN ('proposed','work','done') LIMIT 1", (p["id"],)).fetchone())


def _open_btn() -> dict:
    return {"text": "Открыть", "web_app": {"url": settings.public_origin.rstrip("/") + "/?go=xt"}}


def _rub(x) -> str:
    return f"{float(x):,.0f} ₸".replace(",", " ")


def _tell_heads(conn, bg: BackgroundTasks, text: str, buttons: list | None = None) -> None:
    """Всем HEAD в бот; «Открыть» — Пульт на этом блоке."""
    kb = [[*(buttons or []), _open_btn()]]
    for h in conn.execute("SELECT tg_id FROM people WHERE status='active' AND role_code='head' AND tg_id IS NOT NULL").fetchall():
        bg.add_task(_send, h["tg_id"], text, kb)


def _to_payroll(conn, r: dict, by: dict) -> None:
    """Принятое — сразу строкой в ФОТ месяца. Остальные начисления не трогаем; пересчёт месяца заменит строку такой же."""
    from .finance import reround, sync_payees
    conn.execute("SELECT pg_advisory_xact_lock(hashtext('fin_compute'))")
    sync_payees(conn)
    f = conn.execute("SELECT id FROM fin_payees WHERE person_id=%s AND status='active'", (r["person_id"],)).fetchone()
    if not f:
        raise HTTPException(409, "Сотрудника нет в ФОТ — сначала верни его в получатели, потом прими задание")
    conn.execute("INSERT INTO fin_accruals (period, payee_id, kind, amount, detail, ref, created_by) VALUES (%s,%s,'extra_task',%s,%s,%s,%s)",
                 (r["pay_ym"], f["id"], r["amount"], _line(r), str(r["id"]), by["id"]))
    reround(conn, r["pay_ym"], f["id"], by["id"])


def _ym(t: datetime) -> str:
    from .finance import TZ
    return t.astimezone(TZ).strftime("%Y-%m")


class TaskIn(BaseModel):
    title: str = Field(min_length=3, max_length=200)
    descr: str | None = Field(default=None, max_length=4000)
    due: date | None = None
    files: list[chatfiles.FileIn] = Field(default_factory=list, max_length=MAX_FILES)
    client_uid: uuid.UUID | None = None
    person_id: int | None = None                 # HEAD даёт задание сам
    amount: float | None = Field(default=None, gt=0, le=10_000_000)


@router.get("/my")
def my_tasks(p: dict = Depends(active)):
    with db.pool.connection() as conn:
        rows = conn.execute("""SELECT x.*, p.full_name FROM extra_tasks x JOIN people p ON p.id=x.person_id
                               WHERE x.person_id=%s AND x.status <> 'cancelled' ORDER BY x.id DESC LIMIT 100""", (p["id"],)).fetchall()
        return {"on": bool(p.get("extra_tasks")), "items": [_out(conn, r) for r in rows]}


@router.post("")
def add_task(b: TaskIn, bg: BackgroundTasks, p: dict = Depends(active)):
    head = p["role_code"] == "head"
    if not head and not p.get("extra_tasks"):
        raise HTTPException(403, f"«{NAME}» включает HEAD в «Команде»")
    if head and not (b.person_id and b.amount):
        raise HTTPException(400, "HEAD: укажи человека и сумму")
    uid = b.client_uid or uuid.uuid4()
    with db.pool.connection() as conn, conn.transaction():
        dup = conn.execute("SELECT * FROM extra_tasks WHERE client_uid=%s", (uid,)).fetchone()
        if dup:
            return _out(conn, dup)
        who = b.person_id if head else p["id"]
        if head and not conn.execute("SELECT 1 FROM people WHERE id=%s AND status='active'", (who,)).fetchone():
            raise HTTPException(404, "нет такого сотрудника")
        att = [chatfiles.save(conn, p, f, uuid.uuid5(uid, str(i)))[0] for i, f in enumerate(b.files)]
        r = conn.execute("""INSERT INTO extra_tasks (client_uid, person_id, title, descr, due, att_ids, status, amount, created_by, taken_at, decided_by)
                            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING *""",
                         (uid, who, b.title.strip(), (b.descr or "").strip() or None, b.due, att, "work" if head else "proposed",
                          b.amount if head else None, p["id"], datetime.now().astimezone() if head else None, p["id"] if head else None)).fetchone()
        db.audit(conn, p["id"], "xtask_add", "extra_tasks", r["id"], {"by_head": head, "amount": b.amount})
        if head:
            t = conn.execute("SELECT tg_id FROM people WHERE id=%s", (who,)).fetchone()
            _send(t and t["tg_id"], f"🧩 Новая задача от HEAD: «{escape(r['title'])}» — {_rub(b.amount)}. Подробности — раздел «{NAME}».", [[_open_btn()]])
        else:
            _tell_heads(conn, bg, f"🧩 «{NAME}»: <b>{escape(p['full_name'] or '')}</b> оформил(а) задачу\n<b>{escape(r['title'])}</b>"
                        + (f"\nСрок: {r['due']:%d.%m.%Y}" if r["due"] else "") + (f"\n{escape(r['descr'][:700])}" if r["descr"] else "")
                        + (f"\n📎 файлов: {len(att)}" if att else "") + "\nПоставь сумму и нажми «Беру в работу».")
        return _out(conn, r)


class DoneIn(BaseModel):
    note: str = Field(min_length=3, max_length=4000)
    files: list[chatfiles.FileIn] = Field(default_factory=list, max_length=MAX_FILES)


@router.post("/{tid}/done")
def mark_done(tid: int, b: DoneIn, bg: BackgroundTasks, p: dict = Depends(active)):
    with db.pool.connection() as conn, conn.transaction():
        r = _row(conn, tid, lock=True)
        if r["person_id"] != p["id"]:
            raise HTTPException(403, "не твоё задание")
        if r["status"] != "work":
            raise HTTPException(409, "«Готово» — только у задания в работе")
        att = [chatfiles.save(conn, p, f, uuid.uuid5(uuid.UUID(int=tid), f"done{i}{f.name}"))[0] for i, f in enumerate(b.files)]
        row = conn.execute("""UPDATE extra_tasks SET status='done', done_note=%s, done_att=%s, done_at=now() WHERE id=%s RETURNING *""",
                           (b.note.strip(), att, tid)).fetchone()
        db.audit(conn, p["id"], "xtask_done", "extra_tasks", tid, {"files": len(att)})
        _tell_heads(conn, bg, f"✅ <b>{escape(p['full_name'] or '')}</b>: задача готова\n<b>{escape(r['title'])}</b> — {_rub(r['amount'])}"
                    f"\nСделано: {escape(b.note.strip()[:700])}" + (f"\n📎 файлов: {len(att)}" if att else ""),
                    [{"text": f"✅ Принять · {_rub(r['amount'])}", "callback_data": f"xt_ok_{tid}"}])
        return _out(conn, row)


@router.post("/{tid}/cancel")
def cancel(tid: int, p: dict = Depends(active)):
    with db.pool.connection() as conn, conn.transaction():
        r = _row(conn, tid, lock=True)
        if r["person_id"] != p["id"] or r["status"] != "proposed":
            raise HTTPException(409, "отменить можно своё, пока HEAD не взял")
        conn.execute("UPDATE extra_tasks SET status='cancelled' WHERE id=%s", (tid,))
        db.audit(conn, p["id"], "xtask_cancel", "extra_tasks", tid)
    return {"ok": True}


@router.get("")
def all_tasks(open_only: bool = True, p: dict = Depends(require_head)):
    with db.pool.connection() as conn:
        rows = conn.execute("""SELECT x.*, p.full_name FROM extra_tasks x JOIN people p ON p.id=x.person_id
                               WHERE """ + ("x.status IN ('proposed','work','done')" if open_only else "x.status <> 'cancelled'")
                            + " ORDER BY (x.status='done') DESC, (x.status='proposed') DESC, x.id DESC LIMIT 200").fetchall()
        return {"items": [_out(conn, r) for r in rows]}


class DecideIn(BaseModel):
    action: Literal["take", "reject", "accept", "return"]
    amount: float | None = Field(default=None, gt=0, le=10_000_000)
    note: str | None = Field(default=None, max_length=2000)


@router.post("/{tid}/decide")
def decide(tid: int, b: DecideIn, p: dict = Depends(require_head)):
    note = (b.note or "").strip() or None
    with db.pool.connection() as conn, conn.transaction():
        r = _row(conn, tid, lock=True)
        if b.action == "take":
            if r["status"] != "proposed" or not b.amount:
                raise HTTPException(400, "«Беру» — у предложенного задания и с суммой")
            row = conn.execute("""UPDATE extra_tasks SET status='work', amount=%s, head_note=%s, taken_at=now(), decided_by=%s WHERE id=%s RETURNING *""",
                               (b.amount, note, p["id"], tid)).fetchone()
            msg = f"🧩 HEAD утвердил задачу «{escape(r['title'])}» — {_rub(b.amount)}. Сделаешь — нажми «Готово» и приложи фото."
        elif b.action == "reject":
            if r["status"] != "proposed" or not note:
                raise HTTPException(400, "«Не берём» — у предложенного задания и с причиной")
            row = conn.execute("UPDATE extra_tasks SET status='rejected', head_note=%s, decided_by=%s WHERE id=%s RETURNING *", (note, p["id"], tid)).fetchone()
            msg = f"HEAD не взял задачу «{escape(r['title'])}»: {escape(note)}"
        elif b.action == "accept":
            if r["status"] != "done":
                raise HTTPException(400, "«Принять» — у задания на приёмке")
            amount = b.amount or r["amount"]
            now = datetime.now().astimezone()
            row = conn.execute("""UPDATE extra_tasks SET status='accepted', amount=%s, head_note=COALESCE(%s, head_note), accepted_at=%s, pay_ym=%s,
                                  decided_by=%s WHERE id=%s RETURNING *""", (amount, note, now, _ym(now), p["id"], tid)).fetchone()
            _to_payroll(conn, row, p)
            msg = f"✅ HEAD принял задачу «{escape(r['title'])}». {_rub(amount)} — в зарплату за {_ym(now)}."
        else:
            if r["status"] != "done" or not note:
                raise HTTPException(400, "«Вернуть» — у задания на приёмке и с комментарием")
            row = conn.execute("UPDATE extra_tasks SET status='work', head_note=%s WHERE id=%s RETURNING *", (note, tid)).fetchone()
            msg = f"↩️ HEAD вернул задачу «{escape(r['title'])}» на доработку: {escape(note)}"
        db.audit(conn, p["id"], f"xtask_{b.action}", "extra_tasks", tid, {"amount": b.amount, "note": note})
        _send(r["tg_id"], msg, [[_open_btn()]])
        return _out(conn, row)


def on_button(chat_id: int, data: str):
    """Кнопка бота HEAD: xt_ok_<id> — «Принять» готовое задание с уже поставленной суммой."""
    if not (data or "").startswith("xt_ok_") or not data[6:].isdigit():
        return None
    with db.pool.connection() as conn:
        me = conn.execute("SELECT * FROM people WHERE tg_id=%s AND status='active'", (chat_id,)).fetchone()
    if not me or me["role_code"] != "head":
        return ("Принимает только HEAD", None)
    try:
        r = decide(int(data[6:]), DecideIn(action="accept"), me)
    except HTTPException as e:
        return (str(e.detail)[:150], None)
    return (f"Принято: {_rub(r['amount'])} — в ФОТ", None)


def accruals(conn, ym: str) -> dict[int, list[tuple]]:
    """Принятые в месяце задания: person_id → [(сумма, строка, ref)] — в ФОТ (finance.compute)."""
    out: dict[int, list[tuple]] = {}
    for r in conn.execute("SELECT id, person_id, title, amount FROM extra_tasks WHERE status='accepted' AND pay_ym=%s ORDER BY id", (ym,)).fetchall():
        out.setdefault(r["person_id"], []).append((float(r["amount"]), _line(r), str(r["id"])))
    return out


def pending_count(conn) -> int:
    return conn.execute("SELECT count(*) AS n FROM extra_tasks WHERE status IN ('proposed','done')").fetchone()["n"]
