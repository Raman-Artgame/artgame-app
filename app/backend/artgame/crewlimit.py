"""Лимит людей на объекте (HEAD 30.11: «Давай сейчас лимитом людей займёмся… давай делаем»).

Руками лимит никто не ставит: это «состав по норме», который приложение считает по площади и сложности из norm.* в «Значениях»
и фиксирует в «Клиент согласовал КП» (kp_agreed.data.crew / shifts); если КП ещё не согласовано — из последнего расчёта сделки.
Куратор ГИП набирает команду в пределах лимита; сверх — «Нужно больше» с причиной, HEAD одобряет или отказывает на Пульте,
одобренное прибавляется к лимиту этого объекта. HEAD ставит людей без лимита. Нормы нет — лимита нет, ничего не блокируем.
Смены не блокируются: перерасход смен только виден (карточка проекта, Пульт).
"""
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from . import bx
from . import constants as consts
from . import db
from .work import active

router = APIRouter(prefix="/api")


# HEAD 01.12: «смены считай по часам 10 часов из значений, если человек приезжал по пару часов это же не 3 смены».
# Факт смен = сумма часов ÷ shift.hours из «Значений»; открытая смена — по сей час (не больше 48 ч, как и запись смены).
HOURS = "extract(epoch FROM least(coalesce({a}ended_at, now()), {a}started_at + interval '48 hours') - {a}started_at) / 3600.0"


def shift_len(conn) -> float:
    return float(consts.latest(conn).get("shift.hours") or 10)


def as_shifts(hours, per: float) -> float:
    return round(float(hours or 0) / per, 1)


def _g(x) -> str:
    return f"{x:g}".replace(".", ",")


def _num(x) -> float:
    try:
        return float(x or 0)
    except (TypeError, ValueError):
        return 0.0


def norm(conn, oid: int) -> dict:
    """Состав и смены по норме: согласованное КП, иначе последний расчёт сделки."""
    r = conn.execute("SELECT data FROM kp_agreed WHERE deal_id=%s AND undone_at IS NULL", (oid,)).fetchone()
    d = (r and r["data"]) or {}
    if not _num(d.get("crew")):
        c = conn.execute("SELECT data FROM deal_calc WHERE deal_id=%s", (oid,)).fetchone()
        d = (((c and c["data"]) or {}).get("out") or {}).get("norm") or d
    return {"crew": int(_num(d.get("crew"))), "shifts": bx.norm_shifts(d.get("shifts"))}   # не меньше 1 смены (HEAD 01.12)


def state(conn, oid: int) -> dict:
    n = norm(conn, oid)
    extra = conn.execute("SELECT coalesce(sum(n), 0) AS n FROM crew_more WHERE object_id=%s AND status='approved'", (oid,)).fetchone()["n"]
    used = conn.execute("""SELECT count(*) AS n FROM object_crew c JOIN people pe ON pe.id=c.person_id
                           WHERE c.object_id=%s AND pe.status='active'""", (oid,)).fetchone()["n"]
    hours = float(conn.execute(f"SELECT coalesce(sum({HOURS.format(a='')}), 0) AS h FROM shifts WHERE object_id=%s AND status <> 'rejected'",
                               (oid,)).fetchone()["h"])
    per = shift_len(conn)
    done = as_shifts(hours, per)
    ask = conn.execute("""SELECT m.id, m.n, m.reason, m.created_at, pe.full_name AS by FROM crew_more m JOIN people pe ON pe.id=m.by_id
                          WHERE m.object_id=%s AND m.status='pending'""", (oid,)).fetchone()
    last = conn.execute("""SELECT m.status, m.n, m.note, m.decided_at FROM crew_more m
                           WHERE m.object_id=%s AND m.status<>'pending' ORDER BY m.decided_at DESC LIMIT 1""", (oid,)).fetchone()
    limit = n["crew"] + int(extra) if n["crew"] else None
    return {"limit": limit, "norm": n["crew"] or None, "extra": int(extra), "used": int(used),
            "free": None if limit is None else max(0, limit - int(used)),
            "shifts": {"norm": n["shifts"] or None, "done": done, "hours": round(hours, 1), "per": per, "over": bool(n["shifts"]) and done > n["shifts"]},
            "ask": ask, "last": last}


def is_head(p: dict) -> bool:
    return p["role_code"] == "head" and not p.get("_view_as")


def check_add(conn, p: dict, oid: int, n: int = 1) -> None:
    """Можно ли поставить ещё n человек. HEAD лимит не держит."""
    if is_head(p):
        return
    conn.execute("SELECT pg_advisory_xact_lock(%s)", (7_300_000_000 + oid,))   # двое кураторов одновременно лимит не обойдут
    s = state(conn, oid)
    if s["limit"] is not None and s["used"] + n > s["limit"]:
        raise HTTPException(409, f"Лимит людей на объекте: {s['limit']}, уже стоит {s['used']}. Нужно больше — кнопка «Нужно больше», решит HEAD.")


class MoreIn(BaseModel):
    n: int = Field(ge=1, le=10)
    reason: str = Field(min_length=5, max_length=300)


@router.post("/objects/{oid}/crew-more")
def more(oid: int, b: MoreIn, p: dict = Depends(active)):
    from .gip import can_crew
    with db.pool.connection() as conn, conn.transaction():
        if not can_crew(conn, p, oid):
            raise HTTPException(403, "Людей сверх лимита просит куратор ГИП этого объекта")
        o = conn.execute("SELECT id, title FROM objects WHERE id=%s", (oid,)).fetchone()
        if not o:
            raise HTTPException(404, "Нет такого объекта")
        if conn.execute("SELECT 1 FROM crew_more WHERE object_id=%s AND status='pending'", (oid,)).fetchone():
            raise HTTPException(409, "Запрос уже у HEAD — дождитесь решения")
        r = conn.execute("INSERT INTO crew_more (object_id, n, reason, by_id) VALUES (%s,%s,%s,%s) RETURNING id",
                         (oid, b.n, b.reason.strip(), p["id"])).fetchone()
        db.audit(conn, p["id"], "crew_more_ask", "objects", oid, {"n": b.n, "reason": b.reason.strip()})
        s = state(conn, oid)
        heads = conn.execute("SELECT tg_id FROM people WHERE status='active' AND role_code='head' AND tg_id IS NOT NULL").fetchall()
    from .gip import _send
    for h in heads:
        _send(h["tg_id"], f"👥 № {oid} «{o['title']}»: {p['full_name']} просит ещё {b.n} чел. сверх лимита ({s['limit'] or '—'}). "
                          f"Причина: {b.reason.strip()}. Решение — на Пульте.")
    return {"id": r["id"], "limit": s}


def pending(conn) -> list[dict]:
    rows = conn.execute("""SELECT m.id, m.object_id, o.title, m.n, m.reason, m.created_at, pe.full_name AS by
                           FROM crew_more m JOIN objects o ON o.id=m.object_id JOIN people pe ON pe.id=m.by_id
                           WHERE m.status='pending' ORDER BY m.created_at""").fetchall()
    out = []
    for r in rows:
        s = state(conn, r["object_id"])
        out.append({**r, "limit": s["limit"], "used": s["used"], "shifts": s["shifts"]})
    return out


def shifts_over(conn) -> list[dict]:
    """Объекты, где отработанных смен больше нормы (HEAD 30.11) — смены не блокируем; HEAD 01.12: принять или спросить куратора ГИП."""
    out, per = [], shift_len(conn)
    for o in conn.execute(f"""SELECT o.id, o.title, o.gip_person_id, o.gip2_person_id, coalesce(sum({HOURS.format(a='s.')}), 0) AS hours, a.asked_at
                             FROM objects o JOIN shifts s ON s.object_id=o.id AND s.status <> 'rejected'
                             LEFT JOIN shifts_over_ack a ON a.object_id=o.id
                             WHERE o.status='active' AND o.id > 0 AND a.accepted_at IS NULL GROUP BY o.id, o.title, a.asked_at
                             HAVING max(s.started_at) > now() - interval '30 days'""").fetchall():
        n = norm(conn, o["id"])["shifts"]
        done = as_shifts(o["hours"], per)
        if n and done > n:
            gids = [x for x in (o["gip_person_id"], o["gip2_person_id"]) if x]
            gips = [r["full_name"] for r in conn.execute("SELECT full_name FROM people WHERE id = ANY(%s) ORDER BY id", (gids,)).fetchall()]
            out.append({"id": o["id"], "title": f"{o['title']} · смен {_g(done)} из {_g(n)}", "name": o["title"], "done": done, "norm": n,
                        "hours": round(float(o["hours"]), 1), "per": per, "over": round(done - n, 1), "gips": gips, "asked_at": o["asked_at"]})
    return out


class OverIn(BaseModel):
    action: str = Field(pattern="^(accept|ask)$")


@router.post("/objects/{oid}/shifts-over")
def over_decide(oid: int, b: OverIn, p: dict = Depends(active)):
    """HEAD 01.12: «Принять перерасход» — строка уходит с Пульта; «Спросить куратора ГИП» — вопрос куратору в бот."""
    if not is_head(p):
        raise HTTPException(403, "Перерасход смен решает HEAD")
    with db.pool.connection() as conn, conn.transaction():
        row = next((x for x in shifts_over(conn) if x["id"] == oid), None)
        if not row:
            raise HTTPException(409, "По этому объекту перерасхода уже нет в списке")
        if b.action == "accept":
            conn.execute("""INSERT INTO shifts_over_ack (object_id, accepted_at, accepted_by, accepted_done) VALUES (%s, now(), %s, %s)
                            ON CONFLICT (object_id) DO UPDATE SET accepted_at=now(), accepted_by=EXCLUDED.accepted_by, accepted_done=EXCLUDED.accepted_done""",
                         (oid, p["id"], row["done"]))
            db.audit(conn, p["id"], "shifts_over_accept", "objects", oid, {"done": row["done"], "norm": row["norm"]})
            return {"ok": True}
        tgs = [r["tg_id"] for r in conn.execute("""SELECT pe.tg_id FROM objects o JOIN people pe ON pe.id IN (o.gip_person_id, o.gip2_person_id)
                                                  WHERE o.id=%s AND pe.status='active' AND pe.tg_id IS NOT NULL""", (oid,)).fetchall()]
        if not tgs:
            raise HTTPException(409, "У объекта нет куратора ГИП в боте — спросить некого")
        conn.execute("""INSERT INTO shifts_over_ack (object_id, asked_at, asked_by) VALUES (%s, now(), %s)
                        ON CONFLICT (object_id) DO UPDATE SET asked_at=now(), asked_by=EXCLUDED.asked_by""", (oid, p["id"]))
        db.audit(conn, p["id"], "shifts_over_ask", "objects", oid, {"done": row["done"], "norm": row["norm"]})
    from .gip import _send
    for tg in tgs:
        _send(tg, f"❓ № {oid} «{row['name']}»: отработано смен {_g(row['done'])} ({_g(row['hours'])} ч) при норме {_g(row['norm'])}. HEAD спрашивает: почему больше нормы и сколько смен ещё нужно? Ответьте HEAD в чате приложения.")
    return {"ok": True, "sent": len(tgs)}


def no_crew(conn) -> list[dict]:
    """Объект в работе, куратор ГИП назначен, а в команде никого (HEAD 30.11: «он обязательно должен ставить этих людей»)."""
    from . import sync_objects
    out = []
    for o in conn.execute("""SELECT o.id, o.title, o.gip_person_id, o.gip2_person_id FROM objects o
                             WHERE o.status='active' AND o.id > 0 AND o.bitrix_stage=%s AND o.gip_person_id IS NOT NULL
                               AND NOT EXISTS (SELECT 1 FROM object_crew c JOIN people pe ON pe.id=c.person_id AND pe.status='active' WHERE c.object_id=o.id)
                             ORDER BY o.id""", (sync_objects.WORK,)).fetchall():
        n = norm(conn, o["id"])
        out.append({"id": o["id"], "title": o["title"], "gips": [x for x in (o["gip_person_id"], o["gip2_person_id"]) if x],
                    "crew": n["crew"] or None, "shifts": n["shifts"] or None})
    return out


class DecideIn(BaseModel):
    approve: bool
    note: str = Field(default="", max_length=300)


@router.post("/crew-more/{mid}/decide")
def decide(mid: int, b: DecideIn, p: dict = Depends(active)):
    if not is_head(p):
        raise HTTPException(403, "Людей сверх лимита одобряет HEAD")
    if not b.approve and len(b.note.strip()) < 3:
        raise HTTPException(400, "Напишите, почему отказ — куратор увидит")
    with db.pool.connection() as conn, conn.transaction():
        r = conn.execute("""UPDATE crew_more SET status=%s, decided_by=%s, decided_at=now(), note=%s WHERE id=%s AND status='pending'
                            RETURNING object_id, n, by_id""", ("approved" if b.approve else "declined", p["id"], b.note.strip() or None, mid)).fetchone()
        if not r:
            raise HTTPException(409, "Запрос уже решён")
        db.audit(conn, p["id"], "crew_more_decide", "objects", r["object_id"], {"approve": b.approve, "n": r["n"], "note": b.note.strip()})
        o = conn.execute("SELECT title FROM objects WHERE id=%s", (r["object_id"],)).fetchone()
        by = conn.execute("SELECT tg_id FROM people WHERE id=%s", (r["by_id"],)).fetchone()
        s = state(conn, r["object_id"])
    from .gip import _send
    _send(by and by["tg_id"], (f"✅ HEAD одобрил ещё {r['n']} чел. на № {r['object_id']} «{o['title']}». Лимит теперь {s['limit']}." if b.approve
                               else f"HEAD не одобрил людей сверх лимита на № {r['object_id']} «{o['title']}»: {b.note.strip()}"))
    return {"ok": True, "limit": s}
