"""«Нужны люди» из проекта (HEAD 28.11: «Делаем, посмотрим как оно работает»).

Куратор ГИП объекта или HEAD: сколько человек, кто (роли), с какого по какое число, город, что делать. Приложение само подбирает:
1) свои — активные с этой ролью, у кого нет смены в эти дни на другом объекте и кто ещё не в команде объекта; свой город первым;
   бот спрашивает «Есть работа… Пойдёшь?» с кнопками «Да / Нет»; первые «Да» до нужного числа — сразу в команду объекта
   (object_crew, как кнопка «Поставить»), остальным «уже набрали»;
2) только HEAD — до 10 человек из «Базы» (talent): город, без «Не приглашать» и «ненадёжных», по рейтингу — с причиной и контактами,
   их HEAD зовёт сам («Пригласить сразу»). Люди базы кураторам не видны (HEAD 28.11).
Не набрали за сутки — сигнал HEAD (hrbot.tick → staffing.tick). Доступность по дням (календарь) — пока нет, HEAD 28.11 «пока не надо».
"""
import re
from datetime import date, datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from . import db
from .config import settings
from .work import active

router = APIRouter(prefix="/api/staff")
OWN_MAX = 15
BASE_MAX = 10


def _gip(conn, p: dict, oid: int) -> None:
    from .gip import can_crew
    if not can_crew(conn, p, oid):
        raise HTTPException(403, "Людей на объект просит куратор ГИП этого объекта или HEAD")


def _head(p: dict) -> bool:
    return p["role_code"] == "head" and not p.get("_view_as")


def _day(d: date) -> str:
    return f"{d:%d.%m}"


def _send(tg_id, text: str, kb: list | None = None) -> bool:
    if not (tg_id and settings.bot_token):
        return False
    try:
        if kb:
            from .tgbot import CALL
            CALL("sendMessage", chat_id=tg_id, text=text, reply_markup={"inline_keyboard": kb})
        else:
            from . import notify
            notify.SEND(tg_id, text)
        return True
    except Exception as e:  # noqa: BLE001
        print("staffing send:", e)
        return False


def pick_own(conn, r: dict) -> list[dict]:
    """Свои свободные: роль из заявки, нет смены в эти дни на другом объекте, ещё не в команде объекта."""
    return conn.execute("""
        SELECT pe.id, pe.full_name, pe.tg_id, pe.city, r.title AS role_title,
               (SELECT count(*) FROM shifts s WHERE s.person_id=pe.id AND s.status IN ('submitted','approved')
                  AND s.started_at > now() - interval '60 days') AS recent
        FROM people pe JOIN roles r ON r.code=pe.role_code
        WHERE pe.status='active' AND (pe.role_code = ANY(%(roles)s) OR pe.extra_roles && %(roles)s::text[])
          AND NOT EXISTS (SELECT 1 FROM object_crew c WHERE c.object_id=%(o)s AND c.person_id=pe.id)
          AND NOT EXISTS (SELECT 1 FROM shifts s WHERE s.person_id=pe.id AND s.object_id<>%(o)s AND s.status IN ('submitted','approved')
                          AND (s.started_at AT TIME ZONE 'Asia/Almaty')::date BETWEEN %(a)s AND %(b)s)
        ORDER BY (coalesce(lower(pe.city),'') = lower(coalesce(%(city)s,''))) DESC, recent DESC, pe.full_name
        LIMIT %(n)s""", {"roles": r["roles"], "o": r["object_id"], "a": r["date_from"], "b": r["date_to"],
                        "city": r["city"], "n": OWN_MAX}).fetchall()


def pick_base(conn, r: dict) -> list[dict]:
    """Из «Базы»: город заявки, не в приложении, без «Не приглашать»/«Не актуален» и «ненадёжных», по рейтингу."""
    return conn.execute("""
        SELECT t.id, t.name, t.phone, t.city, t.sheet, t.rating, t.rating_src, t.rating_quote, t.status, t.candidate_id
        FROM talent t WHERE t.kind='person' AND t.person_id IS NULL AND t.phone<>''
          AND coalesce(t.status,'') NOT IN ('Не приглашать','Не актуален') AND coalesce(t.reliable,'') <> 'risk' AND coalesce(t.head_status,'') <> 'fired'
          AND (%(city)s = '' OR t.city ILIKE %(city)s || '%%')
        ORDER BY t.rating DESC NULLS LAST, (t.status IN ('В команде','Работаем')) DESC, t.name LIMIT %(n)s""",
                        {"city": r["city"] or "", "n": BASE_MAX}).fetchall()


def ask_text(r: dict, o: dict) -> str:
    when = _day(r["date_from"]) if r["date_from"] == r["date_to"] else f"{_day(r['date_from'])}–{_day(r['date_to'])}"
    return (f"Есть работа: объект № {o['id']} «{o['title']}»{', ' + r['city'] if r['city'] else ''}, {when}."
            + (f"\n{r['note']}" if r["note"] else "") + "\nПойдёшь?")


def _kb(oid: int) -> list:
    return [[{"text": "✓ Да, пойду", "callback_data": f"st_y_{oid}"}, {"text": "Нет", "callback_data": f"st_n_{oid}"}]]


class ReqIn(BaseModel):
    need: int = Field(ge=1, le=30)
    roles: list[str] = Field(min_length=1, max_length=8)
    date_from: date
    date_to: date
    city: str = Field(default="", max_length=60)
    note: str = Field(default="", max_length=300)


@router.post("/objects/{oid}")
def create(oid: int, b: ReqIn, p: dict = Depends(active)):
    if b.date_to < b.date_from:
        raise HTTPException(400, "«По» раньше, чем «с»")
    if b.date_to < date.today():
        raise HTTPException(400, "Даты уже прошли")
    from .gip import CREW_ROLES
    roles = [x for x in b.roles if x in CREW_ROLES]
    if not roles:
        raise HTTPException(400, "Выбери, кто нужен")
    with db.pool.connection() as conn, conn.transaction():
        _gip(conn, p, oid)
        o = conn.execute("SELECT id, title, city FROM objects WHERE id=%s", (oid,)).fetchone()
        if not o:
            raise HTTPException(404, "Нет такого объекта")
        from . import crewlimit
        crewlimit.check_add(conn, p, oid, b.need)   # лимит людей (HEAD 30.11): звать можно только на свободные места
        r = conn.execute("""INSERT INTO staff_requests (object_id, need, roles, date_from, date_to, city, note, by_id)
                            VALUES (%s,%s,%s,%s,%s,%s,%s,%s) RETURNING *""",
                         (oid, b.need, roles, b.date_from, b.date_to, (b.city.strip() or o["city"] or None), b.note.strip() or None, p["id"])).fetchone()
        sent = 0
        for pe in pick_own(conn, r):
            why = ", ".join(x for x in (pe["role_title"], pe["city"], f"смен за 2 мес.: {pe['recent']}") if x)
            st = "sent" if pe["tg_id"] and pe["tg_id"] > 0 else "nobot"
            off = conn.execute("""INSERT INTO staff_offers (request_id, person_id, reason, status) VALUES (%s,%s,%s,%s)
                                  ON CONFLICT DO NOTHING RETURNING id""", (r["id"], pe["id"], why, st)).fetchone()
            if off and st == "sent":
                sent += _send(pe["tg_id"], ask_text(r, o), _kb(off["id"]))
        for t in pick_base(conn, r):
            why = " · ".join(x for x in (t["sheet"], t["city"], t["status"]) if x)
            conn.execute("INSERT INTO staff_offers (request_id, talent_id, reason, status) VALUES (%s,%s,%s,'base') ON CONFLICT DO NOTHING",
                         (r["id"], t["id"], why))
        db.audit(conn, p["id"], "staff_request", "objects", oid, {"need": b.need, "roles": roles, "sent": sent})
        if not _head(p):
            _send(settings.head_tg_id, f"{p['full_name']}: нужны люди на № {oid} «{o['title']}» — {b.need} чел., "
                                       f"{_day(b.date_from)}–{_day(b.date_to)}. Бот спросил {sent} своих. Из базы — в проекте.")
        return one(conn, r["id"], p)


def one(conn, rid: int, p: dict) -> dict:
    r = conn.execute("SELECT * FROM staff_requests WHERE id=%s", (rid,)).fetchone()
    offers = conn.execute("""SELECT f.id, f.status, f.reason, f.answered_at, f.person_id, f.talent_id,
                                    pe.full_name AS person, pe.phone AS person_phone, t.name AS talent, t.phone AS talent_phone,
                                    t.rating, t.rating_quote, t.candidate_id
                             FROM staff_offers f LEFT JOIN people pe ON pe.id=f.person_id LEFT JOIN talent t ON t.id=f.talent_id
                             WHERE f.request_id=%s ORDER BY f.status='yes' DESC, f.status='sent' DESC, f.id""", (rid,)).fetchall()
    head = _head(p)
    out = []
    for f in offers:
        if f["talent_id"] and not head:
            continue
        out.append({"id": f["id"], "status": f["status"], "reason": f["reason"], "name": f["person"] or f["talent"],
                    "phone": f["person_phone"] or f["talent_phone"], "base": bool(f["talent_id"]), "rating": f["rating"],
                    "quote": f["rating_quote"], "invited": bool(f["candidate_id"]), "talent_id": f["talent_id"],
                    "at": f["answered_at"] and f["answered_at"].isoformat()})
    yes = sum(1 for f in offers if f["status"] == "yes")
    return {"id": r["id"], "need": r["need"], "yes": yes, "roles": r["roles"], "from": r["date_from"].isoformat(), "to": r["date_to"].isoformat(),
            "city": r["city"], "note": r["note"], "status": r["status"], "created_at": r["created_at"].isoformat(), "offers": out,
            "asked": sum(1 for f in offers if f["person_id"] and f["status"] != "nobot")}


@router.get("/objects/{oid}")
def of_object(oid: int, p: dict = Depends(active)):
    from .gip import CREW_ROLES, can_crew
    with db.pool.connection() as conn:
        edit = can_crew(conn, p, oid)
        if not edit:
            return {"can_edit": False, "items": []}
        ids = [x["id"] for x in conn.execute("""SELECT id FROM staff_requests WHERE object_id=%s AND (status='open' OR created_at > now() - interval '14 days')
                                                ORDER BY id DESC LIMIT 5""", (oid,)).fetchall()]
        roles = conn.execute("SELECT code, title FROM roles WHERE code = ANY(%s) ORDER BY title", (list(CREW_ROLES),)).fetchall()
        return {"can_edit": True, "items": [one(conn, i, p) for i in ids], "roles": [[x["code"], x["title"]] for x in roles]}


@router.post("/requests/{rid}/close")
def close(rid: int, p: dict = Depends(active)):
    with db.pool.connection() as conn, conn.transaction():
        r = conn.execute("SELECT * FROM staff_requests WHERE id=%s FOR UPDATE", (rid,)).fetchone()
        if not r:
            raise HTTPException(404, "Нет такой заявки")
        _gip(conn, p, r["object_id"])
        conn.execute("UPDATE staff_requests SET status='closed', closed_at=now() WHERE id=%s", (rid,))
        _late(conn, r)
        db.audit(conn, p["id"], "staff_close", "objects", r["object_id"], {"request": rid})
        return one(conn, rid, p)


def _late(conn, r: dict) -> None:
    """Набрали или закрыли — кто ещё не ответил, тому «уже набрали»."""
    for f in conn.execute("""UPDATE staff_offers f SET status='late' FROM people pe
                             WHERE f.request_id=%s AND f.status='sent' AND pe.id=f.person_id RETURNING pe.tg_id""", (r["id"],)).fetchall():
        _send(f["tg_id"], "Спасибо! На этот объект уже набрали людей — позовём в следующий раз.")


def _accept(conn, r: dict, f: dict, by_id: int | None) -> bool:
    """«Да» — в команду объекта, если ещё есть место. Возвращает, взяли ли."""
    yes = conn.execute("SELECT count(*) AS n FROM staff_offers WHERE request_id=%s AND status='yes'", (r["id"],)).fetchone()["n"]
    from . import crewlimit
    lim = crewlimit.state(conn, r["object_id"]) if f["person_id"] else {"free": None}
    if r["status"] != "open" or yes >= r["need"] or lim["free"] == 0:   # мест по лимиту уже нет — «уже набрали"
        conn.execute("UPDATE staff_offers SET status='late', answered_at=now() WHERE id=%s", (f["id"],))
        return False
    conn.execute("UPDATE staff_offers SET status='yes', answered_at=now() WHERE id=%s", (f["id"],))
    if f["person_id"]:
        conn.execute("INSERT INTO object_crew (object_id, person_id, added_by) VALUES (%s,%s,%s) ON CONFLICT DO NOTHING",
                     (r["object_id"], f["person_id"], by_id or r["by_id"]))
    if yes + 1 >= r["need"]:
        conn.execute("UPDATE staff_requests SET status='filled', closed_at=now() WHERE id=%s", (r["id"],))
        _late(conn, r)
        by = conn.execute("SELECT tg_id FROM people WHERE id=%s", (r["by_id"],)).fetchone()
        o = conn.execute("SELECT title FROM objects WHERE id=%s", (r["object_id"],)).fetchone()
        _send(by and by["tg_id"], f"Набрали людей на № {r['object_id']} «{o['title']}»: {r['need']} из {r['need']}. Команда — в карточке проекта.")
    return True


@router.post("/offers/{fid}/yes")
def mark_yes(fid: int, p: dict = Depends(active)):
    """Человек согласился по телефону / в личке (свой без бота или из базы, уже в приложении) — отметить вручную."""
    with db.pool.connection() as conn, conn.transaction():
        f = conn.execute("SELECT * FROM staff_offers WHERE id=%s FOR UPDATE", (fid,)).fetchone()
        if not f:
            raise HTTPException(404, "Нет такого предложения")
        r = conn.execute("SELECT * FROM staff_requests WHERE id=%s FOR UPDATE", (f["request_id"],)).fetchone()
        _gip(conn, p, r["object_id"])
        if f["talent_id"] and not _head(p):
            raise HTTPException(403, "Людей из базы отмечает HEAD")
        if f["status"] == "yes":
            raise HTTPException(409, "Уже отмечен")
        if not _accept(conn, r, f, p["id"]):
            raise HTTPException(409, "Уже набрали нужное число")
        db.audit(conn, p["id"], "staff_yes", "objects", r["object_id"], {"offer": fid})
        return one(conn, r["id"], p)


def on_button(chat_id: int, data: str) -> tuple[str, None] | None:
    m = re.fullmatch(r"st_(y|n)_(\d+)", data or "")
    if not m:
        return None
    with db.pool.connection() as conn, conn.transaction():
        f = conn.execute("""SELECT f.*, pe.tg_id, pe.full_name FROM staff_offers f JOIN people pe ON pe.id=f.person_id
                            WHERE f.id=%s FOR UPDATE OF f""", (int(m[2]),)).fetchone()
        if not f or f["tg_id"] != chat_id:
            return ("Кнопка не ваша", None)
        if f["status"] not in ("sent",):
            return ({"yes": "Вы уже в команде объекта", "no": "Ответ уже есть", "late": "Уже набрали — спасибо!"}.get(f["status"], "Неактуально"), None)
        r = conn.execute("SELECT * FROM staff_requests WHERE id=%s FOR UPDATE", (f["request_id"],)).fetchone()
        o = conn.execute("SELECT id, title, city FROM objects WHERE id=%s", (r["object_id"],)).fetchone()
        by = conn.execute("SELECT tg_id FROM people WHERE id=%s", (r["by_id"],)).fetchone()
        if m[1] == "n":
            conn.execute("UPDATE staff_offers SET status='no', answered_at=now() WHERE id=%s", (f["id"],))
            return ("Понял, спасибо", None)
        if not _accept(conn, r, f, None):
            return ("Уже набрали — спасибо!", None)
        db.audit(conn, f["person_id"], "staff_yes", "objects", r["object_id"], {"offer": f["id"], "by": "bot"})
    _send(chat_id, f"Записал: ты в команде объекта № {o['id']} «{o['title']}», {_day(r['date_from'])}–{_day(r['date_to'])}. "
                   "В «Смене» он у тебя первым, в «Проектах» — адрес и эскизы.")
    _send(by and by["tg_id"], f"{f['full_name']} идёт на № {o['id']} «{o['title']}» — добавлен в команду объекта.")
    return ("Записал!", None)


def tick(conn, now: datetime | None = None) -> int:
    """Заявка открыта сутки и не набрана — HEAD один раз."""
    now = now or datetime.now(timezone.utc)
    n = 0
    for r in conn.execute("""SELECT r.*, o.title, (SELECT count(*) FROM staff_offers f WHERE f.request_id=r.id AND f.status='yes') AS yes
                             FROM staff_requests r JOIN objects o ON o.id=r.object_id
                             WHERE r.status='open' AND r.late_sent_at IS NULL AND r.created_at < %s""", (now - timedelta(hours=24),)).fetchall():
        _send(settings.head_tg_id, f"Нужны люди на № {r['object_id']} «{r['title']}»: за сутки набрали {r['yes']} из {r['need']}. "
                                   "В проекте — люди из базы с контактами, позови через «Пригласить сразу».")
        conn.execute("UPDATE staff_requests SET late_sent_at=now() WHERE id=%s", (r["id"],))
        n += 1
    return n
