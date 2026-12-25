"""Финансы ARTGAME (HEAD 06.11.2026): с ноября весь доход и расход ведётся здесь, Google Таблица — витрина.

Три книги (миграция 012):
- fin_ledger — журнал денег: приход и расход по дате денег и счёту (Kaspi ИП Яковлев, наличные, переводы HEAD).
- fin_accruals — начисления ФОТ по месяцу: смены × ставка роли, бонусы печати, доплата до минимума, оклады,
  % МОП, возмещение своих денег по чекам. Выплату отмечает только HEAD (строка «Выплата людям» в журнале денег).
- expenses — чеки сотрудников: на объект (project), склад расходников (stock), мастерская холстов (canvas),
  отдел продаж (sales). Закупки на склад и в мастерскую — расход бюджета, не объекта (HEAD 06.11).
Все ставки, лимиты и план бюджета — из «Значений» (pay.*, fin.*). Чего в «Значениях» нет, не считаем и говорим об этом.
"""
import calendar
from datetime import date, datetime, timedelta
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from pydantic import BaseModel, Field

from . import constants as consts
from . import db, drive
from .deps import is_owner, require_head, require_owner
from .work import active, with_receipt

HIST_CUT = date(2026, 11, 1)   # живой учёт с ноября 2026 (= fin_bx.START); раньше — история из старых таблиц

router = APIRouter(prefix="/api")
TZ = ZoneInfo("Asia/Almaty")

# Ставка смены по роли: (ключ смены 10 ч, ключ часа или None). Ключи — лист «Значения».
RATE = {"support": ("pay.support.shift", "pay.support.hour"), "artist": ("pay.artist.shift", "pay.artist.hour"),
        "artist_pro": ("pay.pro.shift", "pay.pro.hour"), "lead_artist": ("pay.chief.shift", "pay.chief.hour"),
        "print_operator": ("pay.print.operator", None), "print_master": ("pay.print.master", None),
        "print_operator_exam": ("pay.print.operator_exam", None),   # оператор после экзамена (people.print_exam_on, HEAD 13.11)
        "carpenter": ("pay.carpenter.shift", "pay.carpenter.hour")}
# «Мастерская» без проекта (HEAD 09.11): печать — своя ставка в час из «Значений»; нет ключа — как обычная смена (с предупреждением)
WORKSHOP_RATE = {"print_master": "pay.print.master.workshop_hour", "print_operator": "pay.print.operator.workshop_hour",
                 "print_operator_exam": "pay.print.operator.workshop_hour"}


def rate_role(role: str | None, exam_on, started_at) -> str | None:
    """Роль для ставки: оператор печати со сдачи экзамена (день в «Команде») — по pay.print.operator_exam (HEAD 13.11)."""
    if role == "print_operator" and exam_on and started_at and started_at.astimezone(TZ).date() >= exam_on:
        return "print_operator_exam"
    return role
# Роли на окладе (HEAD 06–07.11): плотник, дизайнер и главный дизайнер — сумма из «Значений».
SALARY_ROLE = {"carpenter": "pay.carpenter.month", "designer_asst": "pay.design_assistant.month",
               "lead_designer": "pay.design.lead.month"}
MINIMUM = {"lead_artist": "pay.chief.min_month", "artist_pro": "pay.pro.min_month"}
OVERTIME = ("pay.design.lead.day_hours", "pay.design.lead.overtime_hour")   # Главный дизайнер: длина дня и сверхурочный час (HEAD 05.12)


UNITS_FROM = "pay.design.lead.units_from"   # Главный дизайнер: с какого месяца единицы сверх нормы (дата дд.мм.гггг), HEAD 22.12


def units_paid(v: dict, ym: str) -> bool:
    """HEAD 22.12 «оставляем систему с единицами»: месяц ym Главному дизайнеру платим за единицы сверх нормы?
    Без ключа сверхурочных — да (как до 05.12). С ним — только с месяца UNITS_FROM; раньше него — сверхурочные."""
    if v.get(OVERTIME[1]) is None:
        return True
    try:
        return ym >= ym_of(datetime.strptime(str(v.get(UNITS_FROM) or ""), "%d.%m.%Y"))
    except ValueError:
        return False


def overtime_hours(rows: list[dict], day_h: float) -> tuple[float, int]:
    """Сверхурочные часы: по каждому дню (Алматы) — сумма часов смен минус рабочий день, если больше. (часы, дней со сверхурочными)."""
    by_day: dict = {}
    for r in rows:
        d = r["started_at"].astimezone(TZ).date()
        by_day[d] = by_day.get(d, 0.0) + (r["ended_at"] - r["started_at"]).total_seconds() / 3600
    extra = [h - day_h for h in by_day.values() if h > day_h]
    return round(sum(extra), 2), len(extra)
GROUP = {"support": "support", "artist": "core", "artist_pro": "core", "lead_artist": "core", "print_operator": "print",
         "print_master": "print", "mop": "sales", "mop_vip": "sales", "carpenter": "workshop",
         "lead_designer": "core", "designer_asst": "core", "marketer": "marketing"}
GROUP_TITLE = {"core": "Основной состав", "support": "Саппорты", "print": "Печать", "sales": "Продажи", "workshop": "Мастерская",
               "office": "Офис", "marketing": "Маркетинг", "contractor": "Подрядчики"}
IN_KINDS = {"income", "opening"}


# ---------- общее ----------

def ym_of(d) -> str:
    return f"{d.year}-{d.month:02d}"


def bounds(ym: str) -> tuple[date, date]:
    try:
        y, m = (int(x) for x in ym.split("-"))
        return date(y, m, 1), date(y + (m == 12), m % 12 + 1, 1)
    except Exception:  # noqa: BLE001
        raise HTTPException(400, "месяц в виде 2026-11")


def now_ym() -> str:
    return ym_of(datetime.now(TZ))


def today_day() -> int:
    return datetime.now(TZ).day


NIGHT_KEYS = ("pay.night.from", "pay.night.to")   # время «22:00» / «06:00» — строкой, иначе ночь не считалась (найдено 12.11)


def vals(conn) -> dict:
    return {k: v for k, v in consts.latest(conn).items() if isinstance(v, (int, float)) or k in NIGHT_KEYS or k == UNITS_FROM}


def _f(x) -> float:
    return float(x or 0)


# ---------- справочники ----------

@router.get("/fin/dict")
def fin_dict(me: dict = Depends(require_head)):
    with db.pool.connection() as conn:
        return {"accounts": conn.execute("SELECT code, title FROM fin_accounts WHERE active ORDER BY sort").fetchall(),
                "articles": conn.execute("""SELECT code, title, kind, plan_key,
                                            -- автосписание (HEAD 12.11): пишется само, в «+ Расход» не предлагаем
                                            EXISTS (SELECT 1 FROM fin_recurring r WHERE r.article_code=fin_articles.code AND r.active AND r.auto) AS auto
                                     FROM fin_articles WHERE active ORDER BY sort""").fetchall(),
                "payees": conn.execute("SELECT id, name, grp FROM fin_payees WHERE status='active' ORDER BY grp, name").fetchall(),
                "groups": GROUP_TITLE, "owner": is_owner(me)}   # отменять операции — только HEAD лично (04.12)


# ---------- журнал денег ----------

class LedgerIn(BaseModel):
    client_uid: UUID
    op_date: date
    account: str
    amount: float = Field(gt=0, le=10_000_000_000)
    article: str
    period: str | None = None            # к какому месяцу относится; по умолчанию месяц даты
    to_account: str | None = None        # для перевода между своими счетами
    deal_id: int | None = Field(default=None, gt=0)
    payee_id: int | None = None
    note: str | None = Field(default=None, max_length=500)
    receipt: str | None = Field(default=None, max_length=8_000_000)


def _receipt(conn, p: dict, name: str, data_url: str, deal_id: int | None = None) -> int:
    if not data_url.startswith(("data:image/jpeg;base64,", "data:image/png;base64,")):
        raise HTTPException(400, "Чек — фото jpeg или png")
    try:
        drive_id = drive.save_receipt(conn, "office", name, data_url, deal_id=deal_id)
    except Exception as ex:  # Диск недоступен — повторить позже
        raise drive.fail(ex)
    data, mime = drive.decode_data_url(data_url)
    return conn.execute("""INSERT INTO files (client_uid, object_id, kind, name, mime, size, drive_id, uploaded_by)
                           VALUES (gen_random_uuid(), 0, 'receipt', %s, %s, %s, %s, %s) RETURNING id""",
                        (name, mime, len(data), drive_id, p["id"])).fetchone()["id"]


def add_ledger(conn, p: dict, *, client_uid, op_date: date, account: str, direction: str, amount: float, article: str,
               period: str, deal_id=None, payee_id=None, expense_id=None, transfer_id=None, note=None,
               receipt_file_id=None, source="manual", source_ref=None) -> dict:
    return conn.execute(
        """INSERT INTO fin_ledger (client_uid, op_date, account_code, direction, amount, article_code, period, deal_id, payee_id,
                                   expense_id, transfer_id, note, receipt_file_id, source, source_ref, created_by)
           VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING *""",
        (client_uid, op_date, account, direction, amount, article, period, deal_id, payee_id, expense_id, transfer_id,
         note, receipt_file_id, source, source_ref, p["id"])).fetchone()


@router.post("/fin/ledger")
def ledger_add(e: LedgerIn, bg: BackgroundTasks, p: dict = Depends(require_head)):
    """HEAD вносит операцию: аренда, реклама, остаток на начало, оплата клиента наличными, перевод между счетами."""
    period = e.period or ym_of(e.op_date)
    bounds(period)
    with db.pool.connection() as conn, conn.transaction():
        dup = conn.execute("SELECT * FROM fin_ledger WHERE client_uid=%s", (e.client_uid,)).fetchone()
        if dup:
            return dup
        art = conn.execute("SELECT * FROM fin_articles WHERE code=%s AND active", (e.article,)).fetchone()
        if not art:
            raise HTTPException(400, "нет такой статьи")
        accounts = {r["code"] for r in conn.execute("SELECT code FROM fin_accounts WHERE active")}
        if e.account not in accounts:
            raise HTTPException(400, "нет такого счёта")
        if art["kind"] == "payroll":
            raise HTTPException(400, "выплату людям отмечайте в «ФОТ», там видно, сколько осталось")
        if e.payee_id and not conn.execute("SELECT 1 FROM fin_payees WHERE id=%s", (e.payee_id,)).fetchone():
            raise HTTPException(400, "нет такого получателя")
        fid = _receipt(conn, p, f"{e.op_date} {art['title']} {e.amount:.0f}", e.receipt, e.deal_id) if e.receipt else None
        if art["kind"] == "transfer":
            if e.to_account not in accounts or e.to_account == e.account:
                raise HTTPException(400, "перевод: укажите другой счёт, куда")
            tid = uuid4()
            out = add_ledger(conn, p, client_uid=e.client_uid, op_date=e.op_date, account=e.account, direction="out", amount=e.amount,
                             article="transfer", period=period, transfer_id=tid, note=e.note, receipt_file_id=fid)
            add_ledger(conn, p, client_uid=uuid4(), op_date=e.op_date, account=e.to_account, direction="in", amount=e.amount,
                       article="transfer", period=period, transfer_id=tid, note=e.note)
            row = out
        else:
            direction = "in" if art["kind"] in IN_KINDS and e.article != "refund" else "out"
            row = add_ledger(conn, p, client_uid=e.client_uid, op_date=e.op_date, account=e.account, direction=direction,
                             amount=e.amount, article=e.article, period=period, deal_id=e.deal_id, payee_id=e.payee_id,
                             note=e.note, receipt_file_id=fid)
        db.audit(conn, p["id"], "fin_ledger_add", "fin_ledger", row["id"], {"article": e.article, "amount": e.amount})
    money_changed(bg, row)
    return row


def money_changed(bg: BackgroundTasks, row: dict | None):
    """Оплата клиента или возврат по сделке — итоги сделки в Битрикс сразу, не через 15 минут (HEAD 10.11)."""
    from . import deal_money
    if row and row.get("deal_id") and row.get("article_code") in deal_money.IN + ("refund",):
        bg.add_task(deal_money.push_deal, int(row["deal_id"]))


@router.get("/fin/ledger")
def ledger_list(ym: str | None = None, _: dict = Depends(require_head)):
    start, end = bounds(ym or now_ym())
    with db.pool.connection() as conn:
        rows = conn.execute(
            """SELECT l.*, a.title AS article_title, a.kind, ac.title AS account_title, py.name AS payee_name, pe.full_name AS author
               FROM fin_ledger l JOIN fin_articles a ON a.code=l.article_code JOIN fin_accounts ac ON ac.code=l.account_code
               LEFT JOIN fin_payees py ON py.id=l.payee_id LEFT JOIN people pe ON pe.id=l.created_by
               WHERE l.op_date >= %s AND l.op_date < %s ORDER BY l.op_date DESC, l.id DESC""", (start, end)).fetchall()
    return [with_receipt(r) for r in rows]


@router.post("/fin/ledger/{item_id}/cancel")
def ledger_cancel(item_id: int, bg: BackgroundTasks, p: dict = Depends(require_owner)):
    """Ошибочная операция: не удаляем, помечаем «отменено» (у перевода — обе строки)."""
    with db.pool.connection() as conn, conn.transaction():
        row = conn.execute("UPDATE fin_ledger SET status='cancelled' WHERE id=%s AND status='active' RETURNING *", (item_id,)).fetchone()
        if not row:
            raise HTTPException(409, "уже отменено или нет такой")
        if row["transfer_id"]:
            conn.execute("UPDATE fin_ledger SET status='cancelled' WHERE transfer_id=%s", (row["transfer_id"],))
        if row["article_code"] == "payroll" and row["payee_id"]:
            conn.execute("""UPDATE expenses SET payout_status='to_pay' WHERE payout_status='paid' AND id IN
                            (SELECT ref::bigint FROM fin_accruals WHERE kind='reimburse' AND payee_id=%s AND period=%s AND status='active')""",
                         (row["payee_id"], row["period"]))
        db.audit(conn, p["id"], "fin_ledger_cancel", "fin_ledger", item_id)
    money_changed(bg, row)
    return {"ok": True}


class AccountIn(BaseModel):
    account: str


@router.post("/fin/ledger/{item_id}/account")
def ledger_account(item_id: int, b: AccountIn, p: dict = Depends(require_head)):
    """Счёт у прихода из Битрикса (там счёт не указан, по умолчанию Kaspi) или у ошибочной операции."""
    with db.pool.connection() as conn, conn.transaction():
        if not conn.execute("SELECT 1 FROM fin_accounts WHERE code=%s AND active", (b.account,)).fetchone():
            raise HTTPException(400, "нет такого счёта")
        row = conn.execute("UPDATE fin_ledger SET account_code=%s WHERE id=%s AND status='active' AND transfer_id IS NULL RETURNING id",
                           (b.account, item_id)).fetchone()
        if not row:
            raise HTTPException(404, "операция не найдена")
        db.audit(conn, p["id"], "fin_ledger_account", "fin_ledger", item_id, {"account": b.account})
    return {"ok": True}


def balances(conn, upto: date | None = None) -> list[dict]:
    """Остаток по каждому счёту на конец дня upto (по умолчанию — сейчас)."""
    return conn.execute(
        """SELECT ac.code, ac.title, coalesce(sum(CASE WHEN l.direction='in' THEN l.amount ELSE -l.amount END), 0) AS balance
           FROM fin_accounts ac LEFT JOIN fin_ledger l ON l.account_code=ac.code AND l.status='active' AND (%s::date IS NULL OR l.op_date < %s::date)
           WHERE ac.active GROUP BY ac.code, ac.title, ac.sort ORDER BY ac.sort""", (upto, upto)).fetchall()


# ---------- получатели ФОТ ----------

class PayeeIn(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    grp: str
    scheme: str = "salary"
    amount: float | None = Field(default=None, ge=0)
    amount_key: str | None = None
    pay_rule: str = "month"
    note: str | None = None
    status: str = "active"


def sync_payees(conn) -> int:
    """Каждый активный человек приложения с ролью — получатель (кроме HEAD). Новых добавляет, старых не трогает."""
    added = 0
    for pe in conn.execute("""SELECT p.id, p.full_name, p.role_code FROM people p LEFT JOIN fin_payees f ON f.person_id=p.id
                              WHERE f.id IS NULL AND p.status='active' AND p.role_code IS NOT NULL AND p.role_code <> 'head'""").fetchall():
        mop = pe["role_code"] in ("mop", "mop_vip")
        key = SALARY_ROLE.get(pe["role_code"])
        conn.execute("""INSERT INTO fin_payees (person_id, name, grp, scheme, amount_key, pay_rule) VALUES (%s,%s,%s,%s,%s,%s)""",
                     (pe["id"], pe["full_name"], GROUP.get(pe["role_code"], "core"), "mop" if mop else "salary" if key else "shifts",
                      key, "weekly" if pe["role_code"] == "support" else "month"))
        added += 1
    return added


@router.get("/fin/payees")
def payees(p: dict = Depends(require_head)):
    with db.pool.connection() as conn, conn.transaction():
        sync_payees(conn)
        return conn.execute("""SELECT f.*, pe.role_code, pe.status = 'active' AS person_active FROM fin_payees f LEFT JOIN people pe ON pe.id=f.person_id
                               ORDER BY f.status, f.grp, f.name""").fetchall()


def _check_payee(b: PayeeIn):
    if b.grp not in GROUP_TITLE or b.scheme not in ("shifts", "salary", "mop", "manual") or b.pay_rule not in ("month", "weekly") \
            or b.status not in ("active", "archived"):
        raise HTTPException(400, "проверьте группу, схему и график выплат")


@router.post("/fin/payees")
def payee_add(b: PayeeIn, p: dict = Depends(require_head)):
    """Получатель без приложения: бухгалтер, SMM, подрядчик. Оклад — суммой или ключом «Значений»."""
    _check_payee(b)
    with db.pool.connection() as conn, conn.transaction():
        row = conn.execute("""INSERT INTO fin_payees (name, grp, scheme, amount, amount_key, pay_rule, note)
                              VALUES (%s,%s,%s,%s,%s,%s,%s) RETURNING *""",
                           (b.name.strip(), b.grp, b.scheme, b.amount, b.amount_key, b.pay_rule, b.note)).fetchone()
        db.audit(conn, p["id"], "fin_payee_add", "fin_payees", row["id"], b.model_dump())
        return row


class ArchiveIn(BaseModel):
    ids: list[int] = Field(min_length=1, max_length=500)


@router.post("/fin/payees/archive")
def payees_archive(b: ArchiveIn, p: dict = Depends(require_head)):
    """HEAD 20.11: «этих можно убрать, оставить только актуальных» — в архив пачкой (ничего не удаляется, «Вернуть» — в карточке)."""
    with db.pool.connection() as conn, conn.transaction():
        rows = conn.execute("UPDATE fin_payees SET status='archived' WHERE id = ANY(%s) AND status='active' RETURNING id, name", (b.ids,)).fetchall()
        db.audit(conn, p["id"], "fin_payee_archive", "fin_payees", None, {"ids": [r["id"] for r in rows]})
    return {"archived": len(rows)}


@router.post("/fin/payees/{payee_id}")
def payee_edit(payee_id: int, b: PayeeIn, p: dict = Depends(require_head)):
    _check_payee(b)
    with db.pool.connection() as conn, conn.transaction():
        row = conn.execute("""UPDATE fin_payees SET name=%s, grp=%s, scheme=%s, amount=%s, amount_key=%s, pay_rule=%s, note=%s, status=%s
                              WHERE id=%s RETURNING *""",
                           (b.name.strip(), b.grp, b.scheme, b.amount, b.amount_key, b.pay_rule, b.note, b.status, payee_id)).fetchone()
        if not row:
            raise HTTPException(404, "нет такого получателя")
        db.audit(conn, p["id"], "fin_payee_edit", "fin_payees", payee_id, b.model_dump())
        return row


# ---------- начисление ФОТ ----------

def role_title(conn, code: str) -> str:
    r = conn.execute("SELECT title FROM roles WHERE code=%s", (code,)).fetchone()
    return r["title"] if r else code


def _hm(x, default: str) -> tuple[int, int]:
    t = str(x if x not in (None, "") else default).strip().replace(".", ":")
    try:
        h, m = (t.split(":") + ["0"])[:2]   # «0:00», «0:00:00», «6»
        return int(float(h)) % 24, int(float(m or 0))
    except ValueError:
        return _hm(default, "0:00") if default != t else (0, 0)


def night_hours(v: dict, start: datetime, end: datetime | None) -> float:
    """Ночные часы смены — pay.night.from / pay.night.to из «Значений» (HEAD 10.11: как в «Значениях», 22:00–06:00), по времени Алматы."""
    if not end or end <= start or not v.get("pay.night.from") or not v.get("pay.night.to"):   # без ключей ночь не считаем
        return 0.0
    (fh, fm), (th, tm) = _hm(v.get("pay.night.from"), "22:00"), _hm(v.get("pay.night.to"), "6:00")
    a, b = start.astimezone(TZ), end.astimezone(TZ)
    total, day = 0.0, (a - timedelta(days=1)).date()
    while datetime(day.year, day.month, day.day, tzinfo=TZ) <= b:
        n0 = datetime(day.year, day.month, day.day, fh, fm, tzinfo=TZ)
        n1 = datetime(day.year, day.month, day.day, th, tm, tzinfo=TZ)
        if n1 <= n0:
            n1 += timedelta(days=1)
        total += max(0.0, (min(b, n1) - max(a, n0)).total_seconds()) / 3600
        day += timedelta(days=1)
    return round(total, 2)


def shift_pay(v: dict, role: str, hours: float, night: float = 0.0) -> tuple[float, str]:
    """Оплата одной смены: полная смена (от 90 % нормы часов) — ставка смены, короче — по часу (или доля смены).
    Сверх нормы часов — каждый час по часовой ставке (правило «Переработка — по той же ставке»; HEAD 09.11: смены дольше 16 ч).
    Ночные часы — плюс pay.night % к часовой ставке (HEAD 09.11)."""
    keys = RATE.get(role)
    if not keys or not v.get(keys[0]):
        return 0.0, f"нет ставки {keys[0] if keys else 'для роли'} в «Значениях»"
    full = v.get("shift.hours", 10) or 10
    shift_rate = v[keys[0]]
    hour_rate = (v.get(keys[1]) if keys[1] else None) or shift_rate / full
    if hours >= full * 0.9:
        pay = float(shift_rate) + max(0.0, hours - full) * hour_rate
    else:
        pay = hours * hour_rate
    pay += min(night, hours) * hour_rate * (v.get("pay.night") or 0) / 100
    return round(pay, 2), ""


def one_shift_pay(v: dict, role: str, kind: str | None, started_at: datetime, ended_at: datetime | None,
                  own_hour=None) -> tuple[float, str]:
    """Оплата одной смены: часы, ночь, мастерская по часовой ставке. Возвращает (сумма, чего не хватает в «Значениях»).
    own_hour — личная ставка в час из «Команды» (people.hour_rate, HEAD 15.11): часы × ставка + ночные %."""
    hours = ((ended_at - started_at).total_seconds() / 3600) if ended_at else (v.get("shift.hours") or 10)
    if own_hour:
        night = night_hours(v, started_at, ended_at)
        own = float(own_hour)
        return round(hours * own + min(night, hours) * own * (v.get("pay.night") or 0) / 100, 2), ""
    wk = WORKSHOP_RATE.get(role) if kind == "workshop" else None
    night = night_hours(v, started_at, ended_at)
    if wk and v.get(wk):
        return round(hours * v[wk] + min(night, hours) * v[wk] * (v.get("pay.night") or 0) / 100, 2), ""
    pay, miss = shift_pay(v, role, hours, night)
    if wk:
        miss = f"нет ставки {wk} в «Значениях» — мастерская посчитана как смена"
    return pay, miss


def company_revenue(y: int, m: int) -> tuple[float | None, str]:
    """Выручка компании за месяц (с НДС) — тот же источник, что у «Месяца» МОП: лист «Проекты <год>» по концу работ."""
    from . import fin
    try:
        return sum(r["sum"] for r in fin.month_rows(y, m)), ""
    except Exception as e:  # noqa: BLE001
        return None, f"выручка месяца не прочитана ({e}) — % МОП не начислен"


def revenue_vat_free(y: int, m: int) -> tuple[float, float]:
    """Выручка месяца без НДС вовсе (сделки через ИП Артамонов и без документов, HEAD 26.11) и налог с неё:
    у ИП Артамонов — % из «Значений» (fin.tax.artamonov), без документов — ничего."""
    from . import fin
    from .deal_money import tax_pct
    try:
        rows = [r for r in fin.month_rows(y, m) if r.get("vat_free")]
    except Exception:  # noqa: BLE001
        return 0.0, 0.0
    return sum(r["sum"] for r in rows), round(sum(r["sum"] * tax_pct(r.get("myco")) / 100 for r in rows), 2)


def mop_revenue(y: int, m: int) -> tuple[dict | None, str]:
    """Выручка месяца без НДС по МОП: {bitrix_user_id: net}. HEAD 29.11: процент каждого — от его сданных сделок;
    НДС вычитается только у ИП Яковлев. Тот же источник, что «Месяц» МОП (лист «Проекты» + сданные сделки Битрикса)."""
    from . import bx
    try:
        deals, _, w = bx.month_deals(y, m, fresh=True)
    except Exception as e:  # noqa: BLE001
        return None, f"выручка месяца по МОП не прочитана ({e}) — % МОП не начислен"
    vat = float(bx._vals().get("vat") or 0)
    by: dict[int, list] = {}
    for d in deals:
        by.setdefault(d["manager_id"], []).append(d)
    return {k: bx.deals_net(ds, vat) for k, ds in by.items()}, w


def checks_by(conn, ym: str) -> dict:
    """HEAD 04.12: «расходы, чеки — не учитывать, мы их каждый понедельник оплачиваем»: чеки «свои деньги» (reimburse) месяца
    по людям — {payee_id: {"total", "paid", "due"}}; «выплачено» = чек отмечен выплаченным (понедельник). В ФОТ месяца
    (начислено / выплачено / осталось / переплата) чеки не входят: из начислено вычитается total, из выплачено — paid."""
    out = {}
    for r in conn.execute("""SELECT a.payee_id, sum(a.amount) AS total,
                                    coalesce(sum(a.amount) FILTER (WHERE e.payout_status='paid'), 0) AS paid
                             FROM fin_accruals a LEFT JOIN expenses e ON a.ref ~ '^[0-9]+$' AND e.id = a.ref::bigint
                             WHERE a.kind='reimburse' AND a.status='active' AND a.period=%s GROUP BY a.payee_id""", (ym,)).fetchall():
        t, pd = _f(r["total"]), _f(r["paid"])
        out[r["payee_id"]] = {"total": t, "paid": pd, "due": round(t - pd, 2)}
    return out


def reround(conn, ym: str, payee_id: int, by_id=None, v: dict | None = None) -> None:
    """HEAD 04.12: «в расчётах округление 500 или 1000». Итог месяца человека (активные начисления) округляется строкой «округление»:
    всегда вверх (сотрудник не теряет) до шага pay.round из «Значений». Ключа нет — не округляем.
    Старая строка «округление» отменяется (не удаляется) и считается заново — после пересчёта, премии, удержания."""
    v = v if v is not None else vals(conn)
    conn.execute("UPDATE fin_accruals SET status='cancelled' WHERE period=%s AND payee_id=%s AND kind='round' AND status='active'", (ym, payee_id))
    step = v.get("pay.round") or 0
    if step <= 0:
        return
    total = _f(conn.execute("""SELECT coalesce(sum(amount),0) AS s FROM fin_accruals WHERE period=%s AND payee_id=%s AND status='active'
                               AND kind <> 'reimburse'""", (ym, payee_id)).fetchone()["s"])   # чеки — отдельно, по понедельникам
    if total <= 0:
        return
    import math
    to = math.ceil(total / step - 1e-9) * step
    if abs(to - total) >= 0.01:
        conn.execute("""INSERT INTO fin_accruals (period, payee_id, kind, amount, detail, created_by) VALUES (%s,%s,'round',%s,%s,%s)""",
                     (ym, payee_id, round(to - total, 2), f"округление вверх до {step:,.0f} ₸".replace(",", " "), by_id))


def compute(conn, ym: str, by: dict, only_person: int | None = None) -> dict:
    """Пересчёт начислений месяца. Старые автоначисления помечаются «отменено», ручные остаются. Ничего не удаляется.
    only_person — пересчёт одного человека (онлайн-«Мои выплаты» в откатываемой транзакции, my_pay)."""
    start, end = bounds(ym)
    v = vals(conn)
    sync_payees(conn)
    warn: list[str] = []
    # only_person — один человек или список (выплаты понедельника считают всех саппортов одним проходом, HEAD 16.11)
    who = None if only_person is None else list(only_person) if isinstance(only_person, (list, tuple, set)) else [only_person]
    one = "" if who is None else " AND payee_id IN (SELECT id FROM fin_payees WHERE person_id = ANY(%s))"
    conn.execute("UPDATE fin_accruals SET status='cancelled' WHERE period=%s AND status IN ('active','pending') AND kind <> 'manual'" + one,
                 (ym,) if who is None else (ym, who))
    payees_ = conn.execute("""SELECT f.*, pe.role_code, pe.print_exam_on, pe.hour_rate, pe.past_hour_rate, pe.past_hour_until, pe.bitrix_user_id FROM fin_payees f LEFT JOIN people pe ON pe.id=f.person_id
                              WHERE f.status='active'""" + ("" if who is None else " AND f.person_id = ANY(%s)"),
                           () if who is None else (who,)).fetchall()
    revenue, rev_warn = (None, "")
    if any(x["scheme"] == "mop" for x in payees_):
        revenue, rev_warn = mop_revenue(start.year, start.month)
        if rev_warn:
            warn.append(rev_warn)

    def acc(pid, kind, amount, detail, ref=None, status="active"):
        if amount:
            conn.execute("INSERT INTO fin_accruals (period, payee_id, kind, amount, detail, ref, created_by, status) VALUES (%s,%s,%s,%s,%s,%s,%s,%s)",
                         (ym, pid, kind, round(amount, 2), detail, ref, by["id"], status))

    # HEAD 14.11: доплата до минимума, пока месяц идёт, — отдельно «по итогам месяца», в начислено и «осталось» не входит
    running = ym >= now_ym()

    t0, t1 = datetime(start.year, start.month, 1, tzinfo=TZ), datetime(end.year, end.month, 1, tzinfo=TZ)
    from . import design
    units_by, cat_by, dwarn = design.accruals(conn, v, t0, t1)
    warn += dwarn
    from . import media, xtasks
    xt_by = xtasks.accruals(conn, ym)
    reels_by, rwarn = media.reels_accruals(conn, v, t0, t1)
    warn += rwarn
    from .rolechange import own_hour, role_on
    for f in payees_:
        # должность на последний день месяца (HEAD 22.12): повышение с 1 января не меняет декабрьский минимум
        role = role_on(conn, f["person_id"], (t1 - timedelta(days=1)).date(), f["role_code"])
        if f["scheme"] == "shifts" and f["person_id"]:
            # по обращению за закрытый месяц (HEAD 11.11) смена считается в месяце, когда HEAD её утвердил (pay_ym)
            shifts = conn.execute("""SELECT id, started_at, ended_at, bonus, kind, trip, role_code, pay_ym, object_id FROM shifts WHERE person_id=%s AND status='approved'
                                     AND ((pay_ym IS NULL AND started_at >= %s AND started_at < %s) OR pay_ym=%s) ORDER BY started_at""",
                                  (f["person_id"], t0, t1, ym)).fetchall()
            # HEAD 30.11: продакшна нет дольше prod.freeze_h — смены самого куратора ГИП на этом объекте заморожены (prodladder)
            frozen = {r["id"] for r in conn.execute("""SELECT id FROM objects WHERE prod_frozen_at IS NOT NULL AND prod_got_at IS NULL
                                                       AND %s IN (gip_person_id, gip2_person_id)""", (f["person_id"],)).fetchall()}
            held, hold = [s for s in shifts if s["object_id"] in frozen], 0.0
            shifts = [s for s in shifts if s["object_id"] not in frozen]
            if held:
                hold = sum(one_shift_pay(v, rate_role(s["role_code"] or role, f["print_exam_on"], s["started_at"]), s["kind"], s["started_at"],
                                         s["ended_at"], own_hour(f, s["started_at"]))[0] + _f(s["bonus"]) for s in held)
                acc(f["id"], "prod_hold", hold, f"{len(held)} смен заморожено до продакшна: № " + ", ".join(str(x) for x in sorted({s["object_id"] for s in held}))
                    + " — загрузите фото и видео, начислится само", ",".join(str(s["id"]) for s in held), status="pending")
            piece, bonus, missing = 0.0, 0.0, ""
            by_role: dict[str, int] = {}
            for s in shifts:   # две роли (HEAD 08.11): каждая смена — по ставке своей роли
                r = s["role_code"] or role
                pay, miss = one_shift_pay(v, rate_role(r, f["print_exam_on"], s["started_at"]), s["kind"], s["started_at"], s["ended_at"], own_hour(f, s["started_at"]))
                missing = miss or missing
                piece += pay
                bonus += _f(s["bonus"])
                by_role[r] = by_role.get(r, 0) + 1
            if shifts and missing:
                warn.append(f"{f['name']}: {missing}")
            roads = sum(s["kind"] == "road" for s in shifts)
            split = ", ".join(f"{role_title(conn, r)} {n}" for r, n in by_role.items()) if len(by_role) > 1 else ""
            late = [s for s in shifts if s["pay_ym"] == ym and s["started_at"] < t0]
            acc(f["id"], "piece", piece, f"{len(shifts)} смен" + (f" ({split})" if split else "") + (f", из них дорога {roads}" if roads else "")
                + (f", из них {len(late)} за прошлый месяц по обращению" if late else ""),
                ",".join(str(s["id"]) for s in shifts))
            # суточные (HEAD 08.11): за каждый день со сменой или дорогой в командировке — pay.trip_food из «Значений»
            trip_days = sorted({s["started_at"].astimezone(TZ).date() for s in shifts if s["trip"]})
            if trip_days:
                food = v.get("pay.trip_food")
                if food:
                    acc(f["id"], "trip_food", food * len(trip_days), f"командировочные {len(trip_days)} дн. × {food:,.0f} ₸".replace(",", " "))
                else:
                    warn.append(f"{f['name']}: {len(trip_days)} дн. командировки, но pay.trip_food в «Значениях» нет — командировочные не начислены")
            acc(f["id"], "bonus", bonus, "бонус печати сверх плана")
            fixed = _f(f["amount"]) or (v.get(f["amount_key"]) or 0 if f["amount_key"] else 0)   # оклад сверх смен, если задан
            acc(f["id"], "salary", fixed, "оклад")
            minimum = v.get(MINIMUM.get(role, ""), 0)
            if minimum and piece + bonus + fixed + hold < minimum:   # замороженное доплатой до минимума не перекрываем
                acc(f["id"], "topup", minimum - piece - bonus - fixed - hold, f"доплата до минимума {minimum:,.0f} ₸".replace(",", " ")
                    + (" — по итогам месяца" if running else ""), status="pending" if running else "active")
        elif f["scheme"] == "salary":
            amount = _f(f["amount"]) or (v.get(f["amount_key"]) if f["amount_key"] else 0)
            if amount:
                acc(f["id"], "salary", amount, "оклад")
            else:
                warn.append(f"{f['name']}: оклад не задан (сумма или ключ «Значений»)")
        elif f["scheme"] == "mop":
            acc(f["id"], "salary", v.get("pay.mop.salary") or 0, "оклад МОП")
            if revenue is not None:
                from .bx import mop_step
                uid = f.get("bitrix_user_id")
                if not uid:
                    warn.append(f"{f['name']}: не связан с пользователем Битрикса — % МОП не начислен")
                else:
                    r = mop_step(v, revenue.get(int(uid), 0.0))
                    acc(f["id"], "mop_pct", r["bonus"], (f"ступень {r['step']}, {r['pct']:g}%" if r["step"] else "ступень не взята")
                        + f", свои сделки без НДС {r['net']:,.0f} ₸".replace(",", " "))
                    acc(f["id"], "mop_bonus", r["plan_bonus"], "бонус за план")
        # HEAD 05.12 (Глеб): оклад + сверхурочные за часы сверх рабочего дня (ключ pay.design.lead.overtime_hour).
        # HEAD 22.12: смен у дизайнеров нет, снова единицы — с месяца units_from; отмеченные раньше дни оплачиваются как были.
        overtime = role == "lead_designer" and v.get(OVERTIME[1]) is not None
        if overtime and f["person_id"]:
            day_h, rate = v.get(OVERTIME[0]), v.get(OVERTIME[1]) or 0
            if not day_h:
                warn.append(f"{f['name']}: нет {OVERTIME[0]} в «Значениях» — сверхурочные не начислены")
            else:
                rows = conn.execute("""SELECT id, started_at, ended_at FROM shifts WHERE person_id=%s AND status='approved' AND ended_at IS NOT NULL
                                       AND ((pay_ym IS NULL AND started_at >= %s AND started_at < %s) OR pay_ym=%s) ORDER BY started_at""",
                                    (f["person_id"], t0, t1, ym)).fetchall()
                over, days = overtime_hours(rows, day_h)
                acc(f["id"], "overtime", over * rate, f"сверхурочные {over:g} ч за {days} дн. (сверх {day_h:g} ч в день) × {rate:,.0f} ₸".replace(",", " "),
                    ",".join(str(r["id"]) for r in rows))
        if role == "lead_designer" and units_paid(v, ym) and f["person_id"] and units_by.get(f["person_id"]):
            u, norm, rate = units_by[f["person_id"]], v.get("pay.design.norm_units"), v.get("pay.design.unit_over") or 0
            if norm is None:
                warn.append(f"{f['name']}: {u:g} ед. дизайна — норма pay.design.norm_units ждёт решения, сверх нормы не начислено")
            elif u > norm and rate:
                acc(f["id"], "design_units", (u - norm) * rate, f"{u - norm:g} ед. сверх нормы {norm:g} × {rate:,.0f} ₸".replace(",", " "))
        for amount, detail, ref in xt_by.get(f["person_id"], []) if f["person_id"] else []:   # доп. задания от HEAD (05.12)
            acc(f["id"], "extra_task", amount, detail, ref)
        for amount, detail, ref in cat_by.get(f["person_id"], []) if f["person_id"] else []:
            acc(f["id"], "catalog", amount, detail, ref)
        if f["person_id"] in reels_by:   # рилс, утверждённые HEAD («Продакшн»)
            acc(f["id"], "reels", *reels_by[f["person_id"]])
        if f["person_id"]:   # свои деньги по одобренным чекам — к возмещению
            for e in conn.execute("""SELECT e.id, e.amount, c.title FROM expenses e JOIN expense_categories c ON c.code=e.category
                                     WHERE e.person_id=%s AND e.paid_by='own' AND e.status='approved' AND e.payout_status IN ('to_pay','paid')
                                       AND ((e.pay_ym IS NULL AND e.created_at >= %s AND e.created_at < %s) OR e.pay_ym=%s)""",
                                  (f["person_id"], t0, t1, ym)).fetchall():
                acc(f["id"], "reimburse", _f(e["amount"]), f"чек: {e['title']}", str(e["id"]))
            # исправление по обращению в закрытом месяце (HEAD 11.11): разница — строкой этого месяца, прошлый не трогаем
            for a in conn.execute("""SELECT id, kind, day, pay_delta FROM appeals WHERE person_id=%s AND status='approved' AND pay_ym=%s
                                     AND coalesce(pay_delta, 0) <> 0 ORDER BY id""", (f["person_id"], ym)).fetchall():
                what = "смены" if a["kind"].startswith("shift") else "чека"
                acc(f["id"], "appeal", _f(a["pay_delta"]), f"{'доначисление' if _f(a['pay_delta']) > 0 else 'удержание'}: исправление {what} "
                    f"{a['day']:%d.%m} по обращению № {a['id']}", str(a["id"]))
    for f in payees_:
        reround(conn, ym, f["id"], by["id"], v)
    if only_person is None:
        db.audit(conn, by["id"], "fin_payroll_compute", "fin_accruals", ym, {"warn": warn})
    return {"warn": warn}


@router.post("/fin/payroll/{ym}/compute")
def payroll_compute(ym: str, p: dict = Depends(require_head)):
    from .fin_bx import START
    if ym < f"{START:%Y-%m}":
        raise HTTPException(400, "до ноября 2026 ФОТ — история из «ФОТ 2026», пересчёт её не трогает")
    with db.pool.connection() as conn, conn.transaction():
        conn.execute("SELECT pg_advisory_xact_lock(hashtext('fin_compute'))")
        out = compute(conn, ym, p)
    return {**payroll(ym, p), **out}


@router.get("/fin/payroll/{ym}")
def payroll(ym: str, p: dict = Depends(require_head)):
    """Начислено, выплачено и осталось по каждому получателю за месяц."""
    bounds(ym)
    with db.pool.connection() as conn:
        pays = conn.execute("SELECT * FROM fin_payees ORDER BY grp, name").fetchall()
        accs = conn.execute("SELECT * FROM fin_accruals WHERE period=%s AND status='active' ORDER BY id", (ym,)).fetchall()
        pend = conn.execute("SELECT * FROM fin_accruals WHERE period=%s AND status='pending' ORDER BY id", (ym,)).fetchall()
        paid = conn.execute("""SELECT payee_id, coalesce(sum(amount),0) AS s, max(op_date) AS last FROM fin_ledger
                               WHERE period=%s AND article_code='payroll' AND status='active' GROUP BY payee_id""", (ym,)).fetchall()
        notes = {r["payee_id"]: r["text"] for r in conn.execute(
            "SELECT payee_id, text FROM fin_pay_notes WHERE period=%s AND status='active'", (ym,)).fetchall()}
    paid_by = {r["payee_id"]: r for r in paid}
    with db.pool.connection() as conn:
        chk = checks_by(conn, ym)
    # HEAD 24.11: «не понятно, что уже выплачивали, что осталось» — каждая выплата месяца у человека: дата, счёт, чек
    with db.pool.connection() as conn:
        pays_all = [with_receipt(x) for x in conn.execute(
            """SELECT l.id, l.payee_id, l.op_date, l.amount, l.account_code, a.title AS account, l.ack_at, l.receipt_file_id,
                      l.note LIKE 'Аванс:%%' AS advance, l.official, coalesce(l.note ~ '(^Понедельник: чеки за|, чеки за [0-9]{4}-[0-9]{2}$)', false) AS checks_pay
               FROM fin_ledger l JOIN fin_accounts a ON a.code=l.account_code
               WHERE l.period=%s AND l.article_code='payroll' AND l.status='active' ORDER BY l.op_date, l.id""", (ym,)).fetchall()]
    rows = []
    for f in pays:
        mine_acc = [a for a in accs if a["payee_id"] == f["id"]]
        lines = [a for a in mine_acc if a["kind"] != "reimburse"]   # HEAD 04.12: чеки — не в ФОТ месяца, их платят по понедельникам
        ck = chk.get(f["id"], {"total": 0.0, "paid": 0.0, "due": 0.0})
        accrued = sum(_f(a["amount"]) for a in lines)
        got = round(_f(paid_by.get(f["id"], {}).get("s")) - ck["paid"], 2)
        mine = [x for x in pays_all if x["payee_id"] == f["id"]]
        later = [a for a in pend if a["payee_id"] == f["id"]]
        if not lines and not got and not ck["total"] and f["status"] != "active":
            continue
        rows.append({"id": f["id"], "name": f["name"], "grp": f["grp"], "group": GROUP_TITLE[f["grp"]], "scheme": f["scheme"],
                     "pay_rule": f["pay_rule"], "lines": lines, "accrued": accrued, "paid": got,
                     "payments": mine, "paid_official": sum(_f(x["amount"]) for x in mine if x["official"]),
                     "checks": [a for a in mine_acc if a["kind"] == "reimburse"], "checks_total": ck["total"], "checks_paid": ck["paid"], "checks_due": ck["due"],
                     "pending": later, "pending_sum": sum(_f(a["amount"]) for a in later),
                     "left": round(accrued - got, 2), "last_paid": paid_by.get(f["id"], {}).get("last"), "note": notes.get(f["id"])})
    return {"month": ym, "rows": rows, "accrued": sum(r["accrued"] for r in rows), "paid": sum(r["paid"] for r in rows),
            "paid_official": sum(r["paid_official"] for r in rows), "checks_due": sum(r["checks_due"] for r in rows), "left": sum(r["left"] for r in rows), "pending": sum(r["pending_sum"] for r in rows)}


class NoteIn(BaseModel):
    payee_id: int
    text: str = Field(max_length=600)   # пусто — убрать отметку


@router.post("/fin/payroll/{ym}/note")
def payroll_note(ym: str, b: NoteIn, p: dict = Depends(require_head)):
    """HEAD 05.12: отметка сотруднику к расчёту месяца (переплата, что отработать и т. п.) — видна ему в «Мои выплаты»."""
    bounds(ym)
    text = b.text.strip()
    with db.pool.connection() as conn, conn.transaction():
        if not conn.execute("SELECT 1 FROM fin_payees WHERE id=%s", (b.payee_id,)).fetchone():
            raise HTTPException(404, "нет такого получателя")
        conn.execute("UPDATE fin_pay_notes SET status='cancelled' WHERE period=%s AND payee_id=%s AND status='active'", (ym, b.payee_id))
        if text:
            conn.execute("INSERT INTO fin_pay_notes (period, payee_id, text, created_by) VALUES (%s,%s,%s,%s)", (ym, b.payee_id, text, p["id"]))
        db.audit(conn, p["id"], "fin_pay_note", "fin_payees", b.payee_id, {"period": ym, "text": text})
    return {"ok": True, "note": text or None}


class ManualIn(BaseModel):
    payee_id: int
    amount: float = Field(ge=-10_000_000, le=10_000_000)   # минус — удержание, ноль нельзя
    detail: str = Field(min_length=2, max_length=200)
    bonus: bool = False   # HEAD 04.12: «премия от HEAD» — своя кнопка, сотруднику приходит сообщение


@router.post("/fin/payroll/{ym}/accrual")
def payroll_manual(ym: str, b: ManualIn, bg: BackgroundTasks, p: dict = Depends(require_head)):
    """Премия, удержание, командировочные, разовая оплата подрядчику — вручную, с причиной."""
    bounds(ym)
    if not b.amount:
        raise HTTPException(400, "сумма не может быть нулём")
    with db.pool.connection() as conn, conn.transaction():
        if not conn.execute("SELECT 1 FROM fin_payees WHERE id=%s", (b.payee_id,)).fetchone():
            raise HTTPException(404, "нет такого получателя")
        if b.bonus and b.amount < 0:
            raise HTTPException(400, "премия не может быть с минусом — для удержания есть «Доплата или удержание»")
        detail = f"Премия от HEAD: {b.detail.strip()}" if b.bonus else b.detail
        row = conn.execute("""INSERT INTO fin_accruals (period, payee_id, kind, amount, detail, created_by)
                              VALUES (%s,%s,'manual',%s,%s,%s) RETURNING *""", (ym, b.payee_id, b.amount, detail, p["id"])).fetchone()
        db.audit(conn, p["id"], "fin_bonus_head" if b.bonus else "fin_accrual_manual", "fin_accruals", row["id"], b.model_dump())
        reround(conn, ym, b.payee_id, p["id"])
        if b.bonus:
            from .payday import month_name, rub
            tg = conn.execute("""SELECT pe.tg_id FROM fin_payees f JOIN people pe ON pe.id=f.person_id
                                  WHERE f.id=%s AND pe.status='active' AND pe.tg_id IS NOT NULL""", (b.payee_id,)).fetchone()
            if tg:
                bg.add_task(_tell, tg["tg_id"], f"🎁 Премия от HEAD: {rub(b.amount)} — {b.detail.strip()}. Начислена в расчёт за {month_name(ym)}.")
        return row


@router.post("/fin/accruals/{acc_id}/cancel")
def accrual_cancel(acc_id: int, p: dict = Depends(require_head)):
    with db.pool.connection() as conn, conn.transaction():
        a = conn.execute("UPDATE fin_accruals SET status='cancelled' WHERE id=%s AND kind='manual' AND status='active' RETURNING id, period, payee_id", (acc_id,)).fetchone()
        if not a:
            raise HTTPException(409, "отменить можно только ручное начисление")
        db.audit(conn, p["id"], "fin_accrual_cancel", "fin_accruals", acc_id)
        reround(conn, a["period"], a["payee_id"], p["id"])
    return {"ok": True}


class PayIn(BaseModel):
    client_uid: UUID
    payee_id: int
    amount: float = Field(gt=0, le=100_000_000)
    account: str
    op_date: date
    note: str | None = Field(default=None, max_length=300)
    receipt: str | None = Field(default=None, max_length=8_000_000)   # чек перевода (HEAD 10.11)
    official: bool = False   # HEAD 04.12: «часть официально, часть не официально»


@router.post("/fin/payroll/{ym}/pay")
def payroll_pay(ym: str, b: PayIn, bg: BackgroundTasks, p: dict = Depends(require_head)):
    """Только HEAD отмечает «выплачено»: строка в журнале денег. Когда месяц человека закрыт — его чеки «выплачено»."""
    bounds(ym)
    with db.pool.connection() as conn, conn.transaction():
        dup = conn.execute("SELECT * FROM fin_ledger WHERE client_uid=%s", (b.client_uid,)).fetchone()
        if dup:
            return dup
        f = conn.execute("SELECT * FROM fin_payees WHERE id=%s", (b.payee_id,)).fetchone()
        if not f:
            raise HTTPException(404, "нет такого получателя")
        if not conn.execute("SELECT 1 FROM fin_accounts WHERE code=%s AND active", (b.account,)).fetchone():
            raise HTTPException(400, "нет такого счёта")
        row = add_ledger(conn, p, client_uid=b.client_uid, op_date=b.op_date, account=b.account, direction="out", amount=b.amount,
                         article="payroll", period=ym, payee_id=b.payee_id, note=b.note or f"{f['name']} за {ym}", source="app",
                         receipt_file_id=_receipt(conn, p, f"Выплата {b.op_date} {f['name']} {b.amount:.0f}", b.receipt) if b.receipt else None)
        if b.official:
            row = conn.execute("UPDATE fin_ledger SET official=true WHERE id=%s RETURNING *", (row["id"],)).fetchone()
        # HEAD 04.12: чеки — не в ФОТ месяца (их платят по понедельникам и отмечают там), выплата ФОТ их не закрывает
        ck = checks_by(conn, ym).get(b.payee_id, {"total": 0.0, "paid": 0.0})
        accrued = _f(conn.execute("SELECT coalesce(sum(amount),0) AS s FROM fin_accruals WHERE period=%s AND payee_id=%s AND status='active'",
                                  (ym, b.payee_id)).fetchone()["s"]) - ck["total"]
        paid = _f(conn.execute("""SELECT coalesce(sum(amount),0) AS s FROM fin_ledger WHERE period=%s AND payee_id=%s
                                  AND article_code='payroll' AND status='active'""", (ym, b.payee_id)).fetchone()["s"]) - ck["paid"]
        db.audit(conn, p["id"], "fin_pay", "fin_ledger", row["id"], {"payee": b.payee_id, "amount": b.amount, "period": ym, "official": b.official})
        # HEAD 04.12 «Мне нужно выплачивать ребятам деньги»: сотруднику — «выплачено» в бот (после записи)
        from .payday import paid_note
        note = paid_note(conn, b.payee_id, ym, b.amount, b.account)
        if note:
            bg.add_task(_tell, *note)
        return {**row, "accrued": accrued, "paid": paid, "left": round(accrued - paid, 2)}


def _tell(tg_id: int, text: str) -> None:
    from . import notify
    from .config import settings
    try:
        notify.SEND(tg_id, text, [[{"text": "Мои выплаты", "web_app": {"url": settings.public_origin.rstrip("/") + "/?go=mine"}}]])
    except Exception as ex:  # noqa: BLE001
        print(f"payroll paid note: telegram {ex}")


class OfficialIn(BaseModel):
    official: bool


@router.post("/fin/ledger/{ledger_id}/official")
def ledger_official(ledger_id: int, b: OfficialIn, p: dict = Depends(require_head)):
    """HEAD 04.12: поправить метку уже внесённой выплаты ФОТ — официально или нет. В журнал действий."""
    with db.pool.connection() as conn, conn.transaction():
        row = conn.execute("""UPDATE fin_ledger SET official=%s WHERE id=%s AND status='active' AND article_code='payroll'
                              RETURNING id, official""", (b.official, ledger_id)).fetchone()
        if not row:
            raise HTTPException(404, "нет такой выплаты ФОТ")
        db.audit(conn, p["id"], "fin_pay_official", "fin_ledger", ledger_id, {"official": b.official})
        return row


class LedgerReceiptIn(BaseModel):
    receipt: str = Field(min_length=30, max_length=8_000_000)


@router.post("/fin/ledger/{ledger_id}/receipt")
def ledger_receipt(ledger_id: int, b: LedgerReceiptIn, p: dict = Depends(require_head)):
    """HEAD 29.11: «чтобы чек можно было подкреплять» — чек к уже внесённой выплате (или другой строке журнала).
    Был чек — новый становится главным, старый файл остаётся в базе и на Диске (ничего не удаляем), ссылка — в журнале действий."""
    with db.pool.connection() as conn, conn.transaction():
        row = conn.execute("""SELECT l.*, f.name AS payee FROM fin_ledger l LEFT JOIN fin_payees f ON f.id=l.payee_id
                              WHERE l.id=%s AND l.status='active'""", (ledger_id,)).fetchone()
        if not row:
            raise HTTPException(404, "нет такой операции")
        who = row["payee"] or (row["note"] or "")[:40]
        fid = _receipt(conn, p, f"Выплата {row['op_date']} {who} {_f(row['amount']):.0f}".strip(), b.receipt, row.get("deal_id"))
        conn.execute("UPDATE fin_ledger SET receipt_file_id=%s WHERE id=%s", (fid, ledger_id))
        db.audit(conn, p["id"], "fin_ledger_receipt", "fin_ledger", ledger_id, {"file": fid, "was": row["receipt_file_id"]})
    return with_receipt({"id": ledger_id, "receipt_file_id": fid})


@router.get("/fin/my")
def my_pay(ym: str | None = None, p: dict = Depends(active)):
    """Каждый видит своё: начислено, выплачено, осталось (без чужих сумм)."""
    ym = ym or now_ym()
    bounds(ym)
    with db.pool.connection() as conn:
        f = conn.execute("SELECT * FROM fin_payees WHERE person_id=%s", (p["id"],)).fetchone()
        v = vals(conn)
        roles = p.get("roles") or [p["role_code"]]
        rroles = [rate_role(r, p.get("print_exam_on"), datetime.now(TZ)) for r in roles]   # оператор после экзамена — своя ставка
        rate = my_rate(v, rroles[0], f, ym)
        own = conn.execute("SELECT hour_rate FROM people WHERE id=%s", (p["id"],)).fetchone()
        if own and own["hour_rate"]:   # личная ставка в час (HEAD 15.11) вместо ставок роли за смену
            rate = [x for x in rate if not x["label"].startswith(("Смена ", "Час ("))]
            rate.insert(0, {"label": "Твоя ставка в час", "amount": float(own["hour_rate"])})
        if p.get("reels") and v.get("pay.reels") and not any(x["label"].startswith("Рилс") for x in rate):   # «Оплачиваемые рилс» (HEAD 09.11)
            rate.append({"label": "Рилс после утверждения HEAD" + (f" (до {v['pay.reels.max']:g} в месяц)" if v.get("pay.reels.max") else ""),
                         "amount": v["pay.reels"]})
        for r in roles[1:]:   # вторая роль (HEAD 08.11): её ставки — отдельными строками с названием роли
            t = role_title(conn, r)
            rate += [{**x, "label": f"{t} · {x['label']}"} for x in my_rate(v, rate_role(r, p.get("print_exam_on"), datetime.now(TZ)), None) if "Минимум" not in x["label"] and "Суточные" not in x["label"]]
        if len(roles) > 1:
            t0 = role_title(conn, roles[0])
            rate = [x if " · " in x["label"] else {**x, "label": f"{t0} · {x['label']}"} for x in rate]
        # онлайн (HEAD 09.11: «почему цифры не считаются»): начислено считается сразу по принятым сменам —
        # тот же compute, только для себя и в транзакции, которая откатывается; ФОТ месяца закрывает HEAD.
        from .fin_bx import START
        live = ym >= f"{START:%Y-%m}" and p["role_code"] != "head"
        lines, pending = [], []
        if live:
            with conn.transaction(force_rollback=True):
                compute(conn, ym, p, only_person=p["id"])
                f = conn.execute("SELECT * FROM fin_payees WHERE person_id=%s", (p["id"],)).fetchone()
                if f:
                    lines = conn.execute("""SELECT kind, amount, detail FROM fin_accruals WHERE period=%s AND payee_id=%s AND status='active'
                                            ORDER BY id""", (ym, f["id"])).fetchall()
                    pending = conn.execute("""SELECT kind, amount, detail FROM fin_accruals WHERE period=%s AND payee_id=%s AND status='pending'
                                              ORDER BY id""", (ym, f["id"])).fetchall()
        if not f:
            return {"month": ym, "lines": [], "pending": [], "accrued": 0, "paid": 0, "left": 0, "rate": rate, "live": live}
        if not live:
            lines = conn.execute("""SELECT kind, amount, detail FROM fin_accruals WHERE period=%s AND payee_id=%s AND status='active' ORDER BY id""",
                                 (ym, f["id"])).fetchall()
        pays = [with_receipt(x) for x in conn.execute("""SELECT l.id, l.op_date, l.amount, l.account_code, a.title AS account, l.ack_at, l.receipt_file_id,
                               l.note LIKE 'Аванс:%%' AS advance
                               FROM fin_ledger l JOIN fin_accounts a ON a.code=l.account_code WHERE l.period=%s AND l.payee_id=%s
                               AND l.article_code='payroll' AND l.status='active' ORDER BY l.op_date""", (ym, f["id"])).fetchall()]
        note = conn.execute("SELECT text FROM fin_pay_notes WHERE period=%s AND payee_id=%s AND status='active'", (ym, f["id"])).fetchone()
    accrued, paid = sum(_f(x["amount"]) for x in lines), sum(_f(x["amount"]) for x in pays)
    return {"month": ym, "lines": lines, "pending": pending, "payments": pays, "accrued": accrued, "paid": paid, "left": round(accrued - paid, 2), "rate": rate, "live": live,
            "note": note["text"] if note else None}


@router.post("/fin/my/ack/{ledger_id}")
def my_ack(ledger_id: int, p: dict = Depends(active)):
    """«Получил» (HEAD 10.11): сотрудник подтверждает выплату — нужно для наличных, где нет чека перевода."""
    if p.get("_view_as"):
        raise HTTPException(403, "режим просмотра")
    with db.pool.connection() as conn, conn.transaction():
        row = conn.execute("""UPDATE fin_ledger l SET ack_at=now() FROM fin_payees f
                              WHERE l.id=%s AND f.id=l.payee_id AND f.person_id=%s AND l.ack_at IS NULL AND l.status='active'
                              RETURNING l.id, l.ack_at""", (ledger_id, p["id"])).fetchone()
        if not row:
            raise HTTPException(404, "нет такой выплаты или уже подтверждена")
        db.audit(conn, p["id"], "fin_ack", "fin_ledger", ledger_id)
        return row


def my_rate(v: dict, role: str | None, f: dict | None, ym: str | None = None) -> list[dict]:
    """Своя ставка из «Значений» строками для «Мои» (таблицу всех ставок не показываем)."""
    out = []
    if f and f["scheme"] == "salary" or not f and role in SALARY_ROLE:
        amount = _f(f["amount"]) if f else 0
        amount = amount or v.get((f or {}).get("amount_key") or SALARY_ROLE.get(role, ""))
        if amount:
            out.append({"label": "Оклад в месяц", "amount": amount})
    elif f and f["scheme"] == "mop" or role in ("mop", "mop_vip"):
        if v.get("pay.mop.salary"):
            out.append({"label": "Оклад МОП", "amount": v["pay.mop.salary"]})
    else:
        keys = RATE.get(role)
        if keys and v.get(keys[0]):
            out.append({"label": f"Смена {v.get('shift.hours', 10):g} ч", "amount": v[keys[0]]})
        if keys and keys[1] and v.get(keys[1]):
            out.append({"label": "Час (смена короче)", "amount": v[keys[1]]})
        if v.get(MINIMUM.get(role, "")):
            out.append({"label": "Минимум в месяц", "amount": v[MINIMUM[role]]})
        if keys and v.get("pay.trip_food"):   # командировка (HEAD 08.11): дорога — как смена, плюс суточные
            out.append({"label": "Суточные в командировке, за день", "amount": v["pay.trip_food"]})
    if role in WORKSHOP_RATE and v.get(WORKSHOP_RATE[role]):
        out.append({"label": "Мастерская без проекта, в час", "amount": v[WORKSHOP_RATE[role]]})
    if role == "lead_designer" and not units_paid(v, ym or ym_of(datetime.now(TZ))):
        if v.get(OVERTIME[1]):
            out.append({"label": f"Сверхурочный час (сверх {v.get(OVERTIME[0]) or '?'} ч в день)", "amount": v[OVERTIME[1]]})
    elif role == "lead_designer":
        if v.get("pay.design.unit_over"):
            out.append({"label": "Единица дизайна сверх нормы", "amount": v["pay.design.unit_over"]})
    if role in ("lead_artist", "artist_pro", "print_master") and v.get("pay.reels"):
        out.append({"label": "Рилс после утверждения HEAD" + (f" (до {v['pay.reels.max']:g} в месяц)" if v.get("pay.reels.max") else ""),
                    "amount": v["pay.reels"]})
    if role in ("lead_designer", "designer_asst") and v.get("pay.design.catalog"):
        out.append({"label": "Каталог референсов (двоим — пополам)", "amount": v["pay.design.catalog"]})
    return out


# ---------- сводка месяца ----------

@router.get("/fin/summary")
def summary(ym: str | None = None, p: dict = Depends(require_head)):
    """Прибыль месяца (начисления) и деньги месяца (журнал). Выручка — по концу работ, деньги — по дате оплаты."""
    ym = ym or now_ym()
    start, end = bounds(ym)
    t0, t1 = datetime(start.year, start.month, 1, tzinfo=TZ), datetime(end.year, end.month, 1, tzinfo=TZ)
    warn = []
    with db.pool.connection() as conn:
        from .recurring import auto_book, month_bills   # здесь, а не сверху: recurring сам берёт функции из этого файла
        auto_book(conn)   # автосписания, которые таймер ещё не записал, — до подсчёта факта
        v = vals(conn)
        gross, w = company_revenue(start.year, start.month)
        if w:
            warn.append(w.replace(" — % МОП не начислен", ""))
        # чеки сотрудников по статьям: на объект, склад, мастерская холстов, отдел продаж
        exp = {r["article"]: _f(r["s"]) for r in conn.execute(
            """SELECT c.article, sum(e.amount) AS s FROM expenses e JOIN expense_categories c ON c.code=e.category
               WHERE e.status='approved' AND e.created_at >= %s AND e.created_at < %s GROUP BY c.article""", (t0, t1)).fetchall()}
        led = conn.execute("""SELECT l.article_code, a.kind, a.title, a.plan_key, l.direction, sum(l.amount) AS s FROM fin_ledger l
                              JOIN fin_articles a ON a.code=l.article_code WHERE l.status='active' AND l.period=%s
                              GROUP BY l.article_code, a.kind, a.title, a.plan_key, l.direction""", (ym,)).fetchall()
        payroll_acc = _f(conn.execute("SELECT coalesce(sum(amount),0) AS s FROM fin_accruals WHERE period=%s AND status='active'",
                                      (ym,)).fetchone()["s"])
        reimb = _f(conn.execute("SELECT coalesce(sum(amount),0) AS s FROM fin_accruals WHERE period=%s AND status='active' AND kind='reimburse'",
                                (ym,)).fetchone()["s"])
        # оклады и доплаты до минимума начислены сразу за месяц (HEAD 14.11: на Пульте — «на сегодня», по прошедшим дням)
        monthly = _f(conn.execute("SELECT coalesce(sum(amount),0) AS s FROM fin_accruals WHERE period=%s AND status='active' AND kind IN ('salary','topup')",
                                  (ym,)).fetchone()["s"])
        cash = conn.execute("""SELECT a.kind, l.article_code, a.title, l.direction, sum(l.amount) AS s FROM fin_ledger l
                               JOIN fin_articles a ON a.code=l.article_code WHERE l.status='active' AND l.op_date >= %s AND l.op_date < %s
                                 AND a.kind <> 'transfer' GROUP BY a.kind, l.article_code, a.title, l.direction ORDER BY a.kind""",
                            (start, end)).fetchall()
        company_paid = _f(conn.execute("""SELECT coalesce(sum(e.amount),0) AS s FROM expenses e WHERE e.status='approved'
                                          AND e.paid_by='company' AND e.created_at >= %s AND e.created_at < %s""", (t0, t1)).fetchone()["s"])
        # HEAD 10.11 «какая-то дичь»: расшифровка денег — ЗП прошлых месяцев в «Ушло», приходы без даты в сделке в «Пришло»
        why = conn.execute("""SELECT coalesce(sum(amount) FILTER (WHERE direction='out' AND article_code='payroll' AND period < %s), 0) AS prev_pay,
                                      coalesce(sum(amount) FILTER (WHERE direction='out' AND article_code='payroll' AND period < %s AND source='import'), 0) AS prev_hist,
                                      coalesce(sum(amount) FILTER (WHERE direction='in' AND note LIKE '%%дата не указана%%'), 0) AS undated
                               FROM fin_ledger WHERE status='active' AND op_date >= %s AND op_date < %s""", (ym, ym, start, end)).fetchone()
        opening, closing = balances(conn, start), balances(conn, end)
        plans = conn.execute("SELECT code, title, kind, plan_key FROM fin_articles WHERE plan_key IS NOT NULL AND active ORDER BY sort").fetchall()
        bills = month_bills(conn, ym)
        days = {r["article_code"]: r["day"] for r in conn.execute(
            "SELECT article_code, min(day) AS day FROM fin_recurring WHERE active AND every='month' GROUP BY 1").fetchall()}
        hist = start < HIST_CUT   # до ноября 2026: расходы проектов — оценки старой таблицы «Проекты 2026»
        hist_mat = _f(conn.execute("""SELECT coalesce(sum(materials + transport + other), 0) AS s FROM fin_projects
                                      WHERE year=%s AND month=%s""", (start.year, start.month)).fetchone()["s"]) if hist else 0.0
    vat_pct = v.get("vat") or 0
    free, tax = revenue_vat_free(start.year, start.month) if gross is not None else (0.0, 0.0)
    free = min(free, gross or 0.0)
    net = (gross - free) / (1 + vat_pct / 100) + free - tax if gross is not None else None   # НДС — только с выручки через ИП Яковлев
    budget = {}
    for r in led:
        if r["kind"] in ("fixed", "variable", "tax"):
            budget.setdefault(r["article_code"], {"title": r["title"], "kind": r["kind"], "fact": 0.0, "plan": None})
            budget[r["article_code"]]["fact"] += _f(r["s"]) * (1 if r["direction"] == "out" else -1)
    for a in plans:
        b = budget.setdefault(a["code"], {"title": a["title"], "kind": a["kind"], "fact": 0.0, "plan": None})
        plan = v.get(a["plan_key"])
        if plan and a["plan_key"].endswith("_year"):
            plan = round(plan / 12)
            b["yearly"] = True   # платим раз в год — в «отметить месяц оплаченным» не берём
        elif plan and a["plan_key"].endswith("_day"):      # ₸ в день × дней в месяце
            plan = round(plan * (end - start).days)
        b["plan"] = plan
    if net is not None and v.get("fin.var.ads_pct"):
        budget.setdefault("ads", {"title": "Реклама", "kind": "variable", "fact": 0.0, "plan": None})["plan"] = round(net * v["fin.var.ads_pct"] / 100)
    if hist:   # HEAD 08.11: до ноября факта нет — постоянные и переменные считаем по нынешним ставкам «Значений» (оценка)
        for code, b in budget.items():
            if b["plan"] and not b["fact"] and code != "ads":   # «ads» (% от выручки) — не поверх отдельных статей рекламы
                b["fact"], b["estimate"] = float(b["plan"]), True
    for code, day in days.items():   # HEAD 30.11: число оплаты из графика — дата по умолчанию в «Отметить оплату»
        if code in budget:
            budget[code]["day"] = day
    for code, rows in bills.items():   # платежи графика за этот месяц: дата и «оплачено» прямо в строке бюджета
        if code in budget:
            budget[code]["bills"] = rows
    fixed = sum(b["fact"] for b in budget.values() if b["kind"] == "fixed")
    variable = sum(b["fact"] for b in budget.values() if b["kind"] == "variable")
    taxes_paid = sum(b["fact"] for b in budget.values() if b["kind"] == "tax")
    # чеки «своими» уже сидят в ФОТ как возмещение — в расходах статей их не считаем второй раз
    costs = {"project": exp.get("project", 0.0), "stock": exp.get("stock", 0.0), "canvas": exp.get("canvas", 0.0),
             "sales": exp.get("sales", 0.0), "payroll": payroll_acc - reimb, "fixed": fixed, "variable": variable, "materials": hist_mat}
    if hist:
        warn.append("до ноября 2026 — история: материалы и транспорт — оценки из «Проекты 2026»; постоянные и переменные (аренда, "
                    "подписки, реклама) — по нынешним ставкам «Значений»; оклады вне «ФОТ 2026» не входят")
    profit = None if net is None else round(net - sum(costs.values()), 2)
    ipn_pct = v.get("fin.tax.ipn")
    if not ipn_pct:
        warn.append("нет ключа fin.tax.ipn в «Значениях» — ИПН не оценён")
    inflow = sum(_f(r["s"]) for r in cash if r["direction"] == "in" and r["kind"] != "opening")
    outflow = sum(_f(r["s"]) for r in cash if r["direction"] == "out")
    today = None
    if ym == now_ym():   # месяц идёт: часть окладов и минимумов, ещё не заработанная, — не расход «на сегодня»
        days, day = (end - start).days, today_day()
        share = min(day, days) / days
        later = round(monthly * (1 - share), 2)
        today = {"share": round(share, 4), "days": day, "days_month": days, "payroll": round(costs["payroll"] - later, 2),
                 "payroll_month": costs["payroll"], "profit": None if profit is None else round(profit + later, 2)}
    return {"month": ym, "warn": warn, "today": today,
            "revenue": {"gross": gross, "net": None if net is None else round(net), "vat": None if gross is None else round(gross - net - tax), "vat_free": round(free), "tax": round(tax)},
            "costs": costs, "profit": profit,
            "ipn": round(max(profit, 0) * ipn_pct / 100) if profit is not None and ipn_pct else None,
            "budget": [{"code": k, **b} for k, b in budget.items()],
            "cash": {"opening": opening, "closing": closing, "in": inflow, "out": outflow,
                     "lines": [{**r, "s": _f(r["s"])} for r in cash], "company_paid_receipts": company_paid,
                     "out_prev_payroll": _f(why["prev_pay"]), "out_prev_payroll_hist": _f(why["prev_hist"]), "in_undated": _f(why["undated"])}}


@router.get("/fin/year")
def year_overview(y: int | None = None, p: dict = Depends(require_head)):
    """Обзор года для графиков «Финансы → Обзор» (HEAD 09.11: «с диаграммами, как в артефакте финансов»):
    по месяцам — выручка, расходы по видам, прибыль, деньги; за год — города и структура расходов. Те же числа, что «Сводка»."""
    from . import fin
    now = datetime.now(TZ)
    y = y or now.year
    last = now.month if y == now.year else 12
    months, cities = [], {}
    for mo in range(1, last + 1):
        s = summary(f"{y}-{mo:02d}", p)
        try:
            rows = fin.month_rows(y, mo)
        except Exception:  # noqa: BLE001 — лист не прочитан: без городов и сделок
            rows = []
        for r in rows:
            c = (r["city"] or "Другой").split(" (")[0].strip() or "Другой"
            cities[c] = cities.get(c, 0.0) + _f(r["sum"])
        months.append({"month": f"{y}-{mo:02d}", "gross": s["revenue"]["gross"], "net": s["revenue"]["net"], "costs": s["costs"],
                       "profit": s["profit"], "cash_in": s["cash"]["in"], "cash_out": s["cash"]["out"], "deals": len(rows),
                       "estimate": f"{y}-{mo:02d}" < f"{HIST_CUT:%Y-%m}"})
    return {"year": y, "months": months, "cities": sorted(({"city": k, "sum": round(v)} for k, v in cities.items()), key=lambda x: -x["sum"])}
