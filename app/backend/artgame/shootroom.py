"""Съёмка в одном месте (HEAD 22.12: «как-то можно сделать в одном месте?»).

Агентство в «Съёмки» → проект → «Предложить съёмку» сразу ставит дату, ссылку на ТЗ и один или несколько сценариев и
отправляет одной кнопкой. Дата уходит Куратору ГИП объекта (как раньше, /objects/{oid}/shoots), ТЗ и сценарии — HEAD
(обычное утверждение сценариев mkt_ideas: «На утверждение» → «Утверждаю» / «Вернуть с правкой»). В карточке съёмки видно
оба ответа, правки HEAD и переписку по этой съёмке — без WhatsApp. «Идеи» остаются для задумок без объекта и даты.
"""
import hashlib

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
    ready = s["status"] == "planned" and all(w["ok"] for w in who)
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
        gip = conn.execute("SELECT string_agg(full_name, ', ') AS n FROM people WHERE id = ANY(%s)",
                           ([g for g in (s["gip_person_id"], s["gip2_person_id"]) if g],)).fetchone()["n"]
    return {"shoot": {k: s[k] for k in ("id", "title", "shoot_date", "at_time", "status", "alt_date", "alt_note", "note", "object_id",
                                        "object_title", "author", "doc_url")},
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
