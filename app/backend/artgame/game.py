"""Игра внутри приложения, этап 1 (HEAD 10.12): «делаешь работу — прокачиваешь персонажа».

Доступ: только лично HEAD и люди с галочкой people.game (ставит лично HEAD в «Команде»). Остальным — 404, вкладки нет.
HEAD в «Смотреть как» видит героя того, на кого смотрит (только чтение — запись закрывает viewas).

Опыт ничего не хранит: считается на лету из того, что приложение уже пишет (принятые смены со звёздами, фото-отчёт,
учёба, «Мой путь», доп. задания, единицы дизайна, согласованное КП, договор, закрытые сделки, принятые идеи).
Отменили смену или единицу — опыт уходит сам. На ставки и выплаты игра не влияет.

Цифр в коде нет: всё из листа «Значения», ключи game.* (опыт за событие, пороги рангов, баллоны за 100 опыта, цены вещей,
game.start — дата, с которой считаем). Ключа нет или он не «Утверждено» — событие даёт 0, экран HEAD показывает, чего не хватает.

Экран (правки дизайнера 10.12): только ранг (без лиги и «LV»), магазин — только вещи героя (голова, верх, штаны,
ботинки, аксессуары), инвентарь — только купленное.
"""
import re
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException
from psycopg.types.json import Jsonb
from pydantic import BaseModel, Field

from . import constants, db
from .config import settings
from .deps import current_person, is_owner

router = APIRouter(prefix="/api/game")

RANKS = [("Той", None), ("Райтер", "game.rank.writer"), ("Мастер", "game.rank.master"),
         ("Кинг", "game.rank.king"), ("Легенда", "game.rank.legend")]
# У продаж своя лестница (HEAD 22.12: «у Ануара отдельная история, Дилер»): значки и пороги те же, названия свои — как в артефакте «Игра»
SALES = {"mop", "mop_vip"}
SALES_RANKS = ["Стажёр", "Дилер", "Хантер", "Клоузер", "Легенда"]
BAL = "game.bal.per100xp"
START = "game.start"
OPEN = "game.open"   # дата, с которой игра открыта всей команде (HEAD 14.12: запуск 15.12); ключа нет — только HEAD и галочки
SINCE = "(%(s)s::timestamptz IS NULL OR {} >= %(s)s::timestamptz)"
MULT = "game.mult."   # + роль смены: скорость опыта за смену по роли (HEAD 13.12: саппорт набирает медленнее Главного); ключа нет — ×1
# Смены для игры (HEAD 22.12, «Да, поправить»): по дню работы, а не приёмки; один день (Казахстан) — как одна смена, берём
# лучшую по звёздам; дорога опыта не даёт. ph — в этот день есть фото-отчёт без замечаний. На оплату смен это не влияет.
DAY = "(s.started_at AT TIME ZONE 'UTC' + interval '5 hours')::date"
SHIFT = f"""SELECT count(*) AS n, coalesce(s.role_code, %(r)s) AS role FROM (
        SELECT DISTINCT ON ({DAY}) s.role_code, s.cur_stars,
               bool_or(EXISTS (SELECT 1 FROM shift_photo_checks c WHERE c.shift_id = s.id AND c.status = 'ok')) OVER (PARTITION BY {DAY}) AS ph
          FROM shifts s WHERE s.person_id=%(p)s AND s.status='approved' AND s.kind <> 'road' AND """ + SINCE.format("s.started_at") + f"""
         ORDER BY {DAY}, coalesce(s.cur_stars, 3) DESC, s.id) s WHERE """

# код · ключ в «Значениях» · название · где это делается в приложении · запрос «сколько раз»
EVENTS = [
    ("shift5", "game.xp.shift5", "Смена принята на 5★", "Смена → куратор оценил → HEAD принял", SHIFT + "s.cur_stars = 5 GROUP BY 2"),
    ("shift4", "game.xp.shift4", "Смена принята на 4★", "Смена → куратор оценил → HEAD принял", SHIFT + "s.cur_stars = 4 GROUP BY 2"),
    ("shift3", "game.xp.shift3", "Смена принята (3★ или без оценки)", "Смена → HEAD принял", SHIFT + "(s.cur_stars = 3 OR s.cur_stars IS NULL) GROUP BY 2"),
    ("photo", "game.xp.photo", "Фото-отчёт смены без замечаний", "Смена → фото до и после",
     SHIFT + "s.ph GROUP BY 2"),
    ("test", "game.xp.test", "Вопрос теста освоен", "Учёба → тест главы",
     "SELECT count(DISTINCT (a.book, a.qid)) AS n FROM study_answers a WHERE a.person_id=%(p)s AND a.ok AND " + SINCE.format("a.at")),
    ("read", "game.xp.read", "Глава учебника прочитана", "Учёба → учебник",
     "SELECT count(*) AS n FROM study_read r WHERE r.person_id=%(p)s AND " + SINCE.format("r.at")),
    ("path", "game.xp.path", "Пункт «Моего пути» подтверждён", "Кабинет → Мой путь → наставник подтвердил",
     "SELECT count(*) AS n FROM grow_marks g WHERE g.person_id=%(p)s AND g.confirmed_at IS NOT NULL AND " + SINCE.format("g.confirmed_at")),
    ("xtask", "game.xp.xtask", "Задача от HEAD принята", "Задачи от HEAD → HEAD принял",
     "SELECT count(*) AS n FROM extra_tasks x WHERE x.person_id=%(p)s AND x.status='accepted' AND " + SINCE.format("x.accepted_at")),
    ("design", "game.xp.design", "Дизайн утверждён", "Дизайн → «УТВЕРЖДЕНО»",
     "SELECT count(*) AS n FROM design_units u WHERE u.person_id=%(p)s AND u.status='active' AND " + SINCE.format("u.approved_at")),
    ("design_first", "game.xp.design_first", "Дизайн утверждён с первого круга", "Дизайн → без кругов правок",
     "SELECT count(*) AS n FROM design_units u WHERE u.person_id=%(p)s AND u.status='active' AND coalesce(u.rounds, 0) <= 1 AND " + SINCE.format("u.approved_at")),
    ("kp", "game.xp.kp", "КП согласовано с клиентом", "Сделка → «КП согласовано»",
     "SELECT count(*) AS n FROM kp_agreed k WHERE k.agreed_by=%(p)s AND k.undone_at IS NULL AND " + SINCE.format("k.agreed_at")),
    ("contract", "game.xp.contract", "Договор утверждён HEAD", "Сделка → договор → HEAD утвердил",
     "SELECT count(*) AS n FROM contract_reviews c WHERE c.created_by=%(p)s AND c.status='approved' AND " + SINCE.format("c.decided_at")),
    ("deal", "game.xp.deal", "Сделка закрыта", "Сделка → «На закрытие» → HEAD закрыл",
     """SELECT count(*) AS n FROM deal_close d WHERE d.status='closed' AND """ + SINCE.format("d.decided_at") + """
        AND (d.sent_by=%(p)s OR (d.sent_by IS NULL AND EXISTS (SELECT 1 FROM objects o JOIN people pe ON pe.bitrix_user_id = o.mop_bx_id
                                                             WHERE o.id = d.deal_id AND pe.id = %(p)s)))"""),
    ("idea", "game.xp.idea", "Идея принята HEAD", "Кабинет → Обращения → идея",
     "SELECT count(*) AS n FROM feedback f WHERE f.person_id=%(p)s AND f.kind='idea' AND f.status='done' AND " + SINCE.format("coalesce(f.answered_at, f.created_at)")),
]

# Вещи героя (как в гардеробе маскота). Категория → коды; цена категории — ключ game.shop.<категория>.
OC = ["#E60041", "#F4F4F4", "#1E1E1E", "#FF8A00", "#9AA0A6", "#B6F03C"]   # худи по цветам — тоже «Верх»
ITEMS = {
    "hat": ["capb", "panama", "band", "helmet", "beanie", "ushanka", "bala"],
    "top": ["tee", "long", "shirt", "track", "vest", "overall", "bomber", "puffer", "blazer", "coat"],
    "bot": ["pants", "cargo", "shorts", "jog"],
    "shoe": ["low", "high", "boot"],
    "acc": ["phones", "ar", "headset", "lamp", "goggles", "resp", "stickers", "drone", "skate", "tube", "harness", "keys", "bracelet", "chain",
            "chain2", "patch", "pins", "bandana", "scarf", "xbag", "waist", "pack", "belt", "badge", "watch", "splash", "knee"],
}
CATS = [("hat", "Голова"), ("top", "Верх"), ("bot", "Штаны"), ("shoe", "Ботинки"), ("acc", "Аксессуары")]
KEYS = [e[1] for e in EVENTS] + [r[1] for r in RANKS[1:]] + [BAL] + [f"game.shop.{c}" for c, _ in CATS]


def cat_of(item: str) -> str | None:
    """Код вещи «категория:код» (худи — «oc:#цвет», это «Верх») → категория; чужой код — None."""
    k, _, v = item.partition(":")
    if k == "oc":
        return "top" if v in OC else None
    return k if v in ITEMS.get(k, ()) else None


def _day(v) -> str | None:
    v = str(v or "").strip()
    for f in ("%Y-%m-%d", "%d.%m.%Y"):
        try:
            return datetime.strptime(v, f).date().isoformat()
        except ValueError:
            pass
    return None


KZ = timezone(timedelta(hours=5))   # время Казахстана


def _moment(v) -> datetime | None:
    """«15.12.2026 16:00» или «15.12.2026» (тогда с 00:00), время Казахстана."""
    v = " ".join(str(v or "").split())
    for f in ("%d.%m.%Y %H:%M", "%d.%m.%Y %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d %H:%M:%S", "%d.%m.%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(v, f).replace(tzinfo=KZ)
        except ValueError:
            pass
    return None


def opened(conn, now: datetime | None = None) -> bool:
    """Игра открыта всей команде: в «Значениях» утверждён ключ game.open (дата или дата со временем), и этот момент наступил."""
    m = _moment(constants.latest(conn).get(OPEN))
    return bool(m) and (now or datetime.now(KZ)) >= m


def on(p: dict) -> bool:
    """Видит ли человек игру. В «Смотреть как» решает тот, кто смотрит (HEAD), а не тот, на кого смотрят."""
    v = p.get("_view_as")
    if not v and (is_owner(p) or bool(p.get("game"))):
        return True
    with db.pool.connection() as conn:
        if opened(conn):
            return True
        if not v:
            return False
        r = conn.execute("SELECT tg_id, game FROM people WHERE id=%s", (v["viewer_id"],)).fetchone()
    return bool(r) and (bool(r["game"]) or (bool(settings.head_tg_id) and r["tg_id"] == settings.head_tg_id))


def player(p: dict = Depends(current_person)) -> dict:
    if p["status"] != "active" or not on(p):
        raise HTTPException(404)   # для остальных игры нет вовсе
    return p


def _n(vals: dict, key: str) -> int:
    v = vals.get(key)
    return int(v) if isinstance(v, (int, float)) and v > 0 else 0


def _mult(vals: dict, role: str | None) -> float:
    """Множитель опыта за смену для роли, в которой смена отработана. Ключа нет или он не число — ×1."""
    v = vals.get(MULT + str(role or ""))
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and v > 0 else 1.0


BY_ROLE = {"shift5", "shift4", "shift3"}   # множитель роли — только на опыт за саму смену; фото, учёба, идеи — всем поровну


def _since(vals: dict):
    """game.start — дата запуска (2026-12-15 или 15.12.2026): считаем только то, что после неё. Нет ключа — всё."""
    d = _day(vals.get(START))
    return d + "T00:00:00+05:00" if d else None


def tally(conn, vals: dict, who: dict[int, str | None]) -> dict[int, dict[str, tuple[int, int]]]:
    """Люди {id: роль} → по каждому {событие: (сколько раз, опыт)}. Один счёт и для своего героя, и для рейтинга команды:
    место в рейтинге всегда сходится с опытом на экране человека. Запрос — один на событие, сколько бы людей ни было."""
    out: dict = {i: {} for i in who}
    q = {"s": _since(vals), "ids": list(who), "roles": list(who.values())}
    for code, key, _, _, sql in EVENTS:
        one, each = sql.replace("%(p)s", "zz.id").replace("%(r)s", "zz.role"), _n(vals, key)
        for r in conn.execute(f"SELECT zz.id AS pid, x.* FROM unnest(%(ids)s::bigint[], %(roles)s::text[]) AS zz(id, role), LATERAL ({one}) x", q):
            n, xp = out[r["pid"]].get(code, (0, 0))
            out[r["pid"]][code] = (n + r["n"], xp + round(r["n"] * each * (_mult(vals, r.get("role")) if code in BY_ROLE else 1)))
    return out


def _name(role: str | None, rank: int) -> str:
    return SALES_RANKS[rank] if role in SALES else RANKS[rank][0]


def _rank(vals: dict, xp: int) -> tuple[int, list[int]]:
    """Опыт → номер ранга и пороги всех рангов."""
    lim = [_n(vals, k) if k else 0 for _, k in RANKS]
    rank = 0
    for i in range(1, len(RANKS)):
        if lim[i] and xp >= lim[i] and rank == i - 1:
            rank = i
    return rank, lim


def state(conn, p: dict) -> dict:
    vals = constants.latest(conn)
    ev, xp, per = [], 0, _n(vals, BAL)   # баллоны идут за опыт: за каждые 100 опыта — game.bal.per100xp баллонов
    done = tally(conn, vals, {p["id"]: p["role_code"]})[p["id"]]
    for code, key, title, how, _ in EVENTS:
        each, (n, got) = _n(vals, key), done.get(code, (0, 0))
        mine = round(each * _mult(vals, p["role_code"])) if code in BY_ROLE else each   # «за раз» — для нынешней роли человека
        xp += got
        ev.append({"code": code, "title": title, "how": how, "n": n, "each": mine, "xp": got, "bal": mine * per // 100})
    rank, lim = _rank(vals, xp)
    nxt = lim[rank + 1] if rank + 1 < len(RANKS) and lim[rank + 1] else None
    buys = conn.execute("SELECT item, price FROM game_buys WHERE person_id=%s ORDER BY id", (p["id"],)).fetchall()
    spent = sum(b["price"] for b in buys)
    h = conn.execute("SELECT nick, fit FROM game_hero WHERE person_id=%s", (p["id"],)).fetchone() or {}
    return {"nick": h.get("nick") or "Player", "fit": h.get("fit") or {}, "role": p["role_code"],
            "xp": xp, "rank": rank, "rank_name": _name(p["role_code"], rank), "rank_from": lim[rank], "next": nxt,
            "next_name": _name(p["role_code"], rank + 1) if rank + 1 < len(RANKS) else None,
            "bal": max(0, xp * per // 100 - spent), "bal_got": xp * per // 100, "bal_spent": spent,   # опыт могли пересчитать вниз: вещи остаются, минуса не показываем
             "bal_per100": per,
            "events": ev, "inv": [b["item"] for b in buys],
            "shop": [{"cat": c, "title": t, "price": _n(vals, f"game.shop.{c}"),
                      "items": ([f"oc:{x}" for x in OC] if c == "top" else []) + [f"{c}:{x}" for x in ITEMS[c]]} for c, t in CATS],
            "since": (_since(vals) or "")[:10] or None, "missing": [k for k in KEYS if not _n(vals, k)] if is_owner(p) or p.get("_view_as") else [],
            "ro": bool(p.get("_view_as"))}


@router.get("")
def game(p: dict = Depends(player)):
    with db.pool.connection() as conn:
        return state(conn, p)


@router.get("/team")
def team(p: dict = Depends(player)):
    """«Команда» (HEAD 22.12: «да, делаем такой экран, даже с рейтингом»): герои тех, кто играет, по местам — по опыту.
    Рейтинга два: «Мастерская» и «Дилеры» — у продаж опыт за сделки, со сменами его не сравниваем (HEAD 22.12).
    Маркетинг пока не играет (HEAD 24.11) — его в списках нет. Равный опыт — одно место. Без опыта — без места, в конце списка. HEAD сам принимает смены, поэтому в рейтинге его нет;
    гостей и тестовых сотрудников — тоже. Баллоны, покупки и «за что опыт» других людей не отдаём: это видно только в своей игре."""
    with db.pool.connection() as conn:
        vals = constants.latest(conn)
        rows = conn.execute("""
            SELECT pe.id, pe.full_name, coalesce(nullif(pe.acting_role, 'head'), pe.role_code) AS role, r.title AS role_title, h.nick, h.fit
              FROM people pe LEFT JOIN game_hero h ON h.person_id = pe.id
              LEFT JOIN roles r ON r.code = coalesce(nullif(pe.acting_role, 'head'), pe.role_code)
             WHERE pe.status = 'active' AND pe.role_code NOT IN ('head', 'marketer') AND pe.tg_id > 0 AND pe.guest_until IS NULL AND (%s OR pe.game)""",
                            (opened(conn),)).fetchall()
        sums = {i: sum(x for _, x in ev.values()) for i, ev in tally(conn, vals, {r["id"]: r["role"] for r in rows}).items()}
    out, last = [], {}   # last: группа → (сколько уже, последнее место, его опыт)
    for r in sorted(rows, key=lambda r: (-sums[r["id"]], r["full_name"])):
        xp = sums[r["id"]]
        rank = _rank(vals, xp)[0]
        grp = "sales" if r["role"] in SALES else "art"
        n, was, was_xp = last.get(grp, (0, 0, None))
        place = (was if was_xp == xp else n + 1) if xp else None
        last[grp] = (n + 1, place, xp)
        out.append({"id": r["id"], "place": place, "name": r["full_name"], "nick": None if r["nick"] in (None, "Player") else r["nick"],
                    "role": r["role"], "role_title": r["role_title"], "xp": xp, "rank": rank, "rank_name": _name(r["role"], rank), "group": grp,
                    "fit": r["fit"] or {}, "me": r["id"] == p["id"]})
    return {"people": out, "since": (_since(vals) or "")[:10] or None}


@router.get("/map")
def world(p: dict = Depends(player)):
    """«Мир» — Карта славы (HEAD 13.12): города → объекты ARTGAME → кто на объекте работал. Только настоящие данные:
    объект попадает на карту, когда работы сданы (сделка в выигранной стадии, «Работы сданы» или закрыта HEAD) или на нём
    уже есть принятые смены («в работе»). Участники — по принятым сменам в приложении; у старых объектов их может не быть.
    Сумм, клиентов и контактов здесь нет — только название объекта, город и команда."""
    with db.pool.connection() as conn:
        objs = conn.execute("""
            SELECT o.id, o.title, btrim(o.city) AS city, o.done_on,
                   (o.status = 'done' OR o.done_on IS NOT NULL OR o.closed_at IS NOT NULL) AS done,
                   concat_ws(', ', g.full_name, g2.full_name) AS gip
              FROM objects o LEFT JOIN people g ON g.id = o.gip_person_id LEFT JOIN people g2 ON g2.id = o.gip2_person_id
             WHERE o.id > 0 AND o.status IN ('active', 'done') AND btrim(coalesce(o.city, '')) <> ''
               AND (o.status = 'done' OR o.done_on IS NOT NULL OR o.closed_at IS NOT NULL
                    OR EXISTS (SELECT 1 FROM shifts s WHERE s.object_id = o.id AND s.status = 'approved'))
             ORDER BY o.done_on DESC NULLS LAST, o.id DESC""").fetchall()
        crew = conn.execute("""
            SELECT s.object_id, pe.id, pe.full_name, r.title AS role, count(*) AS n
              FROM shifts s JOIN people pe ON pe.id = s.person_id LEFT JOIN roles r ON r.code = coalesce(s.role_code, pe.role_code)
             WHERE s.status = 'approved' AND s.object_id > 0
             GROUP BY s.object_id, pe.id, pe.full_name, r.title ORDER BY count(*) DESC, pe.full_name""").fetchall()
    by: dict = {}
    for c in crew:
        by.setdefault(c["object_id"], []).append({"name": c["full_name"], "role": c["role"], "n": c["n"], "me": c["id"] == p["id"]})
    cities: dict = {}
    for o in objs:
        ppl = by.get(o["id"], [])
        c = cities.setdefault(o["city"].casefold(), {"name": o["city"], "done": 0, "work": 0, "mine": 0, "objects": []})
        c["done" if o["done"] else "work"] += 1
        mine = any(x["me"] for x in ppl)
        c["mine"] += mine
        c["objects"].append({"id": o["id"], "title": o["title"], "done": o["done"], "done_on": o["done_on"].isoformat() if o["done_on"] else None,
                             "gip": o["gip"] or None, "people": ppl, "mine": mine})
    out = sorted(cities.values(), key=lambda c: -(c["done"] + c["work"]))
    return {"cities": out, "my": {"objects": sum(c["mine"] for c in out), "cities": sum(1 for c in out if c["mine"])}}


class BuyIn(BaseModel):
    item: str = Field(max_length=40)


@router.post("/buy")
def buy(b: BuyIn, p: dict = Depends(player)):
    cat = cat_of(b.item)
    if not cat:
        raise HTTPException(400, "нет такой вещи")
    with db.pool.connection() as conn:
        conn.execute("SELECT pg_advisory_xact_lock(%s)", (7_194_000_000 + p["id"],))   # два касания подряд — одна покупка
        s = state(conn, p)
        if b.item in s["inv"]:
            return s
        price = next(c["price"] for c in s["shop"] if c["cat"] == cat)
        if not price:
            raise HTTPException(409, "цена ещё не задана")
        if s["bal"] < price:
            raise HTTPException(409, "не хватает баллонов")
        conn.execute("INSERT INTO game_buys (person_id, item, price) VALUES (%s, %s, %s)", (p["id"], b.item, price))
        db.audit(conn, p["id"], "game_buy", "game_buys", p["id"], {"item": b.item, "price": price})
        return state(conn, p)


class FitIn(BaseModel):
    fit: dict[str, str] = Field(max_length=8)


@router.post("/fit")
def fit(b: FitIn, p: dict = Depends(player)):
    """Надеть купленное. Пустой образ — базовый. Каждая вещь образа должна лежать в инвентаре."""
    f = {k: v for k, v in b.fit.items() if v}
    with db.pool.connection() as conn:
        inv = {r["item"] for r in conn.execute("SELECT item FROM game_buys WHERE person_id=%s", (p["id"],))}
        for k, v in f.items():
            item = None if (k, v) == ("top", "hoodie") and f.get("oc") else f"{k}:{v}"
            if k not in ("oc", "hat", "top", "bot", "shoe", "acc") or (item and item not in inv):
                raise HTTPException(400, "этой вещи нет в инвентаре")
        conn.execute("""INSERT INTO game_hero (person_id, fit) VALUES (%s, %s)
                        ON CONFLICT (person_id) DO UPDATE SET fit = EXCLUDED.fit, updated_at = now()""", (p["id"], Jsonb(f)))
        return state(conn, p)


class NickIn(BaseModel):
    nick: str = Field(max_length=14)


@router.post("/nick")
def nick(b: NickIn, p: dict = Depends(player)):
    n = re.sub(r"[^A-Za-z0-9 _.\-]", "", b.nick).strip() or "Player"   # латиница: шрифт ника дизайнера без кириллицы
    with db.pool.connection() as conn:
        conn.execute("""INSERT INTO game_hero (person_id, nick) VALUES (%s, %s)
                        ON CONFLICT (person_id) DO UPDATE SET nick = EXCLUDED.nick, updated_at = now()""", (p["id"], n))
        return state(conn, p)
