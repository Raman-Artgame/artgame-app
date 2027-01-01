"""«Как тебе платят» в «Правилах игры» (HEAD 05.12: «там должны быть полноценные должностные инструкции, условия оплаты»).

Схема оплаты роли и пример расчёта — живыми цифрами из листа «Значения» (pay.*, shift.*, design.unit.*),
с пометкой «по константам от <дата>» (дата последнего снимка листа или поздняя «Изменено» у использованных ключей).
Цифр в коде нет: нет ключа в «Значениях» — строку не показываем и называем ключ в `missing`.
Ничего не начисляет: начисления — finance.compute, здесь только объяснение.

Кто видит: сотрудник — свои роли (основная, вторая, исполняемая); HEAD — любую роль и любого человека
(кнопка «Правила игры и оплата» в карточке человека в «Команде»).
"""
import math
from datetime import date, datetime

from fastapi import APIRouter, Depends, HTTPException

from . import constants as consts
from . import db
from .deps import roles_of
from .work import active

router = APIRouter(prefix="/api")

SHIFT_ROLES = {"support": ("pay.support.shift", "pay.support.hour"), "artist": ("pay.artist.shift", "pay.artist.hour"),
               "lead_artist": ("pay.chief.shift", "pay.chief.hour"), "artist_pro": ("pay.pro.shift", "pay.pro.hour")}
MINIMUM = {"lead_artist": "pay.chief.min_month", "artist_pro": "pay.pro.min_month"}
PROMO = {"lead_artist": "pay.promo.chief", "artist_pro": "pay.promo.pro"}
REELS = {"lead_artist", "artist_pro", "print_master"}
PRINT = {"print_operator": ("pay.print.operator", "pay.print.bonus_operator", "pay.print.operator.workshop_hour"),
         "print_master": ("pay.print.master", "pay.print.bonus_master", "pay.print.master.workshop_hour")}
SALARY = {"designer_asst": "pay.design_assistant.month", "carpenter": "pay.carpenter.month", "marketer": "pay.smm.month"}
ROLES = set(SHIFT_ROLES) | set(PRINT) | set(SALARY) | {"mop", "mop_vip", "lead_designer"}


def money(x) -> str:
    """15000 → «15 000 ₸» (неразрывный пробел)."""
    n = round(float(x))
    return f"{n:,}".replace(",", " ") + " ₸"


def smen(n: int) -> str:
    """1 смена, 3 смены, 5 смен."""
    if n % 10 == 1 and n % 100 != 11:
        return f"{n} смена"
    return f"{n} смены" if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14 else f"{n} смен"


def num(x) -> str:
    return f"{float(x):g}".replace(".", ",")


class Rules:
    """Собирает строки и помнит, какие ключи взяты и каких нет."""

    def __init__(self, v: dict):
        self.v, self.used, self.missing = v, set(), []
        self.scheme, self.lines, self.also = [], [], []
        self.total = None

    def has(self, *keys) -> bool:
        ok = True
        for k in keys:
            if isinstance(self.v.get(k), (int, float)) and not isinstance(self.v.get(k), bool):
                self.used.add(k)
            else:
                ok = False
                if k not in self.missing:
                    self.missing.append(k)
        return ok

    def __getitem__(self, k):
        return self.v[k]


def _shift(r: Rules, role: str):
    shift, hour = SHIFT_ROLES[role]
    h = f" {num(r['shift.hours'])} ч" if r.has("shift.hours") else ""
    if r.has(shift):
        r.scheme.append(f"Смена{h} — {money(r[shift])}." + (f" Смена короче — по часам: {money(r[hour])} за час." if r.has(hour) else ""))
    if r.has("pay.night"):
        frm, to = r.v.get("pay.night.from") or "22:00", r.v.get("pay.night.to") or "6:00"
        r.scheme.append(f"Ночь ({frm}–{to}) — плюс {num(r['pay.night'])}% к ставке за эти часы.")
    mk = MINIMUM.get(role)
    if mk and r.has(mk):
        r.scheme.append(f"Гарантированный минимум — {money(r[mk])} в месяц: если по сменам вышло меньше, "
                        "после конца месяца доплачиваем до минимума.")
    if r.has("pay.trip_food"):
        r.scheme.append(f"Командировка: день дороги — как смена, плюс питание {money(r['pay.trip_food'])} в день.")
    if role in PROMO and r.has(PROMO[role]):
        r.also.append(f"За ученика, который сдал экзамен на ступень, — {money(r[PROMO[role]])}.")
    if role in REELS:
        _reels(r)
    # пример
    if not r.has(shift):
        return
    if mk and r.v.get(mk):
        n = max(1, math.floor(r[mk] / r[shift] / 2))   # месяц, где по сменам вышло меньше минимума
        got = n * r[shift]
        r.lines.append(f"{smen(n)} × {money(r[shift])} = {money(got)}")
        if got < r[mk]:
            r.lines.append(f"Это меньше минимума {money(r[mk])} → доплата {money(r[mk] - got)} после конца месяца")
        r.total = max(got, r[mk])
        n2 = 20
        r.also.insert(0, f"Если {smen(n2)}: {n2} × {money(r[shift])} = {money(n2 * r[shift])} — больше минимума, доплаты нет.")
    else:
        n, short = 20, 6
        got = n * r[shift]
        r.lines.append(f"{smen(n)}{h and ' по' + h} × {money(r[shift])} = {money(got)}")
        if r.v.get(hour):
            r.lines.append(f"1 короткая смена {short} ч × {money(r[hour])} = {money(short * r[hour])}")
            got += short * r[hour]
        r.total = got


def _reels(r: Rules):
    if r.has("pay.reels"):
        mx = f", до {num(r['pay.reels.max'])} в месяц" if r.has("pay.reels.max") else ""
        r.also.append(f"Рилс с объекта после утверждения HEAD — {money(r['pay.reels'])}{mx}.")


def _print(r: Rules, role: str):
    shift, bonus, workshop = PRINT[role]
    if r.has(shift):
        r.scheme.append(f"Смена — {money(r[shift])}.")
    if role == "print_operator" and r.has("pay.print.operator_exam"):
        r.scheme.append(f"После экзамена у Мастера печати — {money(r['pay.print.operator_exam'])} за смену.")
    ok = r.has("print.plan_per_shift", "pay.print.bonus_step_m2", bonus)
    if ok:
        r.scheme.append(f"План — {num(r['print.plan_per_shift'])} м² за смену. За каждые {num(r['pay.print.bonus_step_m2'])} м² "
                        f"сверх плана — бонус {money(r[bonus])}.")
    if r.has(workshop):
        r.scheme.append(f"Мастерская без проекта (ТО принтера, ремонт, тест, обучение) — {money(r[workshop])} в час.")
    if r.has("pay.trip_food"):
        r.scheme.append(f"Командировка: день дороги — как смена, плюс питание {money(r['pay.trip_food'])} в день.")
    if role == "print_master" and r.has("pay.print.master_training"):
        r.also.append(f"За обучение оператора — {money(r['pay.print.master_training'])}.")
    if role in REELS:
        _reels(r)
    if not r.v.get(shift):
        return
    got = r[shift]
    r.lines.append(f"Смена — {money(got)}")
    if ok:
        plan, step = r["print.plan_per_shift"], r["pay.print.bonus_step_m2"]
        done = plan + 2 * step + 2   # напечатал больше плана на два шага с хвостиком
        steps = math.floor((done - plan) / step)
        r.lines.append(f"Напечатал {num(done)} м²: сверх плана {num(done - plan)} м² → {steps} шага × {money(r[bonus])} = {money(steps * r[bonus])}")
        got += steps * r[bonus]
    r.total = got
    r.also.insert(0, f"За месяц из 20 таких смен — {money(20 * got)}.")


def _mop(r: Rules):
    if r.has("pay.mop.salary"):
        r.scheme.append(f"Оклад — {money(r['pay.mop.salary'])} в месяц.")
    steps = []
    for i in (1, 2, 3):
        if r.has(f"pay.mop.step{i}.from", f"pay.mop.step{i}.pct"):
            steps.append((i, r[f"pay.mop.step{i}.from"], r[f"pay.mop.step{i}.pct"]))
    for i, frm, pct in steps:
        r.scheme.append(f"Ступень {i}: своя выручка за месяц без НДС свыше {money(frm)} — {num(pct)}% от всей своей выручки.")
    if r.has("pay.mop.bonus_plan") and steps:
        r.scheme.append(f"На ступени {steps[-1][0]} — ещё бонус за план {money(r['pay.mop.bonus_plan'])}.")
    vat = r.v.get("vat") if r.has("vat") else None
    r.scheme.append("Сделка засчитывается в месяце, когда HEAD её закрыл, и только в нём."
                    + (f" У сделок ИП Яковлев НДС {num(vat)}% вычитаем." if vat else ""))
    if len(steps) < 2 or not r.v.get("pay.mop.salary"):
        return
    _, frm2, pct2 = steps[1]
    net = (frm2 // 1_000_000 + 1) * 1_000_000   # чуть выше второй ступени
    if vat:
        r.lines.append(f"Закрыл сделок на {money(net * (1 + vat / 100))} с НДС → без НДС {money(net)}")
    else:
        r.lines.append(f"Своя выручка без НДС — {money(net)}")
    bonus = net * pct2 / 100
    r.lines.append(f"Ступень 2: {num(pct2)}% × {money(net)} = {money(bonus)}")
    r.lines.append(f"Оклад {money(r['pay.mop.salary'])} + {money(bonus)}")
    r.total = r["pay.mop.salary"] + bonus


def _lead_overtime(r: Rules):
    """HEAD 05.12: оклад + сверхурочные за часы сверх рабочего дня; единицы не начисляются."""
    if r.has("pay.design.lead.month"):
        r.scheme.append(f"Оклад — {money(r['pay.design.lead.month'])} в месяц.")
    ok = r.has("pay.design.lead.day_hours", "pay.design.lead.overtime_hour")
    if ok:
        r.scheme.append(f"Рабочий день — {num(r['pay.design.lead.day_hours'])} ч. Новые дни больше не отмечаем (HEAD 22.12) — в расчёт идут уже отмеченные.")
        r.scheme.append(f"Всё, что сверх {num(r['pay.design.lead.day_hours'])} ч за день, — сверхурочные: {money(r['pay.design.lead.overtime_hour'])} за час. "
                        "Считаются только утверждённые HEAD дни.")
    r.scheme.append("Единицы дизайна учитываются как выработка, отдельно не оплачиваются.")
    _catalog(r)
    if r.has("pay.design.ext_pct", "pay.design.ext_own_pct"):
        r.also.append(f"Внешний заказ по заявке компании — {num(r['pay.design.ext_pct'])}% от оплаты клиента; "
                      f"свой клиент («Свой клиент» в Битриксе) — {num(r['pay.design.ext_own_pct'])}%.")
    if not (ok and r.v.get("pay.design.lead.month")):
        return
    day, rate = r["pay.design.lead.day_hours"], r["pay.design.lead.overtime_hour"]
    long_days, extra = 8, 2
    r.lines.append(f"{long_days} дней задержался на {num(extra)} ч сверх {num(day)} ч → {num(long_days * extra)} ч")
    r.lines.append(f"{num(long_days * extra)} ч × {money(rate)} = {money(long_days * extra * rate)}")
    r.lines.append(f"Оклад {money(r['pay.design.lead.month'])} + {money(long_days * extra * rate)}")
    r.total = r["pay.design.lead.month"] + long_days * extra * rate


def _lead_designer(r: Rules):
    from .finance import TZ, units_paid, ym_of
    if not units_paid(r.v, ym_of(datetime.now(TZ))):
        return _lead_overtime(r)
    has_norm = r.has("pay.design.lead.month", "pay.design.norm_units")
    if has_norm:
        r.scheme.append(f"Оклад — {money(r['pay.design.lead.month'])} в месяц. В него входит норма {num(r['pay.design.norm_units'])} единиц дизайна.")
    if r.has("pay.design.unit_over"):
        r.scheme.append(f"Каждая единица сверх нормы — {money(r['pay.design.unit_over'])}.")
    sizes = [(z.upper(), f"design.unit.{z}") for z in ("xs", "s", "m", "l", "xl")]
    got = [(z, r[k]) for z, k in sizes if r.has(k)]
    if got:
        r.scheme.append("Единицы за проект: " + ", ".join(f"{z} — {num(u)}" for z, u in got)
                        + ".")
    _catalog(r)
    if r.has("pay.design.ext_pct", "pay.design.ext_own_pct"):
        r.also.append(f"Внешний заказ по заявке компании — {num(r['pay.design.ext_pct'])}% от оплаты клиента; "
                      f"свой клиент («Свой клиент» в Битриксе) — {num(r['pay.design.ext_own_pct'])}%.")
    if not (has_norm and r.v.get("pay.design.unit_over") and all(r.v.get(f"design.unit.{z}") for z in ("s", "m", "l"))):
        return
    u = {z: r[f"design.unit.{z}"] for z in ("s", "m", "l")}
    total_u = 2 * u["l"] + 3 * u["m"] + 5 * u["s"]
    over = max(0, total_u - r["pay.design.norm_units"])
    r.lines.append(f"За месяц: 2 L ({num(2 * u['l'])} ед.) + 3 M ({num(3 * u['m'])} ед.) + 5 S ({num(5 * u['s'])} ед.) = {num(total_u)} ед.")
    r.lines.append(f"Сверх нормы {num(over)} ед. × {money(r['pay.design.unit_over'])} = {money(over * r['pay.design.unit_over'])}")
    r.lines.append(f"Оклад {money(r['pay.design.lead.month'])} + {money(over * r['pay.design.unit_over'])}")
    r.total = r["pay.design.lead.month"] + over * r["pay.design.unit_over"]


def _catalog(r: Rules):
    if r.has("pay.design.catalog"):
        r.also.append(f"Готовый каталог референсов (60+ работ, утверждён HEAD) — {money(r['pay.design.catalog'])}; вдвоём — пополам.")


def _salary(r: Rules, role: str):
    k = SALARY[role]
    if r.has(k):
        r.scheme.append(f"Оклад — {money(r[k])} в месяц.")
        r.lines.append(f"Оклад — {money(r[k])}")
        r.total = r[k]
    if role == "designer_asst":
        _catalog(r)
        if r.v.get(k) and r.v.get("pay.design.catalog"):
            half = r["pay.design.catalog"] / 2
            r.lines.append(f"Каталог вдвоём: {money(r['pay.design.catalog'])} ÷ 2 = {money(half)}")
            r.total += half


def build(role: str, v: dict, changed: dict | None = None, snap_day: date | None = None) -> dict:
    """Схема оплаты роли + пример. changed: ключ → «Изменено» (дд.мм.гггг) из «Значений»."""
    r = Rules(v)
    if role in SHIFT_ROLES:
        _shift(r, role)
    elif role in PRINT:
        _print(r, role)
    elif role in ("mop", "mop_vip"):
        _mop(r)
    elif role == "lead_designer":
        _lead_designer(r)
    elif role in SALARY:
        _salary(r, role)
    else:
        return {"role": role, "scheme": [], "example": None, "also": [], "asof": None, "missing": []}
    if r.has("pay.final_day"):
        r.also.append(f"Расчёт за месяц — до {num(r['pay.final_day'])} числа следующего месяца.")
    days = []
    for k in r.used:
        try:
            days.append(datetime.strptime(str((changed or {}).get(k) or "").strip(), "%d.%m.%Y").date())
        except ValueError:
            pass
    # снимок «Значений» хранится только когда что-то поменялось — его дата и есть «константы от»; у части строк «Изменено» пустая
    asof = max(days + ([snap_day] if snap_day else [])) if days or snap_day else None
    return {"role": role, "scheme": r.scheme, "also": r.also, "missing": r.missing,
            "example": {"lines": r.lines, "total": money(r.total)} if r.lines and r.total is not None else None,
            "asof": asof.strftime("%d.%m.%Y") if asof else None}


@router.get("/payrules")
def payrules(role: str, person_id: int | None = None, p: dict = Depends(active)):
    """Схема оплаты для «Правил игры». Сотрудник — только своих ролей; HEAD — любой роли и любого человека."""
    head = p["role_code"] == "head"
    mine = set(roles_of(p)) | {p["role_code"]}
    if role not in ROLES:
        raise HTTPException(404, "для этой роли схемы оплаты нет")
    if not head and role not in mine:
        raise HTTPException(403, "только своя роль")
    with db.pool.connection() as conn:
        snap = conn.execute("SELECT values, fetched_at FROM constants_versions ORDER BY id DESC LIMIT 1").fetchone()
        v = consts.latest(conn)
        out = build(role, v, {k: x.get("changed") for k, x in (snap["values"] if snap else {}).items()},
                    snap["fetched_at"].date() if snap else None)
        who = person_id if head and person_id else (None if head else p["id"])
        if who:
            own = conn.execute("SELECT hour_rate FROM people WHERE id=%s", (who,)).fetchone()
            if own and own["hour_rate"]:   # личная ставка в час (HEAD 15.11) — главнее ставки роли
                out["personal"] = f"Личная ставка: {money(own['hour_rate'])} в час — вместо ставки роли за смену."
    return out
