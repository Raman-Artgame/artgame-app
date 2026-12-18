"""Дизайн в карточке проекта (HEAD 14.11): на любой стадии сделки основной воронки, в т. ч. ушедшей сразу на «Выполнение».

- Сложность XS–XL: Главный дизайнер или HEAD; S–XL пишется в поле сделки «Сложность дизайна», XS — только в приложении (design_sizes).
- «+ Дизайн / правка / докидка»: кто делал, размер, что сделано, ссылка → HEAD «утверждаю» → единицы design.unit.<размер>
  дизайнеру в месяце утверждения (тот же счёт, что и «УТВЕРЖДЕНО» в воронке «Дизайн РК»).
"""
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from . import bx, bxw, db
from . import constants as consts
from .design import DESIGNERS, F_DESIGNER, F_SIZE, SIZE_ENUM, ENUM_SIZE, SIZES, unit_of
from .work import active

router = APIRouter(prefix="/api")
EDIT = {"lead_designer", "head"}
SEE_ROWS = {"lead_designer", "designer_asst", "head"}   # правки и единицы — дизайнерам и HEAD; эскиз в блоке видят все (HEAD 14.11)
KIND = {"design": "Дизайн проекта", "fix": "Правка / докидка"}


def can_edit(conn, p: dict, oid: int) -> bool:
    """Главный дизайнер и HEAD — любой проект; дизайнер — проект, где у него живое задание (Глеб 01.12: второй дизайнер
    и доли — прямо в задании до «Утверждено»)."""
    return p["role_code"] in EDIT or (p["role_code"] in DESIGNERS and bool(conn.execute(
        """SELECT 1 FROM design_tasks WHERE deal_id=%s AND designer_id=%s AND status='active'
           UNION ALL SELECT 1 FROM design_unit_shares s JOIN design_tasks t ON t.deal_id=s.deal_id AND t.status='active'
                     WHERE s.deal_id=%s AND s.person_id=%s""", (oid, p["id"], oid, p["id"])).fetchone()))


def _obj(conn, oid: int) -> dict:
    o = conn.execute("SELECT id, title FROM objects WHERE id=%s AND id<>0", (oid,)).fetchone()
    if not o:
        raise HTTPException(404, "Нет такого проекта")
    return o


def _rows(conn, oid: int) -> list[dict]:
    return conn.execute("""SELECT x.*, pe.full_name AS person_name, c.full_name AS by_name FROM design_extras x
                             JOIN people pe ON pe.id=x.person_id JOIN people c ON c.id=x.created_by
                            WHERE x.object_id=%s AND x.status<>'cancelled' ORDER BY x.id""", (oid,)).fetchall()


@router.get("/design/object/{oid}")
def get(oid: int, p: dict = Depends(active)):
    with db.pool.connection() as conn:
        _obj(conn, oid)
        local = conn.execute("SELECT size FROM design_sizes WHERE deal_id=%s", (oid,)).fetchone()
        size = (local or {}).get("size")
        try:
            d = bx.read("crm.deal.get", {"id": oid})
            d = (d.get("result", d) if isinstance(d, dict) else {}) or {}
        except Exception:  # noqa: BLE001 — Битрикс недоступен: размер и дизайнера из сделки просто не показываем
            d = {}
        size = size or ENUM_SIZE.get(str(d.get(F_SIZE) or ""))
        v = consts.latest(conn)
        edit = can_edit(conn, p, oid)
        team = conn.execute("SELECT id, full_name FROM people WHERE status='active' AND role_code = ANY(%s) ORDER BY full_name",
                            (sorted(DESIGNERS),)).fetchall() if edit else []
        return {"size": size, "rows": _rows(conn, oid) if p["role_code"] in SEE_ROWS else [], "can_edit": p["role_code"] in EDIT,
                "can_designers": edit, "can_decide": p["role_code"] == "head",
                "sizes": [{"code": s, "units": unit_of(v, s)} for s in SIZES], "team": team,
                "designers": designers(conn, oid, d.get(F_DESIGNER)), "unit_total": unit_of(v, size),
                "unit_got": bool(conn.execute("SELECT 1 FROM design_units WHERE deal_id=%s AND status='active'", (oid,)).fetchone())}


def designers(conn, oid: int, bx_user=None) -> list[dict]:
    """Дизайнер проекта и второй дизайнер с долями (HEAD 30.11). Долей нет — дизайнер проекта тот, кому засчитана единица,
    иначе тот, кто стоит в поле дизайнера сделки; доля 1."""
    rows = conn.execute("""SELECT s.person_id AS id, pe.full_name, s.share, s.lead FROM design_unit_shares s JOIN people pe ON pe.id=s.person_id
                           WHERE s.deal_id=%s ORDER BY s.lead DESC, s.person_id""", (oid,)).fetchall()
    if rows:
        return [{"id": r["id"], "full_name": r["full_name"], "share": float(r["share"]), "lead": r["lead"]} for r in rows]
    r = conn.execute("""SELECT pe.id, pe.full_name FROM design_units u JOIN people pe ON pe.id=u.person_id WHERE u.deal_id=%s""", (oid,)).fetchone()
    if not r and int(bx_user or 0):
        r = conn.execute("SELECT id, full_name FROM people WHERE bitrix_user_id=%s AND status='active' ORDER BY id LIMIT 1", (int(bx_user),)).fetchone()
    return [{"id": r["id"], "full_name": r["full_name"], "share": 1.0, "lead": True}] if r else []


class DesignersIn(BaseModel):
    lead: int                                       # дизайнер проекта: ведёт задачу и делает итоговые макеты
    second: int | None = None                       # второй дизайнер (например, довёл эскизы и готовил файлы художникам)
    lead_share: float = Field(default=0.5, gt=0, lt=1)   # доля дизайнера проекта, если дизайнеров двое; по умолчанию пополам


@router.post("/design/object/{oid}/designers")
def set_designers(oid: int, b: DesignersIn, p: dict = Depends(active)):
    """Главный дизайнер или HEAD: кто дизайнер проекта и делится ли единица со вторым. Единица проекта идёт по долям
    (Кабинет, ФОТ). Дизайнер проекта пишется и в поле «Дизайнер» сделки — по нему единица заводится, когда проект ушёл в работу."""
    if b.second == b.lead:
        raise HTTPException(400, "Второй дизайнер — другой человек")
    ids = [b.lead] + ([b.second] if b.second else [])
    share = round(b.lead_share, 4) if b.second else 1.0
    with db.pool.connection() as conn, conn.transaction():
        _obj(conn, oid)
        if not can_edit(conn, p, oid):
            raise HTTPException(403, "Дизайнеров проекта ставят Главный дизайнер, HEAD и дизайнер задания")
        ok = conn.execute("SELECT id, full_name, bitrix_user_id FROM people WHERE id = ANY(%s) AND status='active' AND role_code = ANY(%s)",
                          (ids, sorted(DESIGNERS))).fetchall()
        if len(ok) != len(ids):
            raise HTTPException(400, "Дизайнеры проекта — действующие дизайнеры")
        lead = next(r for r in ok if r["id"] == b.lead)
        conn.execute("DELETE FROM design_unit_shares WHERE deal_id=%s", (oid,))
        conn.execute("INSERT INTO design_unit_shares (deal_id, person_id, share, lead, set_by) VALUES (%s,%s,%s,true,%s)", (oid, b.lead, share, p["id"]))
        if b.second:
            conn.execute("INSERT INTO design_unit_shares (deal_id, person_id, share, lead, set_by) VALUES (%s,%s,%s,false,%s)",
                         (oid, b.second, round(1 - share, 4), p["id"]))
        conn.execute("UPDATE design_units SET person_id=%s, bitrix_user_id=coalesce(%s, bitrix_user_id) WHERE deal_id=%s",
                     (b.lead, lead["bitrix_user_id"], oid))
        # HEAD 03.12: верхний выбор «Дизайнер» в задании убран — дизайнер проекта и есть исполнитель живых заданий сделки
        conn.execute("""UPDATE design_tasks SET designer_id=%s, updated_at=now()
                        WHERE deal_id=%s AND status='active' AND designer_id IS DISTINCT FROM %s""", (b.lead, oid, b.lead))
        db.audit(conn, p["id"], "design_designers", "objects", oid, {"lead": b.lead, "second": b.second, "lead_share": share})
        out = designers(conn, oid)
    res = "local"
    if lead["bitrix_user_id"] and bxw.enabled():
        names = " и ".join(f"{r['full_name']} {round((share if r['id'] == b.lead else 1 - share) * 100):g}%" for r in sorted(ok, key=lambda r: r["id"] != b.lead))
        try:
            bxw.CALL("crm.deal.update", {"id": oid, "fields": {F_DESIGNER: lead["bitrix_user_id"]}})
            bxw.CALL("crm.timeline.comment.add", {"fields": {"ENTITY_ID": oid, "ENTITY_TYPE": "deal",
                                                             "COMMENT": f"{p['full_name']} (приложение): дизайнер проекта {lead['full_name']}"
                                                                        + (f"; единицы: {names}" if b.second else "")}})
            bx._cache.clear()
            res = "ok"
        except Exception as ex:  # noqa: BLE001
            res = "error: " + str(ex)[:200]
    return {"ok": True, "designers": out, "bx": res}


class SizeIn(BaseModel):
    size: str


@router.post("/design/object/{oid}/size")
def set_size(oid: int, b: SizeIn, p: dict = Depends(active)):
    if p["role_code"] not in EDIT:
        raise HTTPException(403, "Сложность ставят Главный дизайнер и HEAD")
    if b.size not in SIZES:
        raise HTTPException(400, "Размер: XS, S, M, L или XL")
    with db.pool.connection() as conn, conn.transaction():
        _obj(conn, oid)
        conn.execute("""INSERT INTO design_sizes (deal_id, size, set_by) VALUES (%s,%s,%s)
                        ON CONFLICT (deal_id) DO UPDATE SET size=EXCLUDED.size, set_by=EXCLUDED.set_by, set_at=now()""", (oid, b.size, p["id"]))
        db.audit(conn, p["id"], "design_size", "objects", oid, {"size": b.size})
    res = "local"
    if b.size in SIZE_ENUM and bxw.enabled():   # XS в Битриксе нет — только в приложении
        try:
            bxw.CALL("crm.deal.update", {"id": oid, "fields": {F_SIZE: SIZE_ENUM[b.size]}})
            bxw.CALL("crm.timeline.comment.add", {"fields": {"ENTITY_ID": oid, "ENTITY_TYPE": "deal",
                                                             "COMMENT": f"{p['full_name']} (приложение): сложность дизайна {b.size.upper()}"}})
            bx._cache.clear()
            res = "ok"
        except Exception as ex:  # noqa: BLE001
            res = "error: " + str(ex)[:200]
    return {"ok": True, "bx": res}


class ExtraIn(BaseModel):
    kind: str
    size: str
    person_id: int
    note: str = Field(min_length=3, max_length=500)
    url: str | None = Field(default=None, max_length=500)


@router.post("/design/object/{oid}/extra")
def add(oid: int, b: ExtraIn, p: dict = Depends(active)):
    if p["role_code"] not in EDIT:
        raise HTTPException(403, "Вносят Главный дизайнер и HEAD")
    if b.kind not in KIND or b.size not in SIZES:
        raise HTTPException(400, "bad kind/size")
    with db.pool.connection() as conn, conn.transaction():
        o = _obj(conn, oid)
        if not conn.execute("SELECT 1 FROM people WHERE id=%s AND status='active' AND role_code = ANY(%s)", (b.person_id, sorted(DESIGNERS))).fetchone():
            raise HTTPException(400, "Исполнитель — дизайнер")
        row = conn.execute("""INSERT INTO design_extras (object_id, person_id, kind, size, note, url, created_by)
                              VALUES (%s,%s,%s,%s,%s,%s,%s) RETURNING id""",
                           (oid, b.person_id, b.kind, b.size, b.note.strip(), (b.url or "").strip() or None, p["id"])).fetchone()
        if p["role_code"] == "head":   # внёс сам HEAD — сразу утверждено
            _decide(conn, row["id"], p, True, None)
        db.audit(conn, p["id"], "design_extra_add", "design_extras", row["id"], b.model_dump())
        head = conn.execute("SELECT tg_id FROM people WHERE role_code='head' AND status='active' ORDER BY id LIMIT 1").fetchone()
    if p["role_code"] != "head":
        try:
            from . import notify
            if head and head.get("tg_id"):
                notify.SEND(head["tg_id"], f"Дизайн на утверждение: {KIND[b.kind].lower()} {b.size.upper()} — №{oid} {o['title']}. "
                                           "Приложение → «Дизайн» → «Единицы».")
        except Exception as e:  # noqa: BLE001
            print("design extra notify:", e)
    return {"ok": True, "id": row["id"]}


def _decide(conn, xid: int, p: dict, ok: bool, reason: str | None) -> None:
    x = conn.execute("SELECT * FROM design_extras WHERE id=%s FOR UPDATE", (xid,)).fetchone()
    if not x or x["status"] != "sent":
        raise HTTPException(409, "Уже решено")
    units = unit_of(consts.latest(conn), x["size"]) if ok else 0
    conn.execute("UPDATE design_extras SET status=%s, units=%s, decided_by=%s, decided_at=now(), reason=%s WHERE id=%s",
                 ("approved" if ok else "returned", units, p["id"], reason, xid))


class DecideIn(BaseModel):
    approve: bool
    reason: str | None = Field(default=None, max_length=300)


@router.post("/design/extra/{xid}/decide")
def decide(xid: int, b: DecideIn, p: dict = Depends(active)):
    if p["role_code"] != "head":
        raise HTTPException(403, "Утверждает HEAD")
    if not b.approve and not (b.reason or "").strip():
        raise HTTPException(400, "Напишите, что не так")
    with db.pool.connection() as conn, conn.transaction():
        _decide(conn, xid, p, b.approve, b.reason)
        db.audit(conn, p["id"], "design_extra_" + ("approved" if b.approve else "returned"), "design_extras", xid, b.model_dump())
    return {"ok": True}


@router.post("/design/extra/{xid}/cancel")
def cancel(xid: int, p: dict = Depends(active)):
    if p["role_code"] not in EDIT:
        raise HTTPException(403)
    with db.pool.connection() as conn, conn.transaction():
        if not conn.execute("""UPDATE design_extras SET status='cancelled' WHERE id=%s AND (status IN ('sent','returned') OR %s)
                               RETURNING id""", (xid, p["role_code"] == "head")).fetchone():
            raise HTTPException(409, "Утверждённое снимает только HEAD")
        db.audit(conn, p["id"], "design_extra_cancel", "design_extras", xid)
    return {"ok": True}


def pending(conn) -> list[dict]:
    return conn.execute("""SELECT x.*, pe.full_name AS person_name, o.title AS object_title FROM design_extras x
                             JOIN people pe ON pe.id=x.person_id JOIN objects o ON o.id=x.object_id
                            WHERE x.status='sent' ORDER BY x.id""").fetchall()


def month_rows(conn, start, end, person_id: int | None = None) -> list[dict]:
    cond, args = ("", []) if person_id is None else (" AND x.person_id=%s", [person_id])
    return conn.execute(f"""SELECT x.*, pe.full_name AS person_name, o.title AS object_title FROM design_extras x
                              JOIN people pe ON pe.id=x.person_id JOIN objects o ON o.id=x.object_id
                             WHERE x.status='approved' AND x.decided_at >= %s AND x.decided_at < %s{cond} ORDER BY x.decided_at""",
                        [start, end, *args]).fetchall()
