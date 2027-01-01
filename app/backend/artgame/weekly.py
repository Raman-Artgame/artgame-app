"""Выплаты по понедельникам (HEAD 10.11): «расходы всех и оплату суппортам мы делаем каждый понедельник».

Каждый понедельник HEAD открывает «Финансы → ФОТ → К выплате в понедельник» и видит:
- Саппорты (получатель с графиком «weekly»): начислено по принятым сменам месяца (тот же расчёт, что «Мои выплаты»,
  онлайн), минус уже выплаченное. Прошлый месяц тоже, пока не закрыт.
- Все остальные: одобренные чеки «свои деньги», ещё не возмещённые («к выплате»).
«Выплачено» — строка ФОТ в журнале денег (статья payroll, за месяц начисления) и чеки → «выплачено».
Сотрудник видит статус у своих расходов и в «Мои выплаты». Месячный ФОТ это учитывает: выплаченное вычитается из «Осталось».
"""
import uuid
from datetime import date, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from . import db
from .deps import require_head
from .work import with_receipt
from .finance import TZ, _f, _receipt, add_ledger, compute, now_ym, sync_payees

router = APIRouter(prefix="/api")


def _prev(ym: str) -> str:
    y, m = map(int, ym.split("-"))
    return f"{y - 1}-12" if m == 1 else f"{y}-{m - 1:02d}"


def _periods() -> list[str]:
    from .fin_bx import START
    cur = now_ym()
    return [x for x in (_prev(cur), cur) if x >= f"{START:%Y-%m}"]


def due(conn, by: dict, payee_id: int | None = None) -> list[dict]:
    """К выплате сейчас: по каждому получателю — строки по месяцам {ym, amount, what, expense_ids}."""
    sync_payees(conn)
    out = []
    payees = conn.execute("""SELECT f.*, pe.role_code FROM fin_payees f JOIN people pe ON pe.id=f.person_id
                             WHERE f.status='active' AND (%s::bigint IS NULL OR f.id=%s) ORDER BY f.name""", (payee_id, payee_id)).fetchall()
    # начисления саппортов — одним пересчётом на месяц для всех сразу (HEAD 16.11, нагрузка): раньше пересчёт месяца
    # шёл отдельно на каждого человека и каждый месяц — при 30 саппортах 60 пересчётов на одно открытие экрана
    weekly_ = [f for f in payees if f["pay_rule"] == "weekly" and f["person_id"]]
    accs: dict = {}
    if weekly_:
        for ym in _periods():
            with conn.transaction(force_rollback=True):
                compute(conn, ym, by, only_person=[f["person_id"] for f in weekly_])
                for a in conn.execute("""SELECT payee_id, kind, amount, ref FROM fin_accruals WHERE period=%s AND payee_id = ANY(%s) AND status='active'""",
                                      (ym, [f["id"] for f in weekly_])).fetchall():
                    accs.setdefault((ym, a["payee_id"]), []).append(a)
    for f in payees:
        lines = []
        if f["pay_rule"] == "weekly":
            for ym in _periods():
                acc = accs.get((ym, f["id"]), [])
                accrued = sum(_f(a["amount"]) for a in acc)
                paid = _f(conn.execute("""SELECT coalesce(sum(amount),0) AS s FROM fin_ledger WHERE period=%s AND payee_id=%s
                                          AND article_code='payroll' AND status='active'""", (ym, f["id"])).fetchone()["s"])
                left = round(accrued - paid, 2)
                if left >= 1:
                    exp = [int(a["ref"]) for a in acc if a["kind"] == "reimburse" and a["ref"]]
                    lines.append({"ym": ym, "amount": left, "what": "смены" + (" и чеки" if exp else ""), "expense_ids": exp})
        else:
            rows = conn.execute("""SELECT id, amount, coalesce(pay_ym, to_char(created_at AT TIME ZONE 'Asia/Almaty', 'YYYY-MM')) AS ym FROM expenses
                                   WHERE person_id=%s AND paid_by='own' AND status='approved' AND payout_status='to_pay'
                                   ORDER BY created_at""", (f["person_id"],)).fetchall()
            by_ym = {}
            for r in rows:
                x = by_ym.setdefault(r["ym"], {"ym": r["ym"], "amount": 0.0, "what": "чеки", "expense_ids": []})
                x["amount"] = round(x["amount"] + _f(r["amount"]), 2)
                x["expense_ids"].append(r["id"])
            lines = list(by_ym.values())
        if lines:
            out.append({"payee_id": f["id"], "person_id": f["person_id"], "name": f["name"], "role_code": f["role_code"],
                        "weekly": f["pay_rule"] == "weekly", "lines": lines, "total": round(sum(x["amount"] for x in lines), 2),
                        "checks": sum(len(x["expense_ids"]) for x in lines)})
    return out


def next_monday(d: date | None = None) -> date:
    d = d or datetime.now(TZ).date()
    return d + timedelta(days=(7 - d.weekday()) % 7)


@router.get("/fin/weekly")
def weekly(p: dict = Depends(require_head)):
    with db.pool.connection() as conn:
        rows = due(conn, p)
        # что уже выплатили (HEAD 10.11: «как отслеживать, что уже оплатили»): последние выплаты с датой и чеком перевода
        paid = [with_receipt(x) for x in conn.execute(
            """SELECT l.id, l.payee_id, l.op_date, l.amount, l.period, l.note, l.receipt_file_id, l.account_code, l.ack_at, f.name, a.title AS account
               FROM fin_ledger l JOIN fin_payees f ON f.id=l.payee_id JOIN fin_accounts a ON a.code=l.account_code
               WHERE l.article_code='payroll' AND l.status='active' AND l.op_date >= current_date - 45
               ORDER BY l.op_date DESC, l.id DESC LIMIT 60""").fetchall()]
    return {"monday": next_monday(), "rows": rows, "total": round(sum(r["total"] for r in rows), 2), "paid": paid}


@router.get("/fin/weekly/{payee_id}/detail")
def weekly_detail(payee_id: int, p: dict = Depends(require_head)):
    """Расшифровка строки «К выплате в понедельник» (HEAD 16.11: «напиши чёткий список кому и за что, чтобы мы произвели оплату»):
    по месяцам — каждый чек (дата, статья, объект, комментарий, сумма, фото) и, у саппортов, каждая принятая смена
    (дата, объект, часы, сумма по ставке) плюс уже выплаченное за месяц. Ничего не меняет: расчёт в транзакции с откатом."""
    from .finance import one_shift_pay, rate_role, vals
    from .rolechange import own_hour
    with db.pool.connection() as conn:
        with conn.transaction(force_rollback=True):
            rows = due(conn, p, payee_id)
            if not rows:
                return {"months": []}
            r = rows[0]
            pe = conn.execute("SELECT role_code, print_exam_on, hour_rate, past_hour_rate, past_hour_until FROM people WHERE id=%s", (r["person_id"],)).fetchone()
            v = vals(conn)
            months = []
            for x in r["lines"]:
                m = {"ym": x["ym"], "due": x["amount"], "shifts": [], "paid_before": 0.0, "shifts_sum": 0.0, "checks_sum": 0.0}
                m["checks"] = [with_receipt({**e, "amount": _f(e["amount"])}) for e in conn.execute(
                    """SELECT e.id, e.created_at, e.amount, e.note, e.receipt_file_id, c.title AS category, o.title AS object_title
                       FROM expenses e LEFT JOIN expense_categories c ON c.code=e.category LEFT JOIN objects o ON o.id=e.object_id
                       WHERE e.id = ANY(%s) ORDER BY e.created_at""", (x["expense_ids"],)).fetchall()]
                m["checks_sum"] = round(sum(e["amount"] for e in m["checks"]), 2)
                from . import receiptcheck   # HEAD 05.12: ⚠ у чека прямо в расшифровке выплаты
                receiptcheck.attach(conn, m["checks"])
                if r["weekly"]:
                    y, mo = map(int, x["ym"].split("-"))
                    t0 = datetime(y, mo, 1, tzinfo=TZ)
                    t1 = datetime(y + (mo == 12), mo % 12 + 1, 1, tzinfo=TZ)
                    for s in conn.execute("""SELECT s.id, s.started_at, s.ended_at, s.kind, s.role_code, s.bonus, o.title AS object_title FROM shifts s
                                             LEFT JOIN objects o ON o.id=s.object_id WHERE s.person_id=%s AND s.status='approved'
                                             AND ((s.pay_ym IS NULL AND s.started_at >= %s AND s.started_at < %s) OR s.pay_ym=%s)
                                             ORDER BY s.started_at""", (r["person_id"], t0, t1, x["ym"])).fetchall():
                        role = rate_role(s["role_code"] or pe["role_code"], pe["print_exam_on"], s["started_at"])
                        pay = one_shift_pay(v, role, s["kind"], s["started_at"], s["ended_at"], own_hour(pe, s["started_at"]))[0] + _f(s["bonus"])
                        h = (s["ended_at"] - s["started_at"]).total_seconds() / 3600 if s["ended_at"] else None
                        m["shifts"].append({"id": s["id"], "started_at": s["started_at"], "object_title": s["object_title"], "kind": s["kind"],
                                            "hours": round(h, 1) if h else None, "pay": round(pay, 2)})
                    m["shifts_sum"] = round(sum(s["pay"] for s in m["shifts"]), 2)
                    m["paid_before"] = _f(conn.execute("""SELECT coalesce(sum(amount),0) AS s FROM fin_ledger WHERE period=%s AND payee_id=%s
                                                          AND article_code='payroll' AND status='active'""", (x["ym"], r["payee_id"])).fetchone()["s"])
                months.append(m)
    return {"name": r["name"], "total": r["total"], "months": months}


class WeeklyPayIn(BaseModel):
    client_uid: uuid.UUID
    payee_id: int
    account: str
    op_date: date
    amount: float = Field(gt=0)    # сколько HEAD видел на экране — сверяем, чтобы не заплатить «не то»
    receipt: str | None = Field(default=None, max_length=8_000_000)   # чек перевода (скриншот из галереи), HEAD 10.11
    # HEAD 20.11: «оплату произвели ещё в понедельник, но саппортам накинулись деньги за смены» — выплата, сделанная раньше
    # мимо приложения: сумма меньше «к выплате», своя дата. Закрывает самое старое: прошлый месяц раньше текущего, чеки по дате внесения.
    earlier: bool = False


def _allocate(r: dict, amount: float, conn) -> list[dict]:
    """Выплата задним числом: по строкам (месяцам) от старых к новым. Саппорт — любая сумма (смены считаются «начислено − выплачено»);
    остальным к выплате только чеки — сумма должна закрывать чеки целиком, от старых к новым."""
    left, out = round(amount, 2), []
    for x in r["lines"]:
        if left < 1:
            break
        take = min(left, x["amount"])
        ids = []
        if x["expense_ids"]:
            rows = conn.execute("SELECT id, amount FROM expenses WHERE id = ANY(%s) ORDER BY created_at, id", (x["expense_ids"],)).fetchall()
            acc = 0.0
            for e in rows:
                if acc + float(e["amount"]) > take + 0.5:
                    break
                acc += float(e["amount"]); ids.append(e["id"])
            if not r["weekly"] and abs(acc - take) >= 1:
                sums, a = [], 0.0
                for e in rows:
                    a += float(e["amount"]); sums.append(f"{a:,.0f}".replace(",", " "))
                raise HTTPException(409, f"Сумма не совпадает с чеками за {x['ym']}: можно {', '.join(sums[:6])} ₸ — чеки закрываются целиком, от старых к новым")
            if r["weekly"] and take < x["amount"] - 0.5:
                ids = []   # месяц саппорта закрыт не весь — чеки остаются «к выплате», сумма вычтется из «осталось»
        out.append({**x, "amount": round(take, 2), "expense_ids": ids})
        left = round(left - take, 2)
    return out


@router.post("/fin/weekly/pay")
def weekly_pay(b: WeeklyPayIn, p: dict = Depends(require_head)):
    with db.pool.connection() as conn:
        if conn.execute("SELECT 1 FROM fin_ledger WHERE client_uid=%s", (b.client_uid,)).fetchone():
            return {"ok": True, "repeat": True}
        if not conn.execute("SELECT 1 FROM fin_accounts WHERE code=%s AND active", (b.account,)).fetchone():
            raise HTTPException(400, "нет такого счёта")
        rows = due(conn, p, b.payee_id)
        if not rows:
            raise HTTPException(409, "к выплате ничего нет — уже выплачено?")
        r = rows[0]
        if b.earlier:
            if b.amount > r["total"] + 0.5:
                raise HTTPException(409, f"Больше, чем к выплате ({r['total']:,.0f} ₸)".replace(",", " "))
            if b.op_date > datetime.now(TZ).date():
                raise HTTPException(400, "Дата выплаты — не позже сегодня")
            r = {**r, "lines": _allocate(r, b.amount, conn), "total": round(b.amount, 2)}
        elif abs(r["total"] - b.amount) >= 1:
            raise HTTPException(409, f"сумма изменилась: сейчас к выплате {r['total']:,.0f} ₸ — обновите экран".replace(",", " "))
        with conn.transaction():
            fid = _receipt(conn, p, f"Выплата {b.op_date} {r['name']} {r['total']:.0f}", b.receipt) if b.receipt else None
            ids = []
            for i, x in enumerate(r["lines"]):
                uid = b.client_uid if i == 0 else uuid.uuid5(b.client_uid, x["ym"])
                row = add_ledger(conn, p, client_uid=uid, op_date=b.op_date, account=b.account, direction="out", amount=x["amount"],
                                 article="payroll", period=x["ym"], payee_id=r["payee_id"],
                                 note=f"{'Выплачено ' + b.op_date.strftime('%d.%m') + ' (внесено позже)' if b.earlier else 'Понедельник'}: {r['name']}, {x['what']} за {x['ym']}",
                                 source="app", receipt_file_id=fid)
                ids.append(row["id"])
                if x["expense_ids"]:
                    conn.execute("UPDATE expenses SET payout_status='paid' WHERE payout_status='to_pay' AND id = ANY(%s)", (x["expense_ids"],))
            db.audit(conn, p["id"], "fin_weekly_pay", "fin_payees", r["payee_id"], {"amount": r["total"], "ledger": ids})
    return {"ok": True, "paid": r["total"], "ledger": ids}


# ── Ключевые цифры Пульта (HEAD 10.11): ждут оплаты, упущено, долг клиентов, в работе ─────────────────────────────
F_LOST, F_DEBT, F_REASON = "UF_CRM_ARTGAME_FIN03_LOST", "UF_CRM_ARTGAME_FIN03_DEBT", "UF_CRM_1753381316974"


def _bx_kpi(ym: str) -> dict:
    from . import bx
    from .fin_bx import DONE
    y, m = map(int, ym.split("-"))
    t0, t1 = f"{y}-{m:02d}-01", (f"{y + 1}-01-01" if m == 12 else f"{y}-{m + 1:02d}-01")
    money = bx._money
    lost = bx.read_all("crm.deal.list", {"filter": {"CATEGORY_ID": [0], "STAGE_SEMANTIC_ID": "F", ">=MOVED_TIME": t0, "<MOVED_TIME": t1},
                                         "select": ["ID", "TITLE", "STAGE_ID", "MOVED_TIME", "OPPORTUNITY", F_LOST, F_REASON]})
    try:
        names = {k: v["name"] for k, v in bx.stages().items()}
    except Exception:  # noqa: BLE001
        names = {}
    items = []
    for d in lost:   # HEAD 10.11: по нажатию — список проигранных с причиной
        if bx.is_test(d):
            continue
        amt, by_deal = money(d.get(F_LOST)), False
        if not amt and money(d.get("OPPORTUNITY")):
            amt, by_deal = money(d.get("OPPORTUNITY")), True   # «Упущено» пусто — берём сумму сделки
        items.append({"id": int(d["ID"]), "title": str(d.get("TITLE") or "").split("·", 1)[-1].strip(), "amount": round(amt),
                      "by_deal": by_deal, "reason": (d.get(F_REASON) or "").strip() or None,
                      "stage": names.get(d.get("STAGE_ID"), d.get("STAGE_ID")), "day": str(d.get("MOVED_TIME") or "")[:10]})
    items.sort(key=lambda x: -x["amount"])
    # тестовые сделки (1409, HEAD 11.11) не считаем ни в одной плитке
    done = [d for d in bx.read_all("crm.deal.list", {"filter": {"CATEGORY_ID": [0], "STAGE_ID": list(DONE)}, "select": ["ID", "TITLE", F_DEBT]})
            if not bx.is_test(d)]
    work = [d for d in bx.read_all("crm.deal.list", {"filter": {"CATEGORY_ID": [0], "STAGE_ID": ["UC_AV00QK"]}, "select": ["ID", "TITLE", "OPPORTUNITY"]})
            if not bx.is_test(d)]
    debt = [money(d.get(F_DEBT)) for d in done]
    return {"lost": {"sum": round(sum(x["amount"] for x in items)), "count": sum(1 for x in items if x["amount"] > 0), "items": items},
            "debt": {"sum": round(sum(debt)), "count": sum(1 for x in debt if x > 0)},
            "in_work": {"sum": round(sum(money(d.get("OPPORTUNITY")) for d in work)), "count": len(work)}}


@router.get("/fin/kpi")
def kpi(ym: str | None = None, p: dict = Depends(require_head)):
    ym = ym or now_ym()
    with db.pool.connection() as conn:
        rows = due(conn, p)
    out = {"month": ym,
           "due_support": round(sum(r["total"] for r in rows if r["weekly"])),
           "due_expenses": round(sum(r["total"] for r in rows if not r["weekly"])),
           "monday": next_monday().isoformat()}
    try:
        out.update(_bx_kpi(ym))
    except Exception as e:  # noqa: BLE001 — Битрикс недоступен: остальные цифры всё равно показываем
        out["bx_error"] = str(e)[:200]
    return out


# HEAD 10.11: «все плитки кликабельные, с нормальной информацией» — расшифровка каждой плитки «Деньги»
def _day(v) -> str:
    return str(v or "")[:10]


@router.get("/fin/kpi/{k}")
def kpi_detail(k: str, ym: str | None = None, p: dict = Depends(require_head)):
    from . import bx, fin
    from .finance import bounds
    from .fin_bx import DONE
    from .work import with_receipt
    ym = ym or now_ym()
    start, end = bounds(ym)
    money = bx._money
    if k == "revenue":
        rows = sorted(fin.month_rows(start.year, start.month), key=lambda r: -r["sum"])
        return {"items": [{"title": f"№{r['id']} {r['title']}", "sub": " · ".join(x for x in (r["city"], "сдан " + r["closed"][8:10] + "." + r["closed"][5:7]) if x),
                           "amount": r["sum"]} for r in rows],
                "note": "Проекты, сданные в этом месяце: стадия «Оплата + закрывающие» или «Успешно», дата — «Окончание факт»."}
    with db.pool.connection() as conn:
        if k == "cash_in":
            rows = conn.execute("""SELECT l.op_date, l.amount, l.note, l.deal_id, a.title AS account FROM fin_ledger l
                                   JOIN fin_accounts a ON a.code=l.account_code JOIN fin_articles r ON r.code=l.article_code
                                   WHERE l.status='active' AND l.direction='in' AND r.kind NOT IN ('transfer','opening')
                                     AND l.op_date >= %s AND l.op_date < %s ORDER BY l.amount DESC""", (start, end)).fetchall()
            return {"items": [{"title": (r["note"] or "").split(" · поступление")[0] or (f"Сделка №{r['deal_id']}" if r["deal_id"] else "Приход"),
                               "sub": f"{r['op_date']:%d.%m} · {r['account']}" + (" · дата не указана в сделке — поставьте её" if "дата не указана" in (r["note"] or "") else ""),
                               "amount": float(r["amount"]), "warn": "дата не указана" in (r["note"] or "")} for r in rows],
                    "note": "«Поступления 1–4» из сделок Битрикса с датой этого месяца. Без даты — ставим днём, когда увидели."}
        if k in ("support", "expenses"):
            rows = [r for r in due(conn, p) if r["weekly"] == (k == "support")]
            ids = [i for r in rows for x in r["lines"] for i in x["expense_ids"]]
            exp = {e["id"]: with_receipt(e) for e in conn.execute(
                """SELECT e.id, e.amount, e.created_at, e.note, e.receipt_file_id, c.title AS cat, o.title AS obj FROM expenses e
                   JOIN expense_categories c ON c.code=e.category JOIN objects o ON o.id=e.object_id WHERE e.id = ANY(%s)""", (ids,)).fetchall()}
            out = []
            for r in sorted(rows, key=lambda r: -r["total"]):
                lines = []
                for x in r["lines"]:
                    if k == "support":
                        lines.append({"t": f"{x['what']} за {x['ym'][5:]}.{x['ym'][:4]}", "amount": x["amount"]})
                    else:
                        for i in x["expense_ids"]:
                            e = exp.get(i)
                            if e:
                                lines.append({"t": f"{e['created_at']:%d.%m} · {e['cat']} · {e['obj']}" + (f" · {e['note']}" if e.get("note") else ""),
                                              "amount": float(e["amount"]), "receipt_url": e["receipt_url"]})
                out.append({"title": r["name"], "sub": f"чеков {r['checks']}" if r["checks"] else "", "amount": r["total"], "lines": lines})
            return {"items": out, "monday": next_monday().isoformat(),
                    "note": ("Саппорты — принятые смены (и их чеки) за прошлый и этот месяц минус уже выплаченное." if k == "support" else
                             "Одобренные чеки «свои деньги», ещё не выплаченные.") + " Выплатить — «Финансы → ФОТ → К выплате в понедельник»."}
    if k == "debt":
        sel = ["ID", "TITLE", "STAGE_ID", "OPPORTUNITY", F_DEBT, "UF_CRM_ARTGAME_FIN03_RECEIVED"]
        rows = [d for d in bx.read_all("crm.deal.list", {"filter": {"CATEGORY_ID": [0], "STAGE_ID": list(DONE)}, "select": sel})
                if money(d.get(F_DEBT)) > 0 and not bx.is_test(d)]
        rows.sort(key=lambda d: -money(d.get(F_DEBT)))
        return {"items": [{"title": f"№{d['ID']} " + str(d.get("TITLE") or "").split("·", 1)[-1].strip(), "amount": money(d.get(F_DEBT)),
                           "sub": f"сумма {money(d.get('OPPORTUNITY')):,.0f} · пришло {money(d.get('UF_CRM_ARTGAME_FIN03_RECEIVED')):,.0f}".replace(",", " ")
                                  + (" · работы сданы" if d.get("STAGE_ID") == "UC_BMKDS4" else " · «Успешно»")} for d in rows],
                "note": "Сданные проекты, где в сделке есть долг (поле «Долг»). Ждём список долгов от HEAD — сверим."}
    if k == "in_work":
        rows = [d for d in bx.read_all("crm.deal.list", {"filter": {"CATEGORY_ID": [0], "STAGE_ID": ["UC_AV00QK"]},
                                                         "select": ["ID", "TITLE", "OPPORTUNITY", "UF_CRM_ARTGAME_FIN03_RECEIVED", F_DEBT]})
                if not bx.is_test(d)]
        rows.sort(key=lambda d: -money(d.get("OPPORTUNITY")))
        return {"items": [{"title": f"№{d['ID']} " + str(d.get("TITLE") or "").split("·", 1)[-1].strip(), "amount": money(d.get("OPPORTUNITY")),
                           "sub": f"пришло {money(d.get('UF_CRM_ARTGAME_FIN03_RECEIVED')):,.0f} · осталось {money(d.get(F_DEBT)):,.0f}".replace(",", " ")} for d in rows],
                "note": "Сделки на стадии «Выполнение проекта»."}
    raise HTTPException(404, "нет такой плитки")
