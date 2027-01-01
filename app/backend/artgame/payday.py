"""Зарплата за прошлый месяц — с 1 числа до pay.final_day (HEAD 04.12: «с 1–5 числа должен быть полноценный отдел выплаты
зарплат за предыдущий месяц»; «всё, что было в предыдущем месяце, считается до 1 числа, у нас просто выплата до 5 числа»;
«Мне нужно выплачивать ребятам деньги» — без подтверждения сотрудником).

Месяц считается по календарю и закрывается 1-го, как и было (appeals.is_closed). Здесь — только выплата:
- `GET /fin/payday` (HEAD): прошлый месяц, срок (pay.final_day из «Значений»; ключа нет — блока нет), кому сколько осталось
  и за что, что ещё держит расчёт (смены, чеки, обращения прошлого месяца на проверке; замороженное до продакшна).
  Месяц пересчитывается сам, если после конца месяца его не пересчитывали или после пересчёта что-то по нему приняли.
  Блок виден с 1-го до срока, а после срока — пока кому-то не выплачено (просрочка).
- Выплата — тот же `POST /fin/payroll/{ym}/pay`; сотруднику в бот приходит «выплачено» (finance.payroll_pay → paid_note).
- Напоминания HEAD (notify, раз в день с 9:00): 1-го — сколько и кому платить; накануне срока — сколько осталось;
  на следующий день после срока — кому не выплачено. Сотрудникам 1-го — их расчёт за месяц (для сведения).
"""
from datetime import date, datetime, timedelta

from fastapi import APIRouter, Depends

from . import db
from .deps import require_head
from .finance import TZ, _f, bounds, compute, payroll, vals

router = APIRouter(prefix="/api")
KEY = "pay.final_day"   # «Расчёт до числа следующего месяца» — лист «Значения»
HOUR = 9                # напоминания — не раньше утренней сводки


def today() -> date:
    return datetime.now(TZ).date()


def prev_ym(d: date) -> str:
    p = d.replace(day=1) - timedelta(days=1)
    return f"{p.year}-{p.month:02d}"


def final_day(conn) -> int | None:
    x = vals(conn).get(KEY)
    return int(x) if isinstance(x, (int, float)) and 1 <= x <= 28 else None


def _stale(conn, ym: str) -> bool:
    """Пересчёт нужен: после конца месяца не считали или после последнего пересчёта по месяцу что-то приняли."""
    start, end = bounds(ym)
    t0, t1 = datetime(start.year, start.month, 1, tzinfo=TZ), datetime(end.year, end.month, 1, tzinfo=TZ)
    last = conn.execute("SELECT max(at) AS at FROM audit_log WHERE action='fin_payroll_compute' AND entity_id=%s", (ym,)).fetchone()["at"]
    if not last or last < t1:
        return True
    moved = conn.execute("""SELECT 1 FROM shifts WHERE checked_at > %s AND ((pay_ym IS NULL AND started_at >= %s AND started_at < %s) OR pay_ym=%s)
                            UNION ALL SELECT 1 FROM expenses WHERE checked_at > %s AND ((pay_ym IS NULL AND created_at >= %s AND created_at < %s) OR pay_ym=%s)
                            UNION ALL SELECT 1 FROM appeals WHERE checked_at > %s AND pay_ym=%s LIMIT 1""",
                         (last, t0, t1, ym, last, t0, t1, ym, last, ym)).fetchone()
    return bool(moved)


def recompute(conn, ym: str, by: dict) -> list[str] | None:
    """Пересчитать месяц, если нужно. None — пересчёт не понадобился."""
    with conn.transaction():
        conn.execute("SELECT pg_advisory_xact_lock(hashtext('fin_compute'))")
        if not _stale(conn, ym):
            return None
        return compute(conn, ym, by)["warn"]


def holds(conn, ym: str) -> list[dict]:
    """Что по прошлому месяцу ещё не решено — пока не решено, в расчёт не попало."""
    start, end = bounds(ym)
    t0, t1 = datetime(start.year, start.month, 1, tzinfo=TZ), datetime(end.year, end.month, 1, tzinfo=TZ)
    out = []
    for r in conn.execute("""SELECT s.status, count(*) AS n, string_agg(DISTINCT pe.full_name, ', ') AS who FROM shifts s JOIN people pe ON pe.id=s.person_id
                             WHERE s.status IN ('submitted','open') AND s.started_at >= %s AND s.started_at < %s GROUP BY s.status""", (t0, t1)).fetchall():
        out.append({"what": "shifts_open" if r["status"] == "open" else "shifts", "n": r["n"], "who": r["who"],
                    "text": (f"Смены не закончены: {r['n']}" if r["status"] == "open" else f"Смены на проверке: {r['n']}"), "go": "review"})
    r = conn.execute("""SELECT count(*) AS n, string_agg(DISTINCT pe.full_name, ', ') AS who FROM expenses e JOIN people pe ON pe.id=e.person_id
                        WHERE e.status='submitted' AND e.paid_by='own' AND e.created_at >= %s AND e.created_at < %s""", (t0, t1)).fetchone()
    if r["n"]:
        out.append({"what": "expenses", "n": r["n"], "who": r["who"], "text": f"Чеки «свои деньги» на проверке: {r['n']}", "go": "review"})
    r = conn.execute("""SELECT count(*) AS n, string_agg(DISTINCT pe.full_name, ', ') AS who FROM appeals a JOIN people pe ON pe.id=a.person_id
                        WHERE a.status='submitted' AND a.day >= %s AND a.day <= %s""", (start, end)).fetchone()
    if r["n"]:
        out.append({"what": "appeals", "n": r["n"], "who": r["who"], "text": f"Обращения на проверке: {r['n']}", "go": "review"})
    r = conn.execute("""SELECT count(*) AS n, coalesce(sum(a.amount),0) AS s, string_agg(DISTINCT f.name, ', ') AS who FROM fin_accruals a
                        JOIN fin_payees f ON f.id=a.payee_id WHERE a.period=%s AND a.status='pending' AND a.kind='prod_hold'""", (ym,)).fetchone()
    if r["n"]:
        out.append({"what": "prod_hold", "n": r["n"], "who": r["who"], "sum": _f(r["s"]),
                    "text": "Смены куратора заморожены до продакшна", "go": "prod"})
    return out


def state(conn, by: dict, d: date | None = None) -> dict:
    d = d or today()
    ym = prev_ym(d)
    fd = final_day(conn)
    if not fd:
        return {"open": False, "month": ym, "warn": [f"В «Значениях» нет {KEY} — срок расчёта не задан"]}
    warn = recompute(conn, ym, by)
    conn.commit()   # payroll() читает своим соединением
    if warn is None:   # пересчитывали раньше — предупреждения того пересчёта
        row = conn.execute("""SELECT data FROM audit_log WHERE action='fin_payroll_compute' AND entity_id=%s ORDER BY at DESC LIMIT 1""", (ym,)).fetchone()
        warn = ((row or {}).get("data") or {}).get("warn") or []
    p = payroll(ym, by)
    rows = [{k: r[k] for k in ("id", "name", "group", "pay_rule", "lines", "payments", "accrued", "paid", "left", "last_paid", "pending", "paid_official", "checks", "checks_total", "checks_paid", "checks_due")}
            for r in p["rows"] if r["accrued"] > 0 or r["paid"] > 0]
    owe = [r for r in rows if r["left"] >= 1]
    deadline = d.replace(day=fd)
    late = d > deadline
    return {"open": not late or bool(owe), "late": late and bool(owe), "month": ym, "deadline": deadline.isoformat(),
            "days_left": (deadline - d).days, "rows": rows, "owe": len(owe), "left": round(sum(r["left"] for r in owe), 2),
            "accrued": p["accrued"], "paid": p["paid"], "holds": holds(conn, ym), "warn": warn}


@router.get("/fin/payday")
def payday(p: dict = Depends(require_head)):
    with db.pool.connection() as conn:
        return state(conn, p)


# ---------- сообщения ----------

MONTHS = ["январь", "февраль", "март", "апрель", "май", "июнь", "июль", "август", "сентябрь", "октябрь", "ноябрь", "декабрь"]


def month_name(ym: str) -> str:
    return MONTHS[int(ym[5:7]) - 1]


def rub(x: float) -> str:
    return f"{x:,.0f} ₸".replace(",", " ")


def paid_note(conn, payee_id: int, ym: str, amount: float, account: str) -> tuple[int, str] | None:
    """Сотруднику после «Выплачено»: (tg_id, текст). Нет телеграма — None."""
    r = conn.execute("""SELECT pe.tg_id FROM fin_payees f JOIN people pe ON pe.id=f.person_id
                        WHERE f.id=%s AND pe.status='active' AND pe.tg_id IS NOT NULL""", (payee_id,)).fetchone()
    if not r:
        return None
    from .finance import checks_by   # чеки — отдельно, по понедельникам (HEAD 04.12)
    ck = checks_by(conn, ym).get(payee_id, {"total": 0.0, "paid": 0.0})
    acc = _f(conn.execute("SELECT coalesce(sum(amount),0) AS s FROM fin_accruals WHERE period=%s AND payee_id=%s AND status='active'",
                          (ym, payee_id)).fetchone()["s"]) - ck["total"]
    got = _f(conn.execute("""SELECT coalesce(sum(amount),0) AS s FROM fin_ledger WHERE period=%s AND payee_id=%s
                             AND article_code='payroll' AND status='active'""", (ym, payee_id)).fetchone()["s"]) - ck["paid"]
    text = f"💸 Зарплата за {month_name(ym)}: выплачено {rub(amount)}"
    text += " наличными. Получил — нажми «Получил» в «Мои выплаты»." if account == "cash" else "."
    left = acc - got
    text += f"\nОсталось получить за {month_name(ym)}: {rub(left)}." if left >= 1 else f"\nЗа {month_name(ym)} выплачено всё: {rub(got)}."
    return r["tg_id"], text


def remind(send, go, now: datetime | None = None) -> int:
    """Раз в день с HOUR: HEAD — 1-го, накануне срока и после срока (если не всё выплачено); сотрудникам 1-го — их расчёт."""
    now = (now or datetime.now(TZ)).astimezone(TZ)
    if now.hour < HOUR:
        return 0
    d = now.date()
    sent = 0
    with db.pool.connection() as conn:
        fd = final_day(conn)
        head = conn.execute("SELECT id, tg_id FROM people WHERE role_code='head' AND status='active' AND tg_id IS NOT NULL ORDER BY id LIMIT 1").fetchone()
        if not fd or not head or not (d.day == 1 or d.day == fd - 1 or d.day == fd + 1):
            return 0
        when = "start" if d.day == 1 else "eve" if d.day == fd - 1 else "late"
        key = f"payday:{prev_ym(d)}:{when}"
        if conn.execute("SELECT 1 FROM notices WHERE person_id=%s AND key=%s", (head["id"], key)).fetchone():
            return 0
        s = state(conn, {"id": head["id"]}, d)
        conn.commit()
        m = month_name(s["month"])
        if when != "start" and not s["owe"]:
            conn.execute("INSERT INTO notices (person_id, key) VALUES (%s, %s) ON CONFLICT DO NOTHING", (head["id"], key))
            return 0
        top = sorted((r for r in s["rows"] if r["left"] >= 1), key=lambda r: -r["left"])
        lines = {"start": [f"💰 <b>Зарплата за {m}</b> — выплатить до {fd} числа.",
                           f"К выплате {rub(s['left'])}, {s['owe']} чел. (начислено {rub(s['accrued'])}, уже выплачено {rub(s['paid'])})."],
                 "eve": [f"⏳ <b>Зарплата за {m}</b>: срок завтра, {fd} числа.", f"Осталось выплатить {rub(s['left'])}, {s['owe']} чел."],
                 "late": [f"❗ <b>Зарплата за {m}</b> не выплачена до {fd} числа.", f"Осталось {rub(s['left'])}, {s['owe']} чел."]}[when]
        lines += [f"• {r['name']} — {rub(r['left'])}" for r in top[:15]] + ([f"…и ещё {len(top) - 15}"] if len(top) > 15 else [])
        if s["holds"]:
            lines.append("Ещё не в расчёте: " + "; ".join(h["text"] for h in s["holds"]) + ". Решишь — сумма пересчитается сама.")
        try:
            send(head["tg_id"], "\n".join(lines), go("Выплатить", "fin:pay"))
        except Exception as ex:  # noqa: BLE001
            print(f"payday head: telegram {ex}")
            return 0
        conn.execute("INSERT INTO notices (person_id, key) VALUES (%s, %s) ON CONFLICT DO NOTHING", (head["id"], key))
        conn.commit()
        sent += 1
        if when == "start":   # сотрудникам — их расчёт за месяц, для сведения
            for r in s["rows"]:
                pe = conn.execute("""SELECT pe.id, pe.tg_id FROM fin_payees f JOIN people pe ON pe.id=f.person_id
                                     WHERE f.id=%s AND pe.status='active' AND pe.tg_id IS NOT NULL AND pe.role_code <> 'head'""", (r["id"],)).fetchone()
                if not pe or not conn.execute("INSERT INTO notices (person_id, key) VALUES (%s, %s) ON CONFLICT DO NOTHING RETURNING 1",
                                              (pe["id"], f"payday:{s['month']}:mine")).fetchone():
                    continue
                text = (f"🧾 Расчёт за {m}: начислено {rub(r['accrued'])}" + (f", уже получено {rub(r['paid'])}" if r["paid"] else "")
                        + (f".\nК выплате {rub(r['left'])} — до {fd} числа." if r["left"] >= 1 else ".\nВсё уже выплачено.")
                        + "\nЗа что — в «Мои выплаты». Видишь ошибку — «Ошибка? Обращение» у смены или чека.")
                try:
                    send(pe["tg_id"], text, go("Мои выплаты", "mine"))
                    sent += 1
                except Exception as ex:  # noqa: BLE001
                    print(f"payday {pe['id']}: telegram {ex}")
                conn.commit()
    return sent
