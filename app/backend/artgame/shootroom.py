"""Съёмка в одном месте (HEAD 22.12: «как-то можно сделать в одном месте?»).

Агентство в «Съёмки» → проект → «Предложить съёмку» сразу ставит дату, ссылку на ТЗ и один или несколько сценариев и
отправляет одной кнопкой. Дата уходит Куратору ГИП объекта (как раньше, /objects/{oid}/shoots), ТЗ и сценарии — HEAD
(обычное утверждение сценариев mkt_ideas: «На утверждение» → «Утверждаю» / «Вернуть с правкой»). В карточке съёмки видно
оба ответа, правки HEAD и переписку по этой съёмке — без WhatsApp. «Идеи» остаются для задумок без объекта и даты.
"""
import hashlib
import re
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from . import db
from .marketing import MKT
from .work import active

router = APIRouter(prefix="/api")


class ScenarioIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    text: str | None = Field(default=None, max_length=8000)


def add_pack(conn, shoot_id: int, oid: int, p: dict, doc_url: str | None, scen: list[ScenarioIn], title: str) -> list[int]:
    """Сценарии к съёмке → утверждение HEAD (HEAD сам — сразу утверждено). Только ссылка на ТЗ — одна карточка «ТЗ»."""
    if doc_url and not scen:
        scen = [ScenarioIn(title=f"ТЗ: {title}"[:200])]
    head = p["role_code"] == "head"
    ids = []
    for s in scen:
        if not (s.text or "").strip() and not doc_url:
            raise HTTPException(400, f"сценарий «{s.title}»: напиши текст или приложи ссылку на ТЗ")
        r = conn.execute("""INSERT INTO mkt_ideas (title, text, kind, object_id, status, author_id, doc_url, shoot_id, reviewed_by, reviewed_at)
                            VALUES (%s,%s,'reels',%s,%s,%s,%s,%s,%s,CASE WHEN %s THEN now() END) RETURNING id""",
                         (s.title.strip(), s.text, oid, "approved" if head else "pending", p["id"], doc_url, shoot_id,
                          p["id"] if head else None, head)).fetchone()
        ids.append(r["id"])
        db.audit(conn, p["id"], "mkt_idea_submit", "mkt_ideas", r["id"], {"title": s.title, "shoot": shoot_id})
    return ids


# ── «Принято» от исполнителей (агентство 22.12) ──────────────────────────────────────────────────────────────────────────
def fingerprint(conn, s: dict) -> str:
    """Дата, время, ТЗ и сценарии (их тексты) — что исполнитель видел, когда нажал «Принято»."""
    sc = conn.execute("SELECT id, md5(coalesce(text,'')||coalesce(doc_url,'')) AS h FROM mkt_ideas WHERE shoot_id=%s AND status<>'dropped' ORDER BY id",
                      (s["id"],)).fetchall()
    raw = f"{s['shoot_date']}|{s['at_time'] or ''}|{s['doc_url'] or ''}|" + ",".join(f"{r['id']}:{r['h']}" for r in sc)
    return hashlib.sha1(raw.encode()).hexdigest()[:16]


def ack_state(conn, s: dict) -> dict:
    """Кто должен подтвердить: Куратор ГИП объекта (один или два). Нет ГИП — дату ставит HEAD, отдельного «Принято» нет."""
    need = [g for g in (s.get("gip_person_id"), s.get("gip2_person_id")) if g]
    fp = fingerprint(conn, s)
    rows = {r["person_id"]: r for r in conn.execute(
        "SELECT a.person_id, a.fp, a.at, pe.full_name FROM mkt_shoot_acks a JOIN people pe ON pe.id=a.person_id WHERE a.shoot_id=%s", (s["id"],))}
    names = {r["id"]: r["full_name"] for r in conn.execute("SELECT id, full_name FROM people WHERE id = ANY(%s)", (need,))} if need else {}
    who = [{"id": g, "name": names.get(g, "ГИП"), "ok": g in rows and rows[g]["fp"] == fp,
            "stale": g in rows and rows[g]["fp"] != fp, "at": rows[g]["at"] if g in rows else None} for g in need]
    shooter_ok = not need or (s.get("shooter_id") and s.get("shooter_answer") == "yes")   # HEAD 24.12: кто снимается — решено
    ready = s["status"] == "planned" and all(w["ok"] for w in who) and bool(shooter_ok)
    return {"fp": fp, "who": who, "ready": ready}


def put_ack(conn, sid: int, person_id: int, fp: str) -> None:
    conn.execute("""INSERT INTO mkt_shoot_acks (shoot_id, person_id, fp) VALUES (%s,%s,%s)
                    ON CONFLICT (shoot_id, person_id) DO UPDATE SET fp=EXCLUDED.fp, at=now()""", (sid, person_id, fp))


def _room_shoot(conn, sid: int, p: dict) -> dict:
    s = conn.execute("""SELECT s.*, o.title AS object_title, o.gip_person_id, o.gip2_person_id, a.full_name AS author
                        FROM mkt_shoots s LEFT JOIN objects o ON o.id=s.object_id JOIN people a ON a.id=s.author_id WHERE s.id=%s""", (sid,)).fetchone()
    if not s:
        raise HTTPException(404, "Нет такой съёмки")
    if not (p["role_code"] in MKT or p["id"] in (s["gip_person_id"], s["gip2_person_id"])):
        raise HTTPException(403, "Съёмку видят маркетинг, ГИП объекта и HEAD")
    return s


@router.get("/shoots/{sid}/room")
def room(sid: int, p: dict = Depends(active)):
    with db.pool.connection() as conn:
        s = _room_shoot(conn, sid, p)
        scen = conn.execute("""SELECT i.id, i.title, i.text, i.status, i.review_note, i.doc_url, r.full_name AS reviewer
                               FROM mkt_ideas i LEFT JOIN people r ON r.id=i.reviewed_by WHERE i.shoot_id=%s OR i.id=%s ORDER BY i.id""",
                            (sid, s["idea_id"] or 0)).fetchall()
        msgs = conn.execute("""SELECT m.id, m.text, m.created_at, m.person_id, pe.full_name AS who, pe.role_code
                               FROM mkt_shoot_msgs m JOIN people pe ON pe.id=m.person_id WHERE m.shoot_id=%s ORDER BY m.id""", (sid,)).fetchall()
        acks = ack_state(conn, s)
        crew = []
        can_assign = p["role_code"] == "head" or p["id"] in (s["gip_person_id"], s["gip2_person_id"])
        if can_assign and s["object_id"]:
            crew = crew_of(conn, s)
        shooter = conn.execute("SELECT full_name FROM people WHERE id=%s", (s["shooter_id"],)).fetchone() if s["shooter_id"] else None
        gip = conn.execute("SELECT string_agg(full_name, ', ') AS n FROM people WHERE id = ANY(%s)",
                           ([g for g in (s["gip_person_id"], s["gip2_person_id"]) if g],)).fetchone()["n"]
    return {"shoot": {k: s[k] for k in ("id", "title", "shoot_date", "at_time", "status", "alt_date", "alt_note", "note", "object_id",
                                        "object_title", "author", "doc_url", "wish", "shooter_id", "shooter_answer", "shooter_note")},
            "shooter": shooter["full_name"] if shooter else None, "crew": crew,
            "can_assign": can_assign and bool(s["object_id"]) and s["status"] in ("proposed", "planned"),
            "gip": gip, "scenarios": scen, "msgs": msgs, "me": p["id"], "acks": acks,
            "can_ack": p["id"] in [w["id"] for w in acks["who"]] and s["status"] == "planned",
            "can_edit": p["role_code"] in MKT, "head": p["role_code"] == "head"}


class MsgIn(BaseModel):
    text: str = Field(min_length=1, max_length=2000)


@router.post("/shoots/{sid}/msgs")
def say(sid: int, b: MsgIn, p: dict = Depends(active)):
    """Переписка по съёмке: агентство, Куратор ГИП, HEAD. Остальным участникам — сообщение в бот."""
    text = b.text.strip()
    if not text:
        raise HTTPException(400, "пустое сообщение")
    with db.pool.connection() as conn, conn.transaction():
        s = _room_shoot(conn, sid, p)
        conn.execute("INSERT INTO mkt_shoot_msgs (shoot_id, person_id, text) VALUES (%s,%s,%s)", (sid, p["id"], text))
        writers = {r["person_id"] for r in conn.execute("SELECT DISTINCT person_id FROM mkt_shoot_msgs WHERE shoot_id=%s", (sid,))}
        tos = ({s["author_id"], s["gip_person_id"], s["gip2_person_id"]} | writers) - {None, p["id"]}
        if not (s["gip_person_id"] or s["gip2_person_id"]) and p["role_code"] != "head":   # ГИП нет — отвечает HEAD
            tos |= {r["id"] for r in conn.execute("SELECT id FROM people WHERE role_code='head' AND status='active'")}
        from .projcard import _tell
        for to in tos - {p["id"]}:
            _tell(conn, to, f"💬 {p['full_name']} · съёмка «{s['title']}» {s['shoot_date']:%d.%m}"
                  f"{' · ' + s['object_title'] if s['object_title'] else ''}:\n{text[:800]}\nОтветить — в приложении, в карточке съёмки.")
    return room(sid, p)


class ScenAdd(BaseModel):
    doc_url: str | None = Field(default=None, max_length=500, pattern=r"^(https://\S+)?$")
    scenarios: list[ScenarioIn] = Field(default_factory=list, max_length=5)


@router.post("/shoots/{sid}/scenarios")
def add_scenarios(sid: int, b: ScenAdd, p: dict = Depends(active)):
    """Добавить сценарии или ТЗ к уже предложенной съёмке — тоже на утверждение HEAD."""
    if p["role_code"] not in MKT:
        raise HTTPException(403, "Сценарии добавляет маркетинг")
    if not b.scenarios and not b.doc_url:
        raise HTTPException(400, "добавь сценарий или ссылку на ТЗ")
    with db.pool.connection() as conn, conn.transaction():
        s = _room_shoot(conn, sid, p)
        if b.doc_url:
            conn.execute("UPDATE mkt_shoots SET doc_url=%s, updated_at=now() WHERE id=%s", (b.doc_url, sid))
        ids = add_pack(conn, sid, s["object_id"], p, b.doc_url or s["doc_url"], b.scenarios, s["title"])
        if s["status"] == "planned":   # ТЗ поменялось после «Принято» — ГИП ознакамливается заново
            from .projcard import _tell
            for g in {s["gip_person_id"], s["gip2_person_id"]} - {None, p["id"]}:
                _tell(conn, g, f"📄 К съёмке «{s['title']}» {s['shoot_date']:%d.%m} добавили ТЗ или сценарий. Посмотрите и нажмите «Принято» "
                      "в «Проектах» → «Съёмки на моих объектах».")
    if p["role_code"] != "head":
        from . import mktnotify
        mktnotify.on_pack(sid, ids, p)
    return room(sid, p)


@router.post("/shoots/{sid}/ack")
def ack(sid: int, p: dict = Depends(active)):
    """Куратор ГИП: «Принято» — ознакомился с ТЗ и сценариями, дата и всё согласовано. Автору съёмки — сообщение в бот."""
    with db.pool.connection() as conn, conn.transaction():
        s = _room_shoot(conn, sid, p)
        if p["id"] not in (s["gip_person_id"], s["gip2_person_id"]):
            raise HTTPException(403, "«Принято» нажимает Куратор ГИП объекта")
        if s["status"] != "planned":
            raise HTTPException(409, "Сначала подтвердите дату")
        put_ack(conn, sid, p["id"], fingerprint(conn, s))
        db.audit(conn, p["id"], "shoot_ack", "mkt_shoots", sid, {})
        st = ack_state(conn, s)
        from .projcard import _tell
        _tell(conn, s["author_id"], f"👌 {p['full_name']}: ТЗ к съёмке «{s['title']}» {s['shoot_date']:%d.%m} прочитал, всё принято."
              + (" Все подтвердили — можно выезжать." if st["ready"] else ""))
    return room(sid, p)



# ── Кто снимается: решает Куратор ГИП (HEAD 24.12) ───────────────────────────────────────────────────────────────────────
def crew_of(conn, s: dict) -> list[dict]:
    """Кого куратор может назначить: кураторы ГИП и люди, поставленные на этот объект."""
    return conn.execute("""SELECT pe.id, pe.full_name FROM people pe
                           WHERE pe.status='active' AND (pe.id = ANY(%s) OR pe.id IN (SELECT person_id FROM object_crew WHERE object_id=%s))
                           ORDER BY pe.full_name""", ([g for g in (s["gip_person_id"], s["gip2_person_id"]) if g], s["object_id"])).fetchall()


class AssignIn(BaseModel):
    person_id: int | None = None   # пусто — «Снимаюсь сам»


def _shooter_msg(s: dict, by: str) -> str:
    import html
    e = lambda x: html.escape(str(x or ""))  # noqa: E731
    t = [f"🎬 <b>Съёмка {s['shoot_date']:%d.%m}{' в ' + e(s['at_time']) if s.get('at_time') else ''}</b>",
         f"№{s['object_id']} {e(s['object_title'])}{', ' + e(s['object_address']) if s.get('object_address') else ''}",
         f"Назначил: {e(by)}", "", f"<b>{e(s['title'])}</b>"]
    if s.get("doc_url"):
        t += ["", f"ТЗ: {e(s['doc_url'])}"]
    if s.get("note"):
        t += ["", e(s["note"])[:500]]
    t += ["", "👕 Форма ARTGAME. Ответь кнопкой: «Не смогу» вернёт съёмку куратору, он назначит другого."]
    return "\n".join(t)


@router.post("/shoots/{sid}/assign")
def assign(sid: int, b: AssignIn, p: dict = Depends(active)):
    """Куратор ГИП: «Снимаюсь сам» или «Назначить» человека с объекта. Если дата ещё ждала ответа — она подтверждается
    этим же нажатием, и ТЗ считается прочитанным (как «Подтверждаю»)."""
    from .projcard import _tell
    with db.pool.connection() as conn, conn.transaction():
        s = _room_shoot(conn, sid, p)
        if not s["object_id"]:
            raise HTTPException(400, "Съёмка не на объекте")
        gips = [g for g in (s["gip_person_id"], s["gip2_person_id"]) if g]
        if not (p["role_code"] == "head" or p["id"] in gips):
            raise HTTPException(403, "Кого снимаем, решает Куратор ГИП объекта")
        if s["status"] not in ("proposed", "planned"):
            raise HTTPException(409, "Съёмка уже не в работе")
        who = b.person_id or p["id"]
        if who != p["id"] and who not in [c["id"] for c in crew_of(conn, s)]:
            raise HTTPException(400, "Назначить можно куратора или человека, поставленного на этот объект")
        if s["status"] == "proposed":
            conn.execute("""UPDATE mkt_shoots SET status='planned', confirmed_by=%s, confirmed_at=now(), alt_date=NULL WHERE id=%s""", (p["id"], sid))
            s = {**s, "status": "planned"}
        conn.execute("""UPDATE mkt_shoots SET shooter_id=%s, shooter_answer=%s, shooter_note=NULL, updated_at=now() WHERE id=%s""",
                     (who, "yes" if who == p["id"] else None, sid))
        if p["id"] in gips:
            put_ack(conn, sid, p["id"], fingerprint(conn, s))
        db.audit(conn, p["id"], "shoot_assign", "mkt_shoots", sid, {"shooter": who})
        name = conn.execute("SELECT full_name, tg_id FROM people WHERE id=%s", (who,)).fetchone()
        _tell(conn, s["author_id"], f"🎬 Съёмка «{s['title']}» {s['shoot_date']:%d.%m}: {p['full_name']} "
              + ("снимается сам — можно выезжать." if who == p["id"] else f"назначил {name['full_name']}, ждём его ответа."))
        if who != p["id"]:
            full = conn.execute("SELECT s.*, o.title AS object_title, o.address AS object_address FROM mkt_shoots s JOIN objects o ON o.id=s.object_id WHERE s.id=%s",
                                (sid,)).fetchone()
            from . import notify
            try:
                notify.SEND(name["tg_id"], _shooter_msg(full, p["full_name"]),
                            [[{"text": "✅ Буду", "callback_data": f"sb_y_{sid}"}, {"text": "❌ Не смогу", "callback_data": f"sb_n_{sid}"}]])
            except Exception as ex:  # noqa: BLE001 — нет бота: куратор видит «ждём ответ» и звонит сам
                print("shoot assign:", str(ex)[:120])
    return room(sid, p)


def on_button(chat_id: int, data: str):
    """Назначенный: «Буду» / «Не смогу». Ответ — куратору ГИП и автору; «Не смогу» — куратор назначает другого."""
    m = re.fullmatch(r"sb_([yn])_(\d+)", data or "")
    if not m:
        return None
    from .projcard import _tell
    with db.pool.connection() as conn, conn.transaction():
        me = conn.execute("SELECT id, full_name FROM people WHERE tg_id=%s", (chat_id,)).fetchone()
        s = conn.execute("""SELECT s.*, o.gip_person_id, o.gip2_person_id FROM mkt_shoots s JOIN objects o ON o.id=s.object_id
                            WHERE s.id=%s FOR UPDATE""", (int(m[2]),)).fetchone()
        if not me or not s or s["shooter_id"] != me["id"]:
            return ("Эта съёмка уже не ваша", None)
        if s["status"] != "planned":
            return ("Съёмку отменили или перенесли", None)
        ans = "yes" if m[1] == "y" else "no"
        conn.execute("UPDATE mkt_shoots SET shooter_answer=%s, updated_at=now() WHERE id=%s", (ans, s["id"]))
        db.audit(conn, me["id"], "shoot_shooter_answer", "mkt_shoots", s["id"], {"answer": ans})
        for g in {s["gip_person_id"], s["gip2_person_id"], s["author_id"]} - {None, me["id"]}:
            _tell(conn, g, f"{'✅' if ans == 'yes' else '❌'} {me['full_name']} — {'будет' if ans == 'yes' else 'не сможет'} на съёмке «{s['title']}» "
                  f"{s['shoot_date']:%d.%m}." + ("" if ans == "yes" or g == s["author_id"] else " Назначьте другого в «Проектах» → «Съёмки на моих объектах»."))
    return ("Отлично, ждём!" if ans == "yes" else "Передали куратору, он назначит другого.", None)


def tick(conn, now: datetime | None = None) -> int:
    """Куратор молчит: через сутки — напоминание ему, за день до даты — HEAD (HEAD 24.12)."""
    from .projcard import _tell
    now = now or datetime.now(timezone.utc)
    n = 0
    rows = conn.execute("""SELECT s.*, o.title AS object_title, o.gip_person_id, o.gip2_person_id FROM mkt_shoots s JOIN objects o ON o.id=s.object_id
                           WHERE s.object_id <> 0 AND s.shoot_date >= %s AND coalesce(o.gip_person_id, o.gip2_person_id) IS NOT NULL
                             AND ((s.status='proposed' AND s.alt_date IS NULL) OR (s.status='planned' AND (s.shooter_id IS NULL OR s.shooter_answer='no')))""",
                        (now.date(),)).fetchall()
    for s in rows:
        gips = [g for g in (s["gip_person_id"], s["gip2_person_id"]) if g]
        if not s["gip_nudged_at"] and s["created_at"] < now - timedelta(hours=24):
            for g in gips:
                _tell(conn, g, f"⏰ Съёмка «{s['title']}» {s['shoot_date']:%d.%m} на «{s['object_title']}» ждёт вас: «Снимаюсь сам», «Назначить» "
                      "или «Другая дата» — в «Проектах» → «Съёмки на моих объектах».")
            conn.execute("UPDATE mkt_shoots SET gip_nudged_at=now() WHERE id=%s", (s["id"],))
            n += 1
        if not s["head_nudged_at"] and s["shoot_date"] <= now.date() + timedelta(days=1):
            for h in conn.execute("SELECT id FROM people WHERE role_code='head' AND status='active'"):
                _tell(conn, h["id"], f"⚠️ Завтра съёмка «{s['title']}» на «{s['object_title']}», а куратор ГИП не решил, кто снимается. "
                      "Позвони куратору или реши сам: карточка проекта → «Съёмки».")
            conn.execute("UPDATE mkt_shoots SET head_nudged_at=now() WHERE id=%s", (s["id"],))
            n += 1
    return n
