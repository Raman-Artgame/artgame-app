"""Авансы.

HEAD 16.11: «Добавь возможность выплачивать авансы с 15-20 числа» (выбор HEAD: «Без просьб, сам») — блок «Аванс» в ФОТ.
HEAD 13.12: «чтобы ребята могли запрашивать аванс через приложение. В любое время, но не более того, что они уже наработали».
Окно 15–20 убрано: и запрос, и выплата — в любой день.

Сколько можно (`rows`): заработано за текущий месяц на сегодня (тот же онлайн-расчёт, что «Мои выплаты»: только принятые
смены, одобренные чеки, начисления; «на проверке» и «по итогам месяца» не входят) минус уже выплаченное за месяц
(аванс, понедельник) минус открытые запросы. Оклад — только за прошедшие дни месяца (оклад × день / дней в месяце):
иначе 1-го числа «наработано» было бы уже за весь месяц.

Путь запроса: сотрудник «Мои выплаты» → «Запросить аванс» (сумма ≤ можно) → HEAD в бот с кнопками «Одобрить / Отказать»
и в Пульте «Ждут решения» → одобрен — в ФОТ «Аванс» сверху «Одобрено — выплатить» → «Выплачено» (перевод с чеком или
наличные) пишет строку ФОТ за месяц, поэтому расчёт 1–5 числа и «К выплате в понедельник» её уже вычитают.
Сотрудник получает сообщение на каждом шаге. Таблица advance_requests (миграция 195).
"""
import calendar
from html import escape
from datetime import date, datetime
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from pydantic import BaseModel, Field

from . import db
from .deps import current_person, is_owner, require_head
from .finance import GROUP_TITLE, TZ, _f, _receipt, add_ledger, compute, sync_payees
from .work import active

router = APIRouter(prefix="/api")
OPEN = ("asked", "approved")


def require_payer(p: dict = Depends(current_person)) -> dict:
    """Платит аванс: HEAD или человек с галочкой «Оплачивает авансы» (HEAD 24.12: Дмитрий Яковлев)."""
    if p["status"] != "active" or not (p["role_code"] == "head" or p.get("pays_advances")):
        raise HTTPException(403, "head only")
    return p


def today() -> date:
    return datetime.now(TZ).date()


def _money(x) -> str:
    return f"{float(x):,.0f} ₸".replace(",", " ")


def rows(conn, by: dict, ym: str, payee_id: int | None = None, person_id: int | None = None, d: date | None = None) -> list[dict]:
    """По каждому сотруднику: заработано за месяц на сегодня, выплачено, в запросах, можно. Расчёт откатывается — ничего не пишет."""
    sync_payees(conn)
    pays = conn.execute("""SELECT f.* FROM fin_payees f JOIN people pe ON pe.id=f.person_id
                           WHERE f.status='active' AND pe.status='active' AND pe.role_code <> 'head'
                             AND (%s::bigint IS NULL OR f.id=%s) AND (%s::bigint IS NULL OR f.person_id=%s) ORDER BY f.grp, f.name""",
                        (payee_id, payee_id, person_id, person_id)).fetchall()
    if not pays:
        return []
    d = d or today()
    y, m = map(int, ym.split("-"))
    frac = 1.0 if (y, m) < (d.year, d.month) else min(1.0, d.day / calendar.monthrange(y, m)[1])   # оклад — за прошедшие дни
    ids = [f["id"] for f in pays]
    with conn.transaction(force_rollback=True):   # один пересчёт месяца на всех (как «К выплате в понедельник»)
        compute(conn, ym, by, only_person=[f["person_id"] for f in pays])
        acc: dict = {}
        for r in conn.execute("""SELECT payee_id, kind, sum(amount) AS s FROM fin_accruals WHERE period=%s AND payee_id = ANY(%s) AND status='active'
                                 GROUP BY payee_id, kind""", (ym, ids)).fetchall():
            a = acc.setdefault(r["payee_id"], {"earned": 0.0, "salary": 0.0})
            a["earned"] += _f(r["s"]) * (frac if r["kind"] == "salary" else 1)
            if r["kind"] == "salary":
                a["salary"] += _f(r["s"])
    paid = {r["payee_id"]: r for r in conn.execute(
        """SELECT payee_id, sum(amount) AS s, max(op_date) AS last FROM fin_ledger WHERE period=%s AND payee_id = ANY(%s)
           AND article_code='payroll' AND status='active' GROUP BY payee_id""", (ym, ids)).fetchall()}
    asked = {r["payee_id"]: _f(r["s"]) for r in conn.execute(
        """SELECT payee_id, sum(amount) AS s FROM advance_requests WHERE period=%s AND payee_id = ANY(%s) AND status = ANY(%s)
           GROUP BY payee_id""", (ym, ids, list(OPEN))).fetchall()}
    out = []
    for f in pays:
        a = acc.get(f["id"], {"earned": 0.0, "salary": 0.0})
        e, pd, q = a["earned"], _f(paid.get(f["id"], {}).get("s")), asked.get(f["id"], 0.0)
        out.append({"payee_id": f["id"], "person_id": f["person_id"], "name": f["name"], "group": GROUP_TITLE[f["grp"]], "scheme": f["scheme"],
                    "weekly": f["pay_rule"] == "weekly", "earned": round(e, 2), "paid": round(pd, 2), "asked": round(q, 2),
                    "salary_part": round(a["salary"] * frac, 2) if a["salary"] else 0, "salary_month": round(a["salary"], 2),
                    "max": max(0, int(e - pd - q)), "last_paid": paid.get(f["id"], {}).get("last")})
    return out


def _requests(conn, where: str, args=()) -> list[dict]:
    return conn.execute(f"""SELECT r.id, r.person_id, r.payee_id, r.period, r.amount, r.can_at_ask, r.note, r.status, r.reason, r.created_at,
                                   r.decided_at, r.paid_at, r.payer_notified_at, pe.full_name AS name, pe.tg_id, d.full_name AS decided_name
                            FROM advance_requests r JOIN people pe ON pe.id=r.person_id LEFT JOIN people d ON d.id=r.decided_by
                            WHERE {where} ORDER BY r.created_at""", args).fetchall()


def pending(conn) -> list[dict]:
    """Для Пульта: запросы, которые ждут HEAD (решить или выплатить)."""
    return [{k: (float(x[k]) if k in ("amount", "can_at_ask") else x[k]) for k in ("id", "name", "amount", "can_at_ask", "note", "status", "created_at", "period", "payer_notified_at")}
            for x in _requests(conn, "r.status = ANY(%s)", (list(OPEN),))]


# ---------- HEAD: блок «Аванс» в ФОТ ----------

@router.get("/fin/advances")
def advances(p: dict = Depends(require_head)):
    d = today(); ym = d.strftime("%Y-%m")
    with db.pool.connection() as conn:
        r = [x for x in rows(conn, p, ym, d=d) if x["earned"] > 0 or x["paid"] > 0 or x["asked"] > 0]
        req = [{**x, "amount": float(x["amount"]), "can_at_ask": float(x["can_at_ask"])} for x in _requests(conn, "r.status = ANY(%s)", (list(OPEN),))]
    for x in req:
        x.pop("tg_id", None)
    return {"open": True, "month": ym, "rows": r, "max": sum(x["max"] for x in r), "requests": req}


class PayIn(BaseModel):
    client_uid: UUID
    payee_id: int | None = None
    request_id: int | None = None    # выплата по одобренному запросу сотрудника (HEAD 13.12)
    amount: float | None = Field(default=None, gt=0, le=100_000_000)
    account: str
    receipt: str | None = Field(default=None, max_length=8_000_000)


@router.post("/fin/advances/pay")
def pay(b: PayIn, bg: BackgroundTasks, p: dict = Depends(require_payer)):
    if p.get("_view_as"):
        raise HTTPException(403, "режим просмотра")
    if p["role_code"] != "head" and not b.request_id:
        raise HTTPException(403, "Без запроса аванс выплачивает только HEAD")
    with db.pool.connection() as conn:
        if conn.execute("SELECT 1 FROM fin_ledger WHERE client_uid=%s", (b.client_uid,)).fetchone():
            return {"ok": True, "repeat": True}
        if not conn.execute("SELECT 1 FROM fin_accounts WHERE code=%s AND active", (b.account,)).fetchone():
            raise HTTPException(400, "нет такого счёта")
        d = today()
        req = None
        if b.request_id:
            req = conn.execute("SELECT * FROM advance_requests WHERE id=%s", (b.request_id,)).fetchone()
            if not req:
                raise HTTPException(404, "нет такого запроса")
            if req["status"] != "approved":
                raise HTTPException(409, {"paid": "Этот аванс уже выплачен", "asked": "Сначала одобри запрос"}.get(req["status"], "Запрос закрыт"))
            ym, payee, amount = req["period"], req["payee_id"], _f(req["amount"])
            r = rows(conn, p, ym, payee_id=payee, d=d)
            if not r:
                raise HTTPException(409, "Сотрудник больше не в ФОТ")
            r = r[0]
            room = r["max"] + amount   # сам запрос уже «занят» в max
        else:
            if not b.payee_id or not b.amount:
                raise HTTPException(400, "кому и сколько")
            ym, payee, amount = d.strftime("%Y-%m"), b.payee_id, b.amount
            r = rows(conn, p, ym, payee_id=payee, d=d)
            if not r or r[0]["earned"] <= 0:
                raise HTTPException(409, "У сотрудника за месяц ещё ничего не начислено")
            r = r[0]
            room = r["max"]
        if amount > room:
            raise HTTPException(409, f"Можно не больше {_money(room)} — столько заработано и ещё не выплачено")
        with conn.transaction():
            fid = _receipt(conn, p, f"Аванс {d} {r['name']} {amount:.0f}", b.receipt) if b.receipt else None
            row = add_ledger(conn, p, client_uid=b.client_uid, op_date=d, account=b.account, direction="out", amount=amount,
                             article="payroll", period=ym, payee_id=payee,
                             note=f"Аванс: {r['name']} за {ym}" + (f" (запрос № {req['id']})" if req else ""),
                             source="app", receipt_file_id=fid)
            if req:
                conn.execute("UPDATE advance_requests SET status='paid', ledger_id=%s, paid_at=now() WHERE id=%s", (row["id"], req["id"]))
            db.audit(conn, p["id"], "advance_pay", "fin_ledger", row["id"], {"payee": payee, "amount": amount, "max": room,
                                                                            "request": req["id"] if req else None})
            tg = conn.execute("SELECT pe.tg_id FROM fin_payees f JOIN people pe ON pe.id=f.person_id WHERE f.id=%s", (payee,)).fetchone()
    if tg and tg["tg_id"]:
        how = "наличными — нажми «Получил», когда возьмёшь" if b.account == "cash" else "переводом" + (", чек — в «Мои выплаты»" if b.receipt else "")
        bg.add_task(_tell, tg["tg_id"], f"💸 Аванс {_money(amount)} выплачен {how}.\nОн вычтется из расчёта за месяц.")
    from .config import settings
    if settings.head_tg_id and not is_owner(p):   # HEAD 24.12: «после того как оплатили — мне в бот, что оплата произведена»
        acc = "наличными" if b.account == "cash" else "переводом" + (" (чек в ФОТ)" if b.receipt else ", без чека")
        bg.add_task(_send, settings.head_tg_id, f"✅ Аванс оплачен: <b>{escape(r['name'])}</b> — {_money(amount)}, {acc}.\nОплатил: {escape(p['full_name'])}.",
                    [[{"text": "ФОТ", "web_app": {"url": settings.public_origin.rstrip("/") + "/?go=fin:pay"}}]])
    return {"ok": True, "ledger": row["id"], "left": room - amount}


class DecideIn(BaseModel):
    approve: bool
    reason: str | None = Field(default=None, max_length=300)


def decide(rid: int, approve: bool, me: dict, reason: str | None = None) -> dict:
    """Одобрить / отказать — из приложения и из кнопок бота."""
    with db.pool.connection() as conn, conn.transaction():
        r = conn.execute("""UPDATE advance_requests SET status=%s, reason=%s, decided_by=%s, decided_at=now()
                            WHERE id=%s AND status='asked' RETURNING *""",
                         ("approved" if approve else "rejected", None if approve else (reason or "").strip() or None, me["id"], rid)).fetchone()
        if not r:
            cur = conn.execute("SELECT status FROM advance_requests WHERE id=%s", (rid,)).fetchone()
            raise HTTPException(404 if not cur else 409, "нет такого запроса" if not cur else "Уже решено")
        db.audit(conn, me["id"], "advance_" + ("approve" if approve else "reject"), "advance_requests", rid, {"amount": float(r["amount"])})
        who = conn.execute("SELECT full_name, tg_id FROM people WHERE id=%s", (r["person_id"],)).fetchone()
    if approve:
        notify_payers()
    if who and who["tg_id"]:
        _tell(who["tg_id"], f"✅ Аванс {_money(r['amount'])} одобрен. Придёт сообщение, когда выплатят." if approve else
              f"Аванс {_money(r['amount'])} не одобрен." + (f"\nПричина: {escape(r['reason'])}" if r["reason"] else "") + "\nВопросы — в «Диалог с HEAD».")
    return {"ok": True, "status": r["status"], "name": who["full_name"] if who else "", "amount": float(r["amount"])}


@router.post("/fin/advances/requests/{rid}/decide")
def decide_api(rid: int, b: DecideIn, p: dict = Depends(require_head)):
    if p.get("_view_as"):
        raise HTTPException(403, "режим просмотра")
    return decide(rid, b.approve, p, b.reason)


def on_button(chat_id: int, data: str):
    """Кнопки бота HEAD: av_ok_<id> / av_no_<id>."""
    if not (data or "").startswith(("av_ok_", "av_no_")) or not data[6:].isdigit():
        return None
    with db.pool.connection() as conn:
        me = conn.execute("SELECT * FROM people WHERE tg_id=%s AND status='active'", (chat_id,)).fetchone()
    if not me or me["role_code"] != "head":
        return ("Решает только HEAD", None)
    ok = data.startswith("av_ok_")
    try:
        r = decide(int(data[6:]), ok, me)
    except HTTPException as e:
        return (str(e.detail)[:150], None)
    return ((f"Одобрено: {r['name']}, {_money(r['amount'])}. Выплатить — ФОТ → «Аванс»" if ok else f"Отказано: {r['name']}"), None)


# ---------- плательщик (HEAD 24.12): одобрено → Дмитрию Яковлеву в бот «оплатить» → оплатил → HEAD в бот ----------

def payers(conn) -> list[dict]:
    return conn.execute("""SELECT id, full_name, tg_id FROM people WHERE pays_advances AND status='active' AND tg_id IS NOT NULL
                           ORDER BY id""").fetchall()


def notify_payers() -> int:
    """Каждый одобренный и ещё не выплаченный аванс — плательщику в бот один раз (и одобренные до выкладки 24.12).
    Отметка ставится в той же строке до отправки: два прохода подряд второй раз не шлют."""
    from .config import settings
    sent = 0
    with db.pool.connection() as conn:
        to = payers(conn)
        if not to:   # плательщик не назначен или не в боте — пусть не теряется: HEAD лично
            to = [{"tg_id": settings.head_tg_id}] if settings.head_tg_id else []
        if not to:
            return 0
        with conn.transaction():
            rs = conn.execute("""UPDATE advance_requests r SET payer_notified_at=now() FROM people pe
                                 WHERE pe.id=r.person_id AND r.status='approved' AND r.payer_notified_at IS NULL
                                 RETURNING r.id, r.amount, r.note, r.decided_at, pe.full_name""").fetchall()
    url = settings.public_origin.rstrip("/") + "/?go=advpay"
    for r in rs:
        text = (f"💸 <b>Оплатить аванс</b>: {escape(r['full_name'])} — <b>{_money(r['amount'])}</b>\n"
                f"Одобрил HEAD" + (f" {r['decided_at'].astimezone(TZ):%d.%m}" if r["decided_at"] else "")
                + (f"\nКомментарий: {escape(r['note'])}" if r["note"] else "")
                + "\nКогда переведёшь — нажми «Отметить оплату» и приложи чек.")
        for x in to:
            _send(x["tg_id"], text, [[{"text": "Отметить оплату", "web_app": {"url": url}}]])
        sent += 1
    return sent


@router.get("/advance/to-pay")
def to_pay(p: dict = Depends(require_payer)):
    """Одобренные авансы к оплате — для плательщика (в «Кабинете») и HEAD."""
    with db.pool.connection() as conn:
        req = [{k: (float(x[k]) if k in ("amount", "can_at_ask") else x[k]) for k in
                ("id", "name", "amount", "can_at_ask", "note", "status", "created_at", "decided_at", "decided_name", "period")}
               for x in _requests(conn, "r.status='approved'")]
        accounts = conn.execute("SELECT code, title FROM fin_accounts WHERE active ORDER BY sort").fetchall()
    return {"requests": req, "accounts": accounts}


# ---------- сотрудник: «Мои выплаты» → «Запросить аванс» ----------

def _my(conn, p: dict) -> dict:
    d = today(); ym = d.strftime("%Y-%m")
    r = rows(conn, p, ym, person_id=p["id"], d=d)
    t0 = datetime(d.year, d.month, 1, tzinfo=TZ)
    review = conn.execute("""SELECT count(*) AS n FROM shifts WHERE person_id=%s AND status='submitted' AND started_at >= %s""",
                          (p["id"], t0)).fetchone()["n"]
    mine = _requests(conn, "r.person_id=%s AND (r.status = ANY(%s) OR r.created_at > now() - interval '14 days')", (p["id"], list(OPEN)))
    reqs = [{k: (float(x[k]) if k == "amount" else x[k]) for k in ("id", "amount", "note", "status", "reason", "created_at", "decided_at", "paid_at")}
            for x in mine][-5:]
    if not r:
        return {"month": ym, "can": 0, "in_pay": False, "review_shifts": review, "requests": reqs}
    x = r[0]
    return {"month": ym, "in_pay": True, "can": x["max"], "earned": x["earned"], "paid": x["paid"], "asked": x["asked"],
            "salary_part": x["salary_part"], "salary_month": x["salary_month"], "review_shifts": review, "requests": reqs,
            "open": any(q["status"] in OPEN for q in reqs)}


@router.get("/advance/my")
def my(p: dict = Depends(active)):
    with db.pool.connection() as conn:
        return _my(conn, p)


class AskIn(BaseModel):
    client_uid: UUID
    amount: float = Field(gt=0, le=100_000_000)
    note: str | None = Field(default=None, max_length=300)


@router.post("/advance/ask")
def ask(b: AskIn, bg: BackgroundTasks, p: dict = Depends(active)):
    if p.get("_view_as"):
        raise HTTPException(403, "режим просмотра")
    if p["role_code"] == "head":
        raise HTTPException(403, "HEAD аванс себе не запрашивает")
    with db.pool.connection() as conn:
        old = conn.execute("SELECT id, status FROM advance_requests WHERE client_uid=%s", (b.client_uid,)).fetchone()
        if old:
            return {"ok": True, "repeat": True, "id": old["id"]}
        conn.execute("SELECT pg_advisory_xact_lock(195000000 + %s)", (p["id"],))   # два нажатия подряд — не два запроса
        if conn.execute("SELECT 1 FROM advance_requests WHERE person_id=%s AND status = ANY(%s)", (p["id"], list(OPEN))).fetchone():
            raise HTTPException(409, "Прошлый запрос ещё не закрыт — дождись решения HEAD или отмени его")
        m = _my(conn, p)
        if not m["in_pay"]:
            raise HTTPException(409, "Тебя нет в ФОТ — напиши HEAD")
        amount = float(int(b.amount))
        if amount > m["can"]:
            raise HTTPException(409, f"Можно не больше {_money(m['can'])} — столько наработано и ещё не выплачено")
        payee = conn.execute("SELECT id FROM fin_payees WHERE person_id=%s", (p["id"],)).fetchone()["id"]
        r = conn.execute("""INSERT INTO advance_requests (client_uid, person_id, payee_id, period, amount, can_at_ask, note)
                            VALUES (%s,%s,%s,%s,%s,%s,%s) RETURNING id""",
                         (b.client_uid, p["id"], payee, m["month"], amount, m["can"], (b.note or "").strip() or None)).fetchone()
        db.audit(conn, p["id"], "advance_ask", "advance_requests", r["id"], {"amount": amount, "can": m["can"]})
        conn.commit()
        heads = conn.execute("SELECT tg_id FROM people WHERE status='active' AND role_code='head' AND tg_id IS NOT NULL").fetchall()
    text = (f"💸 <b>{escape(p['full_name'])}</b> просит аванс <b>{_money(amount)}</b>\n"
            f"Наработано и не выплачено: {_money(m['can'])}"
            + (f" (оклад — за {today().day} дн.)" if m.get("salary_part") else "")
            + (f"\nКомментарий: {escape(b.note.strip())}" if (b.note or "").strip() else "")
            + (f"\nЕщё на проверке смен: {m['review_shifts']}" if m["review_shifts"] else ""))
    kb = [[{"text": "✅ Одобрить", "callback_data": f"av_ok_{r['id']}"}, {"text": "✕ Отказать", "callback_data": f"av_no_{r['id']}"}]]
    for h in heads:
        bg.add_task(_send, h["tg_id"], text, kb)
    return {"ok": True, "id": r["id"]}


@router.post("/advance/{rid}/cancel")
def cancel(rid: int, p: dict = Depends(active)):
    if p.get("_view_as"):
        raise HTTPException(403, "режим просмотра")
    with db.pool.connection() as conn, conn.transaction():
        r = conn.execute("UPDATE advance_requests SET status='cancelled' WHERE id=%s AND person_id=%s AND status='asked' RETURNING id",
                         (rid, p["id"])).fetchone()
        if not r:
            raise HTTPException(409, "Отменить можно только запрос, который ещё ждёт решения")
        db.audit(conn, p["id"], "advance_cancel", "advance_requests", rid)
    return {"ok": True}


def _send(tg_id: int, text: str, rows_=None) -> None:
    from . import notify
    try:
        notify.SEND(tg_id, text, rows_)
    except Exception as ex:  # noqa: BLE001 — уведомление не ломает действие
        print("advances: telegram", str(ex)[:120])


def _tell(tg_id: int, text: str) -> None:
    from .config import settings
    _send(tg_id, text, [[{"text": "Мои выплаты", "web_app": {"url": settings.public_origin.rstrip("/") + "/?go=mine"}}]])
