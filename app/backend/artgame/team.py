"""«Команда» (HEAD 08.12, «да» на план): селфи сотрудника, колесо баланса у каждого (кураторы и HEAD + сам о себе раз в месяц).

Селфи: при входе экран «Добавь своё фото» (можно «Позже» — спросим на следующий день), фото — в person_photos,
ссылка на картинку подписана (в <img> заголовок не передать). Колесо — те же 12 пунктов, что на пробной (hrtrial.WHEEL), 1–10.
"""
import base64
import hashlib
import hmac
import time
from datetime import date

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from psycopg.types.json import Jsonb
from pydantic import BaseModel, Field

from . import db
from .files import _key
from .hrtrial import WHEEL, WHEEL_KEYS, WHEEL_MAX
from .work import active

router = APIRouter(prefix="/api")
TTL = 12 * 3600
MAX_PHOTO = 600_000
RATERS = {"head", "lead_artist", "artist_pro", "print_master", "lead_designer"}   # кто оценивает других (и галочка can_gip)


def _sig(pid: int, exp: int) -> str:
    return hmac.new(_key(), f"{pid}:selfie:{exp}".encode(), hashlib.sha256).hexdigest()[:32]


def photo_url(pid: int, at) -> str | None:
    if not at:
        return None
    exp = int(time.time() + TTL)
    return f"/api/people/{pid}/photo?exp={exp}&sig={_sig(pid, exp)}&v={int(at.timestamp())}"


def photo_ask(p: dict) -> bool:
    """Просим селфи у всех активных с ролью, пока его нет; «Позже» — до завтра. «Смотреть как» не трогаем.
    HEAD 12.12: с 13.12 обязательно — «Позже» больше нет (photo_must); HEAD не просим («мне можно не напоминать пока что»)."""
    if p.get("_view_as") or p.get("status") != "active" or not p.get("role_code") or p.get("photo_at") or p.get("role_code") == "head":
        return False
    return photo_must() or not (p.get("photo_later") and p["photo_later"] >= date.today())


PHOTO_MUST_FROM = date(2026, 12, 13)   # HEAD 12.12: «сделать обязательным с завтрашнего дня»


def photo_must() -> bool:
    from datetime import datetime
    from zoneinfo import ZoneInfo
    return datetime.now(ZoneInfo("Asia/Almaty")).date() >= PHOTO_MUST_FROM


class PhotoIn(BaseModel):
    data: str = Field(min_length=100, max_length=1_000_000)   # data:image/jpeg;base64,… — страница сама ужимает до ~600 px


@router.post("/me/photo")
def save_photo(b: PhotoIn, p: dict = Depends(active)):
    head, _, raw = b.data.partition(",")
    if not head.startswith("data:image/") or ";base64" not in head:
        raise HTTPException(400, "Нужна картинка")
    try:
        data = base64.b64decode(raw, validate=True)
    except ValueError:
        raise HTTPException(400, "Картинка не прочиталась — попробуй ещё раз")
    if len(data) > MAX_PHOTO:
        raise HTTPException(400, "Фото слишком большое")
    if not (data[:3] == b"\xff\xd8\xff" or data[:8] == b"\x89PNG\r\n\x1a\n" or data[8:12] == b"WEBP"):
        raise HTTPException(400, "Нужна фотография (JPEG или PNG)")
    with db.pool.connection() as conn, conn.transaction():
        conn.execute("""INSERT INTO person_photos (person_id, data) VALUES (%s, %s)
                        ON CONFLICT (person_id) DO UPDATE SET data=EXCLUDED.data, at=now()""", (p["id"], data))
        at = conn.execute("UPDATE people SET photo_at=now(), photo_later=NULL WHERE id=%s RETURNING photo_at", (p["id"],)).fetchone()["photo_at"]
        db.audit(conn, p["id"], "selfie", "people", p["id"], {})
    return {"ok": True, "photo_url": photo_url(p["id"], at)}


@router.post("/me/photo/later")
def photo_later(p: dict = Depends(active)):
    if photo_must():
        raise HTTPException(400, "С 13.12 фото обязательно — сделай селфи")
    with db.pool.connection() as conn:
        conn.execute("UPDATE people SET photo_later=current_date WHERE id=%s", (p["id"],))
    return {"ok": True}


@router.get("/people/{pid}/photo")
def photo(pid: int, exp: int, sig: str, v: int = 0):
    if exp < time.time() or not hmac.compare_digest(_sig(pid, exp), sig):
        raise HTTPException(403, "link expired")
    with db.pool.connection() as conn:
        r = conn.execute("SELECT data FROM person_photos WHERE person_id=%s", (pid,)).fetchone()
    if not r:
        raise HTTPException(404, "no photo")
    d = bytes(r["data"])
    mime = "image/png" if d[:4] == b"\x89PNG" else "image/webp" if d[8:12] == b"WEBP" else "image/jpeg"
    return Response(d, media_type=mime, headers={"Cache-Control": "private, max-age=86400"})


# ---------- «Команда» у руководителей среднего звена (HEAD 09.12, «да») ----------
LEAD_ROLES = RATERS - {"head"}


def is_lead(p: dict) -> bool:
    """Главные, Про, мастер печати, ведущий дизайнер (и второй ролью) и все с галочкой «Может быть куратором ГИП». Гость — нет."""
    if p.get("status") != "active" or p.get("guest_until") or p.get("role_code") == "head":
        return False
    return bool({p.get("role_code"), *(p.get("extra_roles") or [])} & LEAD_ROLES) or bool(p.get("can_gip"))


def people_only(p: dict) -> bool:
    """HEAD 22.12: Главному дизайнеру в «Команде» — только люди с контактами и «Мои кандидаты», без «Базы» и «Подрядчиков»."""
    return p.get("role_code") == "lead_designer"


def need_lead(p: dict) -> None:
    if not (p.get("role_code") == "head" or is_lead(p)):
        raise HTTPException(403, "«Команда» — у HEAD и руководителей: Главные, Про, мастер печати, ведущий дизайнер, кураторы ГИП")


@router.get("/team/people")
def team_people(p: dict = Depends(active)):
    """Лица команды без ставок, допусков и личных данных: имя, роль, фото, телефон для связи, метки."""
    need_lead(p)
    with db.pool.connection() as conn:
        rows = conn.execute("""SELECT p.id, p.full_name, p.nickname, p.role_code, p.extra_roles, p.acting_role, p.city, p.phone, p.tg_username,
                                      p.can_gip, p.guest_until, p.photo_at, p.created_at AS since,
                                      (SELECT max(c.hired_at) FROM candidates c WHERE c.person_id=p.id) AS hired_at
                               FROM people p WHERE p.status='active' AND p.role_code IS NOT NULL AND p.role_code <> 'head'
                               ORDER BY p.full_name""").fetchall()
    out = []
    for r in rows:
        r = dict(r)
        r["photo_url"] = photo_url(r["id"], r.pop("photo_at"))
        r["newbie"] = bool(r["hired_at"] and (date.today() - r["hired_at"].date()).days <= 30) if r["hired_at"] else False
        for k in ("since", "hired_at", "guest_until"):
            r[k] = r[k] and r[k].isoformat()
        out.append(r)
    return {"items": out}


# ---------- колесо баланса ----------
def can_rate(p: dict) -> bool:
    return p["role_code"] in RATERS or bool(p.get("can_gip")) or is_lead(p)


def layers(conn, person_ids: list[int], cand_ids: list[int] | None = None) -> dict | None:
    """Два слоя: «кураторы и HEAD» (все оценки, кроме самооценки) — среднее; «сам о себе» — последняя самооценка."""
    rows = conn.execute("""SELECT source, marks, at FROM wheel_marks WHERE person_id = ANY(%s) OR cand_id = ANY(%s) ORDER BY at""",
                        (person_ids, cand_ids or [])).fetchall()
    if not rows:
        return None
    others = [r for r in rows if r["source"] != "self"]
    mine = [r for r in rows if r["source"] == "self"]
    last_self = mine[-1]["marks"] if mine else {}
    axes = []
    for k, t, hint in WHEEL:
        v = [r["marks"][k] for r in others if isinstance(r["marks"].get(k), int)]
        s = last_self.get(k)
        axes.append({"k": k, "t": t, "hint": hint, "cur": round(sum(v) / len(v), 1) if v else None, "self": s if isinstance(s, int) else None})
    got = [a for a in axes if a["cur"] is not None]
    top = sorted(got, key=lambda a: -a["cur"])
    return {"axes": axes, "n": len(others), "n_self": len(mine), "max": WHEEL_MAX,
            "self_at": mine[-1]["at"].isoformat() if mine else None,
            "avg": round(sum(a["cur"] for a in got) / len(got), 1) if got else None,
            "best": [a["t"] for a in top[:3] if a["cur"] >= 8], "weak": [a["t"] for a in top[::-1][:3] if a["cur"] <= 6],
            "gap": [a["t"] for a in axes if a["cur"] is not None and a["self"] is not None and abs(a["cur"] - a["self"]) >= 2]}


class WheelIn(BaseModel):
    person_id: int
    marks: dict[str, int]
    note: str = Field(default="", max_length=2000)
    object_id: int | None = None


@router.post("/team/wheel")
def rate(b: WheelIn, p: dict = Depends(active)):
    miss = [t for k, t, _ in WHEEL if b.marks.get(k) not in range(1, WHEEL_MAX + 1)]
    if miss:
        raise HTTPException(400, "Оцени все пункты: " + ", ".join(miss))
    me = b.person_id == p["id"]
    if not me and not can_rate(p):
        raise HTTPException(403, "Оценивают куратор, Главный, Про, Мастер печати, Главный дизайнер и HEAD")
    note = " ".join(b.note.split())
    if not me and len(note) < 30:
        raise HTTPException(400, "Напиши отзыв хотя бы в пару предложений: что хорошо и что подтянуть")
    src = "self" if me else "head" if p["role_code"] == "head" else "curator"
    with db.pool.connection() as conn, conn.transaction():
        if not conn.execute("SELECT 1 FROM people WHERE id=%s AND status='active'", (b.person_id,)).fetchone():
            raise HTTPException(404, "Нет такого сотрудника")
        if me:   # самооценка — одна в месяц: повтор в том же месяце заменяет прежнюю
            conn.execute("""DELETE FROM wheel_marks WHERE person_id=%s AND source='self' AND date_trunc('month', at) = date_trunc('month', now())""", (p["id"],))
        conn.execute("""INSERT INTO wheel_marks (source, person_id, object_id, by_id, marks, note) VALUES (%s,%s,%s,%s,%s,%s)""",
                     (src, b.person_id, b.object_id, p["id"], Jsonb({k: b.marks[k] for k in WHEEL_KEYS}), note or None))
        db.audit(conn, p["id"], "wheel", "people", b.person_id, {"source": src})
        return {"ok": True, "wheel": layers(conn, [b.person_id])}


@router.get("/team/wheel/my")
def my_wheel(p: dict = Depends(active)):
    """«Моё колесо» в «Кабинете»: раз в месяц оценить себя; рядом — как видят кураторы."""
    with db.pool.connection() as conn:
        done = conn.execute("""SELECT 1 FROM wheel_marks WHERE person_id=%s AND source='self'
                               AND date_trunc('month', at) = date_trunc('month', now())""", (p["id"],)).fetchone()
        return {"due": not done and p["role_code"] != "head", "wheel": layers(conn, [p["id"]]),
                "items": [[k, t, h] for k, t, h in WHEEL], "max": WHEEL_MAX}


@router.get("/team/wheel/{pid}")
def person_wheel(pid: int, p: dict = Depends(active)):
    if pid != p["id"] and not can_rate(p):
        raise HTTPException(403, "нет доступа")
    with db.pool.connection() as conn:
        last = conn.execute("""SELECT w.source, w.note, w.at, b.full_name AS by FROM wheel_marks w LEFT JOIN people b ON b.id=w.by_id
                               WHERE w.person_id=%s AND w.source<>'self' AND w.note IS NOT NULL ORDER BY w.at DESC LIMIT 6""", (pid,)).fetchall()
        return {"wheel": layers(conn, [pid]), "items": [[k, t, h] for k, t, h in WHEEL], "max": WHEEL_MAX,
                "notes": [{**r, "at": r["at"].isoformat()} for r in last]}
