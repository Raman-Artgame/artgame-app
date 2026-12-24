"""Карточка проекта (HEAD 14.11, «одна вещь — в одном месте»): кто встречает на объекте и деньги проекта.

Контакт: имя видят все, телефон — ГИП объекта, МОП и HEAD; вносят они же. Деньги — только HEAD и МОП (свои сделки):
сумма, поступило, долг, затраты (как в паспорте закрытия) и маржа сейчас, а не только при закрытии. Оплаты вносятся в сделке.
"""
import sys
from datetime import date, datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from . import bx, db, deal_money
from .marketing import MKT
from .work import active

router = APIRouter(prefix="/api")


def can_phone(p: dict, *gip_ids: int | None) -> bool:
    return p["role_code"] in bx.BX_ROLES or p["id"] in gip_ids


class ContactIn(BaseModel):
    name: str = Field("", max_length=120)
    phone: str = Field("", max_length=40)


@router.post("/objects/{oid}/contact")
def set_contact(oid: int, b: ContactIn, p: dict = Depends(active)):
    with db.pool.connection() as conn:
        o = conn.execute("SELECT id, gip_person_id, gip2_person_id FROM objects WHERE id=%s AND id<>0", (oid,)).fetchone()
        if not o:
            raise HTTPException(404, "Нет такого проекта")
        if not can_phone(p, o["gip_person_id"], o["gip2_person_id"]):
            raise HTTPException(403, "Контакт на объекте вносят ГИП, МОП и HEAD")
        name, phone = b.name.strip() or None, b.phone.strip() or None
        conn.execute("UPDATE objects SET site_contact=%s, site_phone=%s WHERE id=%s", (name, phone, oid))
        db.audit(conn, p["id"], "site_contact", "object", oid, {"name": name, "phone": bool(phone)})
    return {"name": name, "phone": phone}


@router.get("/objects/{oid}/money")
def money(oid: int, p: dict = Depends(active)):
    if p["role_code"] not in bx.BX_ROLES:
        raise HTTPException(403, "Деньги проекта видят HEAD и МОП")
    d = bx._deal(p, oid)
    from .closing import costs
    m = deal_money.card(d)
    opp = bx._money(d.get("OPPORTUNITY"))
    nt = deal_money.net_of(d, opp)
    vat, net = nt["vat_pct"], nt["net"]
    with db.pool.connection() as conn:
        c = costs(conn, oid)
    profit = round(net - c["total"], 2)
    return {"sum": opp, "net": net, "vat_pct": vat, "tax_pct": nt["tax_pct"], "tax": nt["tax"], "received": m["received"], "debt": m["debt"], "on_check": m["on_check"],
            "overpaid": m["overpaid"], "costs": [{"key": g["key"], "title": g["title"], "total": g["total"]} for g in c["groups"]],
            "costs_total": c["total"], "profit": profit, "margin": round(profit / net * 100, 1) if net > 0 else None, "warn": c["warn"]}


# ---------- материалы и расходы на объект (HEAD 14.11, п. 6) ----------
# Сбор на объект (что взяли и вернули) + купленное по чекам на объект. Командировка — своим блоком рядом.
MAT_ROLES = {"head", "mop", "mop_vip", "lead_artist", "artist_pro", "print_master"}


@router.get("/objects/{oid}/materials")
def materials(oid: int, p: dict = Depends(active)):
    from .closing import TRIP
    from .kit import KIT, usage
    with db.pool.connection() as conn:
        o = conn.execute("SELECT id, gip_person_id, gip2_person_id FROM objects WHERE id=%s AND id<>0", (oid,)).fetchone()
        if not o:
            raise HTTPException(404, "Нет такого проекта")
        if p["role_code"] not in MAT_ROLES and p["id"] not in (o["gip_person_id"], o["gip2_person_id"]):
            raise HTTPException(403, "Материалы проекта видят ГИП, главные, МОП и HEAD")
        kits = []
        for k in conn.execute("SELECT zone_code, items, status, updated_at FROM kit_lists WHERE object_id=%s ORDER BY zone_code", (oid,)).fetchall():
            it, z = k["items"] or {}, KIT[k["zone_code"]]
            names = {c: (t, u) for c, t, u in z["mat"]}
            u = usage(it) if k["status"] == "closed" else None
            rows = []
            if it.get("aerosol"):
                rows.append({"title": "Аэрозоль", "taken": sum(r.get("taken") or 0 for r in it["aerosol"]), "unit": "шт",
                             "used": u["aerosol_total"] if u else None})
            if it.get("facade") and (it["facade"].get("taken") or 0) > 0:
                rows.append({"title": "Фасадная краска", "taken": it["facade"]["taken"], "unit": "л", "used": u["facade_l"] if u else None})
            for c, r in (it.get("mat") or {}).items():
                if (r.get("taken") or 0) > 0 and c in names:
                    rows.append({"title": names[c][0], "taken": r["taken"], "unit": names[c][1], "used": u["mat"].get(c) if u else None})
            for r in it.get("extra") or []:
                if (r.get("taken") or 0) > 0:
                    rows.append({"title": r["title"], "taken": r["taken"], "unit": r.get("unit") or "шт", "used": None})
            took = sum(1 for r in (it.get("obr") or {}).values() if r.get("took"))
            kits.append({"zone": k["zone_code"], "closed": k["status"] == "closed", "rows": rows, "tools": took,
                         "lost": len(u["lost"]) if u else 0})
        buys = conn.execute("""SELECT e.id, c.title, e.amount, e.status, e.created_at, pe.full_name AS person, e.note
                               FROM expenses e JOIN expense_categories c ON c.code=e.category JOIN people pe ON pe.id=e.person_id
                               WHERE (e.object_id=%s OR e.deal_id=%s) AND e.status IN ('submitted','approved') AND NOT (e.category = ANY(%s))
                               ORDER BY e.created_at DESC""", (oid, oid, list(TRIP))).fetchall()
    return {"kits": kits, "buys": [{**b, "amount": float(b["amount"])} for b in buys],
            "buys_total": round(sum(float(b["amount"]) for b in buys if b["status"] == "approved"), 2)}


# ---------- строка маркетинга (HEAD 14.11, п. 7) ----------

class PublishIn(BaseModel):
    ok: bool | None = None


@router.get("/objects/{oid}/promo")
def promo(oid: int, p: dict = Depends(active)):
    with db.pool.connection() as conn:
        o = conn.execute("SELECT publish_ok FROM objects WHERE id=%s AND id<>0", (oid,)).fetchone()
        if not o:
            raise HTTPException(404, "Нет такого проекта")
        n = conn.execute("""SELECT count(*) FILTER (WHERE review='approved' AND coalesce(media_type,'photo')='photo') AS photo,
                                   count(*) FILTER (WHERE review='approved' AND media_type='video') AS video,
                                   count(*) FILTER (WHERE review='approved' AND media_type='reels') AS reels,
                                   count(*) FILTER (WHERE kind='media' AND review='pending') AS wait
                            FROM files WHERE object_id=%s AND status='ready' AND kind IN ('photo','media')""", (oid,)).fetchone()
        from . import prodladder
        from .closing import _can_done
        nn = prodladder.norm(conn, oid)   # HEAD 09.12: норма по стенам + «Стен: N · поправить»
        cw = _can_done(conn, p, oid)
    return {**n, "publish": o["publish_ok"], "can_set": p["role_code"] in bx.BX_ROLES, "norm": nn, "can_walls": cw}


@router.post("/objects/{oid}/publish")
def set_publish(oid: int, b: PublishIn, p: dict = Depends(active)):
    if p["role_code"] not in bx.BX_ROLES:
        raise HTTPException(403, "Разрешение клиента отмечают МОП и HEAD")
    with db.pool.connection() as conn:
        if not conn.execute("UPDATE objects SET publish_ok=%s WHERE id=%s AND id<>0 RETURNING id", (b.ok, oid)).fetchone():
            raise HTTPException(404, "Нет такого проекта")
        db.audit(conn, p["id"], "publish_ok", "object", oid, {"ok": b.ok})
    return {"publish": b.ok}


# ---------- съёмки по проекту (HEAD 14.11): маркетолог предлагает, ГИП объекта подтверждает ----------
# Таблица mkt_shoots — общая с «Маркетинг → Съёмки». proposed — ждёт ГИП; «Подтверждаю» → planned;
# «Другая дата» — alt_date, статус остаётся proposed, маркетолог принимает дату (→ planned) или предлагает свою.

class ShootScen(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    text: str | None = Field(default=None, max_length=8000)


class ShootPropose(BaseModel):
    shoot_date: date
    at_time: str | None = Field(default=None, max_length=40)
    title: str = Field(min_length=2, max_length=200)
    note: str | None = Field(default=None, max_length=1000)
    doc_url: str | None = Field(default=None, max_length=500, pattern=r"^(https://\S+)?$")   # ТЗ агентства (HEAD 22.12)
    scenarios: list[ShootScen] = Field(default_factory=list, max_length=5)                  # сценарии — на утверждение HEAD
    wish: str | None = Field(default=None, max_length=300)   # HEAD 24.12: кого агентство хочет снять — решает куратор ГИП


class ShootAnswer(BaseModel):
    ok: bool
    alt_date: date | None = None
    note: str | None = Field(default=None, max_length=500)


def _tell(conn, person_id: int | None, text: str) -> None:
    if not person_id:
        return
    r = conn.execute("SELECT tg_id FROM people WHERE id=%s AND status='active'", (person_id,)).fetchone()
    if r and r["tg_id"]:
        try:
            from .dm import SEND
            SEND(r["tg_id"], text)
        except Exception as e:  # noqa: BLE001 — бот недоступен: съёмка всё равно в карточке
            print("shoot notify:", e, file=sys.stderr)


def _shoot_obj(conn, oid: int) -> dict:
    o = conn.execute("SELECT id, title, gip_person_id, gip2_person_id FROM objects WHERE id=%s AND id<>0", (oid,)).fetchone()
    if not o:
        raise HTTPException(404, "Нет такого проекта")
    return o


@router.get("/objects/{oid}/shoots")
def obj_shoots(oid: int, p: dict = Depends(active)):
    with db.pool.connection() as conn:
        o = _shoot_obj(conn, oid)
        confirm = p["role_code"] == "head" or p["id"] in (o["gip_person_id"], o["gip2_person_id"])
        if not (confirm or p["role_code"] in MKT):
            raise HTTPException(403, "Съёмки видят маркетинг, ГИП и HEAD")
        rows = conn.execute("""SELECT s.id, s.title, s.shoot_date, s.at_time, s.note, s.status, s.alt_date, s.alt_note, s.confirmed_at, s.doc_url, s.wish, s.shooter_id, s.shooter_answer,
                                      (SELECT full_name FROM people WHERE id=s.shooter_id) AS shooter, (SELECT count(*) FROM mkt_shoot_msgs m WHERE m.shoot_id=s.id) AS msgs,
                                      a.full_name AS author, c.full_name AS confirmed_name
                               FROM mkt_shoots s JOIN people a ON a.id=s.author_id LEFT JOIN people c ON c.id=s.confirmed_by
                               WHERE s.object_id=%s AND s.status<>'cancelled' ORDER BY s.shoot_date DESC, s.id DESC""", (oid,)).fetchall()
        from .shootroom import ack_state
        for r in rows:   # «Принято» исполнителей (агентство 22.12)
            a = ack_state(conn, {**r, "gip_person_id": o["gip_person_id"], "gip2_person_id": o["gip2_person_id"]})
            r["ready"], r["wait_ack"] = a["ready"], [w["name"] for w in a["who"] if not w["ok"]]
        hint = None
        if p["role_code"] in MKT:   # HEAD 07.12: у маркетинга в карточке — что снять на этом этапе (та же подсказка, что на доске «Съёмки»)
            from .marketing import object_hint
            hint = object_hint(conn, oid)
    return {"items": rows, "can_propose": p["role_code"] in MKT, "can_confirm": confirm, "gip": bool(o["gip_person_id"] or o["gip2_person_id"]),
            "hint": hint}


@router.post("/objects/{oid}/shoots")
def obj_shoot_propose(oid: int, b: ShootPropose, p: dict = Depends(active)):
    if p["role_code"] not in MKT:
        raise HTTPException(403, "Съёмку предлагает маркетинг")
    with db.pool.connection() as conn, conn.transaction():
        o = _shoot_obj(conn, oid)
        st = "planned" if p["role_code"] == "head" else "proposed"   # HEAD ставит сразу
        r = conn.execute("""INSERT INTO mkt_shoots (title, shoot_date, at_time, object_id, note, status, author_id, confirmed_by, confirmed_at, doc_url, wish)
                            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id""",
                         (b.title.strip(), b.shoot_date, b.at_time, oid, b.note, st, p["id"],
                          p["id"] if st == "planned" else None, datetime.now(timezone.utc) if st == "planned" else None, b.doc_url or None,
                          (b.wish or "").strip() or None)).fetchone()
        from .shootroom import ScenarioIn, add_pack
        pack = add_pack(conn, r["id"], oid, p, b.doc_url or None, [ScenarioIn(**s.model_dump()) for s in b.scenarios], b.title.strip())
        db.audit(conn, p["id"], "shoot_propose", "mkt_shoots", r["id"], {"object": oid, "date": str(b.shoot_date)})
        if st == "proposed":
            ask_gip(conn, o, p, b.title, b.shoot_date, b.at_time, b.doc_url or None, (b.wish or "").strip() or None)
    if pack and p["role_code"] != "head":   # сценарии и ТЗ — HEAD одним сообщением
        from . import mktnotify
        mktnotify.on_pack(r["id"], pack, p)
    return {"id": r["id"], "status": st, "scenarios": len(pack)}


def ask_gip(conn, o: dict, p: dict, title: str, when: date, at_time: str | None, doc_url: str | None = None, wish: str | None = None) -> None:
    """Съёмку на объекте подтверждает Куратор ГИП; нет ГИП — HEAD. Сообщение в бот (и из «Идей» → «В съёмку», HEAD 22.12)."""
    tos = [g for g in (o["gip_person_id"], o["gip2_person_id"]) if g] or [
        (conn.execute("SELECT id FROM people WHERE role_code='head' AND status='active' ORDER BY id LIMIT 1").fetchone() or {}).get("id")]
    for to in tos:
        _tell(conn, to, f"🎥 {p['full_name']} предлагает съёмку на объекте «{o['title']}»: {when:%d.%m}"
              f"{' ' + at_time if at_time else ''} — {title}.{(' ТЗ: ' + doc_url) if doc_url else ''}"
              f"{(' Хотят снять: ' + wish + '.') if wish else ''}"
              f" Решаете вы: «Снимаюсь сам», «Назначить» человека с объекта или «Другая дата» — в «Проектах» → «Съёмки на моих объектах».")


@router.get("/shoots/mine")
def my_shoots(p: dict = Depends(active)):
    """Календарь съёмок Куратора ГИП (HEAD 26.11: агентство договаривается с ГИП в приложении, без HEAD): ждут ответа и в плане
    на его объектах, от вчера и дальше. HEAD — по объектам без Куратора ГИП (подтверждает за него)."""
    head = p["role_code"] == "head"
    with db.pool.connection() as conn:
        rows = conn.execute("""SELECT s.id, s.title, s.shoot_date, s.at_time, s.note, s.status, s.alt_date, s.alt_note, s.object_id, s.doc_url, o.gip_person_id, o.gip2_person_id, s.wish,
                                      s.shooter_id, s.shooter_answer, (SELECT full_name FROM people WHERE id=s.shooter_id) AS shooter, (SELECT count(*) FROM mkt_shoot_msgs m WHERE m.shoot_id=s.id) AS msgs,
                                      o.title AS object_title, o.city AS object_city, a.full_name AS author
                               FROM mkt_shoots s JOIN objects o ON o.id=s.object_id JOIN people a ON a.id=s.author_id
                               WHERE s.status IN ('proposed','planned') AND s.object_id <> 0 AND s.shoot_date >= current_date - 1
                                 AND """ + ("coalesce(o.gip_person_id, o.gip2_person_id) IS NULL" if head else "%s IN (o.gip_person_id, o.gip2_person_id)") + """
                               ORDER BY s.status <> 'proposed', s.shoot_date, s.at_time NULLS LAST, s.id""",
                            () if head else (p["id"],)).fetchall()
        from .shootroom import ack_state
        for r in rows:
            a = ack_state(conn, r)
            r["ready"] = a["ready"]
            r["need_ack"] = r["status"] == "planned" and (any(w["id"] == p["id"] and not w["ok"] for w in a["who"])
                                                          or not r["shooter_id"] or r["shooter_answer"] == "no")
    return {"items": rows, "waiting": sum(1 for r in rows if (r["status"] == "proposed" and not r["alt_date"]) or r["need_ack"])}


def _shoot(conn, sid: int) -> dict:
    s = conn.execute("""SELECT s.*, o.gip_person_id, o.gip2_person_id, o.title AS object_title FROM mkt_shoots s JOIN objects o ON o.id=s.object_id
                        WHERE s.id=%s""", (sid,)).fetchone()
    if not s:
        raise HTTPException(404, "Нет такой съёмки")
    return s


@router.post("/shoots/{sid}/answer")
def shoot_answer(sid: int, b: ShootAnswer, p: dict = Depends(active)):
    """ГИП объекта (или HEAD): «Подтверждаю» или «Другая дата» с датой и комментарием."""
    with db.pool.connection() as conn, conn.transaction():
        s = _shoot(conn, sid)
        if not (p["role_code"] == "head" or p["id"] in (s["gip_person_id"], s["gip2_person_id"])):
            raise HTTPException(403, "Съёмку подтверждает Куратор ГИП объекта")
        if s["status"] != "proposed":
            raise HTTPException(409, "Съёмка уже не ждёт ответа")
        if b.ok:
            conn.execute("""UPDATE mkt_shoots SET status='planned', confirmed_by=%s, confirmed_at=now(), alt_date=NULL, updated_at=now()
                            WHERE id=%s""", (p["id"], sid))
            from .shootroom import fingerprint, put_ack
            if p["id"] in (s["gip_person_id"], s["gip2_person_id"]):   # «Подтверждаю» = дата подходит и ТЗ прочитано (агентство 22.12)
                put_ack(conn, sid, p["id"], fingerprint(conn, {**s, "status": "planned"}))
            text = f"✅ {p['full_name']} подтвердил съёмку «{s['title']}» {s['shoot_date']:%d.%m} на объекте «{s['object_title']}»"
            text += " и прочитал ТЗ — можно выезжать." if s.get("doc_url") or conn.execute(
                "SELECT 1 FROM mkt_ideas WHERE shoot_id=%s", (sid,)).fetchone() else "."
        else:
            if not b.alt_date:
                raise HTTPException(400, "Укажите другую дату")
            conn.execute("UPDATE mkt_shoots SET alt_date=%s, alt_note=%s, updated_at=now() WHERE id=%s", (b.alt_date, b.note, sid))
            text = (f"📅 {p['full_name']} предлагает другую дату съёмки «{s['title']}»: {b.alt_date:%d.%m}"
                    f"{' — ' + b.note if b.note else ''}. Примите в карточке проекта.")
        db.audit(conn, p["id"], "shoot_answer", "mkt_shoots", sid, {"ok": b.ok, "alt": str(b.alt_date) if b.alt_date else None})
        _tell(conn, s["author_id"], text)
    return {"ok": True}


@router.post("/shoots/{sid}/accept")
def shoot_accept(sid: int, p: dict = Depends(active)):
    """Маркетинг принимает дату, которую предложил ГИП: съёмка в плане."""
    if p["role_code"] not in MKT:
        raise HTTPException(403, "Дату принимает маркетинг")
    with db.pool.connection() as conn, conn.transaction():
        s = _shoot(conn, sid)
        if s["status"] != "proposed" or not s["alt_date"]:
            raise HTTPException(409, "Другой даты нет")
        conn.execute("""UPDATE mkt_shoots SET status='planned', shoot_date=alt_date, alt_date=NULL, confirmed_by=%s, confirmed_at=now(),
                        updated_at=now() WHERE id=%s""", (s["gip_person_id"] or p["id"], sid))
        db.audit(conn, p["id"], "shoot_accept", "mkt_shoots", sid, {})
        for to in {s["gip_person_id"], s["gip2_person_id"]} - {None}:
            _tell(conn, to, f"✅ Съёмка «{s['title']}» на объекте «{s['object_title']}» — {s['alt_date']:%d.%m}, как вы предложили.")
    return {"ok": True}
