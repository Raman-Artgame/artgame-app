"""«Площадки» маркетинга (HEAD 03.12.2026: «Да, всё по плану»).

HEAD: «добавить отдел Threads, OLX… у Кристины и у ребят SMM — определённый доступ, а у меня — вообще всё. И доски
объявлений, и карты». «Проебал вспышку, объявления сейчас неактивные… раз в неделю или раз в 2 недели чёткое время…
всё в одном месте, все напоминания приходили».

  • Площадки (mkt_platforms): Instagram, Threads, TikTok, YouTube, OLX, Market.kz, Авито, 2ГИС, Google и Яндекс Карты.
  • Доступ: у маркетолога свой список (people.mkt_places), HEAD видит всё и раздаёт в «Площадках» → «Доступы».
  • Объявления и карточки (mkt_listings): ссылка, город, «активно до», кодовое слово. «Продлил» сдвигает срок на
    renew_days площадки. За 3 и за 1 день до срока и после него — «горит» в бот владельцу и HEAD, каждый день, пока
    не продлят или не уберут. Сами ничего не продлеваем и не платим.
  • Проверка статуса без API: Claude на сервере раз в день открывает кабинеты через браузер (HEAD один раз входит)
    и пишет итог через `python -m artgame.mktplaces todo|set` (check_status). Не смог — пункт «проверь руками».
  • «Час площадок»: HEAD выбирает день, час и раз в 1 или 2 недели. В это время HEAD и владельцам — одна карточка:
    что истекает за неделю, что неактивно, что без заявок 30 дней (убрать или обновить), каких площадок нет совсем.
"""
import json
import sys
from datetime import date, datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from . import db, notify
from .work import active

router = APIRouter(prefix="/api")
TZ = notify.TZ
HOUR_DEF = {"dow": 1, "hour": 10, "every": 1}       # понедельник 10:00, каждую неделю — пока HEAD не выбрал своё
WARN = (3, 1)                                       # «горит» за столько дней до срока


def _get(conn, key, dflt):
    r = conn.execute("SELECT value FROM mkt_settings WHERE key=%s", (key,)).fetchone()
    try:
        return json.loads(r["value"]) if r else dflt
    except ValueError:
        return dflt


def _put(conn, key, val):
    conn.execute("INSERT INTO mkt_settings (key, value) VALUES (%s,%s) ON CONFLICT (key) DO UPDATE SET value=EXCLUDED.value",
                 (key, json.dumps(val, ensure_ascii=False)))


def mine(p: dict) -> set | None:
    """None — видит всё (HEAD)."""
    if p["role_code"] == "head":
        return None
    if p["role_code"] != "marketer":
        raise HTTPException(403, "площадки — у маркетинга и HEAD")
    return set(p.get("mkt_places") or [])


def _can(p: dict, platform: str):
    m = mine(p)
    if m is not None and platform not in m:
        raise HTTPException(403, "эта площадка не ваша — доступ даёт HEAD")


def days_left(r: dict, today: date) -> int | None:
    return (r["active_until"] - today).days if r.get("active_until") else None


def _state(r: dict, today: date) -> str:
    """hot — горит (≤ 3 дней или истекло), off — неактивно/на паузе/проверка нашла выключенным, ok."""
    if r["status"] in ("expired", "paused") or r.get("check_status") == "inactive":
        return "off"
    d = days_left(r, today)
    if d is not None and d < 0:
        return "off"
    if d is not None and d <= WARN[0]:
        return "hot"
    return "ok"


@router.get("/mkt/places")
def places(p: dict = Depends(active)):
    m = mine(p)
    today = date.today()
    with db.pool.connection() as conn:
        plats = [x for x in conn.execute("SELECT * FROM mkt_platforms WHERE active ORDER BY sort").fetchall() if m is None or x["key"] in m]
        keys = [x["key"] for x in plats]
        rows = conn.execute("""SELECT l.*, pe.full_name AS owner,
                                      (SELECT count(*) FROM mkt_lead_src s JOIN mkt_posts mp ON mp.id=s.post_id
                                       WHERE l.code IS NOT NULL AND lower(mp.code)=lower(l.code)) AS leads
                               FROM mkt_listings l LEFT JOIN people pe ON pe.id=l.owner_id
                               WHERE l.status<>'removed' AND l.platform = ANY(%s) ORDER BY l.phones DESC NULLS LAST, l.active_until NULLS LAST, l.id""", (keys,)).fetchall()
        hour = _get(conn, "places_hour", HOUR_DEF)
        team = conn.execute("""SELECT id, full_name, mkt_job, mkt_places FROM people WHERE status='active' AND role_code='marketer'
                               ORDER BY full_name""").fetchall() if m is None else []
    items = [{**r, "state": _state(r, today), "left": days_left(r, today)} for r in rows]
    out = [{**x, "items": [i for i in items if i["platform"] == x["key"]]} for x in plats]
    for x in out:
        x["hot"] = sum(i["state"] == "hot" for i in x["items"])
        x["off"] = sum(i["state"] == "off" for i in x["items"])
    return {"platforms": out, "hour": hour, "head": m is None, "team": team,
            "hot": sum(x["hot"] for x in out), "off": sum(x["off"] for x in out)}


class ListingIn(BaseModel):
    platform: str
    title: str = Field(min_length=2, max_length=200)
    url: str | None = Field(default=None, max_length=500)
    city: str | None = Field(default=None, max_length=60)
    active_until: date | None = None
    owner_id: int | None = None
    code: str | None = Field(default=None, max_length=30)
    note: str | None = Field(default=None, max_length=1000)


@router.post("/mkt/places/listings")
def listing_add(b: ListingIn, p: dict = Depends(active)):
    return listing_save(None, b, p)


@router.post("/mkt/places/listings/{lid}")
def listing_save(lid: int | None, b: ListingIn, p: dict = Depends(active)):
    _can(p, b.platform)
    if b.url and not b.url.startswith(("http://", "https://")):
        raise HTTPException(400, "ссылка должна начинаться с https://")
    from .mktsrc import norm
    code = norm(b.code) if b.code and b.code.strip() else None
    with db.pool.connection() as conn, conn.transaction():
        if not conn.execute("SELECT 1 FROM mkt_platforms WHERE key=%s", (b.platform,)).fetchone():
            raise HTTPException(400, "нет такой площадки")
        args = (b.platform, b.title.strip(), b.url, b.city, b.active_until, b.owner_id or p["id"], code, b.note)
        if lid:
            old = conn.execute("SELECT platform FROM mkt_listings WHERE id=%s", (lid,)).fetchone()
            if not old:
                raise HTTPException(404)
            _can(p, old["platform"])
            conn.execute("""UPDATE mkt_listings SET platform=%s, title=%s, url=%s, city=%s, active_until=%s, owner_id=%s, code=%s, note=%s,
                            status=CASE WHEN status='expired' AND %s::date >= current_date THEN 'active' ELSE status END, updated_at=now()
                            WHERE id=%s""", (*args, b.active_until, lid))
        else:
            lid = conn.execute("""INSERT INTO mkt_listings (platform, title, url, city, active_until, owner_id, code, note, created_by)
                                  VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id""", (*args, p["id"])).fetchone()["id"]
        db.audit(conn, p["id"], "mkt_listing_save", "mkt_listings", lid, {"platform": b.platform, "until": str(b.active_until)})
    return {"id": lid}


def renew(conn, lid: int, by: int | None) -> date | None:
    r = conn.execute("""SELECT l.*, pl.renew_days FROM mkt_listings l JOIN mkt_platforms pl ON pl.key=l.platform WHERE l.id=%s FOR UPDATE""",
                     (lid,)).fetchone()
    if not r:
        raise HTTPException(404)
    until = date.today() + timedelta(days=r["renew_days"]) if r["renew_days"] else None
    conn.execute("""UPDATE mkt_listings SET status='active', active_until=%s, renewed_at=now(), check_status=NULL, updated_at=now()
                    WHERE id=%s""", (until, lid))
    db.audit(conn, by, "mkt_listing_renew", "mkt_listings", lid, {"until": str(until)})
    return until


class StatusIn(BaseModel):
    status: str


@router.post("/mkt/places/listings/{lid}/renewed")
def listing_renewed(lid: int, p: dict = Depends(active)):
    with db.pool.connection() as conn, conn.transaction():
        r = conn.execute("SELECT platform FROM mkt_listings WHERE id=%s", (lid,)).fetchone()
        if not r:
            raise HTTPException(404)
        _can(p, r["platform"])
        return {"until": renew(conn, lid, p["id"])}


@router.post("/mkt/places/listings/{lid}/status")
def listing_status(lid: int, b: StatusIn, p: dict = Depends(active)):
    if b.status not in ("active", "paused", "expired", "removed"):
        raise HTTPException(400)
    with db.pool.connection() as conn, conn.transaction():
        r = conn.execute("SELECT platform FROM mkt_listings WHERE id=%s", (lid,)).fetchone()
        if not r:
            raise HTTPException(404)
        _can(p, r["platform"])
        conn.execute("UPDATE mkt_listings SET status=%s, updated_at=now() WHERE id=%s", (b.status, lid))   # «убрать» — не удаляем, статус
        db.audit(conn, p["id"], "mkt_listing_status", "mkt_listings", lid, {"status": b.status})
    return {"ok": True}


class StatRow(BaseModel):
    ext_id: str = Field(min_length=1, max_length=40)
    title: str = Field(min_length=2, max_length=200)
    city: str | None = Field(default=None, max_length=60)
    url: str | None = Field(default=None, max_length=500)
    status: str = "active"                 # active | paused | expired — как в кабинете площадки
    views: int = Field(default=0, ge=0)
    phones: int = Field(default=0, ge=0)
    msgs: int = Field(default=0, ge=0)
    favs: int = Field(default=0, ge=0)
    promo: str | None = Field(default=None, max_length=80)
    promo_cost: float | None = Field(default=None, ge=0)


class ImportIn(BaseModel):
    platform: str
    rows: list[StatRow] = Field(max_length=500)


def stat_import(conn, platform: str, rows: list[StatRow], by: int | None) -> dict:
    """Цифры из кабинета площадки: по ext_id обновляем, нового — заводим. Срок «активно до», кодовое слово и владельца не трогаем."""
    new = upd = 0
    for r in rows:
        st = r.status if r.status in ("active", "paused", "expired") else "expired"
        old = conn.execute("SELECT id FROM mkt_listings WHERE platform=%s AND ext_id=%s", (platform, r.ext_id)).fetchone()
        vals = (r.views, r.phones, r.msgs, r.favs, r.promo, r.promo_cost)
        if old:
            conn.execute("""UPDATE mkt_listings SET title=%s, city=coalesce(%s, city), url=coalesce(%s, url), status=%s,
                            views=%s, phones=%s, msgs=%s, favs=%s, promo=coalesce(%s, promo), promo_cost=coalesce(%s, promo_cost),
                            stats_at=now(), updated_at=now() WHERE id=%s""", (r.title, r.city, r.url, st, *vals, old["id"]))
            upd += 1
        else:
            conn.execute("""INSERT INTO mkt_listings (platform, title, url, city, status, ext_id, views, phones, msgs, favs, promo, promo_cost,
                                                     stats_at, owner_id, created_by)
                            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,now(),%s,%s)""",
                         (platform, r.title, r.url, r.city, st, r.ext_id, *vals, by, by))
            new += 1
    db.audit(conn, by, "mkt_listing_import", "mkt_platforms", None, {"platform": platform, "new": new, "upd": upd})
    return {"new": new, "updated": upd}


@router.post("/mkt/places/import")
def listing_import(b: ImportIn, p: dict = Depends(active)):
    _can(p, b.platform)
    with db.pool.connection() as conn, conn.transaction():
        if not conn.execute("SELECT 1 FROM mkt_platforms WHERE key=%s", (b.platform,)).fetchone():
            raise HTTPException(400, "нет такой площадки")
        return stat_import(conn, b.platform, b.rows, p["id"])


class HourIn(BaseModel):
    dow: int = Field(ge=1, le=7)          # 1 — понедельник
    hour: int = Field(ge=7, le=21)
    every: int = Field(ge=1, le=2)        # раз в 1 или 2 недели


@router.post("/mkt/places/hour")
def hour_set(b: HourIn, p: dict = Depends(active)):
    if p["role_code"] != "head":
        raise HTTPException(403, "время часа площадок выбирает HEAD")
    with db.pool.connection() as conn:
        _put(conn, "places_hour", b.model_dump())
        db.audit(conn, p["id"], "mkt_places_hour", data=b.model_dump())
    return {"ok": True}


class AccessIn(BaseModel):
    places: list[str] = Field(default_factory=list, max_length=30)


@router.post("/mkt/places/access/{person_id}")
def access_set(person_id: int, b: AccessIn, p: dict = Depends(active)):
    if p["role_code"] != "head":
        raise HTTPException(403, "доступы раздаёт HEAD")
    with db.pool.connection() as conn, conn.transaction():
        ok = {r["key"] for r in conn.execute("SELECT key FROM mkt_platforms")}
        bad = [x for x in b.places if x not in ok]
        if bad:
            raise HTTPException(400, f"нет площадки: {', '.join(bad)}")
        r = conn.execute("UPDATE people SET mkt_places=%s WHERE id=%s AND role_code='marketer' RETURNING id", (sorted(set(b.places)), person_id)).fetchone()
        if not r:
            raise HTTPException(404, "нет такого человека в маркетинге")
        db.audit(conn, p["id"], "mkt_places_access", "people", person_id, {"places": b.places})
    return {"ok": True}


# ---------- бот: «горит», кнопка «Продлил», час площадок ----------
def _heads(conn):
    return conn.execute("SELECT id, tg_id FROM people WHERE status='active' AND role_code='head' AND tg_id IS NOT NULL").fetchall()


def _once(conn, pid: int, key: str) -> bool:
    return bool(conn.execute("INSERT INTO notices (person_id, key) VALUES (%s,%s) ON CONFLICT DO NOTHING RETURNING person_id", (pid, key)).fetchone())


def hot(now: datetime | None = None) -> int:
    """Каждый день (из notify): истекает за 3/1 день или уже истекло/неактивно — владельцу и HEAD, пока не продлят."""
    now = (now or datetime.now(timezone.utc)).astimezone(TZ)
    if not notify.HOURS[0] <= now.hour < notify.HOURS[1]:
        return 0
    today, sent = now.date(), 0
    with db.pool.connection() as conn, conn.transaction():
        rows = conn.execute("""SELECT l.*, pl.title AS ptitle, pe.tg_id AS owner_tg, pe.id AS oid FROM mkt_listings l
                               JOIN mkt_platforms pl ON pl.key=l.platform LEFT JOIN people pe ON pe.id=l.owner_id AND pe.status='active'
                               WHERE l.status IN ('active','expired','paused') AND (l.active_until <= %s OR l.check_status='inactive')""",
                            (today + timedelta(days=WARN[0]),)).fetchall()
        for r in rows:
            d = days_left(r, today)
            if r["status"] == "active" and d is not None and d < 0:
                conn.execute("UPDATE mkt_listings SET status='expired', updated_at=now() WHERE id=%s", (r["id"],))
            if r["check_status"] != "inactive" and d is not None and 0 <= d and d not in (*WARN, 0):
                continue    # между 3 и 1 днём не дёргаем каждый день
            when = ("истекло" if d is not None and d < 0 else "гаснет сегодня" if d == 0 else f"гаснет через {d} дн." if d is not None
                    else "неактивно по проверке")
            text = f"🔥 {r['ptitle']}: «{r['title']}» — {when}{(', ' + r['city']) if r['city'] else ''}."
            rows_b = [[{"text": "✅ Продлил", "callback_data": f"pl_ok_{r['id']}"}, {"text": "Убрать", "callback_data": f"pl_rm_{r['id']}"}]]
            if r["url"]:
                rows_b.append([{"text": "Открыть объявление", "url": r["url"]}])
            for pid, tg in {(h["id"], h["tg_id"]) for h in _heads(conn)} | ({(r["oid"], r["owner_tg"])} if r["owner_tg"] else set()):
                if _once(conn, pid, f"pl_hot:{r['id']}:{today}"):
                    try:
                        notify.SEND(tg, text, rows_b)
                        sent += 1
                    except Exception as ex:  # noqa: BLE001
                        print("places hot:", str(ex)[:120])
    return sent


def on_button(chat_id: int, data: str):
    if not (data or "").startswith(("pl_ok_", "pl_rm_")) or not data[6:].isdigit():
        return None
    lid = int(data[6:])
    with db.pool.connection() as conn, conn.transaction():
        me = conn.execute("SELECT * FROM people WHERE tg_id=%s AND status='active'", (chat_id,)).fetchone()
        r = conn.execute("SELECT platform FROM mkt_listings WHERE id=%s", (lid,)).fetchone()
        if not me or not r:
            return ("Не нашли объявление", None)
        try:
            _can(me, r["platform"])
        except HTTPException:
            return ("Эта площадка не ваша", None)
        if data.startswith("pl_rm_"):
            conn.execute("UPDATE mkt_listings SET status='removed', updated_at=now() WHERE id=%s", (lid,))
            db.audit(conn, me["id"], "mkt_listing_status", "mkt_listings", lid, {"status": "removed"})
            return ("Убрали из списка", None)
        until = renew(conn, lid, me["id"])
    return (f"Отметили: активно до {until:%d.%m}" if until else "Отметили: активно", None)


def review(conn, today: date) -> list[str]:
    """Разбор для часа площадок: что истекает, что неактивно, что без заявок, каких площадок нет."""
    rows = conn.execute("""SELECT l.*, pl.title AS ptitle,
                                  (SELECT count(*) FROM mkt_lead_src s JOIN mkt_posts mp ON mp.id=s.post_id
                                   WHERE l.code IS NOT NULL AND lower(mp.code)=lower(l.code) AND s.at >= now() - interval '30 days') AS leads30
                           FROM mkt_listings l JOIN mkt_platforms pl ON pl.key=l.platform WHERE l.status<>'removed'""").fetchall()
    out = []
    soon = [r for r in rows if r["status"] == "active" and r["active_until"] and 0 <= (r["active_until"] - today).days <= 7]
    off = [r for r in rows if _state(r, today) == "off"]
    if soon:
        out.append("⏳ Истекает за неделю: " + "; ".join(f"{r['ptitle']} «{r['title']}» {r['active_until']:%d.%m}" for r in soon))
    if off:
        off.sort(key=lambda r: -(r.get("phones") or 0))    # сверху — те, что давали звонки
        more = f" и ещё {len(off) - 8}" if len(off) > 8 else ""
        out.append("⛔ Неактивно: " + "; ".join(f"{r['ptitle']} «{r['title']}»" + (f" (☎ {r['phones']})" if r.get("phones") else "")
                                             for r in off[:8]) + more + " — продлить или убрать")
    old = [r for r in rows if r["status"] == "active" and r["code"] and not r["leads30"] and r["created_at"] < datetime.now(timezone.utc) - timedelta(days=30)]
    if old:
        out.append("🤷 Без заявок 30 дней: " + "; ".join(f"{r['ptitle']} «{r['title']}»" for r in old) + " — обновить фото и текст или убрать")
    nocode = [r for r in rows if r["status"] == "active" and not r["code"]]
    if nocode:
        out.append(f"🔑 Без кодового слова: {len(nocode)} — не видно, приносят ли заявки")
    have = {r["platform"] for r in rows}
    miss = [x["title"] for x in conn.execute("SELECT key, title FROM mkt_platforms WHERE active AND kind IN ('board','map') ORDER BY sort") if x["key"] not in have]
    if miss:
        out.append("➕ Нас нет на: " + ", ".join(miss))
    unchecked = [r for r in rows if r["platform"] not in ("instagram", "threads") and (not r["checked_at"] or r["check_status"] == "error")]
    if unchecked:
        out.append("👀 Проверь руками (сервер не смог посмотреть): " + "; ".join(f"{r['ptitle']} «{r['title']}»" for r in unchecked[:8]))
    return out


def hour_tick(now: datetime | None = None) -> int:
    """Из notify каждый запуск: если сейчас день и час HEAD (и нужная неделя) — одна карточка HEAD и владельцам."""
    now = (now or datetime.now(timezone.utc)).astimezone(TZ)
    sent = 0
    with db.pool.connection() as conn, conn.transaction():
        h = _get(conn, "places_hour", HOUR_DEF)
        if now.isoweekday() != h["dow"] or now.hour < h["hour"] or (h.get("every", 1) == 2 and now.isocalendar()[1] % 2):
            return 0
        lines = review(conn, now.date()) or ["Всё активно, сроки в порядке. Загляни в «Площадки», если есть новые работы для объявлений."]
        text = f"🗺 Час площадок ({now:%d.%m}, {h['hour']}:00)\n\n" + "\n\n".join(lines)
        rows = [[{"text": "Открыть «Площадки»", "web_app": {"url": notify.settings.public_origin.rstrip('/') + '/'}}]]
        who = {(x["id"], x["tg_id"]) for x in _heads(conn)} | {(x["id"], x["tg_id"]) for x in conn.execute(
            """SELECT DISTINCT pe.id, pe.tg_id FROM mkt_listings l JOIN people pe ON pe.id=l.owner_id
               WHERE l.status<>'removed' AND pe.status='active' AND pe.tg_id IS NOT NULL AND pe.role_code<>'head'""")}
        for pid, tg in who:
            if _once(conn, pid, f"pl_hour:{now.date()}"):
                try:
                    notify.SEND(tg, text, rows)
                    sent += 1
                except Exception as ex:  # noqa: BLE001
                    print("places hour:", str(ex)[:120])
    return sent


# ---------- проверка Claude на сервере (браузер): что проверить и куда записать ----------
def todo() -> list[dict]:
    with db.pool.connection() as conn:
        return conn.execute("""SELECT l.id, l.platform, pl.title AS ptitle, pl.url AS cabinet, l.title, l.url, l.active_until
                               FROM mkt_listings l JOIN mkt_platforms pl ON pl.key=l.platform
                               WHERE l.status IN ('active','paused','expired') AND pl.kind IN ('board','map')
                               ORDER BY l.platform, l.id""").fetchall()


def set_check(lid: int, status: str, note: str = "", until: date | None = None) -> None:
    if status not in ("active", "inactive", "error"):
        raise ValueError("status: active | inactive | error")
    with db.pool.connection() as conn:
        conn.execute("""UPDATE mkt_listings SET check_status=%s, check_note=%s, checked_at=now(),
                        active_until=coalesce(%s, active_until), updated_at=now() WHERE id=%s""", (status, note[:500], until, lid))
        db.audit(conn, None, "mkt_listing_check", "mkt_listings", lid, {"status": status, "note": note[:200]})


if __name__ == "__main__":   # python -m artgame.mktplaces todo | set <id> <active|inactive|error> [до ГГГГ-ММ-ДД] [заметка]
    db.open_pool()
    if sys.argv[1:2] == ["todo"]:
        print(json.dumps(todo(), ensure_ascii=False, default=str, indent=1))
    elif sys.argv[1:2] == ["set"] and len(sys.argv) >= 4:
        a = sys.argv[4:]
        u = date.fromisoformat(a[0]) if a and len(a[0]) == 10 and a[0][4] == "-" else None
        set_check(int(sys.argv[2]), sys.argv[3], " ".join(a[1:] if u else a), u)
        print("ok")
    else:
        print(__doc__)
