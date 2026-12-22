"""Дизайн: единицы дизайнеров и каталог референсов (HEAD 06–07.11.2026).

- Воронки «Дизайн РК» больше нет (HEAD 01.12: «воронку удалил, её можно убирать из приложения»): работа дизайнеров — в «Задачах»
  (designtasks.py), сделки — в основной воронке «Продажи РК».
- Единицы: XS 0,5 / S 1 / M 2 / L 4 / XL 8 (design.unit.* в «Значениях») — по сделкам основной воронки в работе или завершённым,
  где заполнен «Ответственный дизайнер» (или дизайнер известен приложению). Если проект в работу не пошёл, HEAD снимает единицу с причиной.
- Каталог референсов: 1–2 исполнителя → HEAD «утверждаю» → pay.design.catalog, двоим пополам (начисление в ФОТ месяца).
"""
import json
from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from . import bx, db
from . import constants as consts
from .work import active

router = APIRouter(prefix="/api")

DESIGNERS = {"lead_designer", "designer_asst"}
ALL = {"lead_designer", "head"}            # видят все сделки дизайна и назначают
F_DESIGNER, F_SIZE, F_DEADLINE = "UF_CRM_ARTGAME_DESIGNER", "UF_CRM_ARTGAME_DESIGN_COMPLEXITY", "UF_CRM_ARTGAME_DESIGN_DEADLINE"
F_FOLDER, F_LAYOUT = "UF_CRM_ARTGAME_PROJECT_URL", "UF_CRM_ARTGAME_APPROVED_LAYOUT"
# «Сложность дизайна» в Битриксе: S, M, L, X, XL. XS там нет — XS хранится в приложении (design_sizes); «X» не считаем.
SIZE_ENUM = {"s": "43343", "m": "43345", "l": "43347", "xl": "43351"}
ENUM_SIZE = {v: k for k, v in SIZE_ENUM.items()}
SIZES = ["xs", "s", "m", "l", "xl"]
SELECT = ["ID", "TITLE", "STAGE_ID", "ASSIGNED_BY_ID", "DATE_MODIFY", "CLOSEDATE", F_DESIGNER, F_SIZE, F_DEADLINE, F_FOLDER, F_LAYOUT,
          bx.CITY, bx.OBJECT]


def need(p: dict):
    if p["role_code"] not in DESIGNERS | {"head"}:
        raise HTTPException(403, "Раздел дизайна — для дизайнеров и HEAD")


def unit_of(v: dict, size: str | None) -> float:
    return float(v.get(f"design.unit.{size}") or 0) if size else 0.0


def _people_by_bx(conn) -> dict:
    return {r["bitrix_user_id"]: r for r in conn.execute(
        "SELECT id, full_name, role_code, bitrix_user_id FROM people WHERE bitrix_user_id IS NOT NULL").fetchall()}


def _size(d: dict, local: dict) -> str | None:
    did = int(d["ID"])
    if did in local:
        return local[did]
    return ENUM_SIZE.get(str(d.get(F_SIZE) or ""))


def _rounds(conn, ids: list[int]) -> dict:
    return {r["deal_id"]: r["n"] for r in conn.execute(
        "SELECT deal_id, max(round) AS n FROM design_rounds WHERE deal_id = ANY(%s) GROUP BY deal_id", (ids,)).fetchall()}


# HEAD 24.11: «чтобы отображался учёт единиц в соответствии с утверждёнными проектами, которые в работе либо завершены».
# По факту утверждённая сделка не доходит до «УТВЕРЖДЕНО» воронки дизайна, а уходит в основную воронку — единиц было 0 у всех.
# Теперь единица — и по сделке основной воронки, где заполнен «Ответственный дизайнер», на этих стадиях:
WORK = ("UC_AV00QK", "UC_BMKDS4", "WON")   # «Выполнение проекта», «Оплата+закрывающие документы», «Оплата получена»
WORK_FROM = "UC_AV00QK"


def _entered_work(did: int) -> datetime | None:
    """Когда сделка впервые попала на «Выполнение проекта» (история стадий) — по этому дню единица ложится в месяц."""
    try:
        hist = bx._rows(bx.read("crm.stagehistory.list", {"entityTypeId": 2, "filter": {"OWNER_ID": did, "STAGE_ID": WORK_FROM},
                                                         "order": {"ID": "ASC"}}))
        return datetime.fromisoformat(hist[0]["CREATED_TIME"]) if hist else None
    except Exception:  # noqa: BLE001 — истории нет: возьмём сегодняшний день
        return None


_SYNC = {"at": 0.0}
_SYNC_LOCK = __import__("threading").Lock()
SYNC_EVERY = 120    # секунд: доска и «Кабинет» открываются вместе — Битрикс читаем не чаще раза в 2 минуты


def sync_work_units(fresh: bool = False) -> int:
    """Раз в SYNC_EVERY секунд (fresh — сразу); пока идёт одна синхронизация, вторая не ждёт и не дублирует запросы
    в Битрикс (HEAD 30.11: в «Кабинете» единицы падали в 0, когда доска и кабинет считали одновременно)."""
    import time
    if not fresh and time.monotonic() - _SYNC["at"] < SYNC_EVERY:
        return 0
    if not _SYNC_LOCK.acquire(blocking=False):
        return 0
    try:
        return _sync_work_units(fresh)
    finally:
        _SYNC["at"] = time.monotonic()
        _SYNC_LOCK.release()


def _sync_work_units(fresh: bool = False) -> int:
    """Сделки основной воронки в работе или завершённые, с дизайнером → единица (одна на сделку). Размер появился позже —
    единицы дописываются. Битрикс недоступен — молча ничего не делаем, экран показывает то, что уже записано."""
    try:
        deals = bx.read_all("crm.deal.list", {"filter": {"CATEGORY_ID": [0], "STAGE_ID": list(WORK)},
                                              "select": SELECT, "order": {"ID": "ASC"}}, fresh=fresh)
    except Exception:  # noqa: BLE001
        return 0
    deals = [d for d in deals if d.get("STAGE_ID") in WORK]
    # HEAD 30.11 «почему единиц нету»: дизайнера в сделке нет, а в приложении он известен (дизайнер проекта или
    # утверждённое задание) — единица всё равно его. Сначала дизайнер проекта, потом исполнитель утверждённого задания.
    with db.pool.connection() as conn:
        app = app_designers(conn, [int(d["ID"]) for d in deals if not int(d.get(F_DESIGNER) or 0)])
        link_people(conn, {int(d[F_DESIGNER]) for d in deals if int(d.get(F_DESIGNER) or 0)})
    deals = [d for d in deals if int(d.get(F_DESIGNER) or 0) or int(d["ID"]) in app]
    if not deals:
        return 0
    ids = [int(d["ID"]) for d in deals]
    with db.pool.connection() as conn:
        have = {r["deal_id"]: r for r in conn.execute("SELECT deal_id, size, person_id, status FROM design_units WHERE deal_id = ANY(%s)", (ids,)).fetchall()}
        # дизайн этого проекта уже засчитан из карточки проекта («+ Дизайн проекта», HEAD 14.11) — второй раз не считаем
        by_card = {r["object_id"] for r in conn.execute(
            "SELECT object_id FROM design_extras WHERE object_id = ANY(%s) AND kind='design' AND status IN ('pending','approved')", (ids,)).fetchall()}
    starts = {i: _entered_work(i) for i in ids if i not in have and i not in by_card}
    added = 0
    with db.pool.connection() as conn, conn.transaction():
        v = consts.latest(conn)
        people = _people_by_bx(conn)
        local = {r["deal_id"]: r["size"] for r in conn.execute("SELECT deal_id, size FROM design_sizes WHERE deal_id = ANY(%s)", (ids,)).fetchall()}
        rounds = _rounds(conn, ids)
        for d in deals:
            did, uid, size = int(d["ID"]), int(d.get(F_DESIGNER) or 0), _size(d, local)
            pid = (people.get(uid) or {}).get("id") if uid else app[did]["id"]
            uid = uid or app[did]["bitrix_user_id"]
            old = have.get(did)
            if old:   # размер или связь с человеком появились позже
                if old["status"] == "active" and ((size and not old["size"]) or (pid and not old["person_id"])):
                    conn.execute("""UPDATE design_units SET size=coalesce(size, %s), units=CASE WHEN size IS NULL THEN %s ELSE units END,
                                    person_id=coalesce(person_id, %s) WHERE deal_id=%s""", (size, unit_of(v, size), pid, did))
                continue
            if did in by_card:
                continue
            conn.execute("""INSERT INTO design_units (deal_id, title, person_id, bitrix_user_id, size, units, rounds, approved_at)
                            VALUES (%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT (deal_id) DO NOTHING""",
                         (did, d.get("TITLE"), pid, uid, size, unit_of(v, size), rounds.get(did, 0), starts.get(did) or datetime.now(timezone.utc)))
            added += 1
    return added


def app_designers(conn, ids: list[int]) -> dict:
    """{deal_id: {id, bitrix_user_id}} — кто дизайнер по данным приложения: дизайнер проекта (design_unit_shares) или
    исполнитель утверждённого задания на дизайн (последнего)."""
    if not ids:
        return {}
    out = {r["deal_id"]: r for r in conn.execute(
        """SELECT DISTINCT ON (t.deal_id) t.deal_id, pe.id, pe.bitrix_user_id FROM design_tasks t JOIN people pe ON pe.id=t.designer_id
           WHERE t.deal_id = ANY(%s) AND t.status='active' AND t.stage='done' ORDER BY t.deal_id, t.approved_at DESC""", (ids,)).fetchall()}
    out.update({r["deal_id"]: r for r in conn.execute(
        """SELECT s.deal_id, pe.id, pe.bitrix_user_id FROM design_unit_shares s JOIN people pe ON pe.id=s.person_id
           WHERE s.deal_id = ANY(%s) AND s.lead""", (ids,)).fetchall()})
    return out


_LAT = dict(zip("абвгдеёжзийклмнопрстуфхцчшщъыьэюяәғқңөұүһі",
                ["a", "b", "v", "g", "d", "e", "e", "zh", "z", "i", "i", "k", "l", "m", "n", "o", "p", "r", "s", "t", "u", "f", "h", "ts",
                 "ch", "sh", "sh", "", "y", "", "e", "yu", "ya", "a", "g", "k", "n", "o", "u", "u", "h", "i"]))


def _norm(name: str) -> list[str]:
    """«Глеб Фокин» и «Gleb Fokin» → ['gleb', 'fokin']: имя в приложении бывает латиницей, в Битриксе — кириллицей."""
    return ["".join(_LAT.get(c, c) for c in w).replace("j", "i").replace("y", "i").replace("kh", "h")
            for w in (name or "").lower().replace("ё", "е").split() if w]


def link_people(conn, uids: set[int]) -> int:
    """Дизайнер стоит в сделке, а в приложении у человека не указан Битрикс ID — единицы «ничьи», в Кабинете 0
    (HEAD 30.11). Связываем сами: дизайнер приложения без Битрикс ID, у которого совпали имя и фамилия (или имя —
    если оно одно и такое имя одно). Каждая связь — в журнале."""
    known = {r["bitrix_user_id"] for r in conn.execute("SELECT bitrix_user_id FROM people WHERE bitrix_user_id = ANY(%s)", (list(uids),)).fetchall()}
    miss = sorted(uids - known)
    if not miss:
        return 0
    free = conn.execute("""SELECT id, full_name FROM people WHERE bitrix_user_id IS NULL AND status='active'
                           AND role_code = ANY(%s)""", (sorted(DESIGNERS),)).fetchall()
    if not free:
        return 0
    try:
        users = bx._rows(bx.read("user.get", {"filter": {"ID": miss}}))
    except Exception:  # noqa: BLE001
        return 0
    n = 0
    for u in users:
        first, last = (_norm(u.get("NAME") or "") or [""])[0], (_norm(u.get("LAST_NAME") or "") or [""])[0]
        if not first:
            continue
        full = [r for r in free if {first, last} <= set(_norm(r["full_name"]))] if last else []
        alone = [r for r in free if _norm(r["full_name"])[:1] == [first]]
        hit = full if len(full) == 1 else alone if not full and len(alone) == 1 else []
        if not hit:
            continue
        r = hit[0]
        conn.execute("UPDATE people SET bitrix_user_id=%s WHERE id=%s AND bitrix_user_id IS NULL", (int(u["ID"]), r["id"]))
        conn.execute("UPDATE design_units SET person_id=%s WHERE bitrix_user_id=%s AND person_id IS NULL", (r["id"], int(u["ID"])))
        db.audit(conn, None, "people_bitrix_link", "people", r["id"], {"bitrix_user_id": int(u["ID"]), "by": "design_units", "name": u.get("NAME"), "last": u.get("LAST_NAME")})
        free = [x for x in free if x["id"] != r["id"]]
        n += 1
    return n


TZ = ZoneInfo("Asia/Almaty")
WAIT_REMIND_DAYS = 7


def month_start(ym: str | None = None) -> date:
    t = date.today() if not ym else date(int(ym[:4]), int(ym[5:7]), 1)
    return t.replace(day=1)


@router.get("/design/team")
def team(p: dict = Depends(active)):
    need(p)
    with db.pool.connection() as conn:
        rows = conn.execute("""SELECT id, full_name, role_code, bitrix_user_id FROM people
                               WHERE status='active' AND role_code = ANY(%s) ORDER BY role_code, full_name""",
                            (sorted(DESIGNERS),)).fetchall()
    # HEAD 09.11: дизайнеры из Битрикса (должность «Дизайнер…»), которых ещё нет в приложении, — тоже в выборе (Малика)
    linked = {r["bitrix_user_id"] for r in rows if r["bitrix_user_id"]}
    return rows + [{"id": None, "full_name": u["name"], "role_code": None, "bitrix_user_id": u["id"], "bx_only": True}
                   for u in bx_designers() if u["id"] not in linked]


def bx_designers() -> list:
    try:
        return [u for u in bx.users() if "дизайн" in (u.get("position") or "").lower() and u["name"]]
    except Exception:   # Битрикс недоступен — выбор из своих
        return []


# Два дизайнера на проекте (HEAD 30.11): если по сделке заданы доли (design_unit_shares), единицы проекта делятся по ним;
# строка единицы — одна на каждого дизайнера, units — его часть, units_total — весь проект.
UNIT_JOIN = "LEFT JOIN design_unit_shares s ON s.deal_id=u.deal_id"
UNIT_COLS = """u.deal_id, u.title, coalesce(s.person_id, u.person_id) AS person_id, u.bitrix_user_id, u.size,
               round(u.units * coalesce(s.share, 1), 2) AS units, u.units AS units_total, s.share, coalesce(s.lead, true) AS lead,
               u.rounds, u.approved_at, u.status, u.reason, u.created_at"""


@router.get("/design/units")
def units(ym: str | None = None, p: dict = Depends(active)):
    """Единицы за месяц: свои; Главный дизайнер и HEAD — все. Норма и доплата — из «Значений» (если норма задана)."""
    need(p)
    sync_work_units()
    start = month_start(ym)
    end = date(start.year + start.month // 12, start.month % 12 + 1, 1)
    with db.pool.connection() as conn:
        from .finance import units_paid
        v = consts.latest(conn)
        cond, args = ("", []) if p["role_code"] in ALL else (" AND coalesce(s.person_id, u.person_id)=%s", [p["id"]])
        rows = conn.execute(f"""SELECT {UNIT_COLS}, pe.full_name FROM design_units u {UNIT_JOIN}
                                LEFT JOIN people pe ON pe.id=coalesce(s.person_id, u.person_id)
                                WHERE u.approved_at >= %s AND u.approved_at < %s{cond} ORDER BY u.approved_at, s.lead DESC NULLS LAST""",
                            [start, end, *args]).fetchall()
        from . import designobj
        extras = designobj.month_rows(conn, start, end, None if p["role_code"] in ALL else p["id"])
        wait = designobj.pending(conn) if p["role_code"] in ALL else []
    mine = sum(float(r["units"]) for r in rows if r["status"] == "active" and r["person_id"] == p["id"]) \
        + sum(float(x["units"]) for x in extras if x["person_id"] == p["id"])
    nosize = sum(1 for r in rows if r["status"] == "active" and not r["size"])
    return {"month": f"{start:%Y-%m}", "rows": rows, "extras": extras, "wait": wait, "mine": mine, "nosize": nosize, "sizes": {z: unit_of(v, z) for z in SIZES}, "norm": v.get("pay.design.norm_units"),
            "unit_over": v.get("pay.design.unit_over") if units_paid(v, f"{start:%Y-%m}") else None, "can_cancel": p["role_code"] == "head",
            "no_bx": p["role_code"] in DESIGNERS and not p.get("bitrix_user_id")}


class CancelIn(BaseModel):
    reason: str = Field(min_length=3, max_length=300)


@router.post("/design/units/{deal_id}/cancel")
def unit_cancel(deal_id: int, b: CancelIn, p: dict = Depends(active)):
    if p["role_code"] != "head":
        raise HTTPException(403, "Снимает единицу только HEAD")
    with db.pool.connection() as conn, conn.transaction():
        if not conn.execute("UPDATE design_units SET status='cancelled', reason=%s WHERE deal_id=%s AND status='active' RETURNING deal_id",
                            (b.reason, deal_id)).fetchone():
            raise HTTPException(409, "Единицы нет или уже снята")
        db.audit(conn, p["id"], "design_unit_cancel", "design_units", deal_id, {"reason": b.reason})
    return {"ok": True}


# ---------- каталог референсов ----------

class CatalogIn(BaseModel):
    title: str = Field(min_length=2, max_length=120)
    style: str | None = Field(default=None, max_length=120)
    url: str | None = Field(default=None, max_length=500)
    works: int | None = Field(default=None, ge=0, le=10000)   # сколько работ внутри (HEAD 11.11)
    authors: list[int] = Field(min_length=1, max_length=2)


def _authors_ok(conn, ids: list[int]):
    ok = conn.execute("SELECT count(*) AS n FROM people WHERE id = ANY(%s) AND role_code = ANY(%s) AND status='active'",
                      (ids, sorted(DESIGNERS))).fetchone()["n"]
    if ok != len(set(ids)):
        raise HTTPException(400, "Исполнители — один или два дизайнера")


@router.get("/design/catalogs")
def catalogs(p: dict = Depends(active)):
    need(p)
    with db.pool.connection() as conn:
        v = consts.latest(conn)
        rows = conn.execute("""SELECT c.*, (SELECT array_agg(full_name ORDER BY full_name) FROM people WHERE id = ANY(c.authors)) AS author_names
                               FROM design_catalogs c WHERE c.status <> 'cancelled' ORDER BY c.id DESC""").fetchall()
    return {"rows": rows, "amount": v.get("pay.design.catalog"), "is_head": p["role_code"] == "head"}


@router.post("/design/catalogs")
def catalog_add(b: CatalogIn, p: dict = Depends(active)):
    if p["role_code"] not in DESIGNERS:
        raise HTTPException(403, "Каталог заводит дизайнер")
    with db.pool.connection() as conn, conn.transaction():
        _authors_ok(conn, b.authors)
        row = conn.execute("""INSERT INTO design_catalogs (title, style, url, works, authors, created_by) VALUES (%s,%s,%s,%s,%s,%s) RETURNING *""",
                           (b.title.strip(), b.style, b.url, b.works, sorted(set(b.authors)), p["id"])).fetchone()
        db.audit(conn, p["id"], "catalog_add", "design_catalogs", row["id"], b.model_dump())
        return row


@router.post("/design/catalogs/{cid}")
def catalog_edit(cid: int, b: CatalogIn, p: dict = Depends(active)):
    with db.pool.connection() as conn, conn.transaction():
        c = conn.execute("SELECT * FROM design_catalogs WHERE id=%s FOR UPDATE", (cid,)).fetchone()
        if not c or (p["id"] not in c["authors"] and p["id"] != c["created_by"]):
            raise HTTPException(403, "Править может исполнитель каталога")
        if c["status"] not in ("draft", "returned"):
            raise HTTPException(409, "Каталог уже у HEAD или утверждён")
        _authors_ok(conn, b.authors)
        conn.execute("UPDATE design_catalogs SET title=%s, style=%s, url=%s, works=%s, authors=%s WHERE id=%s",
                     (b.title.strip(), b.style, b.url, b.works, sorted(set(b.authors)), cid))
        db.audit(conn, p["id"], "catalog_edit", "design_catalogs", cid, b.model_dump())
    return {"ok": True}


@router.post("/design/catalogs/{cid}/send")
def catalog_send(cid: int, p: dict = Depends(active)):
    with db.pool.connection() as conn, conn.transaction():
        c = conn.execute("SELECT * FROM design_catalogs WHERE id=%s FOR UPDATE", (cid,)).fetchone()
        if not c or (p["id"] not in c["authors"] and p["id"] != c["created_by"]):
            raise HTTPException(403, "Отправляет исполнитель каталога")
        if c["status"] not in ("draft", "returned"):
            raise HTTPException(409, "Каталог уже отправлен")
        if not (c["url"] or "").strip():
            raise HTTPException(409, "Добавьте ссылку на папку или рефборд")
        if not c.get("works"):
            raise HTTPException(409, "Укажите, сколько работ в каталоге")
        conn.execute("UPDATE design_catalogs SET status='sent', sent_at=now() WHERE id=%s", (cid,))
        db.audit(conn, p["id"], "catalog_send", "design_catalogs", cid)
        head = conn.execute("SELECT tg_id FROM people WHERE role_code='head' AND status='active' ORDER BY id LIMIT 1").fetchone()
    try:
        from . import notify
        if head and head.get("tg_id"):
            notify.SEND(head["tg_id"], f"Каталог референсов «{c['title']}» на утверждение. Приложение → «Дизайн» → «Каталоги».")
    except Exception as e:  # noqa: BLE001
        print("catalog notify:", e)
    return {"ok": True}


class DecideIn(BaseModel):
    approve: bool
    comment: str | None = Field(default=None, max_length=500)


@router.post("/design/catalogs/{cid}/decide")
def catalog_decide(cid: int, b: DecideIn, p: dict = Depends(active)):
    if p["role_code"] != "head":
        raise HTTPException(403, "Утверждает HEAD")
    if not b.approve and not (b.comment or "").strip():
        raise HTTPException(400, "Напишите, что поправить")
    with db.pool.connection() as conn, conn.transaction():
        c = conn.execute("SELECT * FROM design_catalogs WHERE id=%s FOR UPDATE", (cid,)).fetchone()
        if not c or c["status"] != "sent":
            raise HTTPException(409, "Каталог не ждёт решения")
        conn.execute("UPDATE design_catalogs SET status=%s, comment=%s, decided_by=%s, decided_at=now() WHERE id=%s",
                     ("approved" if b.approve else "returned", b.comment, p["id"], cid))
        db.audit(conn, p["id"], "catalog_" + ("approved" if b.approve else "returned"), "design_catalogs", cid, b.model_dump())
    return {"ok": True}


@router.post("/design/catalogs/{cid}/comment-archive")
def catalog_comment_archive(cid: int, p: dict = Depends(active)):
    """Убрать старое замечание HEAD (Глеб 01.12): не удаляем — переносим в архив каталога (comment_archive)."""
    with db.pool.connection() as conn, conn.transaction():
        c = conn.execute("SELECT * FROM design_catalogs WHERE id=%s FOR UPDATE", (cid,)).fetchone()
        if not c or (p["role_code"] != "head" and p["id"] not in c["authors"] and p["id"] != c["created_by"]):
            raise HTTPException(403, "Убирает исполнитель каталога или HEAD")
        if not (c["comment"] or "").strip():
            return {"ok": True}
        if c["status"] == "returned" and p["role_code"] != "head":
            raise HTTPException(409, "Сначала поправьте и отправьте HEAD — потом замечание можно убрать")
        item = {"text": c["comment"], "at": c["decided_at"].isoformat() if c.get("decided_at") else None,
                "archived_by": p["full_name"], "archived_at": datetime.now().isoformat(timespec="seconds")}
        conn.execute("UPDATE design_catalogs SET comment=NULL, comment_archive = comment_archive || %s::jsonb WHERE id=%s",
                     (json.dumps([item], ensure_ascii=False), cid))
        db.audit(conn, p["id"], "catalog_comment_archive", "design_catalogs", cid, item)
    return {"ok": True}


def accruals(conn, v: dict, start: datetime, end: datetime) -> tuple[dict, dict, list]:
    """Для ФОТ месяца: {person_id: единиц}, {person_id: [(сумма, текст, id)]} по каталогам, предупреждения."""
    units_by = {r["person_id"]: float(r["s"]) for r in conn.execute(
        f"""SELECT coalesce(s.person_id, u.person_id) AS person_id, sum(u.units * coalesce(s.share, 1)) AS s FROM design_units u {UNIT_JOIN}
            WHERE u.status='active' AND coalesce(s.person_id, u.person_id) IS NOT NULL
              AND u.approved_at >= %s AND u.approved_at < %s GROUP BY 1""", (start, end)).fetchall()}
    for r in conn.execute("""SELECT person_id, sum(units) AS s FROM design_extras WHERE status='approved'
                             AND decided_at >= %s AND decided_at < %s GROUP BY person_id""", (start, end)).fetchall():
        units_by[r["person_id"]] = units_by.get(r["person_id"], 0) + float(r["s"])   # дизайн и докидки из карточки проекта (HEAD 14.11)
    cat_by: dict = {}
    warn = []
    amount = v.get("pay.design.catalog") or 0
    for c in conn.execute("SELECT * FROM design_catalogs WHERE status='approved' AND decided_at >= %s AND decided_at < %s",
                          (start, end)).fetchall():
        if not amount:
            warn.append("каталог референсов: нет pay.design.catalog в «Значениях»")
            break
        share = round(amount / len(c["authors"]), 2)
        for a in c["authors"]:
            cat_by.setdefault(a, []).append((share, f"каталог «{c['title']}»" + (" (пополам)" if len(c["authors"]) > 1 else ""), str(c["id"])))
    return units_by, cat_by, warn
