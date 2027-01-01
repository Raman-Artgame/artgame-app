"""Перенос смены на другой объект (HEAD 14.11: в 1611 УйДомДонер оказались смены и фото других объектов —
в «Прошлой смене» объект стоял первым по умолчанию). Только HEAD. Смена, её фото «до/после» и все фото смены
переходят на выбранный объект: в базе и на Диске (файл переезжает в «МЕДИА / Отчёты» нужной сделки). Ничего не удаляется.
"""
import sys

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from psycopg.types.json import Jsonb
from pydantic import BaseModel

from . import db, drive, sync_objects
from .deps import require_head
from .work import is_trip

router = APIRouter(prefix="/api")


SHOP0 = "Без объекта / Мастерская"


class MoveIn(BaseModel):
    object_id: int


@router.get("/head/move-targets")
def targets(p: dict = Depends(require_head)):
    with db.pool.connection() as conn:
        # HEAD 15.11: «оставь только актуальные проекты, которые в выполнении и оплатах» — стадии sync_objects.ACTIVE
        rows = conn.execute("""SELECT id, title, city FROM objects WHERE id<>0 AND closed_at IS NULL AND bitrix_stage = ANY(%s)
                               ORDER BY (bitrix_stage = %s) DESC, id DESC""", (list(sync_objects.ACTIVE), sync_objects.WORK)).fetchall()
    # HEAD 15.11 (Асель): работала не на объекте — смену переносят в «Без объекта / Мастерская» (object_id 0)
    return [{"id": 0, "title": SHOP0, "city": None}, *rows]


def _move_files(obj: dict, ids: list[str]) -> None:
    try:
        d = drive.Drive()
        with db.pool.connection() as conn:
            parent = drive.folder_of(conn, obj, "photo", d)
        for fid in ids:
            d.move(fid, parent)
    except Exception as e:  # noqa: BLE001 — в базе уже перенесено; на Диске можно повторить кнопкой ещё раз
        print("shift move drive:", e, file=sys.stderr)


def move_shift(conn, p: dict, sid: int, object_id: int) -> tuple[dict, list[str]]:
    """Смена (и все её фото) — на другой объект в базе. Возвращает объект и id файлов на Диске для переноса в фоне."""
    s = conn.execute("SELECT * FROM shifts WHERE id=%s FOR UPDATE", (sid,)).fetchone()
    if not s or s["status"] == "cancelled":
        raise HTTPException(404, "Смена не найдена")
    o = conn.execute("SELECT * FROM objects WHERE id=%s", (object_id,)).fetchone()
    if not o:
        raise HTTPException(404, "Нет такого объекта")
    if s["object_id"] == object_id:
        raise HTTPException(400, "Смена уже на этом объекте")
    if o["closed_at"] and object_id != 0:
        raise HTTPException(409, "Этот проект уже закрыт — смены на него не вносятся")
    trip = object_id != 0 and is_trip(conn, s["person_id"], object_id)
    if s["kind"] == "road" and not trip:   # HEAD 21.12 (Кай: дорога записана на Косшы, а была в Экибастуз) — дорогу только на командировочный
        raise HTTPException(400, "Дорога считается только на командировочный объект — этот не командировочный")
    files = conn.execute("""SELECT id, drive_id FROM files WHERE id = ANY(
                              SELECT unnest(ARRAY[%s::bigint, %s::bigint]) UNION SELECT file_id FROM shift_photos WHERE shift_id=%s)""",
                         (s["photo_before"], s["photo_after"], sid)).fetchall()
    conn.execute("UPDATE shifts SET object_id=%s, trip=%s WHERE id=%s", (object_id, trip, sid))
    if files:
        conn.execute("UPDATE files SET object_id=%s WHERE id = ANY(%s)", (object_id, [f["id"] for f in files]))
    # обращение по этой смене, которое ещё ждёт решения, — показываем уже с новым объектом
    conn.execute("UPDATE appeals SET object_id=%s WHERE kind='shift_fix' AND target_id=%s AND status='submitted'", (object_id, sid))
    db.audit(conn, p["id"], "shift_move", "shifts", sid, {"from": s["object_id"], "to": object_id, "files": [f["id"] for f in files]})
    return o, [f["drive_id"] for f in files if f["drive_id"]]


@router.post("/shifts/{sid}/move")
def move(sid: int, b: MoveIn, bg: BackgroundTasks, p: dict = Depends(require_head)):
    with db.pool.connection() as conn, conn.transaction():
        o, ids = move_shift(conn, p, sid, b.object_id)
    if ids and b.object_id != 0:   # без объекта папки сделки нет — на Диске фото остаются, где были
        bg.add_task(_move_files, o, ids)
    return {"ok": True, "files": len(ids), "object_id": b.object_id, "object_title": SHOP0 if b.object_id == 0 else o["title"]}


# ---------- фото с объекта не на том объекте (HEAD 14.11: в 1611 фото добавляли через «Добавить фото с объекта», без смены) ----------

class FileMoveIn(BaseModel):
    object_id: int
    same_day: bool = False   # и все фото этого человека на этом объекте за тот же день


@router.post("/files/{fid}/move")
def move_file(fid: int, b: FileMoveIn, bg: BackgroundTasks, p: dict = Depends(require_head)):
    with db.pool.connection() as conn, conn.transaction():
        f = conn.execute("SELECT * FROM files WHERE id=%s AND kind IN ('photo','media') AND status='ready'", (fid,)).fetchone()
        if not f:
            raise HTTPException(404, "Фото не найдено")
        if b.object_id == 0 or b.object_id == f["object_id"]:
            raise HTTPException(400, "Выберите другой объект")
        o = conn.execute("SELECT * FROM objects WHERE id=%s", (b.object_id,)).fetchone()
        if not o:
            raise HTTPException(404, "Нет такого объекта")
        if o["closed_at"] and b.object_id != 0:
            raise HTTPException(409, "Этот проект уже закрыт")
        rows = [f]
        if b.same_day:
            rows = conn.execute("""SELECT * FROM files WHERE object_id=%s AND uploaded_by=%s AND kind IN ('photo','media') AND status='ready'
                                   AND (created_at AT TIME ZONE 'Asia/Almaty')::date = (%s AT TIME ZONE 'Asia/Almaty')::date""",
                                (f["object_id"], f["uploaded_by"], f["created_at"])).fetchall()
        ids = [r["id"] for r in rows]
        linked = conn.execute("""SELECT DISTINCT s.id FROM shifts s LEFT JOIN shift_photos sp ON sp.shift_id=s.id
                                 WHERE s.status<>'cancelled' AND (s.photo_before = ANY(%s) OR s.photo_after = ANY(%s) OR sp.file_id = ANY(%s))""",
                              (ids, ids, ids)).fetchall()
        if linked:
            raise HTTPException(409, "Это фото смены — перенесите смену целиком: «Вся история проекта» → «Перенести на другой объект»")
        conn.execute("UPDATE files SET object_id=%s WHERE id = ANY(%s)", (b.object_id, ids))
        db.audit(conn, p["id"], "file_move", "files", fid, {"from": f["object_id"], "to": b.object_id, "files": ids})
    drv = [r["drive_id"] for r in rows if r["drive_id"]]
    if drv:
        bg.add_task(_move_files, o, drv)
    return {"ok": True, "files": len(ids), "object_id": b.object_id, "object_title": o["title"]}


# ---------- расход не на том проекте (HEAD 08.12: Маликов, 20.11 записал на «Каллиграфия доработка», а был на «Школа Косшы») ----------
# Только HEAD, кнопкой. Расход любого статуса (на проверке, принят, отклонён) переходит на выбранный проект, его чек — в
# «РАСХОДЫ ЧЕКИ» новой сделки. Сумма, статус и выплата не меняются. История — в журнале действий: кто, когда, откуда, куда.
# Обращение «ошибка в расходе / не внёс расход» на проверке — переносится вместе с расходом (или само, если расхода ещё нет).

NOT_PROJECT = ("stock", "canvas", "sales")   # склад, мастерская холстов, отдел продаж — у таких трат проекта нет


def _move_receipt(obj: dict, drive_id: str) -> None:
    try:
        d = drive.Drive()
        with db.pool.connection() as conn:
            folder, _ = drive.receipt_folder(conn, d, "", obj["id"])
        d.move(drive_id, folder)
    except Exception as e:  # noqa: BLE001 — в базе уже перенесено; чек на Диске остался в старой папке, ссылка работает
        print("expense move drive:", e, file=sys.stderr)


def _target(conn, object_id: int) -> dict:
    o = conn.execute("SELECT * FROM objects WHERE id=%s", (object_id,)).fetchone()
    if not o:
        raise HTTPException(404, "Нет такого проекта")
    if o["closed_at"] and object_id != 0:
        raise HTTPException(409, "Этот проект уже закрыт — расходы на него не вносятся")
    return o


def moves_of(conn, ids: list[int], action: str = "expense_move", entity: str = "expenses") -> dict[int, list[dict]]:
    """История переносов расходов: {expense_id: [{from, from_title, to, to_title, by, at}]} — по журналу действий."""
    if not ids:
        return {}
    rows = conn.execute("""SELECT a.entity_id, a.at, a.data, pe.full_name AS by_name, f.title AS from_title, t.title AS to_title
                           FROM audit_log a LEFT JOIN people pe ON pe.id=a.person_id
                           LEFT JOIN objects f ON f.id = (a.data->>'from')::bigint LEFT JOIN objects t ON t.id = (a.data->>'to')::bigint
                           WHERE a.action=%s AND a.entity=%s AND a.entity_id = ANY(%s) ORDER BY a.at""",
                        (action, entity, [str(i) for i in ids])).fetchall()
    out: dict[int, list[dict]] = {}
    for r in rows:
        d = r["data"] or {}
        out.setdefault(int(r["entity_id"]), []).append({
            "from": d.get("from"), "from_title": SHOP0 if d.get("from") == 0 else r["from_title"],
            "to": d.get("to"), "to_title": SHOP0 if d.get("to") == 0 else r["to_title"], "by": r["by_name"], "at": r["at"]})
    return out


def attach_moves(conn, rows: list[dict], key: str = "id") -> list[dict]:
    m = moves_of(conn, [r[key] for r in rows if r.get(key)])
    for r in rows:
        r["moves"] = m.get(r.get(key), [])
    return rows


def _move_expense(conn, p: dict, eid: int, object_id: int) -> tuple[dict, dict, str | None]:
    e = conn.execute("""SELECT e.*, c.article FROM expenses e LEFT JOIN expense_categories c ON c.code=e.category
                        WHERE e.id=%s FOR UPDATE OF e""", (eid,)).fetchone()
    if not e or e["status"] == "cancelled":
        raise HTTPException(404, "Расход не найден")
    if e["article"] in NOT_PROJECT:
        raise HTTPException(400, "Это трата склада, мастерской или отдела продаж — у неё нет проекта")
    if e["object_id"] == object_id:
        raise HTTPException(400, "Расход уже на этом проекте")
    o = _target(conn, object_id)
    conn.execute("UPDATE expenses SET object_id=%s WHERE id=%s", (object_id, eid))
    drive_id = None
    if e["receipt_file_id"]:
        f = conn.execute("UPDATE files SET object_id=%s WHERE id=%s RETURNING drive_id", (object_id, e["receipt_file_id"])).fetchone()
        drive_id = f and f["drive_id"]
    # обращение по этому расходу, которое ещё ждёт решения, — показываем уже с новым проектом
    conn.execute("UPDATE appeals SET object_id=%s WHERE kind='expense_fix' AND target_id=%s AND status='submitted'", (object_id, eid))
    db.audit(conn, p["id"], "expense_move", "expenses", eid, {"from": e["object_id"], "to": object_id})
    return e, o, drive_id


@router.post("/expenses/{eid}/move")
def move_expense(eid: int, b: MoveIn, bg: BackgroundTasks, p: dict = Depends(require_head)):
    with db.pool.connection() as conn, conn.transaction():
        _e, o, drive_id = _move_expense(conn, p, eid, b.object_id)
        moves = moves_of(conn, [eid]).get(eid, [])
    if drive_id and b.object_id != 0:   # без проекта папки сделки нет — чек остаётся, где был
        bg.add_task(_move_receipt, o, drive_id)
    return {"ok": True, "object_id": b.object_id, "object_title": SHOP0 if b.object_id == 0 else o["title"], "moves": moves}


@router.post("/appeals/{aid}/move")
def move_appeal(aid: int, b: MoveIn, bg: BackgroundTasks, p: dict = Depends(require_head)):
    """Обращение на проверке не на том проекте. «Ошибка в расходе / смене» — переносим саму запись (смену — с фото);
    «не внёс расход / смену» — запись появится уже на нужном проекте (чек и фото переезжают сразу)."""
    drive_id, pics = None, []
    with db.pool.connection() as conn, conn.transaction():
        a = conn.execute("SELECT * FROM appeals WHERE id=%s AND status='submitted' FOR UPDATE", (aid,)).fetchone()
        if not a:
            raise HTTPException(404, "Обращение на проверке не найдено")
        x = a["data"] or {}
        if a["kind"] == "expense_fix":
            _e, o, drive_id = _move_expense(conn, p, a["target_id"], b.object_id)
        elif a["kind"] == "shift_fix":   # HEAD 21.12: «ошибка в смене» — объект тоже можно поправить
            if b.object_id == 0:
                raise HTTPException(400, "Выберите объект")
            o, pics = move_shift(conn, p, a["target_id"], b.object_id)
            if "object_id" in x:   # сотрудник просил другой объект — HEAD решил сам, просьба больше не нужна
                old = dict(a["old"] or {})
                old.pop("object_id", None)
                x = dict(x)
                x.pop("object_id")
                conn.execute("UPDATE appeals SET data=%s, old=%s WHERE id=%s", (Jsonb(x), Jsonb(old), aid))
        else:
            if a["object_id"] == b.object_id:
                raise HTTPException(400, "Обращение уже на этом проекте")
            if a["kind"] == "shift_late":
                if b.object_id == 0 or x.get("workshop"):
                    raise HTTPException(400, "Смена мастерской — без проекта")
                o = conn.execute("SELECT * FROM objects WHERE id=%s", (b.object_id,)).fetchone()
                if not o:
                    raise HTTPException(404, "Нет такого объекта")
                if o["closed_at"]:
                    raise HTTPException(409, "Этот проект уже закрыт — смены на него не вносятся")
                ids = [i for i in [x.get("photo_id"), *(x.get("photo_ids") or [])] if i]
                if ids:
                    pics = [r["drive_id"] for r in conn.execute("UPDATE files SET object_id=%s WHERE id = ANY(%s) RETURNING drive_id",
                                                                 (b.object_id, ids)).fetchall() if r["drive_id"]]
            else:
                o = _target(conn, b.object_id)
                fid = x.get("receipt_file_id")
                if fid:
                    f = conn.execute("UPDATE files SET object_id=%s WHERE id=%s RETURNING drive_id", (b.object_id, fid)).fetchone()
                    drive_id = f and f["drive_id"]
            conn.execute("UPDATE appeals SET object_id=%s WHERE id=%s", (b.object_id, aid))
            db.audit(conn, p["id"], "appeal_move", "appeals", aid, {"from": a["object_id"], "to": b.object_id})
    if drive_id and b.object_id != 0:
        bg.add_task(_move_receipt, o, drive_id)
    if pics:
        bg.add_task(_move_files, o, pics)
    return {"ok": True, "object_id": b.object_id, "object_title": SHOP0 if b.object_id == 0 else o["title"]}
