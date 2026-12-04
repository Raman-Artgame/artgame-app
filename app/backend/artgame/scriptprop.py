"""Предложения по скриптам продаж (HEAD 30.11: «Почему так коряво и почему это в пульте?» — доработку скрипта от Ануара
прислали обращением, на Пульте она шла одной простынёй за край экрана).

МОП в «Учёбе → Скрипты» жмёт «Предложить правку» у реплики: «Было» подставляется само, он пишет «Стало» и «Почему».
HEAD видит их в «Ещё → Скрипты» карточками Было / Стало / Почему: «Принять в скрипт» (можно поправить «Стало») или
«Отклонить» с ответом; автору приходит ответ в бот. На Пульте — только строка «Предложения по скриптам: N».
Принятое ложится поверх зашифрованного свода (places/mop/scripts.json): script_overrides, свод не перешифровываем.
Старые обращения «Доработка · Скрипт» переносятся сюда сами (Было/Стало — из кавычек, Почему — после «что поменялось»).
"""
import difflib
import json
import re

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from . import db, places
from .deps import require_head
from .feedback import _send
from .work import active

router = APIRouter(prefix="/api")


def raw_scripts() -> dict | None:
    f = places.ROOT / "mop" / "scripts.json.enc"
    if not f.exists():
        return None
    return json.loads(places.decrypt(f.read_bytes(), "mop/scripts.json"))


def _items(data: dict) -> list:
    s = (data or {}).get("scr") or {}
    return [it for part in ("p1", "p2") for _, items in (s.get(part) or []) for it in items]


def apply(data: dict, conn) -> dict:
    """Принятые правки HEAD — поверх свода: ru реплики заменяется, отметка «обновлено»."""
    ov = {r["code"]: r for r in conn.execute("SELECT code, ru, title, updated_at FROM script_overrides ORDER BY code").fetchall()}
    seen = set()
    for it in _items(data):
        o = ov.get(it.get("c"))
        seen.add(it.get("c"))
        if o:
            it["ru"] = o["ru"]
            it["upd"] = o["updated_at"].date().isoformat()
    # Новые ситуации, которых нет в своде (Claude по итогам недели, HEAD 03.12) — отдельным разделом в конце
    new = [{"c": c, "s": o["title"] or "", "ru": o["ru"], "upd": o["updated_at"].date().isoformat()}
           for c, o in ov.items() if c not in seen]
    if new and isinstance(data.get("scr"), dict):
        data["scr"].setdefault("p2", []).append(["Новые ситуации (по итогам недель)", new])
    return data


# «от 10 000 за м²» в старом шаблоне МОП ниже любого пола ставки (разбор переписок 04.12, «запускаем всё» HEAD):
# ориентир за м² в скриптах — только из «Значений» (mural.easy.a, как в калькуляторе), цифру в коде не держим.
OLD_FLOOR = re.compile(r"от\s*10(?:[\s\u00a0\u202f]?000|\s*тыс\w*\.?)(\s*(?:₸|тг|тенге))?", re.I)


def fix_prices(data: dict) -> dict:
    from . import bx
    try:
        lo = float(bx._vals().get("mural.easy.a") or 0)
    except Exception:  # noqa: BLE001 — нет «Значений»: цифру не подставляем, только убираем «от 10 000»
        lo = 0
    to = f"от {int(lo):,} ₸".replace(",", " ") if lo else "по калькулятору"
    for it in _items(data):
        ru = it.get("ru") or ""
        if OLD_FLOOR.search(ru):
            it["ru"] = OLD_FLOOR.sub(to, ru)
            it["upd"] = it.get("upd") or "цена из «Значений»"
    return data


def scripts_for(conn) -> dict | None:
    data = raw_scripts()
    return fix_prices(apply(data, conn)) if data is not None else None


# ---------- перенос старых обращений «Скрипт» ----------

QUOTE = re.compile(r"[\"«“]([^\"«»“”]{30,})[\"»”]", re.S)
WHY = re.compile(r"что поменял\w*(?: и почему)?\s*\??", re.I)


def parse(text: str) -> dict:
    """«Текущий скрипт "…" Я бы … "…" ___ Что поменялось и почему? - …» → было / стало / почему."""
    t = (text or "").strip()
    body, why = t, ""
    m = WHY.search(t)
    if m:
        body, why = t[:m.start()], t[m.end():]
    q = [x.strip() for x in QUOTE.findall(body)]
    was, now = (q[0], q[1]) if len(q) >= 2 else ("", q[0] if q else body.strip(" _\n"))
    why = re.sub(r"(?:^|\s+)-\s+", "\n— ", " " + why.strip(" _\n")).strip()
    return {"was": was, "now": now, "why": why}


def guess_code(was: str, data: dict | None) -> str | None:
    if not was or not data:
        return None
    best, code = 0.0, None
    for it in _items(data):
        r = difflib.SequenceMatcher(None, was.lower(), (it.get("ru") or "").lower()).ratio()
        if r > best:
            best, code = r, it.get("c")
    return code if best >= 0.6 else None


def import_feedback(conn) -> int:
    rows = conn.execute("""SELECT f.* FROM feedback f WHERE f.status<>'done' AND f.place ~* 'скрипт'
                           AND NOT EXISTS (SELECT 1 FROM script_proposals s WHERE s.feedback_id=f.id)""").fetchall()
    if not rows:
        return 0
    try:
        data = raw_scripts()
    except Exception:  # noqa: BLE001 — нет ключа содержимого: перенесём без кода реплики
        data = None
    for f in rows:
        x = parse(f["text"])
        conn.execute("""INSERT INTO script_proposals (person_id, code, was, proposed, why, feedback_id, created_at)
                        VALUES (%s,%s,%s,%s,%s,%s,%s)""",
                     (f["person_id"], guess_code(x["was"], data), x["was"], x["now"], x["why"] or "", f["id"], f["created_at"]))
        conn.execute("UPDATE feedback SET status='done', answer=coalesce(answer, 'Перенесено в «Скрипты» — предложения по скриптам') WHERE id=%s", (f["id"],))
    return len(rows)


def count_new(conn) -> int:
    import_feedback(conn)
    return conn.execute("SELECT count(*) AS n FROM script_proposals WHERE status='new'").fetchone()["n"]


# ---------- API ----------

def _can_propose(p: dict) -> bool:
    return p["role_code"] in places.PLACES["mop"]["roles"]


class PropIn(BaseModel):
    code: str | None = Field(default=None, max_length=10)
    now: str = Field(min_length=5, max_length=4000)
    why: str = Field(default="", max_length=2000)


@router.post("/scripts/proposals")
def propose(b: PropIn, p: dict = Depends(active)):
    if not _can_propose(p):
        raise HTTPException(403, "только МОП и HEAD")
    was = ""
    if b.code:
        with db.pool.connection() as conn:
            data = scripts_for(conn)
        it = next((x for x in _items(data or {}) if x.get("c") == b.code), None)
        if not it:
            raise HTTPException(404, "нет такой реплики")
        was = it.get("ru") or ""
        if b.now.strip() == was.strip():
            raise HTTPException(422, "Текст не изменился")
    with db.pool.connection() as conn, conn.transaction():
        row = conn.execute("""INSERT INTO script_proposals (person_id, code, was, proposed, why) VALUES (%s,%s,%s,%s,%s) RETURNING *""",
                           (p["id"], b.code, was, b.now.strip(), b.why.strip())).fetchone()
        db.audit(conn, p["id"], "script_propose", "script", b.code or "", {"id": row["id"]})
    return row


@router.get("/scripts/proposals")
def proposals(p: dict = Depends(active)):
    head = p["role_code"] == "head"
    if not head and not _can_propose(p):
        raise HTTPException(403, "только МОП и HEAD")
    with db.pool.connection() as conn, conn.transaction():
        if head:
            import_feedback(conn)
        rows = conn.execute(
            """SELECT s.*, pe.full_name, d.full_name AS decided_name FROM script_proposals s JOIN people pe ON pe.id=s.person_id
               LEFT JOIN people d ON d.id=s.decided_by WHERE (%s OR s.person_id=%s)
               ORDER BY s.status<>'new', s.created_at DESC LIMIT 60""", (head, p["id"])).fetchall()
        codes = []
        if head:
            try:
                data = scripts_for(conn)
                codes = [{"c": x.get("c"), "s": x.get("s") or "", "ru": x.get("ru") or ""} for x in _items(data or {})]
            except HTTPException:
                codes = []
    return {"items": rows, "codes": codes}


class DecideIn(BaseModel):
    accept: bool
    code: str | None = Field(default=None, max_length=10)
    now: str | None = Field(default=None, max_length=4000)
    answer: str = Field(default="", max_length=2000)


@router.post("/scripts/proposals/{pid}")
def decide(pid: int, b: DecideIn, p: dict = Depends(require_head)):
    if p.get("_view_as"):
        raise HTTPException(403, "только HEAD")
    with db.pool.connection() as conn, conn.transaction():
        s = conn.execute("""SELECT s.*, pe.tg_id FROM script_proposals s JOIN people pe ON pe.id=s.person_id
                            WHERE s.id=%s FOR UPDATE OF s""", (pid,)).fetchone()
        if not s:
            raise HTTPException(404, "нет предложения")
        if s["status"] != "new":
            raise HTTPException(409, "уже решено")
        code = b.code or s["code"]
        now = (b.now or s["proposed"]).strip()
        if b.accept:
            if not code:
                raise HTTPException(422, "Выберите, какую реплику заменить")
            if not any(x.get("c") == code for x in _items(scripts_for(conn) or {})):
                raise HTTPException(404, "нет такой реплики")
            conn.execute("""INSERT INTO script_overrides (code, ru, proposal_id, updated_by) VALUES (%s,%s,%s,%s)
                            ON CONFLICT (code) DO UPDATE SET ru=EXCLUDED.ru, proposal_id=EXCLUDED.proposal_id,
                            updated_by=EXCLUDED.updated_by, updated_at=now()""", (code, now, pid, p["id"]))
        elif len(b.answer.strip()) < 3:
            raise HTTPException(422, "Напишите автору, почему не принимаем")
        row = conn.execute("""UPDATE script_proposals SET status=%s, code=%s, proposed=%s, answer=%s, decided_by=%s, decided_at=now()
                              WHERE id=%s RETURNING *""",
                           ("accepted" if b.accept else "rejected", code, now, b.answer.strip() or None, p["id"], pid)).fetchone()
        db.audit(conn, p["id"], "script_" + ("accept" if b.accept else "reject"), "script", code or "", {"id": pid})
    tg = s["tg_id"] if s["tg_id"] and s["tg_id"] > 0 else None
    _send(tg, (f"HEAD принял вашу правку скрипта {code}: теперь она в скриптах у всех МОП." if b.accept else
               f"HEAD не принял правку скрипта{' ' + code if code else ''}: {b.answer.strip()}") +
          (f" Комментарий: {b.answer.strip()}" if b.accept and b.answer.strip() else ""))
    return row
