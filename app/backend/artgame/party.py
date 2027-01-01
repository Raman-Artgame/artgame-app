"""Праздник команды — красный баннер с таймером на самом верху приложения (HEAD 04.12.2026: день рождения ARTGAME 15.12).

- Видят только приглашённые; закрыть нельзя; после hide_at баннер пропадает сам.
- Адрес до address_open_at сервер не отдаёт вовсе (не подсмотреть) — вместо него «Адрес откроется …».
- Кто приглашён: активные сотрудники (и HEAD), кроме основной роли из skip_roles («Саппорт»),
  плюс add_ids (Аля Буторина, Индира), минус drop_ids. Гости пробного дня и тестовые (tg_id <= 0) — не приглашены.
- Бот (HEAD 15.12 00:55: «всем в бот написать время, адрес — в приложении»): один раз, когда открылся адрес
  (address_open_at), каждому приглашённому — время сбора и «адрес в приложении» с кнопкой. Ключ в notices: party:<id>.
"""
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from . import db
from .deps import current_person, require_head

router = APIRouter(prefix="/api/party")

INVITED = """SELECT pe.id, pe.full_name, pe.role_code, r.title AS role_title,
                    (pe.id = ANY(t.add_ids)) AS added, (pe.id = ANY(t.drop_ids)) AS dropped,
                    (pe.role_code = ANY(t.skip_roles)) AS skipped
             FROM people pe LEFT JOIN roles r ON r.code = pe.role_code, team_party t
             WHERE t.id = %s AND pe.status = 'active' AND pe.tg_id > 0
               AND (pe.guest_until IS NULL OR pe.guest_until < (now() AT TIME ZONE 'Asia/Almaty')::date OR pe.id = ANY(t.add_ids))"""


def _current(conn):
    return conn.execute("""SELECT * FROM team_party WHERE status='active' AND hide_at > now()
                           ORDER BY starts_at LIMIT 1""").fetchone()


def _people(conn, pid: int) -> list[dict]:
    rows = conn.execute(INVITED + " ORDER BY r.level NULLS LAST, r.title, pe.full_name", (pid,)).fetchall()
    for x in rows:
        x["invited"] = not x["dropped"] and (x["added"] or not x["skipped"])
    return rows


def invited(conn, t: dict, person_id: int) -> bool:
    return any(x["id"] == person_id and x["invited"] for x in _people(conn, t["id"]))


def _public(t: dict, now: datetime) -> dict:
    open_ = now >= t["address_open_at"]
    return {"id": t["id"], "title": t["title"], "starts_at": t["starts_at"], "address_open_at": t["address_open_at"],
            "hide_at": t["hide_at"], "lead": t["lead"], "dress": t["dress"], "gift": t["gift"],
            "address": t["address"] if open_ else "", "map_url": t["map_url"] if open_ else "", "address_open": open_, "now": now}


@router.get("")
def mine(p: dict = Depends(current_person)):
    """Баннер для меня: null — не приглашён или праздник прошёл."""
    now = datetime.now(timezone.utc)
    with db.pool.connection() as conn:
        t = _current(conn)
        if not t or not invited(conn, t, p["id"]):
            return None
        out = _public(t, now)
        if p["role_code"] == "head" and not p.get("_view_as"):
            out["can_edit"] = True
    return out


@router.get("/admin")
def admin(p: dict = Depends(require_head)):
    """HEAD: всё о празднике (адрес — даже до открытия) и список людей с отметкой «приглашён»."""
    with db.pool.connection() as conn:
        t = _current(conn)
        if not t:
            raise HTTPException(404, "праздника нет")
        people = _people(conn, t["id"])
    return {"party": {k: t[k] for k in ("id", "title", "starts_at", "address_open_at", "hide_at", "address", "map_url", "lead", "dress", "gift")},
            "people": people, "count": sum(1 for x in people if x["invited"])}


class PartyIn(BaseModel):
    title: str | None = Field(default=None, min_length=2, max_length=80)
    lead: str | None = Field(default=None, max_length=300)
    address: str | None = Field(default=None, max_length=300)
    map_url: str | None = Field(default=None, max_length=500, pattern=r"^(https://\S+)?$")
    dress: str | None = Field(default=None, max_length=200)
    gift: str | None = Field(default=None, max_length=200)


@router.post("/{pid}")
def edit(pid: int, b: PartyIn, p: dict = Depends(require_head)):
    if p.get("_view_as"):
        raise HTTPException(403, "смотришь как сотрудник — правка закрыта")
    sets = {k: v.strip() for k, v in b.model_dump().items() if v is not None}
    if not sets:
        return {"ok": True}
    with db.pool.connection() as conn, conn.transaction():
        cols = ", ".join(f"{k}=%s" for k in sets)
        row = conn.execute(f"UPDATE team_party SET {cols}, updated_by=%s, updated_at=now() WHERE id=%s RETURNING id",
                           (*sets.values(), p["id"], pid)).fetchone()
        if not row:
            raise HTTPException(404, "праздника нет")
        db.audit(conn, p["id"], "party_edit", "team_party", pid, sets)
    return {"ok": True}


class WhoIn(BaseModel):
    person_id: int
    invited: bool


@router.post("/{pid}/who")
def who(pid: int, b: WhoIn, p: dict = Depends(require_head)):
    """HEAD отмечает человека «зовём / не зовём» поверх правила «все, кроме саппортов»."""
    if p.get("_view_as"):
        raise HTTPException(403, "смотришь как сотрудник — правка закрыта")
    with db.pool.connection() as conn, conn.transaction():
        if b.invited:
            row = conn.execute("""UPDATE team_party SET add_ids = array_append(array_remove(add_ids, %s), %s),
                                  drop_ids = array_remove(drop_ids, %s), updated_by=%s, updated_at=now() WHERE id=%s RETURNING id""",
                               (b.person_id, b.person_id, b.person_id, p["id"], pid)).fetchone()
        else:
            row = conn.execute("""UPDATE team_party SET drop_ids = array_append(array_remove(drop_ids, %s), %s),
                                  add_ids = array_remove(add_ids, %s), updated_by=%s, updated_at=now() WHERE id=%s RETURNING id""",
                               (b.person_id, b.person_id, b.person_id, p["id"], pid)).fetchone()
        if not row:
            raise HTTPException(404, "праздника нет")
        db.audit(conn, p["id"], "party_who", "team_party", pid, {"person_id": b.person_id, "invited": b.invited})
        people = _people(conn, pid)
    return {"people": people, "count": sum(1 for x in people if x["invited"])}


def bot_tick(send, now: datetime | None = None) -> int:
    """Вызывается таймером уведомлений (каждые 15 мин). После открытия адреса — одно сообщение каждому приглашённому."""
    from zoneinfo import ZoneInfo
    from .config import settings
    now = now or datetime.now(timezone.utc)
    with db.pool.connection() as conn:
        t = _current(conn)
        if not t or now >= t["starts_at"]:
            return 0
        local = t["starts_at"].astimezone(ZoneInfo("Asia/Almaty"))
        when = local.strftime("%H:%M")
        if now < t["address_open_at"]:
            # HEAD 15.12 01:03 «прямо сейчас»: время сбора поменялось — разово, сразу, даже ночью (только праздник 15.12)
            if local.date().isoformat() != "2026-12-15" or when == "16:00":   # время не поменялось в базе — не врём людям
                return 0
            opens = t["address_open_at"].astimezone(ZoneInfo("Asia/Almaty")).strftime("%H:%M")
            key = f"party-time:{t['id']}"
            text = (f"⏰ <b>{t['title']}: время сбора поменялось!</b>\n\nСбор гостей сегодня в <b>{when}</b> (а не в 16:00).\n"
                    f"Адрес появится в приложении в {opens} — в красном баннере на самом верху.")
            rows = [[{"text": "Открыть приложение", "web_app": {"url": settings.public_origin + "/"}}]]
        else:
            key = f"party:{t['id']}"
            text = (f"🎉 <b>Сегодня — {t['title']}!</b>\n\nСбор гостей в <b>{when}</b>.\n"
                    "Адрес и кнопка «Открыть на карте» — в приложении, в красном баннере на самом верху.")
            rows = [[{"text": "Открыть адрес", "web_app": {"url": settings.public_origin + "/"}}]]
            if t.get("map_url"):
                rows.append([{"text": "Открыть на карте", "url": t["map_url"]}])
        people = [x for x in _people(conn, t["id"]) if x["invited"]]
        done = {r["person_id"] for r in conn.execute("SELECT person_id FROM notices WHERE key=%s", (key,)).fetchall()}
        n = 0
        for x in people:
            if x["id"] in done:
                continue
            tg = conn.execute("SELECT tg_id FROM people WHERE id=%s", (x["id"],)).fetchone()["tg_id"]
            try:
                send(tg, text, rows)
            except Exception as ex:  # noqa: BLE001 — заблокировал бота и т. п.: не мешаем остальным
                print(f"party {x['id']}: {ex}")
            conn.execute("INSERT INTO notices (person_id, key) VALUES (%s, %s) ON CONFLICT DO NOTHING", (x["id"], key))
            conn.commit()
            n += 1
        return n
