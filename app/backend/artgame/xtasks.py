"""«Доп. задания от HEAD» (HEAD 05.12: «он не только дизайном занимается, а ещё прикладными задачами — задача, сроки,
описание, фото и сумма; после принятия сумма зачисляется; пусть сам заполнит, я ставлю сумму»). Пока только тем,
кому HEAD включил галочку в «Команде» (people.extra_tasks; 05.12 — Глеб).

Путь: сотрудник «Предложить» (proposed) → HEAD «Беру, сумма» (work) или «Не берём» (rejected) → сотрудник «Готово» с фото (done)
→ HEAD «Принять» (accepted: сумма в ФОТ месяца принятия, строка extra_task) или «Вернуть на доработку» (work, с комментарием).
HEAD может дать задание и сам — сразу «в работе» с суммой. Ничего не удаляется: отмена — статус cancelled.
Койны игры за задания — позже, с запуском игры.
"""
import uuid
from datetime import date, datetime
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from . import chatfiles, db
from .deps import require_head
from .feedback import _send
from .work import active

router = APIRouter(prefix="/api/xtasks")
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


def _row(conn, tid: int) -> dict:
    r = conn.execute("SELECT x.*, p.full_name, p.tg_id FROM extra_tasks x JOIN people p ON p.id=x.person_id WHERE x.id=%s", (tid,)).fetchone()
    if not r:
        raise HTTPException(404, "нет такого задания")
    return r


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
def add_task(b: TaskIn, p: dict = Depends(active)):
    head = p["role_code"] == "head"
    if not head and not p.get("extra_tasks"):
        raise HTTPException(403, "Доп. задания включает HEAD в «Команде»")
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
            _send(t and t["tg_id"], f"🧩 Доп. задание от HEAD: «{r['title']}» — {b.amount:,.0f} ₸. Подробности — «Кабинет» → «Доп. задания».".replace(",", " "))
        return _out(conn, r)


class DoneIn(BaseModel):
    note: str = Field(min_length=3, max_length=4000)
    files: list[chatfiles.FileIn] = Field(default_factory=list, max_length=MAX_FILES)


@router.post("/{tid}/done")
def mark_done(tid: int, b: DoneIn, p: dict = Depends(active)):
    with db.pool.connection() as conn, conn.transaction():
        r = _row(conn, tid)
        if r["person_id"] != p["id"]:
            raise HTTPException(403, "не твоё задание")
        if r["status"] != "work":
            raise HTTPException(409, "«Готово» — только у задания в работе")
        att = [chatfiles.save(conn, p, f, uuid.uuid5(uuid.UUID(int=tid), f"done{i}{f.name}"))[0] for i, f in enumerate(b.files)]
        row = conn.execute("""UPDATE extra_tasks SET status='done', done_note=%s, done_att=%s, done_at=now() WHERE id=%s RETURNING *""",
                           (b.note.strip(), att, tid)).fetchone()
        db.audit(conn, p["id"], "xtask_done", "extra_tasks", tid, {"files": len(att)})
        return _out(conn, row)


@router.post("/{tid}/cancel")
def cancel(tid: int, p: dict = Depends(active)):
    with db.pool.connection() as conn, conn.transaction():
        r = _row(conn, tid)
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
        r = _row(conn, tid)
        if b.action == "take":
            if r["status"] != "proposed" or not b.amount:
                raise HTTPException(400, "«Беру» — у предложенного задания и с суммой")
            row = conn.execute("""UPDATE extra_tasks SET status='work', amount=%s, head_note=%s, taken_at=now(), decided_by=%s WHERE id=%s RETURNING *""",
                               (b.amount, note, p["id"], tid)).fetchone()
            msg = f"🧩 HEAD взял доп. задание «{r['title']}» — {b.amount:,.0f} ₸. Сделаешь — нажми «Готово» и приложи фото.".replace(",", " ")
        elif b.action == "reject":
            if r["status"] != "proposed" or not note:
                raise HTTPException(400, "«Не берём» — у предложенного задания и с причиной")
            row = conn.execute("UPDATE extra_tasks SET status='rejected', head_note=%s, decided_by=%s WHERE id=%s RETURNING *", (note, p["id"], tid)).fetchone()
            msg = f"HEAD не взял доп. задание «{r['title']}»: {note}"
        elif b.action == "accept":
            if r["status"] != "done":
                raise HTTPException(400, "«Принять» — у задания на приёмке")
            amount = b.amount or r["amount"]
            now = datetime.now().astimezone()
            row = conn.execute("""UPDATE extra_tasks SET status='accepted', amount=%s, head_note=COALESCE(%s, head_note), accepted_at=%s, pay_ym=%s,
                                  decided_by=%s WHERE id=%s RETURNING *""", (amount, note, now, _ym(now), p["id"], tid)).fetchone()
            msg = f"✅ HEAD принял доп. задание «{r['title']}». {float(amount):,.0f} ₸ — в зарплату за {_ym(now)}.".replace(",", " ")
        else:
            if r["status"] != "done" or not note:
                raise HTTPException(400, "«Вернуть» — у задания на приёмке и с комментарием")
            row = conn.execute("UPDATE extra_tasks SET status='work', head_note=%s WHERE id=%s RETURNING *", (note, tid)).fetchone()
            msg = f"↩️ HEAD вернул доп. задание «{r['title']}» на доработку: {note}"
        db.audit(conn, p["id"], f"xtask_{b.action}", "extra_tasks", tid, {"amount": b.amount, "note": note})
        _send(r["tg_id"], msg)
        return _out(conn, row)


def accruals(conn, ym: str) -> dict[int, list[tuple]]:
    """Принятые в месяце задания: person_id → [(сумма, строка, ref)] — в ФОТ (finance.compute)."""
    out: dict[int, list[tuple]] = {}
    for r in conn.execute("SELECT id, person_id, title, amount FROM extra_tasks WHERE status='accepted' AND pay_ym=%s ORDER BY id", (ym,)).fetchall():
        out.setdefault(r["person_id"], []).append((float(r["amount"]), f"Доп. задание: {r['title']}", str(r["id"])))
    return out


def pending_count(conn) -> int:
    return conn.execute("SELECT count(*) AS n FROM extra_tasks WHERE status IN ('proposed','done')").fetchone()["n"]
