"""КПД и загрузка всей команды за месяц (HEAD 05.12, выбрал «Из того, что уже есть»: людям ничего нового не добавляем).

Источники — только то, что уже пишется:
- смены (табель, tabel.build): дни, часы, смены (÷ shift.hours), сверх shift.hours в день, м², КПД к норме, звёзды,
  прогулы и выходные (с 01.12), ждёт проверки;
- загрузка = вышел дней ÷ доступных дней (прошедшие дни месяца с первого рабочего дня человека минус отмеченные выходные);
- МОП — сданные сделки месяца и выручка без НДС из Битрикса (тот же источник, что % МОП);
- дизайнеры — отдельный блок designday (отчёт дня), здесь не дублируются.
Пометки «на что смотреть» — только подсказка HEAD, на деньги не влияют.
"""
from datetime import date

from fastapi import APIRouter, Depends

from . import db, tabel
from .deps import require_head
from .finance import TZ, bounds, now_ym

router = APIRouter(prefix="/api/teamkpd")
DESIGN = ("lead_designer", "designer_asst")
MOP = ("mop", "mop_vip")
LOW_KPD, LOW_STARS, LOW_LOAD = 0.8, 3.5, 0.5


def _avail(cells: list[dict], first: date, d0: date, today: date) -> int:
    """Доступных дней: прошедшие дни месяца (с первого дня человека) без отмеченных выходных."""
    n = 0
    for c in cells:
        dd = date(d0.year, d0.month, c["d"])
        if c["st"] in ("work", "pend"):   # вышел — день доступный всегда (и до даты в системе)
            n += 1
        elif first <= dd < today and c["st"] != "off":
            n += 1
    return n


def _mop(conn, ym: str) -> tuple[list[dict], str]:
    people = conn.execute("""SELECT id, full_name, role_code, bitrix_user_id FROM people
                             WHERE status='active' AND role_code = ANY(%s) ORDER BY full_name""", (list(MOP),)).fetchall()
    if not people:
        return [], ""
    from . import bx
    y, m = int(ym[:4]), int(ym[5:])
    try:
        deals, _, _ = bx.month_deals(y, m)
        vat = float(bx._vals().get("vat") or 0)
    except Exception as e:  # noqa: BLE001 — Битрикс недоступен: сводка по сменам всё равно нужна
        return [{"id": p["id"], "name": p["full_name"], "deals": None, "net": None} for p in people], f"сделки МОП из Битрикса не прочитаны ({e})"
    out = []
    for p in people:
        mine = [d for d in deals if p["bitrix_user_id"] and str(d.get("manager_id")) == str(p["bitrix_user_id"])]
        out.append({"id": p["id"], "name": p["full_name"], "deals": len(mine), "net": round(bx.deals_net(mine, vat)) if mine else 0,
                    "linked": bool(p["bitrix_user_id"])})
    out.sort(key=lambda x: -(x["net"] or 0))
    return out, ""


def month(conn, ym: str, mop: bool = True) -> dict:
    t = tabel.build(conn, ym)
    d0, _ = bounds(ym)
    today = tabel._now().date()
    full = t["shift_hours"]
    starts = {r["id"]: r["created_at"] for r in conn.execute("SELECT id, created_at FROM people WHERE id = ANY(%s)",
                                                              ([r["id"] for r in t["rows"]],)).fetchall()}
    rows = []
    for r in t["rows"]:
        if r["role"] in DESIGN or r["role"] in MOP:
            continue
        tot = r["tot"]
        st = starts.get(r["id"])
        first = max(d0, st.astimezone(TZ).date()) if st else d0
        avail = _avail(r["cells"], first, d0, today)
        over = round(sum(max(0.0, c["h"] - full) for c in r["cells"] if c["st"] in ("work", "pend")), 1)
        load = round(tot["days"] / avail, 2) if avail else None
        notes = []
        if tot["kpd"] is not None and tot["kpd"] < LOW_KPD:
            notes.append(f"КПД {round(tot['kpd'] * 100)}%")
        if tot["stars"] is not None and tot["stars"] < LOW_STARS:
            notes.append(f"оценка ★{tot['stars']:g}")
        if tot["absent"]:
            notes.append(f"не вышел без отметки {tot['absent']} дн.")
        if load is not None and load < LOW_LOAD and avail >= 5:
            notes.append(f"загрузка {round(load * 100)}%")
        if tot["pend"]:
            notes.append(f"ждёт проверки {tot['pend']} дн.")
        rows.append({"id": r["id"], "name": r["name"], "role": r["role"], "role_title": r["role_title"], "group": r["group"],
                     "days": tot["days"], "avail": avail, "load": load, "hours": tot["hours"], "shifts": tot["shifts"], "over": over,
                     "night": tot["night"], "m2": tot["m2"], "kpd": tot["kpd"], "stars": tot["stars"], "objects": tot["objects"],
                     "off": tot["off"], "absent": tot["absent"], "pend": tot["pend"], "notes": notes})
    mops, warn = _mop(conn, ym) if mop else ([], "")
    return {"ym": ym, "shift_hours": full, "groups": t["groups"], "rows": rows, "mop": mops, "warn": warn,
            "note": "Из табеля, смен и сделок — людям ничего нового. Пометки — подсказка, на деньги не влияют."}


@router.get("")
def team(ym: str | None = None, _: dict = Depends(require_head)):
    with db.pool.connection() as conn:
        return month(conn, ym or now_ym())


def summary_text(m: dict) -> str:
    from .payday import month_name
    lines = [f"👥 <b>Загрузка и КПД команды за {month_name(m['ym'])}</b>"]
    by: dict[str, list] = {}
    for r in m["rows"]:
        by.setdefault(r["group"], []).append(r)
    for g, rs in by.items():
        lines.append(f"\n<b>{m['groups'].get(g, g)}</b>")
        for r in sorted(rs, key=lambda x: -x["hours"]):
            if not r["days"] and not r["absent"]:
                continue
            bits = [f"{r['days']} дн.", f"{r['shifts']:g} смен"]
            if r["load"] is not None:
                bits.append(f"загрузка {round(r['load'] * 100)}%")
            if r["m2"]:
                bits.append(f"{r['m2']:g} м²")
            if r["kpd"] is not None:
                bits.append(f"КПД {round(r['kpd'] * 100)}%")
            if r["stars"] is not None:
                bits.append(f"★{r['stars']:g}")
            if r["over"]:
                bits.append(f"сверх {m['shift_hours']:g} ч: {r['over']:g} ч")
            lines.append(f"• {r['name']} — " + ", ".join(bits) + (f" ⚠ {'; '.join(r['notes'])}" if r["notes"] else ""))
    if m["mop"]:
        lines.append("\n<b>Продажи</b>")
        for x in m["mop"]:
            lines.append(f"• {x['name']} — " + ("нет данных Битрикса" if x["deals"] is None else
                         f"сдано сделок {x['deals']}, выручка без НДС {x['net']:,.0f} ₸".replace(",", " ")))
    if m["warn"]:
        lines.append(m["warn"])
    tail = "\nПомечено ⚠ — на что посмотреть. Подробно — «Команда» → «КПД»."
    text = "\n".join(lines)
    if len(text) + len(tail) > 4000:   # лимит Telegram 4096
        text = text[:3900].rsplit("\n", 1)[0] + "\n…"
    return text + tail
