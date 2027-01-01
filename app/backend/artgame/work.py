"""Раздел «Смены и расходы». Отправка идемпотентна по client_uid (офлайн-очередь на телефоне)."""
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo
from typing import Literal
from uuid import UUID, uuid5

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, ValidationError

import math

from . import constants as consts
from . import db, drive, sync_objects
from .config import settings
from .deps import current_person

TZ = ZoneInfo("Asia/Almaty")
router = APIRouter(prefix="/api")

# Кто проверяет какую зону (ARCHITECTURE.md «Роли и зоны»). HEAD — всё, ГИП — свой объект.
CHECKS = {"lead_artist": {"mural"}, "artist_pro": {"mural"}, "print_master": {"print"}, "lead_designer": {"design"}}
# Лестница (константы, HEAD 06.11): Саппорт → Художник → Главный → Про. По зоне проверяют только тех, кто ниже по уровню:
# Главный не проверяет Главного и Про; Про проверяет Главного. ГИП своего объекта и HEAD — всех.
RANK_SQL = "(SELECT r.level FROM people pp JOIN roles r ON r.code=pp.role_code WHERE pp.id=x.person_id)"

# Проверка в две ступени (HEAD 11.11): куратор (ГИП объекта или старший по зоне) ставит оценку, утверждает только HEAD.
# Смены и траты самих кураторов — сразу к HEAD. Нет куратора или он не успел за 24 ч — тоже к HEAD («без оценки»).
CURATORS = ("lead_artist", "artist_pro", "print_master", "lead_designer")
CURATE_HOURS = 24
DIRECT_SQL = ("((SELECT coalesce(pp.acting_role, pp.role_code) FROM people pp WHERE pp.id=x.person_id) = ANY('{%s}'::text[]))"
              % ",".join(CURATORS + ("head",)))
_ZONE_PAIRS = ",".join(f"('{z}','{r}')" for r, zs in CHECKS.items() for z in sorted(zs))
HAS_CUR_SQL = f"""EXISTS (SELECT 1 FROM people c JOIN roles cr ON cr.code = coalesce(c.acting_role, c.role_code)
                     WHERE c.status='active' AND c.id <> x.person_id
                       AND (c.id IN (o.gip_person_id, o.gip2_person_id) OR ((x.zone_code, cr.code) IN ({_ZONE_PAIRS}) AND cr.level > COALESCE({RANK_SQL}, 0))))"""
# к HEAD: оценено, или автор — куратор, или оценить некому, или куратор не успел
READY_SQL = (f"(x.cur_at IS NOT NULL OR {DIRECT_SQL} OR NOT {HAS_CUR_SQL} "
             f"OR coalesce(x.submitted_at, x.created_at) < now() - interval '{CURATE_HOURS} hours')")


def stage_of(x: dict) -> str:
    """Где запись у HEAD: rated — куратор оценил; direct — смена куратора / оценить некому; late — куратор не успел; wait — ждёт оценки."""
    if x.get("cur_at"):
        return "rated"
    if x.get("direct") or not x.get("has_cur"):
        return "direct"
    sent = x.get("submitted_at") or x.get("created_at")
    return "late" if sent and sent < datetime.now(TZ) - timedelta(hours=CURATE_HOURS) else "wait"


def active(p: dict = Depends(current_person)) -> dict:
    if p["status"] != "active":
        raise HTTPException(403, "pending")
    return p


CLOSED = "Сделка закрыта HEAD: смены и расходы на этот объект больше не вносятся"


ONBOARD = "Сначала знакомство: правила роли, ТБ и соглашение — в приложении на главном экране"


def check_zone(conn, p: dict, zone: str, object_id: int, past: bool = False):
    if p.get("onboard"):   # HEAD 26.11: новый сотрудник — сначала со всем ознакомился, потом смены и расходы
        raise HTTPException(403, ONBOARD)
    if zone not in p["zones"]:
        raise HTTPException(400, "zone not assigned")
    o = conn.execute("SELECT status, closed_at FROM objects WHERE id=%s", (object_id,)).fetchone()
    if o and o["closed_at"]:   # HEAD 12.11: сделка закрыта через паспорт — цифры паспорта не должны поплыть
        raise HTTPException(400, CLOSED)
    if not o or o["status"] not in (("active", "done") if past else ("active",)):
        raise HTTPException(400, "object closed or missing")


CREW_ONLY = {"support"}   # HEAD 01.12: «это только саппортов касается» — художники, Про и Главные выходят на любой объект


def only_support(p: dict) -> bool:
    """Саппорт без второй роли (HEAD 30.11; 01.12 — только саппорт, не художники): выходит только туда,
    куда его поставил куратор ГИП или где он сам куратор ГИП. Печать и мастерская — без ограничения."""
    return set(p.get("roles") or [p["role_code"]]) <= CREW_ONLY and not p.get("acting_role") and not p.get("_view_as")   # тест-сотрудник HEAD — без ограничения


def crew_gate(conn, p: dict, object_id: int) -> None:
    """Команда объекта (HEAD 30.11): саппорт начинает смену только на объекте, куда его поставили; остальные, выйдя на объект,
    сами попадают в его команду. Мастерская (объект 0) — без команды."""
    if not object_id:
        return
    if conn.execute("SELECT 1 FROM object_crew WHERE object_id=%s AND person_id=%s", (object_id, p["id"])).fetchone():
        return
    if conn.execute("SELECT 1 FROM objects WHERE id=%s AND %s IN (gip_person_id, gip2_person_id)", (object_id, p["id"])).fetchone():
        return   # куратор ГИП объекта выходит на свой объект всегда
    if only_support(p):
        g = conn.execute("""SELECT string_agg(pe.full_name, ', ') AS who FROM objects o JOIN people pe ON pe.id IN (o.gip_person_id, o.gip2_person_id)
                            WHERE o.id=%s""", (object_id,)).fetchone()
        who = f" Куратор ГИП: {g['who']}." if g and g["who"] else ""
        raise HTTPException(403, f"Тебя ещё не поставили на этот объект. Попроси куратора ГИП добавить тебя в команду.{who}")
    conn.execute("INSERT INTO object_crew (object_id, person_id, added_by) VALUES (%s,%s,%s) ON CONFLICT DO NOTHING", (object_id, p["id"], p["id"]))
    db.audit(conn, p["id"], "crew_auto", "objects", object_id, {"person": p["id"]})


def backfill_window() -> dict:
    """Задним числом (HEAD 09.11: «чтобы ребята всё заполнили с 1 ноября»): с какого дня и до какого числа открыто."""
    today = datetime.now(TZ).date()
    a, b = date.fromisoformat(settings.backfill_from), date.fromisoformat(settings.backfill_until)
    return {"from": a.isoformat(), "until": b.isoformat(), "open": a <= today <= b}


def _ru(d: str) -> str:
    x = date.fromisoformat(d)
    return f"{x.day} {['января','февраля','марта','апреля','мая','июня','июля','августа','сентября','октября','ноября','декабря'][x.month - 1]}"


def check_past_day(day: date, today_ok: bool = False) -> datetime:
    """День «задним числом». today_ok — смена, которая сегодня уже закончилась (HEAD 10.11: обучение в мастерской 15:30–18:00)."""
    w = backfill_window()
    if not w["open"]:
        raise HTTPException(400, f"Внести задним числом можно было до {_ru(w['until'])}")
    today = datetime.now(TZ).date()
    if day < date.fromisoformat(w["from"]) or day > today or (day == today and not today_ok):
        raise HTTPException(400, f"Выберите день с {_ru(w['from'])} по {'сегодня' if today_ok else 'вчера'}"
                                 + ("" if today_ok else ". Сегодняшнюю трату внесите обычным способом — без «задним числом»"))
    return datetime(day.year, day.month, day.day, 9, 0, tzinfo=TZ)


# Саппорт тратит только на такси и докупку на объект (HEAD 08.11).
ROLE_CATS = {"support": ("transport", "purchase"),
             # дизайнеры — только такси / доставка и «Другое» (HEAD 09.11)
             "lead_designer": ("transport", "other"), "designer_asst": ("transport", "other")}
# Категории только для некоторых ролей: проживание в командировке — Главный, Про, Мастер печати (HEAD 08.11)
CAT_ROLES = {"lodging": {"lead_artist", "artist_pro", "print_master", "head"}}


def cats_for(conn, role: str | None) -> list[dict]:
    rows = conn.execute("SELECT code, title FROM expense_categories WHERE active AND article='project' ORDER BY sort").fetchall()
    allow = ROLE_CATS.get(role or "")
    # trip_* вносятся в карточке проекта (блок «Командировка»), не в обычных расходах
    return [r for r in rows if not r["code"].startswith("trip_") and (not allow or r["code"] in allow)
            and (r["code"] not in CAT_ROLES or role in CAT_ROLES[r["code"]])]


@router.get("/work/dict")
def work_dict(p: dict = Depends(active)):
    with db.pool.connection() as conn:
        return {
            # объекты, куда человека поставили (object_crew, HEAD 09.11), — первыми, с пометкой mine
            "objects": conn.execute("""SELECT o.id, o.title, o.city, (c.person_id IS NOT NULL OR %(me)s IN (COALESCE(o.gip_person_id, 0), COALESCE(o.gip2_person_id, 0))) AS mine FROM objects o
                                       LEFT JOIN object_crew c ON c.object_id=o.id AND c.person_id=%(me)s
                                       WHERE o.status='active' AND (o.id=0 OR o.bitrix_stage=%(st)s)
                                         AND (o.id=0 OR c.person_id IS NOT NULL OR %(me)s IN (COALESCE(o.gip_person_id, 0), COALESCE(o.gip2_person_id, 0)) OR NOT %(only)s)
                                       ORDER BY (c.person_id IS NOT NULL OR %(me)s IN (COALESCE(o.gip_person_id, 0), COALESCE(o.gip2_person_id, 0))) DESC, o.id DESC""",
                                       {"me": p["id"], "st": sync_objects.WORK, "only": only_support(p)}).fetchall()
                       if not set(p.get("roles") or [p["role_code"]]) & set(WORKSHOP_ROLES) else
                       [{**o, "title": WORKSHOP_TITLE.get(workshop_zone(p) or "", SHOP)} if o["id"] == 0 else o for o in conn.execute("""SELECT o.id, o.title, o.city, (c.person_id IS NOT NULL OR %(me)s IN (COALESCE(o.gip_person_id, 0), COALESCE(o.gip2_person_id, 0))) AS mine
                                       FROM objects o LEFT JOIN object_crew c ON c.object_id=o.id AND c.person_id=%(me)s
                                       WHERE o.status='active' AND (o.id=0 OR o.bitrix_stage=%(st)s)
                                         AND (o.id=0 OR c.person_id IS NOT NULL OR %(me)s IN (COALESCE(o.gip_person_id, 0), COALESCE(o.gip2_person_id, 0)) OR NOT %(only)s)
                                       ORDER BY (c.person_id IS NOT NULL OR %(me)s IN (COALESCE(o.gip_person_id, 0), COALESCE(o.gip2_person_id, 0))) DESC, o.id DESC""",
                                       {"me": p["id"], "st": sync_objects.WORK, "only": only_support(p)}).fetchall()],
            "categories": cats_for(conn, p["role_code"]),
            "taxi": __import__("artgame.receiptcheck", fromlist=["taxi_left"]).taxi_left(conn, p["id"]),   # лимит такси на сегодня (HEAD 05.12)
            "zones": p["zones"],
            "printer": consts.latest(conn).get("print.tech.printer"),
            "role": p["role_code"],
            "no_shift": no_shift(p),   # дизайнеры (HEAD 22.12)
            "crew_only": only_support(p),   # саппорт видит только объекты, куда поставили (HEAD 30.11)
            "workshop": WORKSHOP_TASKS_BY[workshop_zone(p)] if workshop_zone(p) else None,
            "workshop_zone": workshop_zone(p), "workshop_title": WORKSHOP_TITLE.get(workshop_zone(p) or ""),
            "roles": p.get("roles") or [p["role_code"]],   # две роли: в какой роли смена — по зоне объекта, можно сменить
            # подсказки смены (HEAD 08.11): ТБ из «Значений», этапы работ
            "safety": {k: x for k, x in consts.latest(conn).items() if k.startswith("safety.")},
            # «Мой путь» (HEAD 11.11): норма росписи и отчёт ГИП — цифры в пути роста только из «Значений»
            "grow": {k: x for k, x in consts.latest(conn).items() if k.startswith(("norm.mural.", "curator.")) or k in ("print.plan_per_shift", "mop.reply_min")},
            # ночь и переработка (HEAD 09.11): подпись в «Прошлой смене»; считает finance.shift_pay
            **(lambda v: {"shift_hours": v.get("shift.hours") or 10, "night_pct": v.get("pay.night") or 0,
                          "night": f"{v.get('pay.night.from') or '22:00'}–{v.get('pay.night.to') or '6:00'}"})(consts.latest(conn)),
            "stages": [{"key": k, "title": t} for k, t in __import__("artgame.promo", fromlist=["STAGES"]).STAGES],
            # задним числом с 1.11 (HEAD 09.11): объекты — и уже сданные
            "backfill": {**backfill_window(), "objects": conn.execute(
                """SELECT id, title, city FROM objects WHERE status IN ('active','done') AND id<>0 AND closed_at IS NULL
                     AND (bitrix_stage=%s OR left_work_at >= %s::date) ORDER BY id DESC""",
                (sync_objects.WORK, backfill_window()["from"])).fetchall()},   # HEAD 10.11: и ушедшие с «Выполнения» после начала срока   # HEAD 09.11: только «Выполнение проекта» — завершённые HEAD сам возвращает туда
        }


def object_cond(conn, object_id: int) -> dict:
    """Условия объекта из сделки (заполняет МОП, команда не выбирает — HEAD 08.11): сложность — поле сделки «Сложность»
    (иначе из расчёта), высота / улица / сложная поверхность — из расчёта в карточке сделки, площадь и адрес — из сделки."""
    o = conn.execute("SELECT id, title, city, level, area_m2, address, geo, level_guess FROM objects WHERE id=%s", (object_id,)).fetchone()
    if not o:
        raise HTTPException(404, "no object")
    c = conn.execute("SELECT data FROM deal_calc WHERE deal_id=%s", (object_id,)).fetchone()
    i = ((c or {}).get("data") or {}).get("in") or {}
    lvl = ""
    if o["level"]:
        try:
            from . import bx
            lvl = bx.level_key(o["level"])
        except Exception:  # noqa: BLE001 — Битрикс недоступен: возьмём из расчёта
            lvl = o["level"] if o["level"] in COMPLEXITY else ""
    src = "deal" if lvl else None
    if not lvl and i.get("service") == "mural" and i.get("level") in COMPLEXITY:
        lvl, src = i["level"], "calc"
    if not lvl and o["level_guess"] in COMPLEXITY and i.get("service") in (None, "mural"):
        lvl, src = o["level_guess"], "price"   # МОП не указал — оценка по сумме сделки и площади (HEAD 08.11)
    from .promo import map_url
    return {"id": o["id"], "title": o["title"], "city": o["city"], "address": o["address"], "complexity_src": src,
            "map": map_url(o["city"], o["address"], o["geo"]),
            "area": float(o["area_m2"]) if o["area_m2"] is not None else (float(i["area"]) if i.get("area") else None),
            "service": i.get("service"), "complexity": lvl or None,
            "at_height": "height" in (i.get("extras") or []), "outdoor": bool(i.get("outdoor")), "hard_surface": bool(i.get("surface"))}


def apply_cond(conn, s) -> None:
    """Роспись: сложность и условия берём из сделки, если МОП их заполнил (выбор на телефоне не нужен)."""
    if s.zone_code != "mural" or not s.object_id:
        return
    c = object_cond(conn, s.object_id)
    if c["complexity"]:
        s.complexity, s.at_height, s.outdoor, s.hard_surface = c["complexity"], c["at_height"], c["outdoor"], c["hard_surface"]


class ShiftIn(BaseModel):
    client_uid: UUID
    object_id: int
    zone_code: str
    started_at: datetime
    ended_at: datetime | None = None
    area_m2: float | None = Field(default=None, ge=0)
    complexity: str | None = None
    note: str | None = None
    geo_lat: float | None = None
    geo_lon: float | None = None
    printer: str | None = Field(default=None, max_length=100)
    at_height: bool = False
    outdoor: bool = False
    hard_surface: bool = False


COMPLEXITY = ("easy", "medium", "hard", "author")
ROLE_NORM = {"support": "norm.role.support", "artist_pro": "norm.role.pro"}
PRINT_BONUS = {"print_operator": "pay.print.bonus_operator", "print_master": "pay.print.bonus_master"}


def _n(v: dict, key: str, default=None):
    x = v.get(key, default)
    return x if isinstance(x, (int, float)) else default


def shift_norm(v: dict, s: ShiftIn, role: str | None) -> dict:
    """Норма/план, КПД и бонус смены по «Значениям». Чего нет в «Значениях» — не считаем."""
    full = _n(v, "shift.hours", 10)
    hours = (s.ended_at - s.started_at).total_seconds() / 3600 if s.ended_at else full
    out = {"plan_m2": None, "kpd": None, "bonus": None}
    if s.zone_code == "mural" and s.complexity in COMPLEXITY:
        base = _n(v, f"norm.mural.{s.complexity}")
        if base:
            k = 1.0
            for flag, key in ((s.at_height, "norm.k.height"), (s.outdoor, "norm.k.outdoor"), (s.hard_surface, "norm.k.surface")):
                if flag:
                    k *= _n(v, key, 1)
            k *= _n(v, ROLE_NORM.get(role, ""), 1)
            out["plan_m2"] = round(base * k * min(hours, full * 1.5) / full, 2)
    elif s.zone_code == "print":
        out["plan_m2"] = _n(v, "print.plan_per_shift")
        step, rate = _n(v, "pay.print.bonus_step_m2"), _n(v, PRINT_BONUS.get(role, ""))
        if out["plan_m2"] and step and rate and s.area_m2:
            out["bonus"] = max(0, math.floor((s.area_m2 - out["plan_m2"]) / step)) * rate
    if out["plan_m2"] and s.area_m2 is not None:
        out["kpd"] = round(s.area_m2 / out["plan_m2"], 3)
    return out


@router.post("/shifts")
def add_shift(s: ShiftIn, p: dict = Depends(active)):
    if s.ended_at and s.ended_at <= s.started_at:
        raise HTTPException(400, "end before start")
    with db.pool.connection() as conn, conn.transaction():
        dup = conn.execute("SELECT * FROM shifts WHERE client_uid=%s", (s.client_uid,)).fetchone()
        if dup:
            return dup
        check_shift(p)
        check_zone(conn, p, s.zone_code, s.object_id)
        crew_gate(conn, p, s.object_id)
        if s.complexity and s.complexity not in COMPLEXITY:
            raise HTTPException(400, "bad complexity")
        apply_cond(conn, s)
        n = shift_norm(consts.latest(conn), s, p["role_code"])
        row = conn.execute(
            """INSERT INTO shifts (client_uid, person_id, object_id, zone_code, started_at, ended_at, area_m2,
                                   complexity, note, geo_lat, geo_lon, printer, at_height, outdoor, hard_surface,
                                   plan_m2, kpd, bonus)
               VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
               ON CONFLICT (client_uid) DO NOTHING RETURNING *""",
            (s.client_uid, p["id"], s.object_id, s.zone_code, s.started_at, s.ended_at, s.area_m2,
             s.complexity, s.note, s.geo_lat, s.geo_lon, s.printer, s.at_height, s.outdoor, s.hard_surface,
             n["plan_m2"], n["kpd"], n["bonus"])).fetchone()
        if not row:  # параллельный повтор успел раньше
            return conn.execute("SELECT * FROM shifts WHERE client_uid=%s", (s.client_uid,)).fetchone()
        db.audit(conn, p["id"], "shift_add", "shifts", row["id"])
        return row


# ---------- смена по шагам (HEAD 08.11): начать с фото «до» → закончить с фото «после», м² и «что сделал» ----------

class StartIn(BaseModel):
    client_uid: UUID
    object_id: int
    zone_code: str
    started_at: datetime
    photo_before: str | None = Field(default=None, max_length=8_000_000)   # обязательно на объекте; в мастерской — нет
    geo_lat: float | None = None
    geo_lon: float | None = None
    role: str | None = None             # две роли (HEAD 08.11): в какой роли смена; по умолчанию — по зоне объекта
    workshop: str | None = Field(default=None, max_length=60)   # «Мастерская» без проекта (HEAD 09.11): ТО принтера и т. п.
    pressed_at: datetime | None = None   # когда нажал «Начать» (время телефона); started_at — своё время, если «Начал раньше?» (HEAD 11.11)
    plan: str | None = Field(default=None, max_length=1000)   # HEAD 03.12: план работ на смену — обязателен на экране объекта


PRINT_ROLES = ("print_master", "print_operator")
SHIFT_ROLES = {"support", "artist", "artist_pro", "lead_artist", *PRINT_ROLES}   # роли, у которых смены
MURAL_ROLES = ("support", "artist", "artist_pro", "lead_artist")
# «Мастерская» без проекта (HEAD 09.11) у печати; «Без объекта» у всех художников (HEAD 11.11)
WORKSHOP_ROLES = PRINT_ROLES + MURAL_ROLES
DESIGN_DAY_ROLES = ("lead_designer", "designer_asst")   # HEAD 05.12: дизайнеры отмечают рабочий день; сверхурочные — только у Главного (finance)
WORKSHOP_ZONES = ("print", "mural", "design")
WORKSHOP_TASKS = ["ТО принтера", "Ремонт и запчасти", "Тест печати", "Подготовка к объекту", "Обучение", "Другое"]
WORKSHOP_TASKS_BY = {"print": WORKSHOP_TASKS,
                     "mural": ["Подготовка к объекту", "Картины и холсты", "Эскиз и пробы", "Сбор и инвентарь", "Обучение", "Другое"],
                     "design": ["Рабочий день", "Выезд на замеры", "Встреча с заказчиком"]}
WORKSHOP_TITLE = {"print": "Мастерская", "mural": "Без объекта", "design": "Рабочий день"}
ZONE_ROLES = {"print": PRINT_ROLES, "mural": MURAL_ROLES, "design": DESIGN_DAY_ROLES}


def workshop_zone(p: dict) -> str | None:
    """Зона смены без объекта: печать — если есть роль печати, иначе роспись. None — такой смены у человека нет."""
    roles = set(p.get("roles") or [p["role_code"]])
    for z, rs in ZONE_ROLES.items():
        if roles & set(rs) and z in (p.get("zones") or []):
            return z
    return None


NO_SHIFT = "Смену у дизайнеров убрали — отмечать день больше не нужно"


def no_shift(p: dict) -> bool:
    """HEAD 22.12: «у дизайнера смену убираем». Начатый раньше день закончить можно, новый — нет; прошлые дни остаются.
    Считаем по роли, в которой человек сейчас: вторая роль художника — смены художника как были."""
    return p["role_code"] in DESIGN_DAY_ROLES


def check_shift(p: dict) -> None:
    if no_shift(p):
        raise HTTPException(400, NO_SHIFT)


def check_workshop(p: dict, zone: str) -> None:
    roles = set(p.get("roles") or [p["role_code"]])
    if zone not in WORKSHOP_ZONES or not roles & set(ZONE_ROLES[zone]):
        raise HTTPException(400, "Смена без объекта — у печати, художников и Главного дизайнера")


def shift_role(p: dict, zone: str, want: str | None = None) -> str:
    """Роль смены: выбранная (из своих), иначе по зоне — печать → роль печати, роспись → роль художника, иначе текущая."""
    roles = p.get("roles") or [p["role_code"]]
    if want and want in roles:
        return want
    pick = [r for r in roles if (r in PRINT_ROLES) == (zone == "print")]
    cur = p["role_code"] if p["role_code"] in roles else roles[0]   # и.о.: ставка — по основной роли, не по исполняемой
    return cur if cur in pick or not pick else pick[0]


def shift_role_on(conn, p: dict, zone: str, at: datetime, want: str | None = None) -> str:
    """shift_role на день смены: должность могла смениться с даты (HEAD 22.12, role_changes)."""
    from .rolechange import role_on
    return role_on(conn, p["id"], at.astimezone(TZ).date(), shift_role(p, zone, want))


class FinishIn(BaseModel):
    client_uid: UUID                    # тот же, что при «Начать»: офлайн-очередь шлёт по порядку, ID смены телефону не нужен
    ended_at: datetime
    area_m2: float | None = Field(default=None, ge=0)
    work_done: str = Field(min_length=3, max_length=2000)
    photo_after: str | None = Field(default=None, max_length=8_000_000)   # обязательно на объекте; в мастерской — нет
    printer: str | None = Field(default=None, max_length=100)
    note: str | None = Field(default=None, max_length=1000)
    stage: str | None = None            # этап, который закрыла смена (promo.STAGES); старые клиенты
    stages: list[str] | None = None     # несколько этапов за смену (Грузков 03.12) — в shifts.stage через запятую
    parts: dict[str, dict] | None = None   # этапы смены (HEAD 01.12): {"fill": {"pct": 60, "m2": 12}} — tabel.STAGES
    fill_pct: int | None = Field(default=None, ge=0, le=100)     # старый формат ползунков (офлайн-очередь телефонов до 131)
    detail_pct: int | None = Field(default=None, ge=0, le=100)
    ready_pct: int | None = Field(default=None, ge=0, le=100)    # готовность рисунка на объекте после смены
    works: list[str] | None = Field(default=None, max_length=12)  # доп. работы отметками (tabel.WORKS)
    pressed_at: datetime | None = None  # когда нажал «Закончить»; ended_at — своё время, если «Закончил раньше?» (HEAD 11.11)
    report: list[dict] | None = Field(default=None, max_length=30)      # дизайн (HEAD 05.12): отчёт дня строками — designday.Row
    report_files: list[dict] | None = Field(default=None, max_length=5)  # скрины работы — chatfiles.FileIn
    video_wait: int | None = Field(default=None, ge=0, le=4)   # HEAD 05.12: сколько видео «после» телефон поставил в очередь следом


def _photo(conn, p, object_id: int, uid: UUID, tag: str, data: str, note: str, pre: dict | None = None) -> int:
    from .files import get_object, store_photo
    return store_photo(conn, p, get_object(conn, object_id), uuid5(uid, tag), data, note, pre=pre)["id"]


def _pre(p, object_id: int | None, uid: UUID, tag: str, data: str | None, note: str,
         zone: str | None = None, past: bool = False) -> dict | None:
    """Фото смены — на Диск до транзакции (HEAD 16.11, зависания): база не ждёт Google. См. files.preupload.
    Доступ к объекту (зона, закрыт ли HEAD) проверяется до загрузки — чужое фото на Диск не уходит."""
    from .files import preupload
    if not object_id or not data or len(data) < 30:
        return None
    if zone:
        with db.pool.connection() as conn:
            check_zone(conn, p, zone, object_id, past=past)
    return preupload(p, object_id, uuid5(uid, tag), data, note)


def is_trip(conn, person_id: int, object_id: int) -> bool:
    """Командировка (HEAD 08.11): МОП отметил на объекте — так и есть; иначе город сотрудника ≠ город объекта."""
    o = conn.execute("SELECT city, trip FROM objects WHERE id=%s", (object_id,)).fetchone()
    if not o or object_id == 0:
        return False
    if o["trip"] is not None:
        return bool(o["trip"])
    pc = (conn.execute("SELECT city FROM people WHERE id=%s", (person_id,)).fetchone() or {}).get("city")
    norm = lambda x: (x or "").split("(")[0].strip().casefold()  # noqa: E731
    return bool(pc and o["city"] and norm(pc) != norm(o["city"]))


def _shift_out(conn, row: dict) -> dict:
    out = dict(row)
    o = conn.execute("SELECT title, city FROM objects WHERE id=%s", (row["object_id"],)).fetchone()
    out["object_title"] = o["title"] if o else ""
    return shop_title(photos(out))


@router.get("/shifts/open")
def open_shift(p: dict = Depends(active)):
    with db.pool.connection() as conn:
        row = conn.execute("SELECT * FROM shifts WHERE person_id=%s AND status='open' ORDER BY started_at DESC LIMIT 1", (p["id"],)).fetchone()
        return {"shift": _shift_out(conn, row) if row else None}


@router.post("/shifts/start")
def start_shift(b: StartIn, p: dict = Depends(active)):
    pre = None if b.workshop else _pre(p, b.object_id, b.client_uid, "before", b.photo_before, "до смены", b.zone_code)
    with db.pool.connection() as conn, conn.transaction():
        dup = conn.execute("SELECT * FROM shifts WHERE client_uid=%s", (b.client_uid,)).fetchone()
        if dup:
            return _shift_out(conn, dup)
        check_shift(p)
        shop = bool(b.workshop)
        if shop:   # мастерская: без объекта, только печать (HEAD 09.11)
            b.object_id = 0
            check_workshop(p, b.zone_code)
        check_zone(conn, p, b.zone_code, b.object_id)
        crew_gate(conn, p, b.object_id)
        if not b.object_id and not shop:
            raise HTTPException(400, "Смена — только на объекте")
        if not shop and not (b.photo_before and len(b.photo_before) >= 30):
            raise HTTPException(422, "Нужно фото стены до начала")
        if conn.execute("SELECT 1 FROM shifts WHERE person_id=%s AND status='open'", (p["id"],)).fetchone():
            raise HTTPException(409, "Смена уже идёт — сначала закончи её")
        note = time_edit("Начало", b.started_at, b.pressed_at)
        if b.pressed_at and b.started_at < b.pressed_at - timedelta(hours=BACK_HOURS):
            raise HTTPException(400, f"«Начал раньше» — не больше чем на {BACK_HOURS} ч. Раньше — через «Прошлую смену»")
        busy = overlap(conn, p["id"], b.started_at, b.pressed_at or b.started_at + timedelta(minutes=1)) if note else None
        if busy:
            raise HTTPException(409, busy)
        ph = None if shop else _photo(conn, p, b.object_id, b.client_uid, "before", b.photo_before, "до смены", pre)
        row = conn.execute(
            """INSERT INTO shifts (client_uid, person_id, object_id, zone_code, started_at, geo_lat, geo_lon, status, photo_before, trip, role_code, kind, task,
                                   time_edited, time_note)
               VALUES (%s,%s,%s,%s,%s,%s,%s,'open',%s,%s,%s,%s,%s,%s,%s) ON CONFLICT (client_uid) DO NOTHING RETURNING *""",
            (b.client_uid, p["id"], b.object_id, b.zone_code, b.started_at, b.geo_lat, b.geo_lon, ph, False if shop else is_trip(conn, p["id"], b.object_id),
             shift_role_on(conn, p, b.zone_code, b.started_at, b.role), "workshop" if shop else "work", b.workshop.strip() if shop else None, bool(note), note)).fetchone()
        if not row:
            row = conn.execute("SELECT * FROM shifts WHERE client_uid=%s", (b.client_uid,)).fetchone()
        else:
            db.audit(conn, p["id"], "shift_start", "shifts", row["id"])
            if not shop and row["object_id"]:   # HEAD 03.12: видео «после» каждый день — с этой смены нет видео = ⚠; план работ
                row = conn.execute("UPDATE shifts SET video_req=true, plan=%s WHERE id=%s RETURNING *",
                                   ((b.plan or "").strip() or None, row["id"])).fetchone()
        return _shift_out(conn, row)


class TripIn(BaseModel):
    trip: bool | None = None   # None — считать по городу


@router.post("/objects/{object_id}/trip")
def set_trip(object_id: int, b: TripIn, p: dict = Depends(active)):
    """МОП поправляет командировку на объекте (HEAD 08.11). Пишется только в приложении, в Битрикс — нет."""
    if p["role_code"] not in ("mop", "mop_vip", "head") or p.get("_view_as"):
        raise HTTPException(403, "командировку отмечает МОП или HEAD")
    with db.pool.connection() as conn, conn.transaction():
        row = conn.execute("UPDATE objects SET trip=%s WHERE id=%s AND id<>0 RETURNING id, trip", (b.trip, object_id)).fetchone()
        if not row:
            raise HTTPException(404, "объекта ещё нет в приложении")
        from .trips import retrip   # HEAD 10.11: смены объекта — заново (питание в командировке)
        n = retrip(conn, object_id)
        db.audit(conn, p["id"], "object_trip", "objects", object_id, {"trip": b.trip, "shifts": n})
        return row


@router.get("/objects/{object_id}/trip")
def get_trip(object_id: int, p: dict = Depends(active)):
    with db.pool.connection() as conn:
        o = conn.execute("SELECT id, city, trip FROM objects WHERE id=%s", (object_id,)).fetchone()
        if not o:
            raise HTTPException(404)
        return o


class PastIn(BaseModel):
    client_uid: UUID
    object_id: int
    zone_code: str
    day: date
    hours: float = Field(gt=0, le=48)   # HEAD 09.11: ночные и длинные проекты — до двух суток одной записью
    start_time: str | None = Field(default=None, pattern=r"^\d{1,2}:\d{2}$")   # когда начали (по умолчанию 9:00) — для ночных часов
    area_m2: float | None = Field(default=None, ge=0)
    work_done: str = Field(min_length=3, max_length=2000)
    photo_after: str | None = Field(default=None, max_length=8_000_000)   # фото по возможности
    role: str | None = None
    workshop: str | None = Field(default=None, max_length=60)   # мастерская без проекта (печать, HEAD 09.11)


EDIT_MIN = 30          # сдвиг времени от нажатия больше — пометка «время поправлено» (HEAD 11.11)
BACK_HOURS = 12        # «Начал раньше?» — не больше чем на 12 ч назад


def time_edit(what: str, at: datetime, pressed: datetime | None) -> str | None:
    """Своё время вместо нажатия: в будущее нельзя; сдвиг больше 30 мин — текст пометки, иначе None."""
    now = datetime.now(TZ)
    if at > now + timedelta(minutes=10):
        raise HTTPException(400, f"Время {what} — не позже, чем сейчас")
    if not pressed or abs((pressed - at).total_seconds()) <= EDIT_MIN * 60:
        return None
    return f"{what}: нажал {pressed.astimezone(TZ):%d.%m %H:%M}, указал {at.astimezone(TZ):%d.%m %H:%M}"


def overlap(conn, person_id: int, start: datetime, end: datetime, skip: int | None = None) -> str | None:
    """HEAD 11.11: в один день можно несколько смен (утром Игротека, вечером Вок Вок) — нельзя только пересекаться по времени.
    Возвращает текст ошибки, если новая смена накладывается на уже внесённую (кроме отклонённых, отменённых и дороги)."""
    r = conn.execute(f"""SELECT s.started_at, s.ended_at, {SHOP_SQL.format(s="s", pe="pe")} AS title FROM shifts s
                         JOIN objects o ON o.id=s.object_id JOIN people pe ON pe.id=s.person_id
                         WHERE s.person_id=%s AND s.status NOT IN ('rejected','cancelled') AND s.kind <> 'road' AND s.id <> %s
                           AND s.started_at < %s AND coalesce(s.ended_at, greatest(now(), s.started_at + interval '1 hour')) > %s
                         ORDER BY s.started_at LIMIT 1""", (person_id, skip or 0, end, start)).fetchone()
    if not r:
        return None
    a = r["started_at"].astimezone(TZ)
    b = f"{r['ended_at'].astimezone(TZ):%H:%M}" if r["ended_at"] else "сейчас"
    return (f"Это время уже занято сменой «{r['title']}» {a:%d.%m} {a:%H:%M}–{b}. Несколько смен в день можно, если они не пересекаются. "
            "Если в той смене ошибка — «Кабинет» → «Мои смены» → «Ошибка? Обращение».")


@router.post("/shifts/past")
def past_shift(b: PastIn, p: dict = Depends(active)):
    """«Прошлая смена» (HEAD 09.11): внести смену задним числом с 1.11 — сразу на проверку, с пометкой backfill."""
    pre = None if b.workshop else _pre(p, b.object_id, b.client_uid, "after", b.photo_after, "после (задним числом)", b.zone_code, past=True)
    with db.pool.connection() as conn, conn.transaction():
        dup = conn.execute("SELECT * FROM shifts WHERE client_uid=%s", (b.client_uid,)).fetchone()
        if dup:
            return _shift_out(conn, dup)
        check_shift(p)
        shop = bool(b.workshop)
        if shop:
            b.object_id, b.area_m2 = 0, None
            check_workshop(p, b.zone_code)
        check_zone(conn, p, b.zone_code, b.object_id, past=True)
        crew_gate(conn, p, b.object_id)
        if not b.object_id and not shop:
            raise HTTPException(400, "Смена — только на объекте")
        start = check_past_day(b.day, today_ok=True)
        if b.start_time:
            h, m = (int(x) for x in b.start_time.split(":"))
            if h > 23 or m > 59:
                raise HTTPException(422, "Время начала — от 0:00 до 23:59")
            start = start.replace(hour=h, minute=m)
        if start + timedelta(hours=b.hours) > datetime.now(TZ) + timedelta(minutes=10):
            raise HTTPException(400, "Эта смена ещё не закончилась. Начните её на вкладке «Смена», а когда закончите — нажмите «Закончить»")
        # день дороги не мешает рабочей смене в тот же день (HEAD 09.11: Ажар не могла внести 8.11 из-за дороги)
        busy = overlap(conn, p["id"], start, start + timedelta(hours=b.hours))
        if busy:
            raise HTTPException(409, busy)
        ph = _photo(conn, p, b.object_id, b.client_uid, "after", b.photo_after, "после (задним числом)", pre) if b.photo_after and not shop else None
        row = conn.execute(
            """INSERT INTO shifts (client_uid, person_id, object_id, zone_code, started_at, ended_at, status, area_m2, work_done, photo_after,
                                   trip, role_code, backfill, kind, task)
               VALUES (%s,%s,%s,%s,%s,%s,'submitted',%s,%s,%s,%s,%s,true,%s,%s) RETURNING *""",
            (b.client_uid, p["id"], b.object_id, b.zone_code, start, start + timedelta(hours=b.hours), b.area_m2, b.work_done, ph,
             False if shop else is_trip(conn, p["id"], b.object_id), shift_role_on(conn, p, b.zone_code, start, b.role),
             "workshop" if shop else "work", b.workshop.strip() if shop else None)).fetchone()
        db.audit(conn, p["id"], "shift_past", "shifts", row["id"], {"day": b.day.isoformat()})
        return _shift_out(conn, row)


class PhotoIn(BaseModel):
    client_uid: UUID                    # у каждого фото свой — повтор не создаёт дубль
    photo: str = Field(min_length=30, max_length=8_000_000)
    tag: Literal["before", "after"] | None = None   # HEAD 04.12: доп. фото и в начале смены («до»), и в конце


EXTRA_MAX = 10   # HEAD 04.12: «фотографий можно делать и загружать до 10 шт» — доп. фото «до» и столько же «после»


@router.post("/shifts/{sid}/photos")
def add_shift_photo(sid: int, b: PhotoIn, p: dict = Depends(active)):
    """Ещё фото к своей смене (HEAD 09.11: «неограниченное количество фотографий»), пока она не проверена.
    HEAD 16.11 («можем только одну фотку прикрепить»): и к обычной смене, не только к отчёту задним числом."""
    return _add_photo(p, b, "id", sid)


@router.post("/shifts/by-uid/{shift_uid}/photos")
def add_shift_photo_uid(shift_uid: UUID, b: PhotoIn, p: dict = Depends(active)):
    """То же по client_uid смены: «Закончить» и доп. фото идут через офлайн-очередь по порядку, ID смены телефону не нужен."""
    return _add_photo(p, b, "client_uid", shift_uid)


def _add_photo(p: dict, b: PhotoIn, col: str, key) -> dict:
    with db.pool.connection() as conn:
        s0 = conn.execute(f"SELECT object_id FROM shifts WHERE {col}=%s AND person_id=%s AND status <> 'cancelled'", (key, p["id"])).fetchone()
    pre = _pre(p, s0["object_id"], b.client_uid, "extra", b.photo, "фото смены") if s0 else None
    with db.pool.connection() as conn, conn.transaction():
        s = conn.execute(f"SELECT * FROM shifts WHERE {col}=%s AND person_id=%s", (key, p["id"])).fetchone()
        if not s:
            raise HTTPException(404, "Смена не найдена")
        if s["status"] == "cancelled" or not s["object_id"]:   # HEAD 05.12: без сети фото догружается позже — и к проверенной смене
            raise HTTPException(400, "Фото добавляются к смене на объекте")
        if conn.execute("""SELECT 1 FROM shift_photos sp JOIN files f ON f.id=sp.file_id WHERE sp.shift_id=%s AND f.client_uid=%s""",
                        (s["id"], uuid5(b.client_uid, "extra"))).fetchone():
            return {"ok": True, "repeat": True}
        tag = b.tag or "after"
        if conn.execute("""SELECT count(*) AS n FROM shift_photos WHERE shift_id=%s AND wall IS NULL AND coalesce(tag, 'after')=%s""",
                        (s["id"], tag)).fetchone()["n"] >= EXTRA_MAX:
            raise HTTPException(400, f"Не больше {EXTRA_MAX} доп. фото «{'до' if tag == 'before' else 'после'}»")
        fid = _photo(conn, p, s["object_id"], b.client_uid, "extra", b.photo, "фото смены", pre)
        conn.execute("INSERT INTO shift_photos (shift_id, file_id, tag) VALUES (%s,%s,%s) ON CONFLICT DO NOTHING", (s["id"], fid, b.tag))
        from . import photocheck   # фото догрузили — проверка фото заново
        photocheck.redo(conn, s["id"])
        n = conn.execute("SELECT count(*) AS n FROM shift_photos WHERE shift_id=%s", (s["id"],)).fetchone()["n"]
        return {"ok": True, "count": n}


class RoadIn(BaseModel):
    client_uid: UUID
    object_id: int
    zone_code: str
    day: datetime                      # день дороги (время — когда выехал)
    direction: str = "there"           # there | back
    note: str | None = Field(default=None, max_length=500)
    ticket: str | None = Field(default=None, max_length=8_000_000)   # фото билета / чека (по желанию)


@router.post("/shifts/road")
def road_day(b: RoadIn, p: dict = Depends(active)):
    """День дороги в командировку (HEAD 08.11): идёт на проверку как смена и оплачивается по ставке смены роли."""
    if b.direction not in ("there", "back"):
        raise HTTPException(400, "bad direction")
    pre = _pre(p, b.object_id, b.client_uid, "ticket", b.ticket, "билет / дорога", b.zone_code)
    with db.pool.connection() as conn, conn.transaction():
        dup = conn.execute("SELECT * FROM shifts WHERE client_uid=%s", (b.client_uid,)).fetchone()
        if dup:
            return _shift_out(conn, dup)
        check_zone(conn, p, b.zone_code, b.object_id)
        crew_gate(conn, p, b.object_id)
        if not is_trip(conn, p["id"], b.object_id):
            raise HTTPException(400, "Объект не командировочный: дорога не считается. Город — в «Команде», отметка — у МОП в сделке")
        day0 = b.day.astimezone(TZ).replace(hour=0, minute=0, second=0, microsecond=0)
        if conn.execute("SELECT 1 FROM shifts WHERE person_id=%s AND kind='road' AND status IN ('submitted','approved') "
                        "AND started_at >= %s AND started_at < %s + interval '1 day'", (p["id"], day0, day0)).fetchone():
            raise HTTPException(409, "Дорога в этот день уже отмечена")
        ph = _photo(conn, p, b.object_id, b.client_uid, "ticket", b.ticket, "билет / дорога", pre) if b.ticket else None
        hours = consts.latest(conn).get("shift.hours") or 10
        start = b.day.astimezone(TZ)
        row = conn.execute(
            """INSERT INTO shifts (client_uid, person_id, object_id, zone_code, started_at, ended_at, status, kind, trip, work_done, note, photo_after, role_code)
               VALUES (%s,%s,%s,%s,%s,%s,'submitted','road',true,%s,%s,%s,%s) RETURNING *""",
            (b.client_uid, p["id"], b.object_id, b.zone_code, start, start + timedelta(hours=float(hours)),
             "Дорога " + ("на объект" if b.direction == "there" else "обратно"), b.note, ph, shift_role_on(conn, p, b.zone_code, start))).fetchone()
        db.audit(conn, p["id"], "shift_road", "shifts", row["id"], {"direction": b.direction})
        return _shift_out(conn, row)


@router.post("/shifts/finish")
def finish_shift(b: FinishIn, p: dict = Depends(active)):
    with db.pool.connection() as conn:
        s0 = conn.execute("SELECT object_id, kind FROM shifts WHERE client_uid=%s AND person_id=%s AND status='open'", (b.client_uid, p["id"])).fetchone()
    pre = _pre(p, s0["object_id"], b.client_uid, "after", b.photo_after, "после смены") if s0 and s0["kind"] != "workshop" else None
    with db.pool.connection() as conn, conn.transaction():
        row = conn.execute("SELECT * FROM shifts WHERE client_uid=%s AND person_id=%s FOR UPDATE", (b.client_uid, p["id"])).fetchone()
        if not row:
            raise HTTPException(404, "Смена не найдена")
        if row["status"] != "open":   # повтор из офлайн-очереди
            return _shift_out(conn, row)
        if b.ended_at <= row["started_at"]:
            raise HTTPException(400, "Конец смены — позже начала" if b.pressed_at else "end before start")
        if b.ended_at - row["started_at"] > timedelta(hours=48):
            raise HTTPException(400, "Одной сменой — до 48 часов. Поставь время конца или внеси по дням через «Прошлую смену»")
        fnote = time_edit("Конец", b.ended_at, b.pressed_at)
        busy = overlap(conn, p["id"], row["started_at"], b.ended_at, skip=row["id"]) if fnote else None
        if busy:
            raise HTTPException(409, busy)
        tnote = "; ".join(x for x in (row.get("time_note"), fnote) if x) or None
        from .promo import STAGE_KEYS, join_stages
        picked = [x for x in (b.stages or []) + ([b.stage] if b.stage else []) if x]
        if any(x not in STAGE_KEYS for x in picked):
            raise HTTPException(400, "bad stage")
        stage = join_stages(picked)
        from psycopg.types.json import Jsonb
        from .tabel import clean_parts, clean_works, parts_m2
        shop = row["kind"] == "workshop"
        parts = None if shop else clean_parts(row["zone_code"], b.parts, b.fill_pct, b.detail_pct)
        works = None if shop else clean_works(row["zone_code"], b.works)
        area = b.area_m2
        if area is None and row["zone_code"] == "mural":
            area = parts_m2(parts)   # роспись: «Сделано, м²» = сумма ≈ м² по этапам
        if not shop and not (b.photo_after and len(b.photo_after) >= 30):
            raise HTTPException(422, "Нужно фото в конце смены")
        ph = None if shop else _photo(conn, p, row["object_id"], b.client_uid, "after", b.photo_after, "после смены", pre)
        from . import chatfiles, designday
        try:
            rep = designday.check(conn, p, row, b.ended_at, [designday.Row(**x) for x in b.report or []],
                                  [chatfiles.FileIn(**x) for x in b.report_files or []])
        except ValidationError as ex:
            raise HTTPException(422, "Отчёт дня: проверь строки — " + ex.errors()[0].get("msg", ""))
        if rep:
            conn.execute("UPDATE shifts SET report=%s, report_att=%s WHERE id=%s", (Jsonb(rep[0]), rep[1], row["id"]))
        s = ShiftIn(client_uid=b.client_uid, object_id=row["object_id"], zone_code=row["zone_code"], started_at=row["started_at"],
                    ended_at=b.ended_at, area_m2=area, printer=b.printer if row["zone_code"] == "print" else None)
        apply_cond(conn, s)
        n = {"plan_m2": None, "kpd": None, "bonus": None} if shop else shift_norm(consts.latest(conn), s, p["role_code"])   # мастерская — без плана
        row = conn.execute(
            """UPDATE shifts SET status='submitted', submitted_at=now(), ended_at=%s, area_m2=%s, work_done=%s, note=%s, photo_after=%s, printer=%s,
                   complexity=%s, at_height=%s, outdoor=%s, hard_surface=%s, plan_m2=%s, kpd=%s, bonus=%s, stage=%s,
                   time_edited=%s, time_note=%s, parts=%s, fill_pct=%s, detail_pct=%s, ready_pct=%s, works=%s
               WHERE id=%s RETURNING *""",
            (b.ended_at, area, b.work_done.strip(), b.note, ph, s.printer, s.complexity, s.at_height, s.outdoor, s.hard_surface,
             n["plan_m2"], n["kpd"], n["bonus"], stage, bool(tnote), tnote,
             Jsonb(parts) if parts else None, (parts or {}).get("fill", {}).get("pct"), (parts or {}).get("detail", {}).get("pct"),
             None if shop else b.ready_pct, works, row["id"])).fetchone()
        if b.video_wait:   # видео «после» идут следом из очереди телефона — до прихода «грузится», а не «нет видео»
            row = conn.execute("UPDATE shifts SET video_wait=%s WHERE id=%s RETURNING *", (b.video_wait, row["id"])).fetchone()
        db.audit(conn, p["id"], "shift_finish", "shifts", row["id"])
        jobs = []
        if "handover" in picked and not shop:   # HEAD 01.12: закрыли «Сдачу» — куратору «объект сдан?» с кнопкой
            from . import prodnudge
            jobs = prodnudge.handover(conn, row["object_id"], p)
        out = _shift_out(conn, row)
    for tg, text, rows in jobs:
        try:
            from . import notify
            notify.SEND(tg, text, rows)
        except Exception as ex:  # noqa: BLE001 — бот недоступен: смена всё равно принята
            print(f"handover: telegram {ex}")
    return out


@router.get("/work/object/{object_id}")
def object_promo(object_id: int, zone: str = "mural", p: dict = Depends(active)):
    """Живая карточка объекта: условия из сделки, норма на смену, эскизы с Диска, ход работ, фото до/после, кто на объекте."""
    with db.pool.connection() as conn:
        c = object_cond(conn, object_id)
        probe = ShiftIn(client_uid=UUID(int=0), object_id=object_id, zone_code=zone, started_at=datetime.now(), complexity=c["complexity"],
                        at_height=c["at_height"], outdoor=c["outdoor"], hard_surface=c["hard_surface"])
        c["plan_m2"] = shift_norm(consts.latest(conn), probe, p["role_code"])["plan_m2"]
        from . import promo
        obj = conn.execute("SELECT * FROM objects WHERE id=%s", (object_id,)).fetchone()
        promo.maybe_sync(conn, obj)
        c["sketches"] = promo.sketches(conn, object_id)
        c.update(promo.progress(conn, object_id, c["area"], p))
        c["trip"] = is_trip(conn, p["id"], object_id)   # командировка для этого человека: в смене кнопка «Дорога», суточные
        c["trip_set"] = obj["trip"]
        c["now"] = [r["full_name"] for r in conn.execute(
            """SELECT DISTINCT pe.full_name FROM shifts s JOIN people pe ON pe.id=s.person_id
               WHERE s.object_id=%s AND s.status='open' ORDER BY 1""", (object_id,)).fetchall()]
        return c


class ExpenseIn(BaseModel):
    client_uid: UUID
    object_id: int
    zone_code: str
    category: str
    amount: float = Field(ge=0)
    paid_by: str = "own"
    receipt: str | None = Field(default=None, max_length=8_000_000)  # data:image/jpeg;base64,… (сжато на телефоне)
    note: str | None = None
    day: date | None = None            # задним числом с 1.11 (HEAD 09.11)


def _same_expense(conn, p: dict, e) -> dict | None:
    """Тот же расход повторно (нажала «Отправить» 3 раза, Звягина 10.11) — второй не создаём."""
    return None if e.day else conn.execute("""SELECT * FROM expenses WHERE person_id=%s AND object_id=%s AND category=%s AND amount=%s
                                   AND paid_by=%s AND coalesce(note,'')=coalesce(%s,'') AND backfill=%s AND status<>'cancelled'
                                   AND created_at > now() - interval '10 minutes'
                                   ORDER BY id LIMIT 1""",
                                           (p["id"], e.object_id, e.category, e.amount, e.paid_by, e.note, bool(e.day))).fetchone()


NO_RECEIPT = "Без чека расход не принимается: приложи фото или скриншот чека"
NO_NOTE = "Напиши в комментарии, на что потрачено"


def need_receipt_note(receipt: str | None, note: str | None) -> str:
    """HEAD 24.11: «без чека расходы не принимать… комментарии обязательны, на что потрачены». Возвращает комментарий."""
    note = (note or "").strip()
    if len(note) < 3:
        raise HTTPException(400, NO_NOTE)
    if not receipt:
        raise HTTPException(400, NO_RECEIPT)
    return note


@router.post("/expenses")
def add_expense(e: ExpenseIn, p: dict = Depends(active)):
    if e.paid_by not in ("own", "company"):
        raise HTTPException(400, "bad paid_by")
    with db.pool.connection() as conn:   # повтор уже принятой записи (очередь телефона) — не отказ
        known = conn.execute("SELECT 1 FROM expenses WHERE client_uid=%s", (e.client_uid,)).fetchone()
    if not known:
        e.note = need_receipt_note(e.receipt, e.note)
    name = f"Чек {datetime.now():%Y-%m-%d %H-%M} {p['full_name']} {e.amount:.0f}"
    drive_id = None
    if e.receipt:   # чек — на Диск до транзакции (HEAD 16.11, зависания): база не ждёт Google
        if not e.receipt.startswith(("data:image/jpeg;base64,", "data:image/png;base64,")):
            raise HTTPException(400, "bad receipt")
        with db.pool.connection() as conn:
            known = conn.execute("SELECT 1 FROM expenses WHERE client_uid=%s", (e.client_uid,)).fetchone() or _same_expense(conn, p, e)
            if not known:   # те же проверки, что ниже, — до загрузки: отказ не оставляет чек на Диске
                check_zone(conn, p, e.zone_code, e.object_id, past=bool(e.day))
                if e.day:
                    check_past_day(e.day)
                if e.category not in {c["code"] for c in cats_for(conn, p["role_code"])}:
                    raise HTTPException(400, "bad category")
        if not known:
            try:
                drive_id = drive.save_receipt(None, e.zone_code, name, e.receipt, deal_id=e.object_id or None)
            except Exception as ex:  # Диск недоступен — телефон повторит позже
                raise drive.fail(ex)
    with db.pool.connection() as conn, conn.transaction():
        dup = conn.execute("SELECT * FROM expenses WHERE client_uid=%s", (e.client_uid,)).fetchone()
        if dup:
            return dup
        # тот же расход повторно (нажала «Отправить» 3 раза, Звягина 10.11) — второй не создаём
        same = _same_expense(conn, p, e)
        if same:
            return with_receipt(same)
        check_zone(conn, p, e.zone_code, e.object_id, past=bool(e.day))
        at = check_past_day(e.day).replace(hour=12) if e.day else None
        if e.category not in {c["code"] for c in cats_for(conn, p["role_code"])}:
            raise HTTPException(400, "bad category")
        row = conn.execute(
            """INSERT INTO expenses (client_uid, person_id, object_id, zone_code, category, amount, paid_by, receipt_url, note, created_at, backfill)
               VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,coalesce(%s, now()),%s)
               ON CONFLICT (client_uid) DO NOTHING RETURNING *""",
            (e.client_uid, p["id"], e.object_id, e.zone_code, e.category, e.amount, e.paid_by, None, e.note, at, bool(e.day))).fetchone()
        if not row:
            return with_receipt(conn.execute("SELECT * FROM expenses WHERE client_uid=%s", (e.client_uid,)).fetchone())
        if drive_id:
            data, mime = drive.decode_data_url(e.receipt)
            f = conn.execute("""INSERT INTO files (client_uid, object_id, kind, name, mime, size, drive_id, uploaded_by)
                                VALUES (gen_random_uuid(), %s, 'receipt', %s, %s, %s, %s, %s) RETURNING id""",
                             (e.object_id, name, mime, len(data), drive_id, p["id"])).fetchone()
            row = conn.execute("UPDATE expenses SET receipt_file_id=%s WHERE id=%s RETURNING *", (f["id"], row["id"])).fetchone()
        row = self_approve(conn, p, row)
        db.audit(conn, p["id"], "expense_add", "expenses", row["id"])
        return with_receipt(row)


class ReceiptIn(BaseModel):
    receipt: str = Field(max_length=12_000_000)   # фото/скрин (jpeg, png) или PDF — квитанция Kaspi, история доставки
    note: str | None = None


RECEIPT_TYPES = ("data:image/jpeg;base64,", "data:image/png;base64,", "data:application/pdf;base64,")


@router.post("/expenses/{expense_id}/receipt")
def expense_receipt(expense_id: int, body: ReceiptIn, p: dict = Depends(active)):
    """«Прикрепить чек и отправить снова» (30.11, траты отклонены без чека): своя отклонённая трата или трата без чека
    на проверке — чек на Диск, трата снова «на проверке». Прежняя причина отказа остаётся в журнале."""
    if not body.receipt.startswith(RECEIPT_TYPES):
        raise HTTPException(400, "Чек — фото, скриншот или PDF")
    with db.pool.connection() as conn:
        e = conn.execute("SELECT * FROM expenses WHERE id=%s", (expense_id,)).fetchone()
    if not e or e["person_id"] != p["id"]:
        raise HTTPException(404, "Нет такой траты")
    if not (e["status"] == "rejected" or e["status"] == "submitted" and not e["receipt_file_id"]):
        raise HTTPException(409, "Чек добавляют к отклонённой трате или к трате без чека")
    note = (body.note or "").strip()
    name = f"Чек {datetime.now():%Y-%m-%d %H-%M} {p['full_name']} {float(e['amount']):.0f} к трате {expense_id}"
    try:
        drive_id = drive.save_receipt(None, e["zone_code"], name, body.receipt, deal_id=e["object_id"] or None)
    except Exception as ex:  # Диск недоступен — повторить позже
        raise drive.fail(ex)
    data, mime = drive.decode_data_url(body.receipt)
    with db.pool.connection() as conn, conn.transaction():
        f = conn.execute("""INSERT INTO files (client_uid, object_id, kind, name, mime, size, drive_id, uploaded_by)
                            VALUES (gen_random_uuid(), %s, 'receipt', %s, %s, %s, %s, %s) RETURNING id""",
                         (e["object_id"], name, mime, len(data), drive_id, p["id"])).fetchone()
        row = conn.execute("""UPDATE expenses SET receipt_file_id=%s, status='submitted', reason=NULL, checked_by=NULL, checked_at=NULL, cur_by=NULL, cur_at=NULL, submitted_at=now(),
                                note=CASE WHEN %s <> '' THEN coalesce(note || ' · ', '') || %s ELSE note END
                              WHERE id=%s AND person_id=%s RETURNING *""", (f["id"], note, note, expense_id, p["id"])).fetchone()
        from . import receiptcheck   # новый чек — проверка заново
        receiptcheck.redo(conn, expense_id)
        db.audit(conn, p["id"], "expense_receipt", "expenses", expense_id,
                 {"was": e["status"], "reason": e["reason"], "note": note or None})
        return with_receipt(row)


def self_approve(conn, p: dict, row: dict) -> dict:
    """Трата самого HEAD (HEAD 08.11: «расход на планшет никуда не подгрузился») не ждёт проверки у него же:
    сразу «принято», свои деньги — «к выплате», и она сразу в «Финансах»."""
    if p["role_code"] != "head" or p.get("_view_as") or row["status"] != "submitted":
        return row
    return conn.execute("""UPDATE expenses SET status='approved', checked_by=%s, checked_at=now(),
                             payout_status=CASE WHEN paid_by='own' THEN 'to_pay' ELSE payout_status END,
                             reason=coalesce(reason, 'трата HEAD — без проверки') WHERE id=%s RETURNING *""", (p["id"], row["id"])).fetchone()


def photos(s: dict) -> dict:
    """Фото стены до / после смены — подписанные миниатюры."""
    from .files import sign
    for k in ("photo_before", "photo_after"):
        s[k + "_url"] = sign(s[k], "thumb") if s.get(k) else None
        s[k + "_full"] = sign(s[k], "content") if s.get(k) else None
    return s


def more_photos(conn, rows: list[dict]) -> list[dict]:
    """Доп. фото смены (отчёт задним числом, HEAD 09.11): s["photos"] = [{url, full}] — подписанные ссылки."""
    from .files import sign
    ids = [r["id"] for r in rows]
    by = {}
    if ids:
        for r in conn.execute("SELECT shift_id, file_id FROM shift_photos WHERE shift_id = ANY(%s) AND wall IS NULL ORDER BY id",   # ещё стены — в shiftvideo.attach
                              (ids,)).fetchall():
            by.setdefault(r["shift_id"], []).append({"url": sign(r["file_id"], "thumb"), "full": sign(r["file_id"], "content")})
    for r in rows:
        r["photos"] = by.get(r["id"], [])
    return rows


SHOP = "Мастерская"
# HEAD 10.11: печать (мастер, оператор) работает в мастерской — их смены без объекта подписываем «Мастерская»
SHOP_SQL = ("CASE WHEN {s}.object_id=0 AND ({s}.kind='workshop' OR {pe}.role_code IN ('print_master','print_operator')) "
            "THEN CASE WHEN {s}.zone_code='mural' THEN 'Без объекта' WHEN {s}.zone_code='design' THEN 'Рабочий день' ELSE 'Мастерская' END ELSE o.title END")


def shop_title(s: dict) -> dict:
    """Смена без объекта: вместо «Офис / без объекта» — «Мастерская · ТО принтера» (печать) или «Без объекта · Эскиз и пробы» (роспись)."""
    if s.get("kind") == "workshop" or (s.get("object_id") == 0 and s.get("object_title") in WORKSHOP_TITLE.values()):
        t = WORKSHOP_TITLE.get(s.get("zone_code"), SHOP)
        s["object_title"] = t + (f" · {s['task']}" if s.get("task") and s["task"] != t else "")   # «Рабочий день», не «Рабочий день · Рабочий день»
    return s


def with_receipt(e: dict) -> dict:
    """Подписанная ссылка на чек (живёт 12 ч)."""
    from .files import sign
    e["receipt_url"] = sign(e["receipt_file_id"], "content") if e.get("receipt_file_id") else None
    return e


@router.get("/my")
def my(p: dict = Depends(active)):
    with db.pool.connection() as conn:
        out = {
            "shifts": more_photos(conn, [shop_title(photos(s)) for s in conn.execute(f"""SELECT s.*, {SHOP_SQL.format(s="s", pe="pe")} AS object_title, cb.full_name AS cur_name FROM shifts s JOIN objects o ON o.id=s.object_id
                                      JOIN people pe ON pe.id=s.person_id LEFT JOIN people cb ON cb.id=s.cur_by
                                      WHERE s.person_id=%s ORDER BY s.started_at DESC LIMIT 100""", (p["id"],)).fetchall()]),
            "expenses": [with_receipt(e) for e in conn.execute("""SELECT e.*, o.title AS object_title, cb.full_name AS cur_name FROM expenses e JOIN objects o ON o.id=e.object_id
                                        LEFT JOIN people cb ON cb.id=e.cur_by WHERE e.person_id=%s ORDER BY e.created_at DESC LIMIT 100""", (p["id"],)).fetchall()],
        }
        from . import prodnudge   # HEAD 01.12: под принятой сменой — сколько начислено
        prodnudge.shift_money(conn, p["id"], out["shifts"])
        from . import shiftvideo   # HEAD 05.12: видно, какого видео «после» нет — его можно дослать из «Моих смен»
        shiftvideo.attach(conn, out["shifts"])
        pr = conn.execute("SELECT pay_rule FROM fin_payees WHERE person_id=%s AND status='active'", (p["id"],)).fetchone()
        out["weekly"] = pr["pay_rule"] == "weekly" if pr else p["role_code"] == "support"   # получателя ещё нет в ФОТ — как его заведут: саппорт по понедельникам
        # несколько ролей (HEAD 02.12): в «Ошибка? Обращение» у смены — выбрать верный тип работы
        roles = [r for r in (p.get("roles") or [p["role_code"]]) if r in SHIFT_ROLES]
        t = {r["code"]: r["title"] for r in conn.execute("SELECT code, title FROM roles WHERE code = ANY(%s)", (roles,)).fetchall()}
        out["roles"] = [[r, t.get(r, r)] for r in roles] if len(roles) > 1 else []
        return out


TABLE = {"shift": "shifts", "expense": "expenses"}


@router.post("/{kind}/{item_id}/cancel")
def cancel(kind: str, item_id: int, p: dict = Depends(active)):
    """Сам отменяет свою запись, пока её не проверили. Не удаляем — помечаем."""
    t = TABLE.get(kind)
    if not t:
        raise HTTPException(404)
    with db.pool.connection() as conn, conn.transaction():
        row = conn.execute(f"SELECT status FROM {t} WHERE id=%s AND person_id=%s AND status IN ('submitted','open') FOR UPDATE",
                           (item_id, p["id"])).fetchone()
        if not row:
            raise HTTPException(409, "not cancellable")
        conn.execute(f"UPDATE {t} SET status='cancelled' WHERE id=%s", (item_id,))
        db.audit(conn, p["id"], f"{kind}_cancel", t, item_id, {"from": row["status"]})
    return {"ok": True}


RESTORE_DAYS = 3


@router.post("/{kind}/{item_id}/restore")
def restore(kind: str, item_id: int, p: dict = Depends(active)):
    """Вернуть свою случайно отменённую запись (HEAD 09.12, Кука): в течение 3 дней после отмены,
    в то состояние, что было до неё (идущая смена — снова идёт, на проверке — снова на проверку)."""
    t = TABLE.get(kind)
    if not t:
        raise HTTPException(404)
    with db.pool.connection() as conn, conn.transaction():
        row = conn.execute(f"SELECT * FROM {t} WHERE id=%s AND person_id=%s AND status='cancelled' FOR UPDATE",
                           (item_id, p["id"])).fetchone()
        a = row and conn.execute("""SELECT data FROM audit_log WHERE action=%s AND entity=%s AND entity_id=%s
                                    AND at > now() - make_interval(days => %s) ORDER BY at DESC LIMIT 1""",
                                 (f"{kind}_cancel", t, str(item_id), RESTORE_DAYS)).fetchone()
        if not a:
            raise HTTPException(409, f"Вернуть можно только свою запись, отменённую сам(а) за последние {RESTORE_DAYS} дня")
        to = (a["data"] or {}).get("from") or ("open" if kind == "shift" and not row["ended_at"] else "submitted")
        if to == "open" and conn.execute("SELECT 1 FROM shifts WHERE person_id=%s AND status='open'", (p["id"],)).fetchone():
            raise HTTPException(409, "Сейчас идёт другая смена — сначала закончи её")
        conn.execute(f"UPDATE {t} SET status=%s WHERE id=%s", (to, item_id))
        db.audit(conn, p["id"], f"{kind}_restore", t, item_id, {"to": to})
    return {"ok": True, "status": to}


def review_filter(p: dict) -> tuple[str, list]:
    """SQL-условие: какие записи человек может проверять (не свои). HEAD — всё; куратор — ещё не оценённое у младших
    (ГИП — на своём объекте), кроме записей других кураторов: они идут сразу к HEAD (HEAD 11.11)."""
    if p["role_code"] == "head":
        return "TRUE", []
    zones = sorted(CHECKS.get(p["role_code"], set()))
    own = f"(SELECT level FROM roles WHERE code=%s)"
    return (f"((x.zone_code = ANY(%s) AND COALESCE({RANK_SQL}, 0) < {own}) OR %s IN (o.gip_person_id, o.gip2_person_id)) AND x.person_id <> %s"
            f" AND x.cur_at IS NULL AND NOT {DIRECT_SQL}",
            [zones, p["role_code"], p["id"], p["id"]])


@router.get("/review")
def review_list(p: dict = Depends(active)):
    cond, args = review_filter(p)
    with db.pool.connection() as conn:
        out = {}
        for kind, t in TABLE.items():
            out[t] = conn.execute(
                f"""SELECT x.*, o.title AS object_title, pe.full_name AS person_name, pe.role_code AS person_role,
                           pe.guest_until IS NOT NULL AS person_guest,
                           coalesce(pe.acting_role, pe.role_code) AS eff_role,
                           cb.full_name AS cur_name, {DIRECT_SQL} AS direct, {HAS_CUR_SQL} AS has_cur
                    FROM {t} x JOIN objects o ON o.id=x.object_id JOIN people pe ON pe.id=x.person_id LEFT JOIN people cb ON cb.id=x.cur_by
                    WHERE x.status='submitted' AND {cond} ORDER BY x.created_at""", args).fetchall()
            for x in out[t]:
                x["stage"] = stage_of(x)
                x["need_stars"] = t == "shifts" and not x.get("cur_at") and x.get("eff_role") in STAR_ROLES
            if t == "shifts":
                for x in out[t]:
                    if x["object_id"] == 0 and (x.get("kind") == "workshop" or x["person_role"] in PRINT_ROLES):
                        x["object_title"] = WORKSHOP_TITLE.get(x["zone_code"], SHOP)
                    if x.get("report_att"):   # отчёт дня дизайнера (05.12): скрины
                        from .xtasks import _files
                        x["report_files"] = _files(conn, x["report_att"])
        cats = {c["code"]: c for c in conn.execute("SELECT code, title, article FROM expense_categories").fetchall()}
        flags = {}   # покупки по каталогу: почему ждёт HEAD (выше потолка / нет ориентира)
        for r in conn.execute("""SELECT expense_id, array_agg(DISTINCT flag) AS f FROM stock_lines
                                 WHERE expense_id = ANY(%s) AND flag IN ('over_cap','no_ref') GROUP BY expense_id""",
                              ([e["id"] for e in out["expenses"]],)).fetchall():
            flags[r["expense_id"]] = [{"over_cap": "выше потолка цены", "no_ref": "нет ориентира цены"}[f] for f in sorted(r["f"], reverse=True)]
        for e in out["expenses"]:   # трата отдела продаж: вместо «Офис / без объекта» — статья и сделка
            c = cats.get(e["category"]) or {}
            e["category_title"] = c.get("title", e["category"])
            e["movable"] = c.get("article") not in ("stock", "canvas", "sales")   # HEAD 08.12: перенести на другой проект
            if c.get("article") in ("stock", "canvas"):
                fl = flags.get(e["id"])
                tail = (" · " + ", ".join(fl)) if fl else (" · сверх лимита" if e.get("over_limit") else "")
                e["object_title"] = ("Склад" if c["article"] == "stock" else "Мастерская холстов") + " · " + e["category_title"] + tail
            if c.get("article") == "sales":
                e["object_title"] = "Отдел продаж · " + e["category_title"] + (f" · сделка № {e['deal_id']}" if e.get("deal_id") else "") + (" · сверх лимита" if e.get("over_limit") else "")
        out["expenses"] = [with_receipt(e) for e in out["expenses"]]
        from .shiftmove import attach_moves   # HEAD 08.12: расход перенесли на другой проект — кто и когда
        attach_moves(conn, out["expenses"])
        out["shifts"] = more_photos(conn, [shop_title(photos(x)) for x in out["shifts"]])
        from . import photocheck   # HEAD 03.12: ⚠ у смены, если с фото что-то не так
        photocheck.attach(conn, out["shifts"])
        from . import shiftvideo
        shiftvideo.attach(conn, out["shifts"])
        if p["role_code"] == "head":   # HEAD 27.12: что утвердить пачкой, что смотреть по одной
            from . import quickreview
            quickreview.attach(conn, out["shifts"])
        from . import receiptcheck   # HEAD 05.12: ⚠ у траты — чек не тот, сумма/дата не совпали, сверх лимита такси
        receiptcheck.attach(conn, out["expenses"])
        from .appeals import review_appeals
        out["appeals"] = review_appeals(conn, p)
        out["curator"] = p["role_code"] != "head"   # куратор оценивает, HEAD утверждает (HEAD 11.11)
        if p["role_code"] != "head":
            for x in out["shifts"]:
                x.pop("bonus", None)
        return out


class FixIn(BaseModel):
    start_time: str = Field(pattern=r"^\d{1,2}:\d{2}$")
    hours: float = Field(gt=0, le=48)
    kind: str | None = None   # «road» → «work»: дорогу поставили вместо смены


@router.post("/shift/{item_id}/fix")
def fix_shift(item_id: int, b: FixIn, p: dict = Depends(active)):
    """HEAD 09.11: проверяющий сам исправляет смену до решения — время начала, часы (до 48, через полночь), дорога ↔ смена.
    Ночь и переработку ФОТ пересчитает по новому времени."""
    if p.get("_view_as"):
        raise HTTPException(403, "только просмотр")
    h, m = (int(x) for x in b.start_time.split(":"))
    if h > 23 or m > 59:
        raise HTTPException(422, "Время начала — от 0:00 до 23:59")
    if b.kind not in (None, "work", "road"):
        raise HTTPException(400, "bad kind")
    cond, args = review_filter(p)
    with db.pool.connection() as conn, conn.transaction():
        s = conn.execute(f"SELECT x.* FROM shifts x JOIN objects o ON o.id=x.object_id WHERE x.id=%s AND x.status='submitted' AND {cond}",
                         [item_id, *args]).fetchone()
        if not s:
            raise HTTPException(403, "исправить можно смену на проверке, которую вы принимаете")
        start = s["started_at"].astimezone(TZ).replace(hour=h, minute=m, second=0, microsecond=0)
        kind = b.kind or s["kind"]
        conn.execute("""UPDATE shifts SET started_at=%s, ended_at=%s, kind=%s,
                          work_done=CASE WHEN %s='work' AND kind='road' THEN coalesce(nullif(note, ''), work_done) ELSE work_done END WHERE id=%s""",
                     (start, start + timedelta(hours=b.hours), kind, kind, item_id))
        db.audit(conn, p["id"], "shift_fix", "shifts", item_id, {"from": [s["started_at"].isoformat(), s["ended_at"].isoformat() if s["ended_at"] else None, s["kind"]],
                                                                  "to": [start.isoformat(), b.hours, kind]})
        row = conn.execute("SELECT * FROM shifts WHERE id=%s", (item_id,)).fetchone()
    return {"ok": True, "started_at": row["started_at"], "ended_at": row["ended_at"], "kind": row["kind"]}


class Decision(BaseModel):
    approve: bool
    reason: str | None = None
    stars: int | None = Field(default=None, ge=1, le=5)   # оценка HEAD (смены Главных и Про — обязательно)
    note: str | None = Field(default=None, max_length=1000)
    role: str | None = None             # обращение «ошибка в смене»: HEAD/куратор сам ставит верный тип работы (HEAD 03.12)


# HEAD 12.11: смены Главного художника и Художника-Про HEAD утверждает только со звёздами; остальным — по желанию
STAR_ROLES = ("lead_artist", "artist_pro")


def head_rate(conn, table: str, item_id: int, person_id: int, d: Decision, p: dict) -> None:
    """Оценка HEAD при утверждении смены: 1–5★ + комментарий (1–2 — обязательно). Уже оценённую куратором не трогаем."""
    if not d.approve:
        return
    row = conn.execute(f"SELECT cur_at FROM {table} WHERE id=%s", (item_id,)).fetchone()
    if row and row["cur_at"]:
        return
    role = conn.execute("SELECT coalesce(acting_role, role_code) AS r FROM people WHERE id=%s", (person_id,)).fetchone()["r"]
    if not d.stars:
        if role in STAR_ROLES:
            raise HTTPException(400, "Поставь оценку смене 1–5★")
        return
    note = (d.note or "").strip() or None
    if d.stars <= 2 and not note:
        raise HTTPException(400, "Оценка 1–2 — напиши, что не так")
    conn.execute(f"UPDATE {table} SET cur_by=%s, cur_at=now(), cur_stars=%s, cur_note=%s WHERE id=%s", (p["id"], d.stars, note, item_id))


@router.post("/{kind}/{item_id}/review")
def review(kind: str, item_id: int, d: Decision, p: dict = Depends(active)):
    t = TABLE.get(kind)
    if not t:
        raise HTTPException(404)
    if not d.approve and not (d.reason or "").strip():
        raise HTTPException(400, "reason required")
    if p["role_code"] != "head":
        raise HTTPException(403, "Куратор ставит оценку, утверждает HEAD")
    cond, args = review_filter(p)
    with db.pool.connection() as conn, conn.transaction():
        ok = conn.execute(f"SELECT x.id, x.person_id FROM {t} x JOIN objects o ON o.id=x.object_id WHERE x.id=%s AND x.status='submitted' AND {cond}",
                          [item_id, *args]).fetchone()
        if not ok:
            raise HTTPException(403, "cannot review")
        if t == "shifts":
            from .shiftvideo import HOLD_MSG, held   # HEAD 01.01: обещал дослать видео — не утверждаем, пока не пришло или не отпустили
            if d.approve and held(conn, item_id):
                raise HTTPException(409, HOLD_MSG)
            head_rate(conn, t, item_id, ok["person_id"], d, p)
        status = "approved" if d.approve else "rejected"
        extra = ", payout_status = CASE WHEN paid_by='own' THEN 'to_pay' ELSE payout_status END" if t == "expenses" and d.approve else ""
        conn.execute(f"UPDATE {t} SET status=%s, reason=%s, checked_by=%s, checked_at=now(){extra} WHERE id=%s",
                     (status, d.reason, p["id"], item_id))
        db.audit(conn, p["id"], f"{kind}_{status}", t, item_id, {"reason": d.reason})
    return {"ok": True, "status": status}


class RateIn(BaseModel):
    stars: int | None = Field(default=None, ge=1, le=5)   # смена: 1–5 звёзд
    ok: bool | None = None                                # расход: верно / есть вопрос
    note: str | None = Field(default=None, max_length=1000)


def check_rate(kind: str, b: RateIn) -> str | None:
    """Оценка куратора: смене — звёзды (1–2 и 5 — с комментарием), расходу — «верно / есть вопрос» (вопрос — с комментарием)."""
    note = (b.note or "").strip() or None
    if kind in ("shift", "shift_late"):
        if not b.stars:
            raise HTTPException(400, "Поставь оценку от 1 до 5 звёзд")
        if b.stars <= 2 and not note:
            raise HTTPException(400, "Оценка 1–2 — напиши, что не так")
        if b.stars == 5 and not note:   # HEAD 09.12: кураторы ставят всем 5★ — за пятёрку объясняют (HEAD сюда не попадает)
            raise HTTPException(400, "Оценка 5★ — напиши, за что такая высокая оценка")
    else:
        if b.ok is None:
            raise HTTPException(400, "Отметь: верно или есть вопрос")
        if not b.ok and not note:
            raise HTTPException(400, "Напиши, какой вопрос")
    return note


@router.post("/{kind}/{item_id}/rate")
def rate(kind: str, item_id: int, b: RateIn, p: dict = Depends(active)):
    """Куратор оценивает смену или расход младшего (HEAD 11.11). Статус не меняется — запись уходит HEAD на утверждение."""
    t = TABLE.get(kind)
    if not t:
        raise HTTPException(404)
    if p["role_code"] == "head":
        raise HTTPException(400, "HEAD утверждает сразу")
    note = check_rate(kind, b)
    cond, args = review_filter(p)
    with db.pool.connection() as conn, conn.transaction():
        if not conn.execute(f"SELECT x.id FROM {t} x JOIN objects o ON o.id=x.object_id WHERE x.id=%s AND x.status='submitted' AND {cond}",
                            [item_id, *args]).fetchone():
            raise HTTPException(403, "оценить можно запись на проверке у младшего, ещё без оценки")
        if t == "shifts":
            conn.execute("UPDATE shifts SET cur_by=%s, cur_at=now(), cur_stars=%s, cur_note=%s WHERE id=%s", (p["id"], b.stars, note, item_id))
        else:
            conn.execute("UPDATE expenses SET cur_by=%s, cur_at=now(), cur_ok=%s, cur_note=%s WHERE id=%s", (p["id"], b.ok, note, item_id))
        db.audit(conn, p["id"], f"{kind}_rate", t, item_id, {"stars": b.stars, "ok": b.ok, "note": note})
    return {"ok": True}


@router.post("/review/expenses/bulk")
def review_expenses_bulk(p: dict = Depends(active)):
    """HEAD 08.12: «все чеки, что проверены ботом, — утвердить пачкой». Только траты на проверке, где бот сказал «чек верный»
    (✓, без ⚠) и у куратора нет вопроса. Остальные — по одной."""
    if p["role_code"] != "head" or p.get("_view_as"):
        raise HTTPException(403, "утверждает HEAD")
    with db.pool.connection() as conn, conn.transaction():
        rows = conn.execute("""UPDATE expenses e SET status='approved', checked_by=%s, checked_at=now(),
                                 payout_status = CASE WHEN paid_by='own' THEN 'to_pay' ELSE payout_status END
                               FROM expense_receipt_checks c
                               WHERE c.expense_id=e.id AND c.status='ok' AND e.status='submitted' AND e.receipt_file_id IS NOT NULL
                                 AND e.cur_ok IS DISTINCT FROM false
                               RETURNING e.id, e.amount""", (p["id"],)).fetchall()
        for r in rows:
            db.audit(conn, p["id"], "expense_approved", "expenses", r["id"], {"bulk": "receipt_ok"})
    return {"ok": True, "approved": len(rows), "sum": round(sum(float(r["amount"]) for r in rows), 2)}


class BulkIn(BaseModel):
    min_stars: int = Field(default=4, ge=1, le=5)


@router.post("/review/bulk")
def review_bulk(b: BulkIn, p: dict = Depends(active)):
    """HEAD одним нажатием утверждает смены, которые куратор оценил на min_stars и выше (HEAD 11.11)."""
    if p["role_code"] != "head":
        raise HTTPException(403, "утверждает HEAD")
    with db.pool.connection() as conn, conn.transaction():
        # HEAD 03.12: смены с ⚠ по фото — только по одной, глазами
        from .shiftvideo import HOLD_SQL
        rows = conn.execute(f"""UPDATE shifts SET status='approved', checked_by=%s, checked_at=now()
                               WHERE status='submitted' AND cur_stars >= %s
                                 AND NOT EXISTS (SELECT 1 FROM shift_photo_checks c WHERE c.shift_id=shifts.id AND c.status='warn')
                                 AND NOT {HOLD_SQL.format(s='shifts')}
                               RETURNING id""", (p["id"], b.min_stars)).fetchall()
        for r in rows:
            db.audit(conn, p["id"], "shift_approved", "shifts", r["id"], {"bulk": b.min_stars})
    return {"ok": True, "approved": len(rows)}
