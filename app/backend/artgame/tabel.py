"""Табель смен за месяц и выходные на неделю (HEAD 01.12: «полноценный график, который формируется в течение месяца, как табель:
кто где и как был, какая выработка… база лидерборда в игре» → «Делаем давай»; выходные: «Давай делаем и разрабатываем»).

Табель руками не ведётся: строки — люди, столбцы — дни, всё берётся из смен (shifts). Клетка — часы за день (смена считается
днём начала, по Алматы), цвет — КПД к норме (area_m2 / plan_m2), ночь — часы 22–06 из «Значений» (finance.night_hours),
пунктир — смена ещё на проверке. Итоги: дни, часы, смены (часы ÷ shift.hours), ночь, м², КПД, средние звёзды, объекты.
Выходные: каждый сам отмечает дни на неделю до понедельника (dayoff.deadline в «Значениях», иначе 10:00); после срока — только
с сегодняшнего дня и с пометкой «поздно». В табеле «выходной» ≠ «не вышел без отметки» (прогул считаем с OFF_FROM).
Лидерборд — только утверждённые HEAD смены: выработка м², КПД (от MIN_SHIFTS смен с нормой), звёзды (от MIN_SHIFTS оценок),
надёжность (смены, прогулы). Игра скрыта до 15.12 — лидерборд видит только HEAD.
"""
import calendar
from collections import defaultdict
from datetime import date, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from . import db
from .deps import SCHEDULERS, require_scheduler
from .finance import TZ, _hm, bounds, night_hours, now_ym, vals
from .work import active

router = APIRouter(prefix="/api")

SHIFT_ROLES = ("support", "artist", "artist_pro", "lead_artist", "print_operator", "print_master", "carpenter")   # = gip.CREW_ROLES
GROUP = {"support": "mural", "artist": "mural", "artist_pro": "mural", "lead_artist": "mural",
         "print_operator": "print", "print_master": "print", "carpenter": "shop", "lead_designer": "design", "designer_asst": "design"}
GROUP_TITLE = {"mural": "Роспись", "print": "Печать", "shop": "Мастерская", "design": "Дизайн", "other": "Другие"}
GROUP_ORDER = ["mural", "print", "shop", "design", "other"]
OFF_FROM = date(2026, 12, 1)   # выходные запущены 01.12.2026: раньше отметок не было — прогулы до этой даты не считаем
MIN_SHIFTS = 3                 # лидерборд КПД и звёзд — от трёх смен, чтобы одна удачная смена не делала первым
WD = ["пн", "вт", "ср", "чт", "пт", "сб", "вс"]
# Этапы смены ползунками (HEAD 01.12 «подходит, делаем»; принтерщики «в таком же формате — перестановка, подготовка»):
# доля смены в % + примерные м² там, где они есть. Сумма долей ≤ 100%. Временная версия до КПД по видам (2027).
# (название, есть ли «≈ м²»). У «Печати» м² — из поля «Напечатано, м²» (на нём план и бонус), поэтому здесь без м².
STAGES = {"mural": {"transfer": ("Перенос эскиза", True), "fill": ("Заливка", True), "outline": ("Контур и обводка", True),
                    "detail": ("Детализация", True)},
          "print": {"print": ("Печать", False), "prep": ("Подготовка стены", True), "move": ("Перестановка принтера", False),
                    "setup": ("Настройка и калибровка", False)}}
# Доп. работы — отметками, можно несколько (HEAD 01.12 «проклейка, исправление и так далее»)
WORKS_BY = {"mural": {"prep": "Грунт", "tape": "Проклейка", "fix": "Исправление", "lacquer": "Лак", "clean": "Подготовка и уборка"},
            "print": {"fix": "Перепечатка, исправление", "lacquer": "Лак, ламинация", "heads": "Чистка головок", "clean": "Уборка"}}
WORKS = {**WORKS_BY["print"], **WORKS_BY["mural"], "transfer": "Перенос эскиза"}   # подписи для старых смен (до 131 перенос был отметкой)


def clean_parts(zone: str, parts: dict | None, fill: int | None = None, detail: int | None = None) -> dict | None:
    """Проверка этапов смены: только этапы своей зоны, доля 0–100 шагом в процент, сумма ≤ 100, м² ≥ 0 и только где они есть.
    Старый телефон (офлайн-очередь до 131) шлёт fill_pct/detail_pct — переводим в этапы."""
    st = STAGES.get(zone)
    if not st:
        return None
    if parts is None and (fill or detail):
        parts = {k: {"pct": v} for k, v in (("fill", fill), ("detail", detail)) if v}
    out = {}
    for k, x in (parts or {}).items():
        if k not in st or not isinstance(x, dict):
            continue
        pct, m2 = x.get("pct"), x.get("m2")
        pct = int(pct) if isinstance(pct, (int, float)) and 0 <= pct <= 100 else 0
        m2 = round(float(m2), 1) if st[k][1] and isinstance(m2, (int, float)) and 0 < m2 <= 5000 else None
        if pct or m2:
            out[k] = {"pct": pct, **({"m2": m2} if m2 else {})}
    if sum(x["pct"] for x in out.values()) > 100:
        raise HTTPException(400, "Этапы вместе — не больше 100% смены")
    return out or None


def clean_works(zone: str, works: list[str] | None) -> list[str] | None:
    return sorted({w for w in (works or []) if w in WORKS_BY.get(zone, {})}) or None


def parts_m2(parts: dict | None) -> float | None:
    """Сумма ≈ м² по этапам — «Сделано, м²» смены росписи (на ней норма и КПД, как раньше)."""
    m = [x["m2"] for x in (parts or {}).values() if x.get("m2")]
    return round(sum(m), 1) if m else None


def parts_out(zone: str, parts: dict | None) -> list[dict]:
    st = STAGES.get(zone, {})
    return [{"key": k, "title": st[k][0] if k in st else k, "pct": x.get("pct", 0), "m2": x.get("m2")}
            for k, x in sorted((parts or {}).items(), key=lambda kv: list(st).index(kv[0]) if kv[0] in st else 99)]


STAGE = {"prep": "Грунт", "transfer": "Перенос эскиза", "paint": "Роспись", "detail": "Детали", "lacquer": "Лак", "handover": "Сдача"}   # promo.STAGES


def _now() -> datetime:
    return datetime.now(TZ)   # тесты подменяют


def _day(ts: datetime) -> date:
    return ts.astimezone(TZ).date()


def week_of(d: date) -> date:
    return d - timedelta(days=d.weekday())


def deadline(v: dict, week: date) -> datetime:
    """Срок отметки выходных недели: понедельник этой недели, время — dayoff.deadline из «Значений» (иначе 10:00)."""
    h, m = _hm(v.get("dayoff.deadline"), "10:00")
    return datetime(week.year, week.month, week.day, h, m, tzinfo=TZ)


def off_map(conn, ids: list[int] | None, d0: date, d1: date) -> dict[int, dict[date, bool]]:
    """{person_id: {день: late}} — живые отметки выходных в [d0, d1)."""
    out: dict[int, dict[date, bool]] = defaultdict(dict)
    q = "SELECT person_id, day, late FROM days_off WHERE removed_at IS NULL AND day >= %s AND day < %s"
    args: list = [d0, d1]
    if ids is not None:
        q += " AND person_id = ANY(%s)"
        args.append(ids)
    for r in conn.execute(q, args).fetchall():
        out[r["person_id"]][r["day"]] = r["late"]
    return out


def off_soon(conn, ids: list[int], days: int = 7) -> dict[int, list[str]]:
    """Для куратора ГИП (Команда объекта): выходные каждого на ближайшие дни — «ср 3», «чт 4»."""
    today = _now().date()
    m = off_map(conn, ids, today, today + timedelta(days=days))
    return {pid: [f"{'сегодня' if d == today else WD[d.weekday()] + ' ' + str(d.day)}" for d in sorted(x)] for pid, x in m.items()}


# ---------- табель ----------

def build(conn, ym: str, person_id: int | None = None, object_id: int | None = None, zone: str | None = None) -> dict:
    d0, d1 = bounds(ym)
    v = vals(conn)
    full = float(v.get("shift.hours") or 10)
    today = _now().date()
    ndays = calendar.monthrange(d0.year, d0.month)[1]
    q = """SELECT s.id, s.person_id, s.object_id, s.zone_code, s.started_at, s.ended_at, s.area_m2, s.plan_m2, s.stage, s.kind,
                  s.status, s.cur_stars, o.title AS obj
           FROM shifts s LEFT JOIN objects o ON o.id = s.object_id
           WHERE s.status IN ('submitted', 'approved') AND s.started_at >= %s AND s.started_at < %s"""
    args: list = [datetime(d0.year, d0.month, d0.day, tzinfo=TZ), datetime(d1.year, d1.month, d1.day, tzinfo=TZ)]
    if person_id:
        q += " AND s.person_id = %s"
        args.append(person_id)
    if object_id is not None:
        q += " AND s.object_id = %s"
        args.append(object_id)
    shifts = conn.execute(q + " ORDER BY s.started_at", args).fetchall()
    by = defaultdict(list)
    for s in shifts:
        by[s["person_id"]].append(s)
    # люди: все, кто выходил в этом месяце, и все активные на сменах (у них видно и пустые дни, и прогулы)
    pq = """SELECT pe.id, pe.full_name, pe.nickname, pe.role_code, pe.created_at, r.title AS role_title
            FROM people pe LEFT JOIN roles r ON r.code = pe.role_code WHERE """
    if person_id:
        people = conn.execute(pq + "pe.id = %s", (person_id,)).fetchall()
    else:
        people = conn.execute(pq + "pe.id = ANY(%s) OR (pe.status = 'active' AND pe.tg_id > 0 AND pe.role_code = ANY(%s) AND %s)",
                              (list(by), list(SHIFT_ROLES), object_id is None)).fetchall()
    off = off_map(conn, [p["id"] for p in people], d0, d1)
    rows = []
    for p in people:
        grp = GROUP.get(p["role_code"], "other")
        mine = by.get(p["id"], [])
        if zone and grp != zone and not any(s["zone_code"] == zone or GROUP.get(p["role_code"]) == zone for s in mine):
            continue
        cells: dict[int, dict] = {}
        tot = {"days": 0, "hours": 0.0, "night": 0.0, "m2": 0.0, "plan": 0.0, "done_planned": 0.0, "stars": [], "objects": set(),
               "pend": 0, "off": 0, "off_late": 0, "absent": 0, "road": 0,
               "ok_m2": 0.0, "ok_plan": 0.0, "ok_done_planned": 0.0, "ok_hours": 0.0, "ok_stars": [], "ok_plan_n": 0}
        for s in mine:
            dd = _day(s["started_at"])
            c = cells.setdefault(dd.day, {"h": 0.0, "night": 0.0, "m2": 0.0, "plan": 0.0, "done_planned": 0.0, "stars": [],
                                          "pend": False, "road": False, "objs": []})
            h = ((s["ended_at"] - s["started_at"]).total_seconds() / 3600) if s["ended_at"] else 0.0
            n = night_hours(v, s["started_at"], s["ended_at"])
            a, pl = float(s["area_m2"] or 0), float(s["plan_m2"] or 0)
            c["h"] += h
            c["night"] += min(n, h)
            c["m2"] += a
            if pl:
                c["plan"] += pl
                c["done_planned"] += a
            if s["cur_stars"]:
                c["stars"].append(s["cur_stars"])
            c["pend"] = c["pend"] or s["status"] == "submitted"
            c["road"] = c["road"] or s["kind"] == "road"
            if s["object_id"] is not None and s["object_id"] not in c["objs"]:
                c["objs"].append(s["object_id"])
            tot["hours"] += h
            tot["night"] += min(n, h)
            tot["m2"] += a
            tot["plan"] += pl
            tot["done_planned"] += a if pl else 0
            if s["cur_stars"]:
                tot["stars"].append(s["cur_stars"])
            if s["object_id"]:
                tot["objects"].add(s["object_id"])
            if s["status"] == "approved":   # в лидерборд — только утверждённое
                tot["ok_hours"] += h
                tot["ok_m2"] += a
                if pl:
                    tot["ok_plan"] += pl
                    tot["ok_done_planned"] += a
                    tot["ok_plan_n"] += 1
                if s["cur_stars"]:
                    tot["ok_stars"].append(s["cur_stars"])
        start = max(OFF_FROM, _day(p["created_at"]) if p["created_at"] else OFF_FROM)
        out_cells = []
        for k in range(1, ndays + 1):
            dd = date(d0.year, d0.month, k)
            c = cells.get(k)
            mark = off.get(p["id"], {}).get(dd)
            if c:
                kpd = round(c["done_planned"] / c["plan"], 3) if c["plan"] else None
                st = "pend" if c["pend"] else "work"
                out_cells.append({"d": k, "st": st, "h": round(c["h"], 1), "night": round(c["night"], 1), "m2": round(c["m2"], 1),
                                  "plan": round(c["plan"], 1) or None, "kpd": kpd, "stars": round(sum(c["stars"]) / len(c["stars"]), 1) if c["stars"] else None,
                                  "road": c["road"], "objs": c["objs"], "off": mark is not None})
                tot["days"] += 1
                tot["pend"] += c["pend"]
                tot["road"] += c["road"]
            elif mark is not None:
                out_cells.append({"d": k, "st": "off", "late": mark})
                tot["off"] += 1
                tot["off_late"] += mark
            elif p["role_code"] in SHIFT_ROLES and start <= dd < today and object_id is None:
                out_cells.append({"d": k, "st": "absent"})
                tot["absent"] += 1
            else:
                out_cells.append({"d": k, "st": "future" if dd >= today else ""})
        rows.append({
            "id": p["id"], "name": p["full_name"], "nickname": p["nickname"], "role": p["role_code"], "role_title": p["role_title"],
            "group": grp, "cells": out_cells,
            "tot": {"days": tot["days"], "hours": round(tot["hours"], 1), "shifts": round(tot["hours"] / full, 1),
                    "night": round(tot["night"], 1), "m2": round(tot["m2"], 1), "plan": round(tot["plan"], 1),
                    "kpd": round(tot["done_planned"] / tot["plan"], 3) if tot["plan"] else None,
                    "stars": round(sum(tot["stars"]) / len(tot["stars"]), 1) if tot["stars"] else None,
                    "objects": len(tot["objects"]), "pend": tot["pend"], "off": tot["off"], "off_late": tot["off_late"],
                    "absent": tot["absent"], "road": tot["road"]},
            "_ok": {"m2": round(tot["ok_m2"], 1), "shifts": round(tot["ok_hours"] / full, 1), "plan_n": tot["ok_plan_n"],
                    "kpd": round(tot["ok_done_planned"] / tot["ok_plan"], 3) if tot["ok_plan"] else None,
                    "stars": round(sum(tot["ok_stars"]) / len(tot["ok_stars"]), 2) if tot["ok_stars"] else None,
                    "stars_n": len(tot["ok_stars"])},
        })
    rows.sort(key=lambda r: (GROUP_ORDER.index(r["group"]), -r["tot"]["hours"], r["name"]))
    objs = conn.execute("""SELECT DISTINCT o.id, o.title FROM shifts s JOIN objects o ON o.id = s.object_id
                           WHERE s.status IN ('submitted','approved') AND s.started_at >= %s AND s.started_at < %s ORDER BY o.id""",
                        args[:2]).fetchall() if not person_id else []
    return {"ym": ym, "today": today.isoformat(), "shift_hours": full,
            "days": [{"d": k, "wd": WD[date(d0.year, d0.month, k).weekday()], "we": date(d0.year, d0.month, k).weekday() >= 5}
                     for k in range(1, ndays + 1)],
            "groups": GROUP_TITLE, "rows": rows, "objects": objs, "off_from": OFF_FROM.isoformat(),
            "objtitles": {o["id"]: o["title"] for o in objs}}


def leaders(rows: list[dict], top: int = 10) -> dict:
    """Лидерборд месяца — только утверждённые смены (HEAD утвердил)."""
    def pick(key, cond, rev=True, extra=None):
        xs = [r for r in rows if cond(r)]
        xs.sort(key=lambda r: ((r["_ok"][key] or 0) * (1 if rev else -1), *(extra(r) if extra else ())), reverse=True)
        return [{"id": r["id"], "name": r["name"], "value": r["_ok"][key], **({"absent": r["tot"]["absent"]} if key == "shifts" else {})}
                for r in xs[:top]]
    return {
        "m2": pick("m2", lambda r: r["_ok"]["m2"] > 0),
        "kpd": pick("kpd", lambda r: r["_ok"]["kpd"] is not None and r["_ok"]["plan_n"] >= MIN_SHIFTS),
        "stars": pick("stars", lambda r: r["_ok"]["stars"] is not None and r["_ok"]["stars_n"] >= MIN_SHIFTS),
        "shifts": pick("shifts", lambda r: r["_ok"]["shifts"] > 0, extra=lambda r: (-r["tot"]["absent"],)),
        "min_shifts": MIN_SHIFTS,
    }


def _public(rows):
    return [{k: x for k, x in r.items() if k != "_ok"} for r in rows]


@router.get("/tabel")
def tabel(ym: str | None = None, object_id: int | None = None, zone: str | None = None, p: dict = Depends(require_scheduler)):
    with db.pool.connection() as conn:
        t = build(conn, ym or now_ym(), object_id=object_id, zone=zone)
    if p["role_code"] == "head":   # лидерборд игры — только HEAD
        t["leaders"] = leaders(t["rows"])
    t["rows"] = _public(t["rows"])
    return t


@router.get("/tabel/my")
def tabel_my(ym: str | None = None, p: dict = Depends(active)):
    with db.pool.connection() as conn:
        t = build(conn, ym or now_ym(), person_id=p["id"])
    t["rows"] = _public(t["rows"])
    return t


@router.get("/tabel/day")
def tabel_day(person_id: int, day: date, p: dict = Depends(active)):
    """Клетка табеля: все смены человека за день — объект, время, этап, сложность, м² против нормы, звёзды, кто проверил, фото."""
    if p["role_code"] not in SCHEDULERS and p["id"] != person_id:
        raise HTTPException(403, "чужой табель видят только HEAD и МОП")
    a = datetime(day.year, day.month, day.day, tzinfo=TZ)
    with db.pool.connection() as conn:
        v = vals(conn)
        rows = conn.execute(
            """SELECT s.id, s.object_id, o.title AS obj, s.zone_code, s.started_at, s.ended_at, s.area_m2, s.plan_m2, s.kpd, s.stage,
                      s.complexity, s.at_height, s.outdoor, s.kind, s.status, s.work_done, s.note, s.cur_stars, s.cur_note,
                      s.fill_pct, s.detail_pct, s.ready_pct, s.works, s.parts, s.progress_at, pb.full_name AS progress_by,
                      cb.full_name AS cur_by, ch.full_name AS checked_by, s.photo_before, s.photo_after, s.role_code
               FROM shifts s LEFT JOIN objects o ON o.id=s.object_id LEFT JOIN people cb ON cb.id=s.cur_by LEFT JOIN people ch ON ch.id=s.checked_by
               LEFT JOIN people pb ON pb.id=s.progress_by
               WHERE s.person_id=%s AND s.status IN ('submitted','approved') AND s.started_at >= %s AND s.started_at < %s
               ORDER BY s.started_at""", (person_id, a, a + timedelta(days=1))).fetchall()
        off = conn.execute("SELECT late, created_at FROM days_off WHERE person_id=%s AND day=%s AND removed_at IS NULL",
                           (person_id, day)).fetchone()
        who = conn.execute("SELECT full_name FROM people WHERE id=%s", (person_id,)).fetchone()
    from .work import photos
    out = []
    for s in rows:
        h = ((s["ended_at"] - s["started_at"]).total_seconds() / 3600) if s["ended_at"] else None
        out.append({**{k: s[k] for k in ("id", "object_id", "obj", "zone_code", "started_at", "ended_at", "stage", "complexity", "at_height",
                                         "outdoor", "kind", "status", "work_done", "note", "cur_stars", "cur_note", "cur_by", "checked_by",
                                         "fill_pct", "detail_pct", "ready_pct", "progress_by", "progress_at")},
                    "works": [WORKS_BY.get(s["zone_code"], {}).get(w) or WORKS.get(w, w) for w in (s["works"] or [])],
                    "parts": parts_out(s["zone_code"], s["parts"]),
                    "stage_title": ", ".join(STAGE.get(k, k) for k in str(s["stage"] or "").split(",") if k) or None,
                    "hours": round(h, 1) if h is not None else None, "night": night_hours(v, s["started_at"], s["ended_at"]),
                    "m2": float(s["area_m2"]) if s["area_m2"] is not None else None, "plan": float(s["plan_m2"]) if s["plan_m2"] is not None else None,
                    "kpd": float(s["kpd"]) if s["kpd"] is not None else (round(float(s["area_m2"]) / float(s["plan_m2"]), 3) if s["area_m2"] and s["plan_m2"] else None),
                    **{k: x for k, x in photos({"photo_before": s["photo_before"], "photo_after": s["photo_after"]}).items() if k.endswith(("_url", "_full"))}})
    return {"person": who["full_name"] if who else "", "day": day.isoformat(), "shifts": out,
            "off": {"late": off["late"]} if off else None}


# ---------- этапы смены ползунками + ≈ м², готовность рисунка, доп. работы (HEAD 01.12) ----------

@router.get("/shift-progress/last")
def progress_last(object_id: int, zone: str = "mural", p: dict = Depends(active)):
    """Последняя отмеченная готовность рисунка на объекте — ползунок в конце смены начинается с неё; этапы и отметки зоны."""
    with db.pool.connection() as conn:
        r = conn.execute("""SELECT ready_pct FROM shifts WHERE object_id=%s AND zone_code=%s AND ready_pct IS NOT NULL
                              AND status IN ('submitted','approved') ORDER BY ended_at DESC NULLS LAST LIMIT 1""", (object_id, zone)).fetchone()
    return {"ready_pct": r["ready_pct"] if r else None,   # готовность росписи и печати — отдельно
            "stages": [{"key": k, "title": t, "m2": m} for k, (t, m) in STAGES.get(zone, {}).items()],
            "works": [{"key": k, "title": t} for k, t in WORKS_BY.get(zone, {}).items()]}


class ProgressIn(BaseModel):
    parts: dict[str, dict] | None = None
    fill_pct: int | None = Field(default=None, ge=0, le=100)     # старый формат (до 131)
    detail_pct: int | None = Field(default=None, ge=0, le=100)
    ready_pct: int | None = Field(default=None, ge=0, le=100)
    works: list[str] | None = Field(default=None, max_length=12)


@router.post("/shift-progress/{sid}")
def progress_fix(sid: int, b: ProgressIn, p: dict = Depends(active)):
    """Куратор ГИП (или проверяющий зоны) поправляет этапы смены при оценке; HEAD — всегда. Было → стало — в progress_was и журнале.
    У росписи правка ≈ м² пересчитывает «Сделано, м²» и КПД смены."""
    from .work import review_filter
    head = p["role_code"] == "head"
    with db.pool.connection() as conn, conn.transaction():
        s = conn.execute("SELECT x.* FROM shifts x JOIN objects o ON o.id=x.object_id WHERE x.id=%s", (sid,)).fetchone()
        if not s:
            raise HTTPException(404, "нет такой смены")
        if not head:
            cond, args = review_filter(p)
            ok = conn.execute(f"SELECT 1 FROM shifts x JOIN objects o ON o.id=x.object_id WHERE x.id=%s AND x.status='submitted' AND {cond}",
                              [sid, *args]).fetchone()
            if not ok:
                raise HTTPException(403, "поправить может куратор ГИП объекта до оценки или HEAD")
        z = s["zone_code"]
        parts = clean_parts(z, b.parts, b.fill_pct, b.detail_pct)
        works = clean_works(z, b.works)
        area, kpd = s["area_m2"], s["kpd"]
        m2 = parts_m2(parts) if z == "mural" else None
        if m2 is not None:
            area = m2
            kpd = round(m2 / float(s["plan_m2"]), 3) if s["plan_m2"] else kpd
        was = {k: (float(s[k]) if k in ("area_m2", "kpd") and s[k] is not None else s[k])
               for k in ("parts", "fill_pct", "detail_pct", "ready_pct", "works", "area_m2", "kpd")}
        from psycopg.types.json import Jsonb
        conn.execute("""UPDATE shifts SET parts=%s, fill_pct=%s, detail_pct=%s, ready_pct=%s, works=%s, area_m2=%s, kpd=%s,
                               progress_by=%s, progress_at=now(), progress_was=coalesce(progress_was, %s) WHERE id=%s""",
                     (Jsonb(parts) if parts else None, (parts or {}).get("fill", {}).get("pct"), (parts or {}).get("detail", {}).get("pct"),
                      b.ready_pct, works, area, kpd, p["id"], Jsonb(was), sid))
        db.audit(conn, p["id"], "shift_progress", "shifts", sid, {"was": was, "now": {**b.model_dump(), "parts": parts}})
    return {"ok": True, "parts": parts_out(z, parts), "ready_pct": b.ready_pct, "works": works,
            "area_m2": float(area) if area is not None else None}


# ---------- выходные на неделю ----------

def _week_state(conn, pid: int, week: date, v: dict, now: datetime) -> dict:
    days = [week + timedelta(days=i) for i in range(7)]
    marks = off_map(conn, [pid], week, week + timedelta(days=7)).get(pid, {})
    saved = conn.execute("SELECT saved_at FROM days_off_weeks WHERE person_id=%s AND week=%s", (pid, week)).fetchone()
    dl = deadline(v, week)
    open_all = now < dl
    worked = {_day(r["started_at"]) for r in conn.execute(
        "SELECT started_at FROM shifts WHERE person_id=%s AND status IN ('submitted','approved') AND started_at >= %s AND started_at < %s",
        (pid, datetime(week.year, week.month, week.day, tzinfo=TZ), datetime(week.year, week.month, week.day, tzinfo=TZ) + timedelta(days=7))).fetchall()}
    return {"week": week.isoformat(), "deadline": dl.isoformat(), "open": open_all, "saved": bool(saved and saved["saved_at"]),
            "days": [{"day": d.isoformat(), "wd": WD[d.weekday()], "n": d.day, "off": d in marks, "late": marks.get(d, False),
                      "worked": d in worked, "can": open_all or d >= now.date()} for d in days]}


@router.get("/daysoff")
def daysoff(person_id: int | None = None, p: dict = Depends(active)):
    """Эта и следующая неделя: какие дни отмечены выходными, до какого времени можно менять."""
    pid = person_id if person_id and p["role_code"] == "head" else p["id"]
    now = _now()
    with db.pool.connection() as conn:
        v = vals(conn)
        w = week_of(now.date())
        return {"weeks": [_week_state(conn, pid, w, v, now), _week_state(conn, pid, w + timedelta(days=7), v, now)],
                "deadline_time": "%02d:%02d" % _hm(v.get("dayoff.deadline"), "10:00")}


class OffIn(BaseModel):
    week: date
    days: list[date] = Field(default_factory=list, max_length=7)
    person_id: int | None = None   # HEAD может отметить за человека


@router.post("/daysoff")
def daysoff_save(b: OffIn, p: dict = Depends(active)):
    head = p["role_code"] == "head"
    pid = b.person_id if b.person_id and head else p["id"]
    week = week_of(b.week)
    now = _now()
    if week < week_of(now.date()) and not head:
        raise HTTPException(400, "прошлую неделю менять нельзя — напиши HEAD обращение")
    if any(week_of(d) != week for d in b.days):
        raise HTTPException(400, "дни — из одной недели")
    with db.pool.connection() as conn, conn.transaction():
        v = vals(conn)
        dl = deadline(v, week)
        late = now >= dl
        cur = off_map(conn, [pid], week, week + timedelta(days=7)).get(pid, {})
        want = set(b.days)
        can = (lambda d: True) if head or not late else (lambda d: d >= now.date())
        bad = [d for d in (want ^ set(cur)) if not can(d)]
        if bad:
            raise HTTPException(400, f"срок прошёл ({dl.strftime('%d.%m %H:%M')}): менять можно только с сегодняшнего дня")
        for d in set(cur) - want:
            conn.execute("UPDATE days_off SET removed_at=now(), removed_by=%s WHERE person_id=%s AND day=%s AND removed_at IS NULL",
                         (p["id"], pid, d))
        for d in want - set(cur):
            conn.execute("INSERT INTO days_off (person_id, day, late, by_id) VALUES (%s,%s,%s,%s)", (pid, d, late and not head, p["id"]))
        conn.execute("""INSERT INTO days_off_weeks (person_id, week, saved_at) VALUES (%s,%s,now())
                        ON CONFLICT (person_id, week) DO UPDATE SET saved_at=now()""", (pid, week))
        db.audit(conn, p["id"], "days_off", "people", pid, {"week": week.isoformat(), "days": sorted(d.isoformat() for d in want)})
        return _week_state(conn, pid, week, v, now)


def tick(conn, now: datetime | None = None) -> int:
    """Воскресенье с 18:00 (таймер sync_objects → hrbot.tick): всем на сменах один раз — «отметь выходные на неделю»."""
    now = now or _now()
    if now.weekday() != 6 or now.hour < 18 or now.hour >= 22:
        return 0
    week = week_of(now.date()) + timedelta(days=7)
    from . import notify
    from .config import settings
    n = 0
    for r in conn.execute("""SELECT pe.id, pe.tg_id FROM people pe
                             LEFT JOIN days_off_weeks w ON w.person_id=pe.id AND w.week=%s
                             WHERE pe.status='active' AND pe.tg_id > 0 AND pe.role_code = ANY(%s) AND pe.guest_until IS NULL
                               AND w.saved_at IS NULL AND w.reminded_at IS NULL""", (week, list(SHIFT_ROLES))).fetchall():
        try:
            notify.SEND(r["tg_id"], f"Отметь выходные на неделю {week.strftime('%d.%m')}–{(week + timedelta(days=6)).strftime('%d.%m')}: "
                                    f"«Кабинет» → «Выходные». До понедельника {'%02d:%02d' % _hm(vals(conn).get('dayoff.deadline'), '10:00')}. "
                                    "Нет выходных — просто нажми «Сохранить».",
                        [[{"text": "Отметить выходные", "web_app": {"url": settings.public_origin.rstrip('/') + "/?go=off"}}]])
        except Exception as e:  # noqa: BLE001
            print("dayoff remind:", e)
            continue
        conn.execute("""INSERT INTO days_off_weeks (person_id, week, reminded_at) VALUES (%s,%s,now())
                        ON CONFLICT (person_id, week) DO UPDATE SET reminded_at=now()""", (r["id"], week))
        n += 1
    return n
