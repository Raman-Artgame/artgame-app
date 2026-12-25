"""КПД дизайна (HEAD 05.12): «во сколько пришёл, во сколько ушёл — обязательно; в конце дня полноценно, что и как делал;
система считает, оправданы ли часы»; «то же у Малики — сколько в среднем на одну задачу, эскиз, дизайн; сводкой мне раз в месяц».

- «Лента дня»: что дизайнер сделал в приложении за рабочий день (audit_log) — по сделкам; пустые промежутки > GAP_H часов.
  Из неё — подсказка отчёта дня. Работу в Photoshop/Corel, звонки и встречи приложение не видит — их дизайнер вписывает сам.
- Отчёт дня (shifts.report, report_att): строки «сделка / доп. задание / задача HEAD / прочее» + часы + что сделано, хотя бы
  один скрин; сумма часов = длина дня (± REPORT_SLACK_H). Проверяет work.finish_shift через check().
- Сводка месяца: часы по видам и сделкам, эскизы отправлены/утверждены, часов на задачу (и среднее по дизайнерам), в срок,
  круги правок, отвлечения на задачи HEAD, дни сверх рабочего дня с флагом 🟢/🟡/🔴. Флаги — только для анализа:
  на обкатке (HEAD 05.12) все сверхурочные засчитываются, деньги считает finance.
- HEAD 22.12: смену у дизайнеров убрали (work.no_shift). Новых дней и отчётов нет, прошлые остаются в сводке; без дней —
  только эскизы, сроки и правки.
"""
import uuid
from collections import defaultdict
from datetime import date, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from . import chatfiles, db
from . import constants as consts
from .finance import OVERTIME, TZ, bounds
from .work import active

router = APIRouter(prefix="/api/designday")
DESIGNERS = ("lead_designer", "designer_asst")
GAP_H = 2              # пусто в ленте дольше — подсветка («черновик в задание каждые 2–3 ч»)
REPORT_SLACK_H = 0.5   # отчёт: сумма часов может отличаться от длины дня не больше чем на полчаса
OTHER_MAX = 0.3        # «прочего» больше 30 % дня — пункт в флаг
MAX_SHOTS = 5
KINDS = {"deal": "Сделка", "xtask": "Доп. задание", "head": "Задача HEAD", "other": "Прочее"}
LABEL = {"file_add": "файл", "design_task_add": "задача", "design_task_edit": "задача", "design_task_ask": "вопрос МОП",
         "design_task_answer": "ответ", "design_brief_link": "бриф", "design_ai_sketch": "ИИ-эскиз", "design_ai_more": "ИИ-эскиз",
         "design_gpt_prompt": "промпт", "design_ai_mark": "ИИ-эскиз", "design_size": "размер", "design_material_role": "материалы",
         "proj_msg_add": "чат проекта", "catalog_add": "каталог", "catalog_edit": "каталог", "catalog_send": "каталог",
         "design_extra_add": "доп. работа"}


class Row(BaseModel):
    kind: str = Field(pattern="^(deal|xtask|head|other)$")
    ref: int | None = None                     # № сделки или доп. задания
    title: str | None = Field(default=None, max_length=200)
    hours: float = Field(gt=0, le=24)
    note: str = Field(min_length=3, max_length=1000)


def _deal(conn, a: dict) -> int | None:
    d = a.get("data") or {}
    for k in ("deal", "object"):
        if str(d.get(k) or "").isdigit():
            return int(d[k])
    if a["entity"] == "design_tasks" and str(a["entity_id"] or "").isdigit():
        r = conn.execute("SELECT deal_id FROM design_tasks WHERE id=%s", (int(a["entity_id"]),)).fetchone()
        return r and r["deal_id"]
    if a["entity"] == "objects" and str(a["entity_id"] or "").isdigit():
        return int(a["entity_id"])
    return None


def feed(conn, pid: int, t0: datetime, t1: datetime) -> dict:
    """Лента: действия человека в приложении с t0 по t1 — блоки по сделкам и пустые промежутки."""
    acts = conn.execute("""SELECT at, action, entity, entity_id, data FROM audit_log WHERE person_id=%s AND at >= %s AND at < %s
                           AND action NOT LIKE 'shift%%' AND action NOT LIKE 'viewas%%' ORDER BY at""", (pid, t0, t1)).fetchall()
    blocks: dict = {}
    for a in acts:
        did = _deal(conn, a)
        key = ("deal", did) if did else ("xtask", int(a["entity_id"])) if a["entity"] == "extra_tasks" else \
            ("other", "cat") if a["entity"] == "design_catalogs" else ("other", "app")
        if key == ("other", "app") and a["action"] not in LABEL:
            continue   # служебное (вход, профиль) — не блок отчёта, но присутствие в приложении (промежутки) учитывает
        b = blocks.setdefault(key, {"kind": key[0], "ref": did if did else key[1] if key[0] == "xtask" else None,
                                    "n": 0, "first": a["at"], "last": a["at"], "what": defaultdict(int)})
        b["n"] += 1
        b["last"] = a["at"]
        b["what"][LABEL.get(a["action"], "действие")] += 1
    titles = {}
    ids = [b["ref"] for b in blocks.values() if b["kind"] == "deal"]
    if ids:
        titles = {r["id"]: r["title"] for r in conn.execute("SELECT id, title FROM objects WHERE id = ANY(%s)", (ids,)).fetchall()}
        for r in conn.execute("SELECT DISTINCT ON (deal_id) deal_id, deal_title FROM design_tasks WHERE deal_id = ANY(%s)", (ids,)).fetchall():
            titles.setdefault(r["deal_id"], r["deal_title"])
    out = []
    for (k, ref), b in blocks.items():
        title = f"№{b['ref']} {titles.get(b['ref'], '')}".strip() if k == "deal" else "Каталоги" if ref == "cat" else \
            f"Доп. задание №{ref}" if k == "xtask" else "Другое в приложении"
        span = (b["last"] - b["first"]).total_seconds() / 3600
        out.append({"kind": k, "ref": b["ref"], "title": title, "n": b["n"], "first": b["first"], "last": b["last"],
                    "what": ", ".join(f"{w} ×{c}" if c > 1 else w for w, c in b["what"].items()),
                    "guess_h": max(0.5, round((span + 0.5) * 2) / 2)})
    out.sort(key=lambda b: b["first"])
    marks = [t0] + [a["at"] for a in acts] + [t1]
    gaps = [{"from": a, "to": b, "hours": round((b - a).total_seconds() / 3600, 1)}
            for a, b in zip(marks, marks[1:]) if (b - a).total_seconds() > GAP_H * 3600]
    return {"blocks": out, "gaps": gaps, "actions": len(acts)}


def _open(conn, pid: int) -> dict | None:
    return conn.execute("""SELECT * FROM shifts WHERE person_id=%s AND status='open' AND kind='workshop' AND zone_code='design'
                           ORDER BY started_at DESC LIMIT 1""", (pid,)).fetchone()


@router.get("/feed")
def my_feed(p: dict = Depends(active)):
    """Подсказка отчёта дня: лента с начала рабочего дня + мои задачи и доп. задания, чтобы выбрать строку."""
    with db.pool.connection() as conn:
        s = _open(conn, p["id"])
        if not s:
            raise HTTPException(404, "Рабочий день не начат")
        now = datetime.now(TZ)
        f = feed(conn, p["id"], s["started_at"], now)
        f["tasks"] = conn.execute("""SELECT DISTINCT ON (deal_id) deal_id AS ref, '№' || deal_id || ' ' || deal_title AS title FROM design_tasks
                                     WHERE designer_id=%s AND status='active' AND stage <> 'done' ORDER BY deal_id, id DESC""", (p["id"],)).fetchall()
        f["xtasks"] = conn.execute("SELECT id AS ref, title FROM extra_tasks WHERE person_id=%s AND status='work' ORDER BY id", (p["id"],)).fetchall()
        f["started_at"], f["kinds"], f["gap_h"] = s["started_at"], KINDS, GAP_H
        return f


def check(conn, p: dict, row: dict, ended_at: datetime, rows: list[Row] | None, shots: list) -> tuple[list[dict], list[int]] | None:
    """Отчёт дня дизайнера — обязателен (HEAD 05.12). Возвращает (строки, id скринов) или None, если это не рабочий день дизайна."""
    if row.get("kind") != "workshop" or row.get("zone_code") != "design":
        return None
    if not rows:
        raise HTTPException(422, "Распиши день: на что ушли часы — сделки, доп. задания, задачи HEAD, прочее")
    total = (ended_at - row["started_at"]).total_seconds() / 3600
    got = sum(r.hours for r in rows)
    if abs(got - total) > REPORT_SLACK_H:
        raise HTTPException(422, f"Расписано {got:g} ч, а день длился {total:.1f} ч — распиши все часы (± полчаса)")
    if any(r.kind in ("deal", "xtask") and not r.ref for r in rows):
        raise HTTPException(422, "У строки «Сделка» или «Доп. задание» выбери номер")
    if not shots:
        raise HTTPException(422, "Добавь хотя бы один скрин работы за день")
    if len(shots) > MAX_SHOTS:
        raise HTTPException(422, f"Скринов — не больше {MAX_SHOTS}")
    ids = [chatfiles.save(conn, p, f, uuid.uuid5(row["client_uid"], f"report{i}"))[0] for i, f in enumerate(shots)]
    return [r.model_dump() for r in rows], ids


def _flag(issues: list[str], has_report: bool) -> str:
    if not has_report or len(issues) >= 2:
        return "red"
    return "yellow" if issues else "green"


def month(conn, ym: str, only: int | None = None) -> dict:
    """Сводка «КПД дизайна» за месяц ym (YYYY-MM)."""
    a, b = bounds(ym)
    t0, t1 = datetime(a.year, a.month, 1, tzinfo=TZ), datetime(b.year, b.month, 1, tzinfo=TZ)
    v = consts.latest(conn)
    day_h = v.get(OVERTIME[0])
    people = conn.execute("""SELECT id, full_name, role_code FROM people WHERE status='active' AND role_code = ANY(%s)
                             AND (%s::bigint IS NULL OR id=%s) ORDER BY role_code DESC, full_name""", (list(DESIGNERS), only, only)).fetchall()
    out = []
    for pe in people:
        days = conn.execute("""SELECT id, started_at, ended_at, status, report, report_att, time_edited, time_note FROM shifts
                               WHERE person_id=%s AND kind='workshop' AND zone_code='design' AND ended_at IS NOT NULL
                                 AND status NOT IN ('rejected','cancelled') AND started_at >= %s AND started_at < %s ORDER BY started_at""",
                            (pe["id"], t0, t1)).fetchall()
        by_kind, by_deal, dlist = defaultdict(float), defaultdict(float), []
        hours = over_h = 0.0
        for s in days:
            h = (s["ended_at"] - s["started_at"]).total_seconds() / 3600
            hours += h
            rep = s["report"] or []
            other = sum(r["hours"] for r in rep if r["kind"] == "other")
            for r in rep:
                by_kind[r["kind"]] += r["hours"]
                if r["kind"] == "deal" and r.get("ref"):
                    by_deal[r["ref"]] += r["hours"]
            gaps = feed(conn, pe["id"], s["started_at"], s["ended_at"])["gaps"]
            issues = []
            if gaps:
                issues.append(f"пусто в приложении {sum(g['hours'] for g in gaps):g} ч")
            if rep and other / h > OTHER_MAX:
                issues.append(f"«прочее» {other:g} из {h:.1f} ч")
            if s["time_edited"]:
                issues.append("время поправлено")
            over = max(0.0, h - day_h) if pe["role_code"] == "lead_designer" and day_h else 0.0
            over_h += over
            dlist.append({"id": s["id"], "day": s["started_at"].astimezone(TZ).date(), "start": s["started_at"], "end": s["ended_at"],
                          "hours": round(h, 2), "over": round(over, 2), "report": rep, "issues": issues, "status": s["status"],
                          "flag": _flag(issues, bool(rep)) if over else None})
        sent = conn.execute("""SELECT count(DISTINCT a.entity_id) AS n FROM audit_log a JOIN design_tasks t ON t.id::text=a.entity_id
                               WHERE a.action='design_task_edit' AND a.data->>'stage'='mop' AND t.designer_id=%s AND a.at >= %s AND a.at < %s""",
                            (pe["id"], t0, t1)).fetchone()["n"]
        done = conn.execute("""SELECT id, deal_id, deadline, approved_at, rounds FROM design_tasks WHERE designer_id=%s AND status='active'
                               AND stage='done' AND approved_at >= %s AND approved_at < %s""", (pe["id"], t0, t1)).fetchall()
        per_deal = defaultdict(int)
        for t in done:
            per_deal[t["deal_id"]] += 1
        spent = {}   # часы на сделку за всё время по отчётам — сколько реально ушло на утверждённый эскиз
        if per_deal:
            for r in conn.execute("""SELECT (x->>'ref')::bigint AS deal, sum((x->>'hours')::float) AS h FROM shifts s, jsonb_array_elements(s.report) x
                                     WHERE s.person_id=%s AND s.report IS NOT NULL AND s.status NOT IN ('rejected','cancelled') AND x->>'kind'='deal' AND (x->>'ref')::bigint = ANY(%s)
                                     GROUP BY 1""", (pe["id"], list(per_deal))).fetchall():
                spent[r["deal"]] = r["h"]
        tracked = [spent[d] / n for d, n in per_deal.items() for _ in range(n) if spent.get(d)]
        with_dl = [t for t in done if t["deadline"]]
        on_time = sum(1 for t in with_dl if t["approved_at"].astimezone(TZ).date() <= t["deadline"])
        titles = {r["id"]: r["title"] for r in conn.execute("SELECT id, title FROM objects WHERE id = ANY(%s)", (list(by_deal),)).fetchall()} if by_deal else {}
        reported = sum(by_kind.values())
        out.append({
            "person_id": pe["id"], "name": pe["full_name"], "role": pe["role_code"], "overtime_on": pe["role_code"] == "lead_designer",
            "days": len(days), "hours": round(hours, 1), "avg_day": round(hours / len(days), 1) if days else None,
            "over_h": round(over_h, 1), "over_days": sum(1 for d in dlist if d["over"]),
            "flags": {c: sum(1 for d in dlist if d["flag"] == c) for c in ("green", "yellow", "red")},
            "no_report": sum(1 for d in dlist if not d["report"]),
            "by_kind": {k: round(by_kind.get(k, 0), 1) for k in KINDS}, "reported": round(reported, 1),
            "deals": sorted(({"ref": d, "title": f"№{d} {titles.get(d, '')}".strip(), "hours": round(h, 1)} for d, h in by_deal.items()),
                            key=lambda x: -x["hours"])[:15],
            "sent": sent, "done": len(done), "per_task": round(sum(tracked) / len(tracked), 1) if tracked else None,
            "on_time": round(100 * on_time / len(with_dl)) if with_dl else None,
            "rounds": round(sum(t["rounds"] or 0 for t in done) / len(done), 1) if done else None,
            "head_share": round(100 * by_kind.get("head", 0) / reported) if reported else None,
            "xtasks": conn.execute("SELECT count(*) AS n FROM extra_tasks WHERE person_id=%s AND status='accepted' AND pay_ym=%s",
                                   (pe["id"], ym)).fetchone()["n"],
            "day_list": dlist})
    per = [x["per_task"] for x in out if x["per_task"]]
    return {"ym": ym, "day_h": day_h, "people": out, "team_per_task": round(sum(per) / len(per), 1) if per else None,
            "note": "Флаги 🟢/🟡/🔴 — только для анализа: на обкатке все сверхурочные засчитываются (HEAD 05.12)."}


@router.get("/kpd")
def kpd(ym: str | None = None, p: dict = Depends(active)):
    """HEAD — все дизайнеры; дизайнер — только себя."""
    ym = ym or datetime.now(TZ).strftime("%Y-%m")
    if p["role_code"] == "head":
        only = None
    elif p["role_code"] in DESIGNERS:
        only = p["id"]
    else:
        raise HTTPException(403)
    with db.pool.connection() as conn:
        return month(conn, ym, only)


def _prev_ym(d: date) -> str:
    return (d.replace(day=1) - timedelta(days=1)).strftime("%Y-%m")


def summary_text(m: dict) -> str:
    from .payday import month_name
    lines = [f"📐 <b>КПД дизайна за {month_name(m['ym'])}</b>"]
    for x in m["people"]:
        k = x["by_kind"]
        if not x["days"]:   # HEAD 22.12: смен у дизайнеров нет — остаются эскизы, сроки, правки
            lines.append(f"\n<b>{x['name']}</b>")
        else:
            lines.append(f"\n<b>{x['name']}</b>: {x['days']} дн., {x['hours']:g} ч (в среднем {x['avg_day']:g} ч в день)"
                     + (f", сверхурочные {x['over_h']:g} ч за {x['over_days']} дн. — 🟢{x['flags']['green']} 🟡{x['flags']['yellow']} 🔴{x['flags']['red']}"
                        if x["overtime_on"] and x["over_days"] else ""))
            lines.append(f"Сделки {k['deal']:g} ч · доп. задания {k['xtask']:g} ч · задачи HEAD {k['head']:g} ч · прочее {k['other']:g} ч"
                         + (f" · без отчёта {x['no_report']} дн." if x["no_report"] else ""))
        lines.append(f"Эскизов отправлено {x['sent']}, утверждено {x['done']}"
                     + (f", в среднем {x['per_task']:g} ч на задачу" if x["per_task"] else "")
                     + (f", в срок {x['on_time']}%" if x["on_time"] is not None else "")
                     + (f", правок {x['rounds']:g} круга" if x["rounds"] is not None else "") + ".")
    if m["team_per_task"]:
        lines.append(f"\nСреднее по дизайнерам: {m['team_per_task']:g} ч на задачу.")
    flags = "Флаги — только для анализа, сверхурочные на обкатке засчитываются все. " if any(x["days"] for x in m["people"]) else ""
    lines.append(flags + "Подробно — «Команда» → «КПД».")
    return "\n".join(lines)


def remind(send, go, now: datetime | None = None) -> int:
    """1-го числа — HEAD сводка за прошлый месяц (один раз, notices)."""
    now = (now or datetime.now(TZ)).astimezone(TZ)
    if now.day != 1:
        return 0
    ym = _prev_ym(now.date())
    from . import teamkpd
    sent = 0
    with db.pool.connection() as conn:
        head = conn.execute("SELECT id, tg_id FROM people WHERE role_code='head' AND status='active' AND tg_id IS NOT NULL ORDER BY id LIMIT 1").fetchone()
        if not head:
            return 0
        # HEAD 05.12: команда целиком (табель, смены, сделки МОП) + дизайн подробно — двумя сообщениями, каждое один раз
        for key, build, text, has in ((f"teamkpd:{ym}", teamkpd.month, teamkpd.summary_text, lambda m: any(r["days"] for r in m["rows"]) or m["mop"]),
                                      (f"designkpd:{ym}", month, summary_text, lambda m: any(x["days"] or x["sent"] or x["done"] for x in m["people"]))):
            if conn.execute("SELECT 1 FROM notices WHERE person_id=%s AND key=%s", (head["id"], key)).fetchone():
                continue
            m = build(conn, ym)
            conn.commit()
            if not has(m):
                continue
            send(head["tg_id"], text(m), go("Открыть", "people:kpd"))
            conn.execute("INSERT INTO notices (person_id, key) VALUES (%s, %s) ON CONFLICT DO NOTHING", (head["id"], key))
            conn.commit()
            sent += 1
        return sent
