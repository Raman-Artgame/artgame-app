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

Ход работы (HEAD 22.12: «нужно, чтобы были дедлайны, процессы, фотографии»; миграция 210): срок обязателен, когда задача идёт
в работу; сотрудник делит её на шаги (extra_task_steps) и прикладывает фото; лента (extra_task_feed) — комментарии и история;
перенос срока — только с согласия HEAD; «Готово» — с фото или файлом результата. Бот: за день до срока — сотруднику,
после срока — ему и HEAD (`remind`, notify).
"""
import uuid
from datetime import date, datetime, timedelta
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
MAX_STEPS = 20
ST = {"proposed": "ждёт HEAD", "work": "в работе", "done": "на проверке", "accepted": "принято", "rejected": "не берём", "cancelled": "отменено"}


def _today() -> date:
    from .finance import TZ
    return datetime.now(TZ).date()


def _dm(d: date) -> str:
    return f"{d:%d.%m.%Y}"


def _filemap(conn, ids) -> dict[int, dict]:
    ids = list(ids)
    return {a["att_id"]: chatfiles.pack(a)["file"] for a in conn.execute(
        f"SELECT {chatfiles.COLS} FROM chat_files cf WHERE cf.id = ANY(%s)", (ids,)).fetchall()} if ids else {}


def _files(conn, ids: list[int]) -> list[dict]:
    """Файлы по id в исходном порядке; берёт и work.py — скрины отчёта дня дизайнера."""
    got = _filemap(conn, ids)
    return [got[i] for i in ids if i in got]


def _pack(conn, rows: list[dict]) -> list[dict]:
    """Задачи для экрана: файлы, шаги и лента — тремя запросами на весь список."""
    ids = [r["id"] for r in rows]
    steps = conn.execute("SELECT id, task_id, title, att_ids, done_at FROM extra_task_steps WHERE task_id = ANY(%s) AND status='active' ORDER BY id", (ids,)).fetchall()
    feed = conn.execute("""SELECT f.id, f.task_id, f.kind, f.text, f.att_ids, f.created_at, pe.full_name AS who, pe.role_code='head' AS head
                           FROM extra_task_feed f JOIN people pe ON pe.id=f.person_id WHERE f.task_id = ANY(%s) ORDER BY f.id""", (ids,)).fetchall()
    att = {i for r in rows for k in ("att_ids", "done_att") for i in r[k] or []} | {i for x in [*steps, *feed] for i in x["att_ids"]}
    got = _filemap(conn, att)
    files = lambda ids_: [got[i] for i in ids_ or [] if i in got]   # noqa: E731
    today, out = _today(), []
    for r in rows:
        r = dict(r)
        r["files"], r["done_files"] = files(r.pop("att_ids")), files(r.pop("done_att"))
        r["steps"] = [{"id": x["id"], "title": x["title"], "done_at": x["done_at"], "files": files(x["att_ids"])} for x in steps if x["task_id"] == r["id"]]
        r["feed"] = [{k: x[k] for k in ("id", "kind", "text", "created_at", "who", "head")} | {"files": files(x["att_ids"])} for x in feed if x["task_id"] == r["id"]]
        r["returned"] = r["status"] == "work" and r["returned_at"] is not None
        r["status_title"] = "вернул с правкой" if r["returned"] else ST.get(r["status"], r["status"])
        r["late"] = r["status"] == "work" and r["due"] is not None and r["due"] < today
        r["amount"] = float(r["amount"]) if r["amount"] is not None else None
        r.pop("tg_id", None)
        out.append(r)
    return out


def _out(conn, r: dict) -> dict:
    return _pack(conn, [r])[0]


def _event(conn, tid: int, p: dict, text: str, att: list[int] | None = None) -> None:
    conn.execute("INSERT INTO extra_task_feed (task_id, person_id, kind, text, att_ids) VALUES (%s,%s,'event',%s,%s)", (tid, p["id"], text, att or []))


def _save(conn, p: dict, files: list, base: uuid.UUID | None = None) -> list[int]:
    base = base or uuid.uuid4()
    return [chatfiles.save(conn, p, f, uuid.uuid5(base, str(i)))[0] for i, f in enumerate(files)]


def _mine(conn, tid: int, p: dict) -> dict:
    """Задача, которую человек вправе менять: своя или любая для HEAD."""
    r = _row(conn, tid, lock=True)
    if r["person_id"] != p["id"] and p["role_code"] != "head":
        raise HTTPException(403, "не твоя задача")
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


def _open_btn(tid: int | None = None) -> dict:
    return {"text": "Открыть", "web_app": {"url": settings.public_origin.rstrip("/") + "/?go=xt" + (f":{tid}" if tid else "")}}


def _rub(x) -> str:
    return f"{float(x):,.0f} ₸".replace(",", " ")


def _tell_heads(conn, bg: BackgroundTasks, tid: int, text: str, buttons: list | None = None) -> None:
    """Всем HEAD в бот; «Открыть» — Пульт на этом блоке."""
    kb = [[*(buttons or []), _open_btn(tid)]]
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
    steps: list[str] = Field(default_factory=list, max_length=MAX_STEPS)
    person_id: int | None = None                 # HEAD даёт задание сам
    amount: float | None = Field(default=None, gt=0, le=10_000_000)


@router.get("/my")
def my_tasks(p: dict = Depends(active)):
    with db.pool.connection() as conn:
        rows = conn.execute("""SELECT x.*, p.full_name FROM extra_tasks x JOIN people p ON p.id=x.person_id
                               WHERE x.person_id=%s AND x.status <> 'cancelled' ORDER BY x.id DESC LIMIT 100""", (p["id"],)).fetchall()
        return {"on": bool(p.get("extra_tasks")), "items": _pack(conn, rows)}


@router.post("")
def add_task(b: TaskIn, bg: BackgroundTasks, p: dict = Depends(active)):
    head = p["role_code"] == "head"
    if not head and not p.get("extra_tasks"):
        raise HTTPException(403, f"«{NAME}» включает HEAD в «Команде»")
    if head and not (b.person_id and b.amount):
        raise HTTPException(400, "HEAD: укажи человека и сумму")
    if head and not b.due:
        raise HTTPException(400, "Поставь срок")
    if b.due and b.due < _today():
        raise HTTPException(400, "Срок уже прошёл — выбери другую дату")
    uid = b.client_uid or uuid.uuid4()
    with db.pool.connection() as conn, conn.transaction():
        dup = conn.execute("SELECT * FROM extra_tasks WHERE client_uid=%s", (uid,)).fetchone()
        if dup:
            return _out(conn, dup)
        who = b.person_id if head else p["id"]
        if head and not conn.execute("SELECT 1 FROM people WHERE id=%s AND status='active'", (who,)).fetchone():
            raise HTTPException(404, "нет такого сотрудника")
        att = _save(conn, p, b.files, uid)
        r = conn.execute("""INSERT INTO extra_tasks (client_uid, person_id, title, descr, due, att_ids, status, amount, created_by, taken_at, decided_by)
                            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING *""",
                         (uid, who, b.title.strip(), (b.descr or "").strip() or None, b.due, att, "work" if head else "proposed",
                          b.amount if head else None, p["id"], datetime.now().astimezone() if head else None, p["id"] if head else None)).fetchone()
        for t in [t.strip()[:200] for t in b.steps if t.strip()]:
            conn.execute("INSERT INTO extra_task_steps (task_id, title, created_by) VALUES (%s,%s,%s)", (r["id"], t, p["id"]))
        _event(conn, r["id"], p, f"Дал задачу: {_rub(b.amount)}, срок {_dm(b.due)}" if head else "Оформил(а) задачу")
        db.audit(conn, p["id"], "xtask_add", "extra_tasks", r["id"], {"by_head": head, "amount": b.amount})
        if head:
            t = conn.execute("SELECT tg_id FROM people WHERE id=%s", (who,)).fetchone()
            _send(t and t["tg_id"], f"🧩 Новая задача от HEAD: «{escape(r['title'])}» — {_rub(b.amount)}, срок {_dm(b.due)}. Подробности — раздел «{NAME}».", [[_open_btn(r["id"])]])
        else:
            _tell_heads(conn, bg, r["id"], f"🧩 «{NAME}»: <b>{escape(p['full_name'] or '')}</b> оформил(а) задачу\n<b>{escape(r['title'])}</b>"
                        + (f"\nСрок: {r['due']:%d.%m.%Y}" if r["due"] else "") + (f"\n{escape(r['descr'][:700])}" if r["descr"] else "")
                        + (f"\n📎 файлов: {len(att)}" if att else "") + "\nПоставь сумму, проверь срок и нажми «Беру в работу».")
        return _out(conn, r)


class DoneIn(BaseModel):
    note: str = Field(min_length=3, max_length=4000)
    files: list[chatfiles.FileIn] = Field(default_factory=list, max_length=MAX_FILES)


@router.post("/{tid}/done")
def mark_done(tid: int, b: DoneIn, bg: BackgroundTasks, p: dict = Depends(active)):
    with db.pool.connection() as conn, conn.transaction():
        r = _row(conn, tid, lock=True)
        if r["person_id"] != p["id"]:
            raise HTTPException(403, "не твоя задача")
        if r["status"] != "work":
            raise HTTPException(409, "«Готово» — только у задачи в работе")
        if not b.files:
            raise HTTPException(400, "Приложи фото или файл результата")
        att = _save(conn, p, b.files)
        row = conn.execute("""UPDATE extra_tasks SET status='done', done_note=%s, done_att=%s, done_at=now(), returned_at=NULL, due_asked=NULL, due_why=NULL
                              WHERE id=%s RETURNING *""", (b.note.strip(), att, tid)).fetchone()
        _event(conn, tid, p, f"Сдал(а) на проверку: {b.note.strip()}", att)
        db.audit(conn, p["id"], "xtask_done", "extra_tasks", tid, {"files": len(att)})
        st = conn.execute("SELECT count(*) AS n, count(done_at) AS d FROM extra_task_steps WHERE task_id=%s AND status='active'", (tid,)).fetchone()
        _tell_heads(conn, bg, tid, f"✅ <b>{escape(p['full_name'] or '')}</b>: задача готова\n<b>{escape(r['title'])}</b> — {_rub(r['amount'])}"
                    f"\nСделано: {escape(b.note.strip()[:700])}" + (f"\nШаги: {st['d']} из {st['n']}" if st["n"] else "") + f"\n📎 файлов: {len(att)}",
                    [{"text": f"✅ Принять · {_rub(r['amount'])}", "callback_data": f"xt_ok_{tid}"}])
        return _out(conn, row)


# ---------- ход работы: шаги, комментарии, срок ----------

class StepIn(BaseModel):
    title: str = Field(min_length=2, max_length=200)


@router.post("/{tid}/steps")
def step_add(tid: int, b: StepIn, p: dict = Depends(active)):
    with db.pool.connection() as conn, conn.transaction():
        r = _mine(conn, tid, p)
        if r["status"] not in ("proposed", "work"):
            raise HTTPException(409, "Шаги меняются, пока задача не сдана")
        if conn.execute("SELECT count(*) AS n FROM extra_task_steps WHERE task_id=%s AND status='active'", (tid,)).fetchone()["n"] >= MAX_STEPS:
            raise HTTPException(409, f"Не больше {MAX_STEPS} шагов")
        s = conn.execute("INSERT INTO extra_task_steps (task_id, title, created_by) VALUES (%s,%s,%s) RETURNING id", (tid, b.title.strip(), p["id"])).fetchone()
        db.audit(conn, p["id"], "xtask_step_add", "extra_tasks", tid, {"step": s["id"]})
        return _out(conn, r)


class StepSet(BaseModel):
    done: bool | None = None
    remove: bool = False
    files: list[chatfiles.FileIn] = Field(default_factory=list, max_length=MAX_FILES)


@router.post("/{tid}/steps/{sid}")
def step_set(tid: int, sid: int, b: StepSet, p: dict = Depends(active)):
    with db.pool.connection() as conn, conn.transaction():
        r = _mine(conn, tid, p)
        s = conn.execute("SELECT * FROM extra_task_steps WHERE id=%s AND task_id=%s AND status='active'", (sid, tid)).fetchone()
        if not s:
            raise HTTPException(404, "нет такого шага")
        if r["status"] != "work" and not (b.remove and r["status"] == "proposed"):
            raise HTTPException(409, "Отмечать шаги можно, когда задача в работе")
        if b.remove:
            conn.execute("UPDATE extra_task_steps SET status='cancelled' WHERE id=%s", (sid,))
        else:
            if r["person_id"] != p["id"]:
                raise HTTPException(403, "Шаги отмечает исполнитель")
            if b.files:
                if len(s["att_ids"]) + len(b.files) > MAX_FILES:
                    raise HTTPException(409, f"К шагу — до {MAX_FILES} файлов")
                conn.execute("UPDATE extra_task_steps SET att_ids = att_ids || %s::bigint[] WHERE id=%s", (_save(conn, p, b.files), sid))
            if b.done is not None and b.done != bool(s["done_at"]):
                conn.execute("UPDATE extra_task_steps SET done_at = CASE WHEN %s THEN now() END WHERE id=%s", (b.done, sid))
                _event(conn, tid, p, ("Сделан шаг: " if b.done else "Снята отметка с шага: ") + s["title"])
        db.audit(conn, p["id"], "xtask_step", "extra_tasks", tid, {"step": sid, "done": b.done, "remove": b.remove, "files": len(b.files)})
        return _out(conn, r)


class CommentIn(BaseModel):
    text: str = Field(default="", max_length=2000)
    files: list[chatfiles.FileIn] = Field(default_factory=list, max_length=MAX_FILES)
    client_uid: uuid.UUID


@router.post("/{tid}/comment")
def comment(tid: int, b: CommentIn, bg: BackgroundTasks, p: dict = Depends(active)):
    text = b.text.strip()
    if not text and not b.files:
        raise HTTPException(400, "Напиши комментарий или приложи фото")
    with db.pool.connection() as conn, conn.transaction():
        r = _mine(conn, tid, p)
        if r["status"] == "cancelled":
            raise HTTPException(409, "Задача отменена")
        if conn.execute("SELECT 1 FROM extra_task_feed WHERE client_uid=%s", (b.client_uid,)).fetchone():
            return _out(conn, r)
        att = _save(conn, p, b.files, b.client_uid)
        conn.execute("INSERT INTO extra_task_feed (task_id, person_id, kind, text, att_ids, client_uid) VALUES (%s,%s,'comment',%s,%s,%s)",
                     (tid, p["id"], text, att, b.client_uid))
        db.audit(conn, p["id"], "xtask_comment", "extra_tasks", tid, {"files": len(att)})
        body = f"\n{escape(text[:700])}" + (f"\n📎 файлов: {len(att)}" if att else "")
        if r["person_id"] == p["id"]:
            _tell_heads(conn, bg, tid, f"💬 <b>{escape(p['full_name'] or '')}</b> · «{escape(r['title'])}»{body}")
        else:
            bg.add_task(_send, r["tg_id"], f"💬 HEAD · «{escape(r['title'])}»{body}", [[_open_btn(tid)]])
        return _out(conn, r)


class DueIn(BaseModel):
    due: date
    note: str | None = Field(default=None, max_length=500)


@router.post("/{tid}/due")
def set_due(tid: int, b: DueIn, bg: BackgroundTasks, p: dict = Depends(active)):
    """HEAD меняет срок сразу. Исполнитель: пока HEAD не утвердил — сам, в работе — просит с причиной."""
    note = (b.note or "").strip()
    if b.due < _today():
        raise HTTPException(400, "Срок уже прошёл — выбери другую дату")
    with db.pool.connection() as conn, conn.transaction():
        r = _mine(conn, tid, p)
        if r["status"] not in ("proposed", "work"):
            raise HTTPException(409, "Срок меняется, пока задача не сдана")
        if b.due == r["due"]:
            raise HTTPException(400, "Это и есть текущий срок")
        if p["role_code"] == "head" or r["status"] == "proposed":
            row = conn.execute("UPDATE extra_tasks SET due=%s, due_asked=NULL, due_why=NULL WHERE id=%s RETURNING *", (b.due, tid)).fetchone()
            _event(conn, tid, p, f"Новый срок: {_dm(b.due)}")
            if r["person_id"] != p["id"]:
                bg.add_task(_send, r["tg_id"], f"📅 HEAD поменял срок: «{escape(r['title'])}» — до {_dm(b.due)}", [[_open_btn(tid)]])
        else:
            if len(note) < 3:
                raise HTTPException(400, "Напиши, почему нужен другой срок")
            row = conn.execute("UPDATE extra_tasks SET due_asked=%s, due_why=%s WHERE id=%s RETURNING *", (b.due, note, tid)).fetchone()
            _event(conn, tid, p, f"Просит перенести срок на {_dm(b.due)}: {note}")
            _tell_heads(conn, bg, tid, f"📅 <b>{escape(p['full_name'] or '')}</b> просит перенести срок\n<b>{escape(r['title'])}</b>"
                        + (f"\nСейчас: {_dm(r['due'])}" if r["due"] else "") + f"\nНовый: {_dm(b.due)}\nПричина: {escape(note)}",
                        [{"text": "✅ Перенести", "callback_data": f"xt_dy_{tid}_{b.due:%Y%m%d}"}, {"text": "✕ Нет", "callback_data": f"xt_dn_{tid}_{b.due:%Y%m%d}"}])
        db.audit(conn, p["id"], "xtask_due", "extra_tasks", tid, {"due": str(b.due), "asked": row["due_asked"] is not None})
        return _out(conn, row)


class DueDecide(BaseModel):
    ok: bool
    due: date      # какой именно перенос решаем: старая кнопка бота не утвердит новую просьбу


@router.post("/{tid}/due/decide")
def decide_due(tid: int, b: DueDecide, p: dict = Depends(require_head)):
    with db.pool.connection() as conn, conn.transaction():
        r = _row(conn, tid, lock=True)
        if r["due_asked"] is None or r["due_asked"] != b.due:
            raise HTTPException(409, "Эта просьба уже решена")
        row = conn.execute("UPDATE extra_tasks SET due = CASE WHEN %s THEN due_asked ELSE due END, due_asked=NULL, due_why=NULL WHERE id=%s RETURNING *",
                           (b.ok, tid)).fetchone()
        _event(conn, tid, p, f"Перенёс срок на {_dm(b.due)}" if b.ok else "Срок не перенёс")
        db.audit(conn, p["id"], "xtask_due_decide", "extra_tasks", tid, {"ok": b.ok, "due": str(b.due)})
        _send(r["tg_id"], f"📅 «{escape(r['title'])}»: " + (f"HEAD перенёс срок на {_dm(b.due)}" if b.ok else "HEAD оставил прежний срок"
              + (f", {_dm(r['due'])}" if r["due"] else "")), [[_open_btn(tid)]])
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
                            + " ORDER BY (x.status='done') DESC, (x.status='proposed') DESC, (x.due_asked IS NOT NULL) DESC, x.due NULLS LAST, x.id DESC LIMIT 200").fetchall()
        return {"items": _pack(conn, rows)}


class DecideIn(BaseModel):
    due: date | None = None     # «Беру в работу» — со сроком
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
            due = b.due or r["due"]
            if not due or due < _today():
                raise HTTPException(400, "Поставь срок — сегодня или позже")
            row = conn.execute("""UPDATE extra_tasks SET status='work', amount=%s, due=%s, head_note=%s, taken_at=now(), decided_by=%s WHERE id=%s RETURNING *""",
                               (b.amount, due, note, p["id"], tid)).fetchone()
            ev = f"Утвердил: {_rub(b.amount)}, срок {_dm(due)}" + (f". {note}" if note else "")
            msg = f"🧩 HEAD утвердил задачу «{escape(r['title'])}» — {_rub(b.amount)}, срок {_dm(due)}. Сделаешь — нажми «Готово» и приложи фото."
        elif b.action == "reject":
            if r["status"] != "proposed" or not note:
                raise HTTPException(400, "«Не берём» — у предложенного задания и с причиной")
            row = conn.execute("UPDATE extra_tasks SET status='rejected', head_note=%s, decided_by=%s WHERE id=%s RETURNING *", (note, p["id"], tid)).fetchone()
            ev = f"Не берём: {note}"
            msg = f"HEAD не взял задачу «{escape(r['title'])}»: {escape(note)}"
        elif b.action == "accept":
            if r["status"] != "done":
                raise HTTPException(400, "«Принять» — у задания на приёмке")
            amount = b.amount or r["amount"]
            now = datetime.now().astimezone()
            row = conn.execute("""UPDATE extra_tasks SET status='accepted', amount=%s, head_note=COALESCE(%s, head_note), accepted_at=%s, pay_ym=%s,
                                  decided_by=%s WHERE id=%s RETURNING *""", (amount, note, now, _ym(now), p["id"], tid)).fetchone()
            _to_payroll(conn, row, p)
            ev = f"Принял: {_rub(amount)} — в зарплату за {_ym(now)}" + (f". {note}" if note else "")
            msg = f"✅ HEAD принял задачу «{escape(r['title'])}». {_rub(amount)} — в зарплату за {_ym(now)}."
        else:
            if r["status"] != "done" or not note:
                raise HTTPException(400, "«Вернуть» — у задания на приёмке и с комментарием")
            row = conn.execute("UPDATE extra_tasks SET status='work', head_note=%s, returned_at=now() WHERE id=%s RETURNING *", (note, tid)).fetchone()
            ev = f"Вернул с правкой: {note}"
            msg = f"↩️ HEAD вернул задачу «{escape(r['title'])}» на доработку: {escape(note)}"
        _event(conn, tid, p, ev)
        db.audit(conn, p["id"], f"xtask_{b.action}", "extra_tasks", tid, {"amount": b.amount, "note": note})
        _send(r["tg_id"], msg, [[_open_btn(tid)]])
        return _out(conn, row)


def on_button(chat_id: int, data: str):
    """Кнопки бота HEAD: xt_ok_<id> — «Принять» готовое; xt_dy_/xt_dn_<id>_<ггггммдд> — перенести срок или нет."""
    import re
    m = re.fullmatch(r"xt_(?:(ok)_(\d+)|(dy|dn)_(\d+)_(\d{8}))", data or "")
    if not m:
        return None
    with db.pool.connection() as conn:
        me = conn.execute("SELECT * FROM people WHERE tg_id=%s AND status='active'", (chat_id,)).fetchone()
    if not me or me["role_code"] != "head":
        return ("Принимает только HEAD", None)
    try:
        if m[1]:
            r = decide(int(m[2]), DecideIn(action="accept"), me)
            return (f"Принято: {_rub(r['amount'])} — в ФОТ", None)
        d = datetime.strptime(m[5], "%Y%m%d").date()
        decide_due(int(m[4]), DueDecide(ok=m[3] == "dy", due=d), me)
        return (f"Срок перенесён на {_dm(d)}" if m[3] == "dy" else "Срок оставлен прежним", None)
    except HTTPException as e:
        return (str(e.detail)[:150], None)


def remind(now: datetime | None = None) -> int:
    """За день до срока — исполнителю; срок прошёл — ему и всем HEAD. По одному разу на каждый срок (notices), с 9:00."""
    from .finance import TZ
    now = (now or datetime.now(TZ)).astimezone(TZ)
    if not 9 <= now.hour < 21:
        return 0
    d, sent = now.date(), 0
    with db.pool.connection() as conn:
        rows = conn.execute("""SELECT x.id, x.title, x.due, x.person_id, pe.tg_id, pe.full_name FROM extra_tasks x JOIN people pe ON pe.id=x.person_id
                               WHERE x.status='work' AND pe.status='active' AND x.due <= %s ORDER BY x.id""", (d + timedelta(days=1),)).fetchall()
        heads = conn.execute("SELECT id, tg_id FROM people WHERE status='active' AND role_code='head' AND tg_id IS NOT NULL").fetchall()
        for r in rows:
            t = escape(r["title"])
            if r["due"] == d:
                continue
            if r["due"] > d:
                to = [(r["person_id"], r["tg_id"], f"⏳ Завтра срок задачи «{t}». Не успеваешь — попроси перенести срок в задаче.")]
            else:
                to = [(r["person_id"], r["tg_id"], f"❗ Срок задачи «{t}» был {_dm(r['due'])}. Сдай её или попроси перенести срок.")] \
                    + [(h["id"], h["tg_id"], f"❗ Просрочена задача «{t}» — {escape(r['full_name'] or '')}, срок был {_dm(r['due'])}.") for h in heads]
            key = f"xt:{r['id']}:{'eve' if r['due'] > d else 'late'}:{r['due']}"
            for pid, tg, text in to:
                if tg and conn.execute("INSERT INTO notices (person_id, key) VALUES (%s,%s) ON CONFLICT DO NOTHING RETURNING key", (pid, key)).fetchone():
                    conn.commit()
                    _send(tg, text, [[_open_btn(r["id"])]])
                    sent += 1
    return sent


def accruals(conn, ym: str) -> dict[int, list[tuple]]:
    """Принятые в месяце задания: person_id → [(сумма, строка, ref)] — в ФОТ (finance.compute)."""
    out: dict[int, list[tuple]] = {}
    for r in conn.execute("SELECT id, person_id, title, amount FROM extra_tasks WHERE status='accepted' AND pay_ym=%s ORDER BY id", (ym,)).fetchall():
        out.setdefault(r["person_id"], []).append((float(r["amount"]), _line(r), str(r["id"])))
    return out


def pending_count(conn) -> int:
    return conn.execute("SELECT count(*) AS n FROM extra_tasks WHERE status IN ('proposed','done') OR (status='work' AND due_asked IS NOT NULL)").fetchone()["n"]
