"""«План» в «Табеле»: кто на каком объекте вперёд (HEAD 22.12: «видеть всех и кто где задействован, что бы прогнозировать перегрузку»).

Табель — прошлое (из смен), план — будущее. Прошедшие дни здесь тоже из смен, выходные — из отметок людей (tabel.off_map).
Людей по дням ставит куратор ГИП объекта (первый или второй), МОП (HEAD 28.12) или HEAD; у куратора план виден, когда HEAD включил его на объекте (is_on).
Поставил на день — человек сразу в команде объекта (лимит людей действует, как в «Поставить»): саппорт без этого не начнёт смену.
Проблемы считаем сами: два объекта в один день, много дней подряд без выходного, стоит в свой выходной, людей меньше нужного, нет дат.
Бот — только по включённым объектам: вечером человеку «Завтра ты на…», в пятницу куратору «следующая неделя пустая», вечером HEAD — кто не заполнил.
"""
from collections import defaultdict
from datetime import date, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from . import crewlimit, db, sync_objects, tabel
from .deps import SCHEDULERS
from .finance import TZ, vals
from .tabel import GROUP, GROUP_ORDER, GROUP_TITLE, SHIFT_ROLES, WD, off_map, week_of
from .work import active

router = APIRouter(prefix="/api")
MAX_DAYS = 42
BACK = 30          # сколько дней назад смотреть, чтобы посчитать дни подряд
STREAK_KEY = "plan.streak_max"   # больше скольких дней подряд — перегруз; ключа в «Значениях» нет — 6 (как на макете HEAD 22.12)


def _today() -> date:
    return tabel._now().date()


def _boss(p: dict) -> bool:
    """Весь план по всем объектам: HEAD и МОП (HEAD 28.12: «открыть МОП этот кабинет полноценно»). «Смотреть как» — без записи."""
    return p["role_code"] in SCHEDULERS and not p.get("_view_as")


def _dm(d: date) -> str:
    return f"{d:%d.%m}"


def objects(conn, extra: set[int]) -> dict[int, dict]:
    """Объекты в работе (несданные) и те, что уже есть в плане или сменах этих дней."""
    rows = conn.execute("""SELECT o.id, o.title, o.city, o.done_on, o.status, o.bitrix_stage, o.gip_person_id, o.gip2_person_id,
                                  a.full_name AS gip, b.full_name AS gip2, x.start_on, x.due_on, x.need, coalesce(x.is_on, false) AS is_on, x.on_at,
                                  (SELECT max((s.started_at AT TIME ZONE 'Asia/Almaty')::date) FROM shifts s
                                    WHERE s.object_id=o.id AND s.status IN ('submitted','approved')) AS last_shift
                           FROM objects o LEFT JOIN people a ON a.id=o.gip_person_id LEFT JOIN people b ON b.id=o.gip2_person_id
                           LEFT JOIN plan_objects x ON x.object_id=o.id
                           WHERE o.id > 0 AND ((o.status='active' AND o.bitrix_stage=%s AND o.done_on IS NULL) OR o.id = ANY(%s))
                           ORDER BY o.id""", (sync_objects.WORK, list(extra))).fetchall()
    out = {}
    crew = defaultdict(list)
    for c in conn.execute("""SELECT c.object_id, c.person_id FROM object_crew c JOIN people pe ON pe.id=c.person_id AND pe.status='active'
                             WHERE c.object_id = ANY(%s)""", ([o["id"] for o in rows],)).fetchall():
        crew[c["object_id"]].append(c["person_id"])
    for o in rows:
        norm = crewlimit.norm(conn, o["id"])["crew"] or None
        live = o["status"] == "active" and o["bitrix_stage"] == sync_objects.WORK and o["done_on"] is None
        out[o["id"]] = {"id": o["id"], "title": o["title"], "city": o["city"], "gips": [x for x in (o["gip"], o["gip2"]) if x],
                        "gip_ids": [x for x in (o["gip_person_id"], o["gip2_person_id"]) if x], "start": o["start_on"], "due": o["due_on"],
                        "need": o["need"] or norm, "need_norm": o["need"] is None and norm is not None,
                        "since": o["on_at"].astimezone(TZ).date() if o["is_on"] and o["on_at"] else None, "on": o["is_on"], "live": live, "crew": crew[o["id"]],
                        "last": o["last_shift"]}
    return out


def build(conn, start: date, days: int, viewer: dict | None = None) -> dict:
    """viewer — куратор ГИП: проекты только его, людей видно всех (иначе не понять, кто свободен). None — HEAD и МОП: всё."""
    today = _today()
    end = start + timedelta(days=days)
    lo = min(start, today) - timedelta(days=BACK)
    fact: dict[int, dict[date, list[int]]] = defaultdict(lambda: defaultdict(list))
    a, b = (datetime(x.year, x.month, x.day, tzinfo=TZ) for x in (lo, end))
    for s in conn.execute("""SELECT person_id, object_id, started_at FROM shifts WHERE status NOT IN ('rejected','cancelled')
                               AND started_at >= %s AND started_at < %s ORDER BY started_at""", (a, b)).fetchall():
        c = fact[s["person_id"]][s["started_at"].astimezone(TZ).date()]
        if (s["object_id"] or 0) not in c:
            c.append(s["object_id"] or 0)   # 0 — офис, мастерская
    plan: dict[int, dict[date, list[int]]] = defaultdict(lambda: defaultdict(list))
    for r in conn.execute("""SELECT person_id, object_id, day FROM plan_days WHERE removed_at IS NULL AND day >= %s AND day < %s
                             ORDER BY id""", (lo, end)).fetchall():
        plan[r["person_id"]][r["day"]].append(r["object_id"])
    rng = [start + timedelta(days=i) for i in range(days)]
    seen = {o for src in (fact, plan) for m in src.values() for d, os in m.items() if d >= start for o in os if o}
    objs = objects(conn, seen)
    busy = [pid for src in (fact, plan) for pid, m in src.items() if any(d >= start for d in m)]
    people = conn.execute("""SELECT pe.id, pe.full_name, pe.role_code, r.title AS role_title FROM people pe LEFT JOIN roles r ON r.code=pe.role_code
                             WHERE pe.id = ANY(%s) OR (pe.status='active' AND pe.tg_id > 0 AND pe.role_code = ANY(%s))""",
                          (busy, list(SHIFT_ROLES))).fetchall()
    off = off_map(conn, [p["id"] for p in people], lo, end)
    limit = int(vals(conn).get(STREAK_KEY) or 6)
    problems, rows = [], []
    have: dict[tuple[int, date], int] = defaultdict(int)

    def at(pid: int, d: date) -> list[int]:
        """Где человек в этот день: прошлое — смены, будущее — план, сегодня — смена, а пока её нет — план."""
        f, pl = fact[pid].get(d, []), plan[pid].get(d, [])
        return f if d < today else pl if d > today else (f or pl)

    for p in people:
        streak, d, cells, worst = 0, lo, [], None
        while d < end:
            os = at(p["id"], d)
            streak = streak + 1 if os else 0
            if d >= start:
                isoff = d in off.get(p["id"], {})
                f, pl = fact[p["id"]].get(d, []), plan[p["id"]].get(d, [])
                flags = []
                if d >= today:
                    if len(pl) > 1:
                        flags.append("two")
                        problems.append({"kind": "two", "person_id": p["id"], "day": d, "objs": pl, "title": f"{p['full_name']}, {_dm(d)}",
                                         "text": "в один день на объектах: " + ", ".join(objs[o]["title"] for o in pl if o in objs)})
                    if isoff and pl:
                        flags.append("off")
                        problems.append({"kind": "off", "person_id": p["id"], "day": d, "objs": pl, "title": f"{p['full_name']}, {_dm(d)}",
                                         "text": "поставлен, а сам отметил выходной"})
                    if streak > limit and os:
                        flags.append("streak")
                        if worst is None or streak > worst[0]:
                            worst = (streak, d, os)
                if d < today and pl:
                    flags += ["miss"] if not f else []
                if f and d <= today and any((since := objs.get(o, {}).get("since")) and d > since and o not in pl for o in f):
                    flags.append("extra")     # вышел на объект с планом, а в плане его нет
                for o in os:
                    have[(o, d)] += 1
                cells.append({"d": d, "objs": os, "plan": pl if d <= today else os, "fact": bool(f) and d <= today, "off": isoff, "flags": flags})
            d += timedelta(days=1)
        if worst:
            problems.append({"kind": "streak", "person_id": p["id"], "day": worst[1], "objs": worst[2], "title": p["full_name"],
                             "text": f"{worst[0]} дней подряд без выходного, по {_dm(worst[1])}"})
        g = GROUP.get(p["role_code"], "other")
        rows.append({"id": p["id"], "name": p["full_name"], "role": p["role_code"], "role_title": p["role_title"], "group": g, "cells": cells})
    rows.sort(key=lambda r: (GROUP_ORDER.index(r["group"]), r["name"].lower()))
    # не хватает людей — до конца этой недели; следующую куратор заполняет до пятницы, поэтому краснеет она с пятницы
    horizon = week_of(today) + timedelta(days=14 if today.weekday() >= 4 else 7)
    olist = []
    for o in objs.values():
        cells, short = [], []
        for d in rng:
            n = have.get((o["id"], d), 0)
            inside = bool(o["start"] or o["due"]) and (not o["start"] or d >= o["start"]) and (not o["due"] or d <= o["due"])
            low = bool(o["live"] and today <= d < horizon and inside and o["need"] and n < o["need"])
            cells.append({"d": d, "n": n, "in": inside, "low": low})
            if low and n == 0:
                short.append(d)
        if short:
            problems.append({"kind": "empty", "object_id": o["id"], "day": short[0], "title": o["title"], "objs": [o["id"]],
                             "text": "никого не поставили: " + ", ".join(_dm(d) for d in short[:4]) + ("…" if len(short) > 4 else "")})
        if o["on"] and o["live"] and not o["due"]:
            problems.append({"kind": "nodate", "object_id": o["id"], "day": today, "title": o["title"], "objs": [o["id"]], "text": "нет даты сдачи"})
        olist.append({**o, "cells": cells, "mine": viewer is None or viewer["id"] in o["gip_ids"]})
    if viewer:
        mine = {o["id"] for o in olist if o["mine"] and o["on"]}
        problems = [x for x in problems if mine & set(x["objs"])]
    order = {"two": 0, "off": 1, "empty": 2, "streak": 3, "nodate": 4}
    problems.sort(key=lambda x: (order[x["kind"]], x["day"]))
    return {"today": today, "start": start, "streak_max": limit, "groups": GROUP_TITLE, "head": viewer is None,
            "days": [{"d": d, "n": d.day, "wd": WD[d.weekday()], "we": d.weekday() >= 5} for d in rng],
            "people": rows, "objects": olist, "problems": problems}


def _viewer(conn, p: dict) -> dict | None:
    if p["role_code"] in SCHEDULERS:
        return None
    if not conn.execute("""SELECT 1 FROM objects o JOIN plan_objects x ON x.object_id=o.id AND x.is_on
                           WHERE o.status='active' AND %s IN (o.gip_person_id, o.gip2_person_id) LIMIT 1""", (p["id"],)).fetchone():
        raise HTTPException(403, "План видят HEAD, МОП и кураторы ГИП объектов, где план включён")
    return p


@router.get("/plan")
def get_plan(start: date | None = None, days: int = 14, p: dict = Depends(active)):
    with db.pool.connection() as conn:
        v = _viewer(conn, p)
        return build(conn, start or week_of(_today()), max(1, min(days, MAX_DAYS)), v)


@router.get("/plan/my")
def my_plan(p: dict = Depends(active)):
    """«Где я» в «Кабинете»: свои дни на неделю вперёд, только по объектам с включённым планом."""
    t = _today()
    with db.pool.connection() as conn:
        rows = conn.execute("""SELECT d.day, o.id, o.title, o.city, o.address FROM plan_days d JOIN objects o ON o.id=d.object_id
                               JOIN plan_objects x ON x.object_id=o.id AND x.is_on
                               WHERE d.person_id=%s AND d.removed_at IS NULL AND d.day >= %s AND d.day < %s ORDER BY d.day, d.id""",
                            (p["id"], t, t + timedelta(days=8))).fetchall()
    return {"today": t, "days": [{**r, "wd": WD[r["day"].weekday()]} for r in rows]}


# ---------- запись ----------

def _edit(conn, p: dict, oid: int) -> dict:
    from .gip import can_crew
    if not _boss(p) and not can_crew(conn, p, oid):
        raise HTTPException(403, "Людей по дням ставит куратор ГИП этого объекта, МОП или HEAD")
    o = conn.execute("""SELECT o.id, o.title, o.status, coalesce(x.is_on, false) AS is_on FROM objects o
                        LEFT JOIN plan_objects x ON x.object_id=o.id WHERE o.id=%s AND o.id > 0""", (oid,)).fetchone()
    if not o or o["status"] != "active":
        raise HTTPException(404, "Нет такого объекта в работе")
    if not o["is_on"] and not _boss(p):
        raise HTTPException(403, "План на этом объекте ещё не включён — включает HEAD или МОП")
    return o


def _put(conn, p: dict, oid: int, pid: int, d: date) -> bool:
    """Поставить на день и, если нужно, в команду объекта. True — человек в команде новый."""
    new = False
    if not conn.execute("SELECT 1 FROM object_crew WHERE object_id=%s AND person_id=%s", (oid, pid)).fetchone():
        crewlimit.check_add(conn, p, oid)
        conn.execute("INSERT INTO object_crew (object_id, person_id, added_by) VALUES (%s,%s,%s) ON CONFLICT DO NOTHING", (oid, pid, p["id"]))
        db.audit(conn, p["id"], "crew_add", "objects", oid, {"person": pid, "from": "plan"})
        new = True
    conn.execute("""INSERT INTO plan_days (object_id, person_id, day, by_id) VALUES (%s,%s,%s,%s)
                    ON CONFLICT (object_id, person_id, day) WHERE removed_at IS NULL DO NOTHING""", (oid, pid, d, p["id"]))
    return new


def _bx(oid: int, p: dict) -> None:
    from . import bxsync   # новый человек в команде — и в «Художники» сделки, как у кнопки «Поставить» (HEAD 30.11)
    bxsync.push(oid, p, clear=("artists",))


class CellIn(BaseModel):
    object_id: int
    person_id: int
    day: date
    on: bool = True


@router.post("/plan/cell")
def cell(b: CellIn, p: dict = Depends(active)):
    t = _today()
    if b.day < t:
        raise HTTPException(400, "Прошедшие дни берутся из смен — в плане их не меняют")
    if b.day > t + timedelta(days=120):
        raise HTTPException(400, "План — не дальше четырёх месяцев")
    new = False
    with db.pool.connection() as conn, conn.transaction():
        _edit(conn, p, b.object_id)
        if b.on:
            pe = conn.execute("SELECT id, full_name FROM people WHERE id=%s AND status='active' AND (role_code = ANY(%s) OR extra_roles && %s::text[])",
                              (b.person_id, list(SHIFT_ROLES), list(SHIFT_ROLES))).fetchone()
            if not pe:
                raise HTTPException(404, "Нет такого человека на сменах")
            if b.day in off_map(conn, [pe["id"]], b.day, b.day + timedelta(days=1)).get(pe["id"], {}):
                raise HTTPException(409, f"{pe['full_name']}: на {_dm(b.day)} отмечен выходной")
            new = _put(conn, p, b.object_id, pe["id"], b.day)
        else:
            conn.execute("""UPDATE plan_days SET removed_at=now(), removed_by=%s
                            WHERE object_id=%s AND person_id=%s AND day=%s AND removed_at IS NULL""", (p["id"], b.object_id, b.person_id, b.day))
        db.audit(conn, p["id"], "plan_on" if b.on else "plan_off", "objects", b.object_id, {"person": b.person_id, "day": b.day.isoformat()})
    if new:
        _bx(b.object_id, p)
    return {"ok": True, "joined": new}


class CopyIn(BaseModel):
    object_id: int
    week: date   # любой день недели, которую заполняем


@router.post("/plan/copy")
def copy(b: CopyIn, p: dict = Depends(active)):
    """«Как на прошлой неделе»: те же люди в те же дни недели. Прошедшие дни — кто вышел на самом деле, остальные — кто стоял в плане.
    Пропускаем: выходной, уже стоит на другом объекте, день прошёл."""
    t, week = _today(), week_of(b.week)
    prev = week - timedelta(days=7)
    if week < week_of(t):
        raise HTTPException(400, "Прошлую неделю не заполняем")
    with db.pool.connection() as conn, conn.transaction():
        _edit(conn, p, b.object_id)
        a, z = (datetime(x.year, x.month, x.day, tzinfo=TZ) for x in (prev, week))
        src = {(r["person_id"], r["started_at"].astimezone(TZ).date()) for r in conn.execute(
            """SELECT person_id, started_at FROM shifts WHERE object_id=%s AND status NOT IN ('rejected','cancelled')
                 AND started_at >= %s AND started_at < %s""", (b.object_id, a, z)).fetchall()}
        src |= {(r["person_id"], r["day"]) for r in conn.execute(
            """SELECT person_id, day FROM plan_days WHERE object_id=%s AND removed_at IS NULL AND day >= %s AND day < %s""",
            (b.object_id, max(prev, t), week)).fetchall()}
        ok = {r["id"] for r in conn.execute("""SELECT id FROM people WHERE id = ANY(%s) AND status='active'
                                                 AND (role_code = ANY(%s) OR extra_roles && %s::text[])""",
                                            (list({x[0] for x in src}), list(SHIFT_ROLES), list(SHIFT_ROLES))).fetchall()}
        off = off_map(conn, list(ok), week, week + timedelta(days=7))
        there = {(r["person_id"], r["day"]): r["object_id"] for r in conn.execute(
            "SELECT person_id, day, object_id FROM plan_days WHERE removed_at IS NULL AND day >= %s AND day < %s",
            (week, week + timedelta(days=7))).fetchall()}
        added = skipped = 0
        new = False
        for pid, d in sorted(src):
            d += timedelta(days=7)
            if d < t or pid not in ok or (pid, d) in there:
                continue
            if d in off.get(pid, {}):
                skipped += 1
                continue
            new = _put(conn, p, b.object_id, pid, d) or new
            added += 1
        db.audit(conn, p["id"], "plan_copy", "objects", b.object_id, {"week": week.isoformat(), "added": added, "off": skipped})
    if new:
        _bx(b.object_id, p)
    return {"added": added, "off": skipped}


class ObjIn(BaseModel):
    start: date | None = None
    due: date | None = None
    need: int | None = Field(default=None, ge=1, le=60)
    on: bool | None = None


@router.post("/plan/object/{oid}")
def set_object(oid: int, b: ObjIn, p: dict = Depends(active)):
    """Старт, сдача, сколько людей нужно; включить план на объекте — HEAD или МОП."""
    if b.start and b.due and b.due < b.start:
        raise HTTPException(400, "Сдача раньше старта")
    if b.on is not None and not _boss(p):
        raise HTTPException(403, "План на объекте включает HEAD или МОП")
    sent = b.model_fields_set
    with db.pool.connection() as conn, conn.transaction():
        _edit(conn, p, oid)
        was = conn.execute("SELECT start_on, due_on, need, is_on FROM plan_objects WHERE object_id=%s FOR UPDATE", (oid,)).fetchone() or {}
        now = {"start_on": b.start if "start" in sent else was.get("start_on"), "due_on": b.due if "due" in sent else was.get("due_on"),
               "need": b.need if "need" in sent else was.get("need"), "is_on": b.on if b.on is not None else was.get("is_on", False)}
        if now["start_on"] and now["due_on"] and now["due_on"] < now["start_on"]:
            raise HTTPException(400, "Сдача раньше старта")
        conn.execute("""INSERT INTO plan_objects (object_id, start_on, due_on, need, is_on, set_by, on_at)
                        VALUES (%s,%s,%s,%s,%s,%s, CASE WHEN %s THEN now() END)
                        ON CONFLICT (object_id) DO UPDATE SET start_on=EXCLUDED.start_on, due_on=EXCLUDED.due_on, need=EXCLUDED.need,
                          is_on=EXCLUDED.is_on, set_by=EXCLUDED.set_by, set_at=now(),
                          on_at=CASE WHEN EXCLUDED.is_on AND NOT plan_objects.is_on THEN now() ELSE plan_objects.on_at END""",
                     (oid, *now.values(), p["id"], now["is_on"]))
        db.audit(conn, p["id"], "plan_object", "objects", oid, {"was": {k: str(v) for k, v in was.items()}, "now": {k: str(v) for k, v in now.items()}})
    return {"ok": True}


# ---------- бот ----------

def _say(tg, text: str) -> bool:
    from . import notify
    try:
        notify.SEND(tg, text)
        return True
    except Exception as e:  # noqa: BLE001
        print("plan send:", e)
        return False


def tick(conn, now: datetime | None = None) -> int:
    """Из hrbot.tick. 19–22: человеку «Завтра ты на…» (повтор — только если план изменился). Пятница 12–18: куратору, если следующая
    неделя пустая; с 18 — HEAD одним сообщением, кто так и не заполнил."""
    now = (now or tabel._now()).astimezone(TZ)
    n, tm = 0, now.date() + timedelta(days=1)
    if 19 <= now.hour < 22:
        want = {r["person_id"]: r for r in conn.execute(
            """SELECT d.person_id, pe.tg_id, array_agg(o.id ORDER BY o.id) AS objs,
                      string_agg('№ ' || o.id || ' «' || o.title || '»' || coalesce(', ' || nullif(o.city, ''), ''), ' и ' ORDER BY o.id) AS names
               FROM plan_days d JOIN people pe ON pe.id=d.person_id AND pe.status='active' AND pe.tg_id > 0
               JOIN objects o ON o.id=d.object_id AND o.status='active' JOIN plan_objects x ON x.object_id=o.id AND x.is_on
               WHERE d.day=%s AND d.removed_at IS NULL AND NOT EXISTS (SELECT 1 FROM days_off f WHERE f.person_id=pe.id AND f.day=d.day AND f.removed_at IS NULL)
               GROUP BY d.person_id, pe.tg_id""", (tm,)).fetchall()}
        told = {r["person_id"]: r for r in conn.execute("""SELECT s.person_id, s.objs, pe.tg_id FROM plan_sent s JOIN people pe ON pe.id=s.person_id
                                                          WHERE s.day=%s""", (tm,)).fetchall()}
        for pid in want.keys() | told.keys():
            w, was = want.get(pid), told.get(pid)
            objs = w["objs"] if w else []
            if was and list(was["objs"]) == list(objs):
                continue
            head = "План на завтра поменялся" if was and was["objs"] else "Завтра"
            text = f"{head}, {WD[tm.weekday()]} {_dm(tm)}: ты на объекте {w['names']}." if w else f"{head}, {_dm(tm)}: на объект выходить не нужно."
            if _say((w or was)["tg_id"], text):
                conn.execute("""INSERT INTO plan_sent (person_id, day, objs) VALUES (%s,%s,%s)
                                ON CONFLICT (person_id, day) DO UPDATE SET objs=EXCLUDED.objs, sent_at=now()""", (pid, tm, objs))
                n += 1
    if now.weekday() == 4 and 12 <= now.hour < 22:
        week = week_of(now.date()) + timedelta(days=7)
        empty = conn.execute("""SELECT o.id, o.title, a.tg_id AS t1, b.tg_id AS t2, a.full_name AS gip, g.gip_at, g.head_at
                                FROM objects o JOIN plan_objects x ON x.object_id=o.id AND x.is_on
                                LEFT JOIN people a ON a.id=o.gip_person_id AND a.status='active' LEFT JOIN people b ON b.id=o.gip2_person_id AND b.status='active'
                                LEFT JOIN plan_nags g ON g.object_id=o.id AND g.week=%(w)s
                                WHERE o.status='active' AND o.bitrix_stage=%(st)s AND o.done_on IS NULL AND (x.due_on IS NULL OR x.due_on >= %(w)s)
                                  AND (x.start_on IS NULL OR x.start_on < %(e)s)
                                  AND NOT EXISTS (SELECT 1 FROM plan_days d WHERE d.object_id=o.id AND d.removed_at IS NULL AND d.day >= %(w)s AND d.day < %(e)s)
                                ORDER BY o.id""", {"w": week, "e": week + timedelta(days=7), "st": sync_objects.WORK}).fetchall()
        span = f"{_dm(week)}–{_dm(week + timedelta(days=6))}"
        mark = "INSERT INTO plan_nags (object_id, week, {c}) VALUES (%s,%s,now()) ON CONFLICT (object_id, week) DO UPDATE SET {c}=now()"
        if now.hour < 18:
            for o in empty:
                tgs = [t for t in (o["t1"], o["t2"]) if t and t > 0]
                if o["gip_at"] or not tgs:
                    continue
                if any([_say(t, f"№ {o['id']} «{o['title']}»: на неделю {span} никого не поставили. «Мои объекты» → «План», "
                                "кнопка «Как на прошлой неделе» заполнит сама, останется поправить.") for t in tgs]):
                    conn.execute(mark.format(c="gip_at"), (o["id"], week))
                    n += 1
        else:
            left = [o for o in empty if not o["head_at"]]
            heads = conn.execute("SELECT tg_id FROM people WHERE status='active' AND role_code='head' AND tg_id > 0").fetchall() if left else []
            text = f"План на {span} не заполнен:\n" + "\n".join(f"№ {o['id']} «{o['title']}», куратор {o['gip'] or 'не назначен'}" for o in left)
            if any([_say(h["tg_id"], text) for h in heads]):
                for o in left:
                    conn.execute(mark.format(c="head_at"), (o["id"], week))
                n += 1
    return n
