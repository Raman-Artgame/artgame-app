"""Сводка зарплаты сотрудника (HEAD 04.12: «посмотреть развёрнутый список полностью: за что человек получил, на каких проектах
работал и так далее»). Только HEAD. Ничего не считает заново и ничего не пишет — раскладывает то, что уже начислено и выплачено:

- `GET /fin/payee/{id}/card?ym=` — по месяцам за год (начислено, выплачено, из них официально, осталось) и выбранный месяц:
  «По проектам» — каждая принятая смена из начисления «смены» по объектам (дата, роль, часы, дорога/командировка, сумма по ставке,
  бонус печати), чеки «свои деньги» по объектам, замороженное до продакшна; сделки МОП месяца с суммой без НДС; остальные строки
  начисления (оклад, командировочные, доплата до минимума, единицы дизайна, рилс, обращения, ручные) и все выплаты месяца.
Сумма по смене — по ставкам «Значений» на сейчас; итог строки «смены» — как начислено при пересчёте (если ставки менялись после
пересчёта, разница видна строкой «округление/ставки»).
"""
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException

from . import db
from .deps import require_head
from .rolechange import own_hour
from .finance import GROUP_TITLE, TZ, _f, bounds, checks_by, one_shift_pay, rate_role, role_title, vals, with_receipt

router = APIRouter(prefix="/api")
KIND = {"piece": "смены", "bonus": "бонус печати", "salary": "оклад", "topup": "доплата до минимума", "mop_pct": "% МОП",
        "mop_bonus": "бонус МОП за план", "reimburse": "чеки «свои деньги»", "manual": "вручную", "trip_food": "командировочные",
        "design_units": "единицы дизайна", "catalog": "каталог", "reels": "рилс", "appeal": "по обращению", "prod_hold": "заморожено", "round": "округление", "overtime": "сверхурочные", "extra_task": "доп. задание"}


def _ids(refs) -> list[int]:
    out = []
    for r in refs:
        out += [int(x) for x in (r or "").split(",") if x.strip().isdigit()]
    return out


def _mop_deals(uid, ym: str) -> tuple[list[dict], str]:
    from . import bx
    y, m = int(ym[:4]), int(ym[5:])
    try:
        deals, _, _ = bx.month_deals(y, m)
        vat = float(bx._vals().get("vat") or 0)
    except Exception as e:  # noqa: BLE001
        return [], f"сделки МОП из Битрикса не прочитаны ({e})"
    mine = [d for d in deals if str(d.get("manager_id")) == str(uid)]
    return [{"id": d["id"], "title": d.get("title", ""), "closed": d.get("closed", ""), "sum": d["sum"],
             "net": round(bx.deals_net([d], vat), 2)} for d in mine], ""


@router.get("/fin/payee/{pid}/card")
def card(pid: int, ym: str | None = None, p: dict = Depends(require_head)):
    with db.pool.connection() as conn:
        f = conn.execute("""SELECT f.*, pe.role_code, pe.print_exam_on, pe.hour_rate, pe.past_hour_rate, pe.past_hour_until, pe.bitrix_user_id FROM fin_payees f
                            LEFT JOIN people pe ON pe.id=f.person_id WHERE f.id=%s""", (pid,)).fetchone()
        if not f:
            raise HTTPException(404, "нет такого получателя")
        months = conn.execute(
            """WITH a AS (SELECT period, sum(amount) AS acc FROM fin_accruals WHERE payee_id=%s AND status='active' GROUP BY period),
                    l AS (SELECT period, sum(amount) AS paid, sum(amount) FILTER (WHERE official) AS off FROM fin_ledger
                          WHERE payee_id=%s AND article_code='payroll' AND status='active' AND period IS NOT NULL GROUP BY period)
               SELECT coalesce(a.period, l.period) AS ym, coalesce(acc,0) AS accrued, coalesce(paid,0) AS paid, coalesce(off,0) AS official
               FROM a FULL JOIN l ON l.period=a.period ORDER BY 1 DESC LIMIT 12""", (pid, pid)).fetchall()
        # HEAD 04.12: «чтобы отработанные часы были видны» — часы принятых смен по месяцу оплаты (как считает ФОТ)
        hrs = {r["ym"]: _f(r["h"]) for r in conn.execute(
            """SELECT coalesce(pay_ym, to_char(started_at AT TIME ZONE 'Asia/Almaty', 'YYYY-MM')) AS ym,
                      sum(extract(epoch FROM ended_at - started_at) / 3600) AS h
               FROM shifts WHERE person_id=%s AND status='approved' AND ended_at IS NOT NULL GROUP BY 1""", (f["person_id"],)).fetchall()} if f["person_id"] else {}
        # HEAD 04.12: чеки «свои деньги» — не в ФОТ месяца (их платят по понедельникам): вычитаем из начислено и выплачено
        mm = []
        for r in months:
            ck = checks_by(conn, r["ym"]).get(pid, {"total": 0.0, "paid": 0.0})
            a_, p_ = _f(r["accrued"]) - ck["total"], _f(r["paid"]) - ck["paid"]
            mm.append({"ym": r["ym"], "accrued": round(a_, 2), "paid": round(p_, 2), "official": _f(r["official"]),
                       "left": round(a_ - p_, 2), "hours": round(hrs.get(r["ym"], 0), 1)})
        months = mm
        ym = ym or (months[0]["ym"] if months else datetime.now(TZ).strftime("%Y-%m"))
        bounds(ym)
        accs = conn.execute("""SELECT id, kind, amount, detail, ref, status FROM fin_accruals WHERE payee_id=%s AND period=%s
                               AND status IN ('active','pending') ORDER BY id""", (pid, ym)).fetchall()
        v = vals(conn)
        projects: dict[int, dict] = {}

        def proj(oid, title, city):
            return projects.setdefault(oid or 0, {"id": oid, "title": title or "без объекта", "city": city or "", "shifts": [],
                                                  "checks": [], "sum": 0.0, "held": 0.0, "hours": 0.0})
        held_ids = set(_ids(a["ref"] for a in accs if a["kind"] == "prod_hold"))
        ids = _ids(a["ref"] for a in accs if a["kind"] in ("piece", "prod_hold"))
        shifts = conn.execute("""SELECT s.id, s.started_at, s.ended_at, s.kind, s.trip, s.role_code, s.bonus, s.pay_ym, s.object_id,
                                        o.title, o.city FROM shifts s LEFT JOIN objects o ON o.id=s.object_id
                                 WHERE s.id = ANY(%s) ORDER BY s.started_at""", (ids,)).fetchall() if ids else []
        piece_calc, titles = 0.0, {}
        for s in shifts:
            role = s["role_code"] or f["role_code"]
            pay, _ = one_shift_pay(v, rate_role(role, f["print_exam_on"], s["started_at"]), s["kind"], s["started_at"], s["ended_at"], own_hour(f, s["started_at"]))
            hours = round((s["ended_at"] - s["started_at"]).total_seconds() / 3600, 1) if s["ended_at"] else None
            hold = s["id"] in held_ids
            pr = proj(s["object_id"], s["title"], s["city"])
            pr["hours"] += hours or 0
            pr["shifts"].append({"id": s["id"], "day": s["started_at"].astimezone(TZ).date().isoformat(), "role": titles.setdefault(role, role_title(conn, role) if role else ""), "kind": s["kind"],
                                 "trip": bool(s["trip"]), "hours": hours, "pay": round(pay, 2), "bonus": _f(s["bonus"]), "held": hold,
                                 "late": bool(s["pay_ym"]) and s["started_at"].astimezone(TZ).strftime("%Y-%m") != ym})
            if hold:
                pr["held"] += pay + _f(s["bonus"])
            else:
                pr["sum"] += pay
                piece_calc += pay
        exp_ids = _ids(a["ref"] for a in accs if a["kind"] == "reimburse")
        for e in conn.execute("""SELECT e.id, e.amount, e.created_at, c.title AS cat, e.object_id, o.title, o.city FROM expenses e
                                 JOIN expense_categories c ON c.code=e.category LEFT JOIN objects o ON o.id=e.object_id
                                 WHERE e.id = ANY(%s) ORDER BY e.created_at""", (exp_ids,)).fetchall() if exp_ids else []:
            pr = proj(e["object_id"], e["title"], e["city"])
            pr["checks"].append({"id": e["id"], "day": e["created_at"].astimezone(TZ).date().isoformat(), "what": e["cat"], "amount": _f(e["amount"])})
            pr["checks_sum"] = pr.get("checks_sum", 0) + _f(e["amount"])   # чеки — справочно, в ФОТ месяца не входят
        # HEAD 21.12: «открывать тем, кому выплачено, и смотреть, за что» — у кого к выплате только чеки «свои деньги»
        # (не саппорт: чеков нет в начислении), сводка была пустой. Показываем одобренные чеки месяца с отметкой «выплачен».
        own = [{"id": e["id"], "day": e["created_at"].astimezone(TZ).date().isoformat(), "what": e["cat"], "object": e["title"] or "",
                "note": e["note"] or "", "amount": _f(e["amount"]), "paid": e["payout_status"] == "paid"}
               for e in conn.execute(
                   """SELECT e.id, e.amount, e.created_at, e.note, e.payout_status, c.title AS cat, o.title FROM expenses e
                      JOIN expense_categories c ON c.code=e.category LEFT JOIN objects o ON o.id=e.object_id
                      WHERE e.person_id=%s AND e.paid_by='own' AND e.status='approved' AND NOT (e.id = ANY(%s::bigint[]))
                        AND coalesce(e.pay_ym, to_char(e.created_at AT TIME ZONE 'Asia/Almaty', 'YYYY-MM'))=%s
                      ORDER BY e.created_at""", (f["person_id"], exp_ids, ym)).fetchall()] if f["person_id"] else []
        piece = sum(_f(a["amount"]) for a in accs if a["kind"] == "piece" and a["status"] == "active")
        other = [{"id": a["id"], "kind": a["kind"], "what": KIND.get(a["kind"], a["kind"]), "detail": a["detail"], "amount": _f(a["amount"]),
                  "pending": a["status"] == "pending"} for a in accs if a["kind"] not in ("piece", "reimburse", "prod_hold")]
        if shifts and abs(piece - piece_calc) >= 1:
            other.append({"id": None, "kind": "diff", "what": "смены: разница со ставками сейчас", "pending": False, "amount": round(piece - piece_calc, 2),
                          "detail": "начислено при пересчёте месяца, а по сменам выше — по ставкам «Значений» на сегодня"})
        deals, warn = _mop_deals(f["bitrix_user_id"], ym) if f["scheme"] == "mop" and f["bitrix_user_id"] else ([], "")
        pays = [with_receipt(x) for x in conn.execute(
            """SELECT l.id, l.op_date, l.amount, l.account_code, a.title AS account, l.ack_at, l.receipt_file_id, l.official,
                      l.note, l.note LIKE 'Аванс:%%' AS advance FROM fin_ledger l JOIN fin_accounts a ON a.code=l.account_code
               WHERE l.period=%s AND l.payee_id=%s AND l.article_code='payroll' AND l.status='active' ORDER BY l.op_date, l.id""",
            (ym, pid)).fetchall()]
        cks = checks_by(conn, ym)
    ck = cks.get(pid, {"total": 0.0, "paid": 0.0, "due": 0.0})
    accrued = round(sum(_f(a["amount"]) for a in accs if a["status"] == "active") - ck["total"], 2)
    paid = round(sum(_f(x["amount"]) for x in pays) - ck["paid"], 2)
    plist = sorted(projects.values(), key=lambda x: -(x["sum"] + x["held"]))
    for x in plist:
        x["sum"], x["held"], x["hours"] = round(x["sum"], 2), round(x["held"], 2), round(x["hours"], 1)
    return {"payee": {"id": f["id"], "name": f["name"], "group": GROUP_TITLE[f["grp"]], "scheme": f["scheme"]},
            "months": months, "month": ym, "accrued": accrued, "paid": paid, "official": sum(_f(x["amount"]) for x in pays if x["official"]),
            "left": round(accrued - paid, 2), "checks": ck, "projects": plist, "shifts": len(shifts), "hours": round(sum(x["hours"] for x in plist), 1), "other": other, "deals": deals,
            "payments": pays, "own_checks": own, "warn": warn}
