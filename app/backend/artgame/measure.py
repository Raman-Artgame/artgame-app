"""Замер на объекте (HEAD 18.12: «продумать анкету выезда на замеры — чтобы можно было через приложение заполнять»).

Идея Ануара 14.12 («Анкета для встречи», бумажный лист): объект и контакт → помещения и размеры стен → особенности
поверхности → услуга и пожелания по рисунку → заметки менеджера (сроки, бюджет, фото/видео). В приложении то же самое
в карточке сделки, кнопками; размеры — по стенам, площадь считается сама. Фото каждой стены сжимается на телефоне и
ложится в «ДИЗАЙН / Фото объекта» сделки (как материалы дизайна — их сразу видит дизайнер). Без сети форма держится
на телефоне и уходит, когда сеть появится (офлайн-очередь, повтор по client_uid не плодит фото).

Заполняют МОП (своей сделки), дизайнеры и HEAD. Смотрят все, кто видит объект: дизайнер в задании, ГИП и бригада в
карточке проекта. Площадь в Битрикс сама не пишется — МОП жмёт «Площадь в сделку» (то же поле, что в шаге «Клиент»).
"""
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from psycopg.types.json import Jsonb
from pydantic import BaseModel, Field

from . import bx, db, drive
from .design import DESIGNERS
from .designtasks import ensure_object
from .files import links
from .work import active

router = APIRouter(prefix="/api")

# Варианты — те же подписи, что на экране (measure.jsx). Чего нет в списке, сервер отбрасывает.
PICK = {
    "service": ["Роспись", "Настенная печать", "Картина", "Комбинированный"],
    "place": ["Внутри", "Улица / фасад"],
    "material": ["Штукатурка", "Гипсокартон", "Бетон", "Кирпич", "Окрашенная стена", "Обои", "Плитка", "Дерево", "Металл", "Стекло"],
    "state": ["Ровная, готова", "Нужна шпаклёвка / грунт", "Трещины, сколы", "Старая краска отходит", "Сырость, плесень", "Фактурная"],
    "height": ["До 3 м", "3–5 м: стремянка / вышка", "Выше 5 м: леса, автовышка"],
    "obst": ["Розетки, выключатели", "Трубы, батареи", "Окна, двери", "Мебель, оборудование", "Выступы, ниши, колонны", "Вывески, камеры"],
    "light": ["Дневной свет", "Только лампы", "Темно — нужен свет"],
    "access": ["Можно днём", "Только ночью / после закрытия", "Нужен пропуск", "Есть электричество", "Есть вода", "Есть где хранить материалы", "Парковка рядом"],
    "has": ["Логотип в векторе", "Фирменные цвета / брендбук", "Референсы от клиента", "Фото и видео объекта сняты"],
}
ONE = {"place", "height", "budget"}
PICK["budget"] = ["До 300 тыс", "300 тыс – 1 млн", "1–3 млн", "3 млн+", "Не знаю"]   # как в брифе клиента (HEAD 30.11)
TEXT = {"org": 200, "address": 200, "site_name": 80, "site_phone": 40, "lpr": 120, "surf_note": 1000, "idea": 2000,
        "notes": 2000, "next": 300}
DATES = ("start", "deadline")
MAX_WALLS = 40
MAX_WALL_PHOTOS = 6
MAX_PHOTO = 8_000_000


def _num(v, top: float) -> float:
    try:
        x = round(float(str(v).replace(",", ".")), 2)
    except (TypeError, ValueError):
        return 0.0
    return x if 0 < x <= top else 0.0


def wall_area(w: dict) -> float:
    s = w["w"] * w["h"] * (w.get("n") or 1) - w.get("minus", 0)
    return round(max(s, 0), 2)


def clean(a: dict) -> dict:
    out: dict = {}
    for k, opts in PICK.items():
        v = a.get(k)
        vals = [v] if isinstance(v, str) else v if isinstance(v, list) else []
        vals = [x for x in vals if x in opts]
        if vals:
            out[k] = vals[0] if k in ONE else list(dict.fromkeys(vals))
    for k, n in TEXT.items():
        v = str(a.get(k) or "").strip()[:n]
        if v:
            out[k] = v
    for k in DATES:
        v = str(a.get(k) or "")[:10]
        if len(v) == 10 and v[4] == "-" and v[7] == "-":
            out[k] = v
    walls = []
    for x in (a.get("walls") or [])[:MAX_WALLS]:
        if not isinstance(x, dict):
            continue
        w = {"room": str(x.get("room") or "").strip()[:60], "w": _num(x.get("w"), 500), "h": _num(x.get("h"), 100),
             "n": int(_num(x.get("n"), 50)) or 1, "minus": _num(x.get("minus"), 5000), "note": str(x.get("note") or "").strip()[:200]}
        if w["room"] or w["w"] or w["h"] or w["note"]:
            w["area"] = wall_area(w) if w["w"] and w["h"] else 0
            walls.append(w)
    if walls:
        out["walls"] = walls
    return out


def total(data: dict) -> float:
    return round(sum(w.get("area") or 0 for w in data.get("walls", [])), 2)


def _can_write(p: dict, deal_id: int):
    """Дизайнеры и HEAD — любую сделку; МОП — только свою (как остальная карточка сделки)."""
    if p["role_code"] in DESIGNERS | {"head"}:
        return
    bx._deal(p, deal_id)


def _out(conn, deal_id: int) -> dict:
    m = conn.execute("""SELECT m.*, a.full_name AS by_name FROM deal_measures m JOIN people a ON a.id=m.updated_by
                        WHERE m.deal_id=%s""", (deal_id,)).fetchone()
    photos = conn.execute("""SELECT f.*, pe.full_name AS by FROM files f JOIN people pe ON pe.id=f.uploaded_by
                             WHERE f.object_id=%s AND f.kind='brief' AND f.status='ready' AND f.note LIKE 'замер%%'
                             ORDER BY f.created_at""", (deal_id,)).fetchall()
    ph = []
    for f in photos:
        x = links(f)
        try:
            x["wall"] = int(f["note"].split("стена ")[1].split()[0])
        except (IndexError, ValueError):
            x["wall"] = 0
        ph.append(x)
    if not m:
        return {"deal_id": deal_id, "data": {}, "area": 0, "by": "", "at": "", "photos": ph}
    return {"deal_id": deal_id, "data": m["data"], "area": float(m["area"]), "by": m["by_name"],
            "at": m["updated_at"].isoformat(), "photos": ph}


@router.get("/objects/{deal_id}/measure")
def get_measure(deal_id: int, p: dict = Depends(active)):
    with db.pool.connection() as conn:
        return _out(conn, deal_id)


class MeasureIn(BaseModel):
    client_uid: UUID | None = None
    data: dict


@router.post("/bx/deals/{deal_id}/measure")
def save_measure(deal_id: int, b: MeasureIn, p: dict = Depends(active)):
    _can_write(p, deal_id)
    data = clean(b.data)
    if not data:
        raise HTTPException(400, "Замер пустой — заполните хотя бы одну стену или заметку")
    area = total(data)
    with db.pool.connection() as conn, conn.transaction():
        was = conn.execute("SELECT area FROM deal_measures WHERE deal_id=%s FOR UPDATE", (deal_id,)).fetchone()
        conn.execute("""INSERT INTO deal_measures (deal_id, data, area, created_by, updated_by) VALUES (%s,%s,%s,%s,%s)
                        ON CONFLICT (deal_id) DO UPDATE SET data=EXCLUDED.data, area=EXCLUDED.area,
                          updated_by=EXCLUDED.updated_by, updated_at=now()""",
                     (deal_id, Jsonb(data), area, p["id"], p["id"]))
        db.audit(conn, p["id"], "measure_save", "deal_measures", deal_id,
                 {"walls": len(data.get("walls", [])), "area": area, "was": float(was["area"]) if was else None})
        return _out(conn, deal_id)


class PhotoIn(BaseModel):
    client_uid: UUID
    data: str = Field(max_length=MAX_PHOTO)
    wall: int = Field(ge=1, le=MAX_WALLS)
    room: str = Field(default="", max_length=60)


@router.post("/bx/deals/{deal_id}/measure/photo")
def measure_photo(deal_id: int, b: PhotoIn, p: dict = Depends(active)):
    """Фото стены с замера → «ДИЗАЙН / Фото объекта» сделки. Повтор из очереди (тот же client_uid) второй раз не грузится."""
    if not b.data.startswith(("data:image/jpeg;base64,", "data:image/png;base64,")):
        raise HTTPException(400, "Нужно фото (JPEG или PNG)")
    _can_write(p, deal_id)
    with db.pool.connection() as conn:
        if conn.execute("SELECT 1 FROM files WHERE client_uid=%s", (b.client_uid,)).fetchone():
            return {"ok": True, "dup": True}
        n = conn.execute("""SELECT count(*) AS n FROM files WHERE object_id=%s AND kind='brief' AND status='ready'
                            AND (note=%s OR note LIKE %s)""", (deal_id, f"замер · стена {b.wall}", f"замер · стена {b.wall} ·%")).fetchone()["n"]
        if n >= MAX_WALL_PHOTOS:
            raise HTTPException(400, f"На стену хватит {MAX_WALL_PHOTOS} фото")
        with conn.transaction():
            ensure_object(conn, deal_id)
        obj = conn.execute("SELECT * FROM objects WHERE id=%s", (deal_id,)).fetchone()
    data, mime = drive.decode_data_url(b.data)
    room = b.room.strip()
    name = f"{deal_id} Замер стена {b.wall}" + (f" {room}" if room else "") + f" ({n + 1})"
    try:
        drive_id = drive.save_photo(None, obj, name, b.data, kind="brief")   # к Google — без занятого соединения с базой
    except Exception as ex:
        raise drive.fail(ex)
    with db.pool.connection() as conn, conn.transaction():
        conn.execute("""INSERT INTO files (client_uid, object_id, kind, name, mime, size, drive_id, note, uploaded_by)
                        VALUES (%s,%s,'brief',%s,%s,%s,%s,%s,%s) ON CONFLICT (client_uid) DO NOTHING""",
                     (b.client_uid, deal_id, name, mime, len(data), drive_id, f"замер · стена {b.wall} · {room}".rstrip(" ·"), p["id"]))
        db.audit(conn, p["id"], "measure_photo", "objects", deal_id, {"wall": b.wall})
    return {"ok": True, "n": n + 1}
