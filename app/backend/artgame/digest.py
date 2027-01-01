"""«Сводка недели» HEAD (HEAD 29.12: «не нужно, чтобы это в бот постоянно попадало, может, сводкой раз в неделю?…
относительно ОП… подробная информация о МОП, кто как справляется и какие изменения нужно сделать, сразу с рекомендациями»).

По понедельникам с 9:00 — одно сообщение лично HEAD, подробно — экран «Ещё → Сводка» (GET /api/head/digest).
- Отдел продаж: каждый МОП за неделю (пн–вс) рядом с позапрошлой: лиды, новые сделки, согласованные КП, закрыто и потеряно,
  звонки, как быстро отвечал ждущим клиентам. «Сейчас» — провалы, ожидания и пустые карточки на момент сборки (salesdesk).
- Рекомендации — правилами, только из этих фактов: что сделать, почему и какие сделки открыть. ИИ их не пишет, выдумать нечего.
- Объекты: люди сверх лимита, пустая команда, перерасход смен, сдача и продакшн без отметки, незакрытый набор людей.
Раньше об этом бот писал HEAD по каждому поводу; кураторам и МОП напоминания остались как были. Оценки видит только HEAD.
"""
import html
import statistics
from datetime import date, datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException
from psycopg.types.json import Jsonb

from . import bx, db
from .config import settings
from .deps import require_head

router = APIRouter(prefix="/api")

MOP_ROLES = ["mop", "mop_vip"]
MANY_CARDS = 3        # столько пустых карточек или переходов мимо приложения — уже повод сказать МОП
SLOW_SHARE = 1 / 3    # доля клиентов, ждавших дольше срока, с которой ответ — проблема, а не случайность
ITEMS = 6             # сделок-ссылок у одной рекомендации


def _tz():
    from .notify import TZ
    return TZ


def last_week(today: date | None = None) -> date:
    """Понедельник последней полной недели."""
    d = today or datetime.now(_tz()).date()
    return d - timedelta(days=d.weekday() + 7)


def _pl(n: int, a: str, b: str, c: str) -> str:
    m, h = n % 10, n % 100
    return a if m == 1 and h != 11 else b if 2 <= m <= 4 and not 12 <= h <= 14 else c


def _money(x) -> str:
    return f"{x:,.0f} ₸".replace(",", " ")


def _span(week: date) -> str:
    return f"{week:%d.%m}–{week + timedelta(days=6):%d.%m}"


def _mins(m: float) -> str:
    return f"{round(m)} мин" if m < 90 else f"{m / 60:.0f} ч" if m < 48 * 60 else f"{m / 1440:.0f} дн."


# ---------- факты недели по МОП ----------

def _facts(conn, ids: list[int], persons: dict, week: date, reply_min: float, warns: list) -> dict:
    """{id МОП в Битриксе: цифры недели}. Не прочитали источник — цифры нет (None), а не ноль."""
    t0 = datetime.combine(week, datetime.min.time(), _tz())
    t1 = t0 + timedelta(days=7)
    a, b = t0.isoformat(), t1.isoformat()
    out = {i: {"leads": None, "deals": None, "won": None, "won_sum": None, "lost": None, "lost_sum": None, "calls": None, "missed": None,
               "lost_items": [], "waits": 0, "answered": 0, "slow": 0, "reply_med": None, "kp": 0, "kp_sum": 0.0, "outside": 0} for i in ids}

    def load(what, fn):
        try:
            return fn()
        except Exception as e:  # noqa: BLE001 — один источник не роняет сводку
            print(f"digest {what}: {type(e).__name__}: {e}")
            if what not in warns:
                warns.append(what)
            return None

    def mine(rows, key="ASSIGNED_BY_ID"):
        by: dict = {i: [] for i in ids}
        for r in rows:
            i = int(r.get(key) or 0)
            if i in by:
                by[i].append(r)
        return by.items()

    rows = load("лиды", lambda: bx.read_all("crm.lead.list", {"filter": {">=DATE_CREATE": a, "<DATE_CREATE": b, "ASSIGNED_BY_ID": ids},
                                                              "select": ["ID", "TITLE", "ASSIGNED_BY_ID", "STATUS_ID"]}))
    if rows is not None:
        vac = load("статусы лидов", _vacancy) or set()   # соискатели — не клиенты
        for i, rs in mine([r for r in rows if r.get("STATUS_ID") not in vac]):
            out[i]["leads"] = len(rs)
    sel = ["ID", "TITLE", "OPPORTUNITY", "ASSIGNED_BY_ID"]
    rows = load("новые сделки", lambda: bx.read_all("crm.deal.list", {"filter": {"CATEGORY_ID": [0], ">=DATE_CREATE": a, "<DATE_CREATE": b,
                                                                                 "ASSIGNED_BY_ID": ids}, "select": sel}))
    if rows is not None:
        for i, rs in mine([r for r in rows if not bx.is_test(r)]):
            out[i]["deals"] = len(rs)
    end = week + timedelta(days=7)
    rows = load("закрытые сделки", lambda: bx.read_all("crm.deal.list", {"filter": {
        "CATEGORY_ID": [0], "STAGE_SEMANTIC_ID": "S", ">=CLOSEDATE": week.isoformat(), "<CLOSEDATE": end.isoformat(), "ASSIGNED_BY_ID": ids}, "select": sel}))
    if rows is not None:
        for i, rs in mine([r for r in rows if not bx.is_test(r)]):
            out[i].update(won=len(rs), won_sum=round(sum(bx._money(r.get("OPPORTUNITY")) for r in rs)))
    from .salesdesk import lost_between
    lost = load("проигранные", lambda: lost_between(a, b))
    if lost is not None:
        cause = {r["deal_id"]: r["cause"] for r in conn.execute("SELECT deal_id, cause FROM sales_lost WHERE deal_id = ANY(%s)",
                                                                ([x["id"] for x in lost],)).fetchall()}
        for i, rs in mine(lost, "mop_id"):
            out[i].update(lost=len(rs), lost_sum=sum(x["amount"] for x in rs), lost_items=[
                {"entity": "deal", "id": x["id"], "title": x["title"], "amount": x["amount"], "reason": x["reason"], "cause": cause.get(x["id"])}
                for x in sorted(rs, key=lambda x: -x["amount"])])
    from .calls import is_missed
    rows = load("звонки", lambda: bx.read_all("crm.activity.list", {"filter": {"TYPE_ID": 2, ">=CREATED": a, "<CREATED": b, "RESPONSIBLE_ID": ids},
                                                                    "select": ["ID", "RESPONSIBLE_ID", "DIRECTION", "SETTINGS"]}))
    if rows is not None:
        for i, rs in mine(rows, "RESPONSIBLE_ID"):
            out[i].update(calls=sum(str(r.get("DIRECTION")) == "2" for r in rs), missed=sum(is_missed(r) for r in rs))
    # «Клиент ждёт»: считаем от момента, когда загорелось (opened_at — только рабочее время), а не от ночного сообщения
    speed: dict = {i: [] for i in ids}
    for r in conn.execute("SELECT bx_user, opened_at, answered_at, answered_by FROM hot_waits WHERE opened_at >= %s AND opened_at < %s AND bx_user = ANY(%s)",
                          (t0, t1, ids)).fetchall():
        f = out[r["bx_user"]]
        if r["answered_by"] == "диалог закрыт":
            continue
        f["waits"] += 1
        m = ((r["answered_at"] or datetime.now(timezone.utc)) - r["opened_at"]).total_seconds() / 60
        f["slow"] += m > reply_min
        if r["answered_at"]:
            f["answered"] += 1
            speed[r["bx_user"]].append(m)
    for i, ms in speed.items():
        out[i]["reply_med"] = round(statistics.median(ms)) if ms else None
    for r in conn.execute("""SELECT agreed_by, count(*) AS n, sum(total) AS s FROM kp_agreed WHERE undone_at IS NULL AND agreed_at >= %s AND agreed_at < %s
                             AND agreed_by = ANY(%s) GROUP BY agreed_by""", (t0, t1, list(persons))).fetchall():
        out[persons[r["agreed_by"]]].update(kp=r["n"], kp_sum=float(r["s"] or 0))
    for r in conn.execute("""SELECT (data->>'by')::bigint AS by, count(*) AS n FROM audit_log WHERE action='stage_outside' AND data ? 'by'
                             AND NOT coalesce((data->>'quiet')::bool, false) AND at >= %s AND at < %s GROUP BY 1""", (t0, t1)).fetchall():
        if r["by"] in out:
            out[r["by"]]["outside"] = r["n"]
    return out


def _vacancy() -> set:
    from .leads import statuses, vacancy
    return set(vacancy(statuses()))


# ---------- рекомендации ----------

def advise(m: dict, reply_min: float, fail_h: float) -> list[dict]:
    """Что сделать с этим МОП — по убыванию важности. level: bad — вмешаться, warn — поправить."""
    w, now, out = m["week"], m["now"], []

    def add(level, do, why, items=()):
        out.append({"level": level, "do": do, "why": why, "items": list(items)[:ITEMS], "more": max(0, len(items) - ITEMS)})
    wait = [x for x in now["fail"] if x["tag"] != "дизайн" and not x["text"].startswith("обещал")]
    late = [x for x in now["fail"] if x["text"].startswith("обещал")]
    if wait:
        n = len(wait)
        add("bad", "Сегодня же ответить брошенным клиентам", f"{n} {_pl(n, 'клиент ждёт', 'клиента ждут', 'клиентов ждут')} дольше {fail_h:g} ч", wait)
    if late:
        n = len(late)
        add("bad" if n >= MANY_CARDS else "warn", "Перезвонить тем, кому обещали, или поставить новую дату",
            f"{n} {_pl(n, 'обещание просрочено', 'обещания просрочены', 'обещаний просрочено')}", late)
    if w["waits"] >= MANY_CARDS and w["slow"] / w["waits"] >= SLOW_SHARE:
        med = f", обычно {_mins(w['reply_med'])}" if w["reply_med"] is not None else ""
        add("bad" if w["slow"] / w["waits"] >= 2 / 3 else "warn", f"Договориться: первый ответ клиенту — до {reply_min:g} мин",
            f"дольше ждали {w['slow']} из {w['waits']} клиентов{med}")
    mop_lost = [x for x in w["lost_items"] if x["cause"] == "mop"]
    dark = [x for x in w["lost_items"] if not x["cause"]]
    if mop_lost:
        add("bad", "Разобрать потери по вине менеджера и попробовать вернуть клиента", f"таких {len(mop_lost)} на {_money(sum(x['amount'] for x in mop_lost))}",
            [{**x, "text": x["reason"] or "причина не указана"} for x in mop_lost])
    if dark:
        add("warn", "Отметить настоящую причину потери (Пульт → «Отдел продаж» → «Потерянные»)", f"без вашей отметки: {len(dark)} на {_money(sum(x['amount'] for x in dark))}",
            [{**x, "text": x["reason"] or "причина не указана"} for x in dark])
    if w["leads"] and w["calls"] is not None and w["leads"] >= MANY_CARDS and w["calls"] < w["leads"]:
        add("warn", "Звонить каждому новому лиду, а не только писать", f"новых лидов {w['leads']}, исходящих звонков {w['calls']}")
    if w["leads"] and w["leads"] >= 2 * MANY_CARDS and w["deals"] == 0:
        add("warn", "Послушать, как менеджер ведёт первый разговор", f"новых лидов {w['leads']}, новых сделок ни одной")
    if len(now["empty"]) >= MANY_CARDS:
        add("warn", "Дать день, чтобы дозаполнить карточки", f"неполных карточек {len(now['empty'])}", now["empty"])
    if w["outside"] >= MANY_CARDS:
        add("warn", "Напомнить: стадии двигаем в приложении", f"мимо приложения сменил {w['outside']} раз")
    return sorted(out, key=lambda r: r["level"] != "bad")


def _good(m: dict) -> list[str]:
    """Что получилось — тоже фактами."""
    w, p, out = m["week"], m["prev"], []
    if w["won"]:
        out.append(f"закрыто сделок: {w['won']} на {_money(w['won_sum'])}")
    if w["kp"]:
        out.append(f"согласовано КП: {w['kp']} на {_money(w['kp_sum'])}")
    if w["reply_med"] is not None and p["reply_med"] is not None and w["reply_med"] < p["reply_med"]:
        out.append(f"отвечает быстрее: {_mins(w['reply_med'])} вместо {_mins(p['reply_med'])}")
    return out


def _team(mops: list[dict]) -> list[dict]:
    """Что поменять в отделе целиком — сравнение менеджеров между собой."""
    out = []
    if len(mops) > 1:
        by = sorted(mops, key=lambda m: len(m["now"]["fail"]))
        lo, hi = by[0], by[-1]
        a, b = len(lo["now"]["fail"]), len(hi["now"]["fail"])
        if b - a >= MANY_CARDS and b >= 2 * a:
            out.append({"do": f"Новые лиды на время перевести на другого менеджера ({lo['name'].split()[0]}), пока {hi['name'].split()[0]} не разберёт хвосты",
                        "why": f"провалов сейчас {b} против {a}"})
    waits, slow = sum(m["week"]["waits"] for m in mops), sum(m["week"]["slow"] for m in mops)
    if len(mops) > 1 and waits >= 2 * MANY_CARDS and all(m["week"]["waits"] and m["week"]["slow"] / m["week"]["waits"] >= SLOW_SHARE for m in mops):
        out.append({"do": "Назначить дежурного по чату на каждый час, а не ждать, кто возьмёт", "why": f"у всех менеджеров клиенты ждут дольше срока: {slow} из {waits}"})
    return out


VERDICT = {"bad": "нужен разговор", "warn": "есть что поправить", "ok": "справляется"}


def build(week: date) -> dict:
    """Собрать сводку по отделу продаж за неделю (читает Битрикс, несколько секунд)."""
    from . import salesdesk
    v, warns = bx._vals(), []
    reply_min = float(v.get("mop.reply_min") or 30)
    with db.pool.connection() as conn:
        people = conn.execute("""SELECT id, full_name, bitrix_user_id FROM people WHERE status='active' AND bitrix_user_id IS NOT NULL
                                 AND role_code = ANY(%s) ORDER BY id""", (MOP_ROLES,)).fetchall()
        head = conn.execute("SELECT * FROM people WHERE role_code='head' AND status='active' ORDER BY tg_id=%s DESC, id LIMIT 1", (settings.head_tg_id,)).fetchone()
        ids, persons = [p["bitrix_user_id"] for p in people], {p["id"]: p["bitrix_user_id"] for p in people}
        cur = _facts(conn, ids, persons, week, reply_min, warns) if ids else {}
        prev = _facts(conn, ids, persons, week - timedelta(days=7), reply_min, warns) if ids else {}
    desk, months, names = {"fail": [], "wait": [], "empty": [], "fail_hours": 24}, {}, {}
    if ids:
        try:
            desk = salesdesk.build(dict(head))
            if desk.get("warn"):
                warns.append(desk["warn"])
            names = {u["id"]: u["name"] for u in bx.users()}
        except Exception as e:  # noqa: BLE001
            print(f"digest desk: {type(e).__name__}: {e}")
            warns.append("что сейчас висит")
        try:
            months = {m["id"]: m for m in bx.month(dict(head))["managers"]}
        except Exception as e:  # noqa: BLE001
            print(f"digest month: {type(e).__name__}: {e}")
            warns.append("месяц МОП")
    mops = []
    for p in people:
        i = p["bitrix_user_id"]
        now = {k: [{f: x.get(f) for f in ("entity", "id", "title", "text", "side", "tag")} for x in desk[k] if x["mop"] and x["mop"] == names.get(i)]
               for k in ("fail", "wait", "empty")}
        for x in now["empty"]:
            x["tag"] = ""
        mo = months.get(i)
        m = {"id": i, "name": p["full_name"], "week": cur[i], "prev": prev[i], "now": now,
             "month": {"count": mo["count"], "net": mo["net"], "step": mo["step"], "next": mo["next"]} if mo else None}
        m["advice"], m["good"] = advise(m, reply_min, desk["fail_hours"]), _good(m)
        m["level"] = m["advice"][0]["level"] if m["advice"] else "ok"
        m["verdict"] = VERDICT[m["level"]]
        mops.append(m)
    mops.sort(key=lambda m: (["bad", "warn", "ok"].index(m["level"]), -len(m["now"]["fail"])))
    return {"week": week.isoformat(), "span": _span(week), "mops": mops, "team": _team(mops), "reply_min": reply_min, "warn": "; ".join(dict.fromkeys(warns))}


def get(week: date, fresh: bool = False) -> dict:
    """Готовая сводка из базы, иначе собрать. Неполную (Битрикс не ответил) не сохраняем — в следующий раз соберётся заново."""
    with db.pool.connection() as conn:
        r = None if fresh else conn.execute("SELECT data, built_at FROM head_digests WHERE week=%s", (week,)).fetchone()
    if r:
        return {**r["data"], "built_at": r["built_at"].isoformat()}
    d = build(week)
    if not d["warn"]:
        with db.pool.connection() as conn:
            conn.execute("""INSERT INTO head_digests (week, data) VALUES (%s,%s)
                            ON CONFLICT (week) DO UPDATE SET data=EXCLUDED.data, built_at=now()""", (week, Jsonb(d)))
    return {**d, "built_at": datetime.now(timezone.utc).isoformat()}


# ---------- объекты: то, о чём бот раньше писал HEAD по одному ----------

def objects(conn) -> dict:
    from . import constants as consts
    from . import crewlimit
    from .prodladder import K_HEAD, _num
    from .prodladder import has as prod_has
    h = _num(consts.latest(conn), K_HEAD) or 0
    over = []
    for o in conn.execute("SELECT o.id, o.title FROM objects o WHERE o.status='active' AND o.id > 0 AND EXISTS (SELECT 1 FROM object_crew c WHERE c.object_id=o.id) ORDER BY o.id").fetchall():
        s = crewlimit.state(conn, o["id"])
        if s["limit"] is not None and s["used"] > s["limit"]:
            over.append({**o, "text": f"в команде {s['used']} при лимите {s['limit']}"})
    hand = conn.execute("""SELECT o.id, o.title, min(s.ended_at) AS at FROM objects o
                           JOIN shifts s ON s.object_id=o.id AND s.status IN ('submitted','approved') AND ',' || s.stage || ',' LIKE '%%,handover,%%'
                           WHERE o.id > 0 AND o.done_on IS NULL AND o.closed_at IS NULL AND o.status<>'archived'
                           GROUP BY o.id HAVING min(s.ended_at) < now() - %s * interval '1 hour' ORDER BY at""", (h,)).fetchall()
    prod = [o for o in conn.execute("""SELECT o.id, o.title, o.prod_due_at AS at FROM objects o WHERE o.prod_due_at < now() - %s * interval '1 hour'
                                       AND o.prod_got_at IS NULL AND o.id <> 0 ORDER BY o.prod_due_at""", (h,)).fetchall() if not prod_has(conn, o["id"])]
    staff = conn.execute("""SELECT r.object_id AS id, o.title, r.need, (SELECT count(*) FROM staff_offers f WHERE f.request_id=r.id AND f.status='yes') AS yes
                            FROM staff_requests r JOIN objects o ON o.id=r.object_id
                            WHERE r.status='open' AND r.created_at < now() - interval '24 hours' ORDER BY r.created_at""").fetchall()
    ago = lambda t: f"{max(1, (datetime.now(timezone.utc) - t).days)} дн."  # noqa: E731
    exp = conn.execute("SELECT count(*) AS n, coalesce(sum(amount),0) AS s FROM expenses WHERE zone_code='sales' AND status='submitted'").fetchone()
    return {"over": over,
            "handover": [{"id": o["id"], "title": o["title"], "text": f"«Сдача» закрыта {ago(o['at'])} назад"} for o in hand],
            "prod": [{"id": o["id"], "title": o["title"], "text": f"сдан, материалов нет {ago(o['at'])}"} for o in prod],
            "staff": [{"id": o["id"], "title": o["title"], "text": f"набрали {o['yes']} из {o['need']}"} for o in staff],
            "sales_expenses": {"n": exp["n"], "sum": float(exp["s"])}}


@router.get("/head/digest")
def api_digest(week: date | None = None, fresh: int = 0, p: dict = Depends(require_head)):
    top = last_week()
    week = week or top
    if week.weekday() or week > top:
        raise HTTPException(400, "сводка бывает за полную неделю: понедельник не позже прошлого")
    with db.pool.connection() as conn:
        weeks = sorted({top, *(r["week"] for r in conn.execute("SELECT week FROM head_digests ORDER BY week DESC LIMIT 12").fetchall())}, reverse=True)
        if week not in weeks:
            raise HTTPException(404, "за эту неделю сводки нет")
        obj = objects(conn)
    # прошлые недели не пересобираем: «сейчас» в них — на тот понедельник
    return {**get(week, bool(fresh) and week == top), "weeks": [{"week": w.isoformat(), "span": _span(w)} for w in weeks], "objects": obj}


# ---------- бот: понедельник ----------

def text(d: dict, conn) -> str:
    from . import crewlimit
    esc = html.escape
    out = [f"📊 <b>Сводка недели {d['span']}</b>", "", "<b>Отдел продаж</b>"]
    for m in d["mops"]:
        w = m["week"]
        nums = [f"{lab} {w[k]}" for k, lab in (("leads", "лидов"), ("deals", "сделок"), ("won", "закрыто"), ("lost", "потеряно")) if w[k] is not None]
        out.append(f"{ {'bad': '🔴', 'warn': '🟡', 'ok': '🟢'}[m['level']] } <b>{esc(m['name'])}</b> — {m['verdict']}\n" + " · ".join(nums))
        out += [f"→ {esc(a['do'])} ({esc(a['why'])})" for a in m["advice"][:2]]
    if not d["mops"]:
        out.append("Нет менеджеров, связанных с Битриксом.")
    out += [f"Отдел: {esc(t['do'])} ({esc(t['why'])})" for t in d["team"]]
    o = objects(conn)
    rows = [("просят людей сверх лимита", len(crewlimit.pending(conn))), ("людей больше лимита", len(o["over"])), ("команда не набрана", len(crewlimit.no_crew(conn))),
            ("перерасход смен", len(crewlimit.shifts_over(conn))), ("не отмечена сдача", len(o["handover"])),
            ("нет материалов после сдачи", len(o["prod"])), ("не набрали людей", len(o["staff"]))]
    rows = [f"• {t}: {n}" for t, n in rows if n]
    out += ["", "<b>Объекты</b>", *(rows or ["Всё в порядке."])]
    if o["sales_expenses"]["n"]:
        out += ["", f"Траты отдела продаж ждут одобрения: {o['sales_expenses']['n']} на {_money(o['sales_expenses']['sum'])}."]
    if d["warn"]:
        out += ["", f"Не всё прочиталось: {esc(d['warn'])}."]
    return "\n".join(out)


def remind(send, now: datetime) -> int:
    """Понедельник с 9:00, один раз и лично HEAD. Битрикс не ответил — до полудня пробуем снова, потом шлём что есть."""
    from .notify import DIGEST_HOUR, HOURS
    if now.weekday() or not DIGEST_HOUR <= now.hour < HOURS[1] or not settings.head_tg_id:
        return 0
    week = last_week(now.date())
    key = f"head_week:{week.isoformat()}"
    with db.pool.connection() as conn:
        h = conn.execute("SELECT id, tg_id FROM people WHERE tg_id=%s AND status='active' AND role_code='head'", (settings.head_tg_id,)).fetchone()
        if not h or conn.execute("SELECT 1 FROM notices WHERE person_id=%s AND key=%s", (h["id"], key)).fetchone():
            return 0
    d = get(week)
    if d["warn"] and now.hour < 12:
        return 0
    with db.pool.connection() as conn:
        send(h["tg_id"], text(d, conn), [[{"text": "Открыть сводку", "web_app": {"url": settings.public_origin.rstrip("/") + "/?go=digest"}}]])
        conn.execute("INSERT INTO notices (person_id, key) VALUES (%s, %s) ON CONFLICT DO NOTHING", (h["id"], key))
        db.audit(conn, h["id"], "notify", data={"keys": [key]})
    return 1
