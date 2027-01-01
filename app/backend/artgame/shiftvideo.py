"""Видео «до» и «после» смены (HEAD 03.12.2026: «чтобы ребята делали фотографии и видео короткие до и после обязательно
каждый день… с подсказками»).

HEAD 03.12 уточнил: в начале смены — план работ и фото общим планом по каждой стене (видео «до» по желанию), в конце — фото и
видео «после» обязательно, видео не короче 8 с. Видео снимает приложение (~1,2 Мбит/с — 8–20 с ≈ 1–3 МБ), уходит через
офлайн-очередь после «Начать» / «Закончить» и ложится в «МЕДИА / Отчёты» сделки рядом с фото. «Не могу снять» (камера
не работает) — причина вместо видео, смене ⚠ (photocheck). В «Проверке» видео рядом с фото,
HEAD лучшее — «В Продакшн» (копия в «МЕДИА / Продакшн / Фото|Видео», для маркетинга).
"""
import sys
from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid5

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from . import db, drive
from .deps import require_head
from .work import active

router = APIRouter(prefix="/api")

MAX_DATA = 30_000_000   # data URL: ~22 МБ видео — с запасом на «Открыть камеру телефона», своя запись — 1–3 МБ
WAIT = timedelta(hours=1)   # сколько после «Закончить» верим, что видео ещё едет с телефона
TAG_RU = {"before": "до", "after": "после"}


WALLS = 4   # стен за смену с отдельной съёмкой «до/после» (HEAD 03.12: «работа может вестись сразу на нескольких стенах»)


def _wall(n: int, tag: str, many: bool) -> str:
    return f"«{TAG_RU[tag]}»" + (f" (стена {n})" if many else "")


class VideoIn(BaseModel):
    client_uid: UUID                     # у каждой отправки свой — повтор из офлайн-очереди не создаёт дубль
    tag: str = Field(pattern="^(before|after)$")
    wall: int = Field(default=1, ge=1, le=WALLS)
    close_kept: bool = False             # фото этой стены — крупный план, Claude просил переснять, человек оставил
    video: str | None = Field(default=None, max_length=MAX_DATA)
    reason: str | None = Field(default=None, max_length=300)   # «Не могу снять»: почему


@router.post("/shifts/by-uid/{shift_uid}/video")
def add_video(shift_uid: UUID, b: VideoIn, p: dict = Depends(active)):
    """Видео «до» (смена открыта) или «после» (смена закрыта, ещё на проверке) — к своей смене на объекте."""
    if not b.video and not (b.reason or "").strip():
        raise HTTPException(422, "Нужно видео или причина, почему снять нельзя")
    if b.video and not b.video.startswith("data:video/"):
        raise HTTPException(400, "Это не видео")
    with db.pool.connection() as conn:
        s = conn.execute("SELECT * FROM shifts WHERE client_uid=%s AND person_id=%s", (shift_uid, p["id"])).fetchone()
        if not s:
            raise HTTPException(404, "Смена не найдена")
        if s["status"] == "cancelled" or not s["object_id"] or s["kind"] != "work":   # HEAD 05.12: без сети видео догружается позже — и к проверенной
            raise HTTPException(400, "Видео добавляется к смене на объекте")
        old = conn.execute("SELECT * FROM shift_videos WHERE shift_id=%s AND wall=%s AND tag=%s", (s["id"], b.wall, b.tag)).fetchone()
        if old and old["file_id"]:
            return {"ok": True, "repeat": True}
        obj = conn.execute("SELECT * FROM objects WHERE id=%s", (s["object_id"],)).fetchone()
    fid = None
    if b.video:
        uid = uuid5(b.client_uid, "video")
        with db.pool.connection() as conn:
            f = conn.execute("SELECT id FROM files WHERE client_uid=%s", (uid,)).fetchone()
        if f:
            fid = f["id"]
        else:
            data, mime = drive.decode_data_url(b.video)
            mime = mime.split(";")[0]
            name = f"{datetime.now().strftime('%Y-%m-%d %H-%M')} {p['full_name']} — видео {TAG_RU[b.tag]} смены" + (f", стена {b.wall}" if b.wall > 1 else "")
            try:   # на Диск — без открытого соединения с базой (HEAD 16.11 «приложение зависает»)
                drive_id = drive.save_photo(None, obj, name, b.video, kind="photo")
            except Exception as ex:  # noqa: BLE001
                raise drive.fail(ex)
            with db.pool.connection() as conn, conn.transaction():
                f = conn.execute("""INSERT INTO files (client_uid, object_id, kind, name, mime, size, drive_id, note, uploaded_by)
                                    VALUES (%s,%s,'photo',%s,%s,%s,%s,%s,%s) ON CONFLICT (client_uid) DO NOTHING RETURNING id""",
                                 (uid, obj["id"], name, mime, len(data), drive_id, f"видео {TAG_RU[b.tag]} смены", p["id"])).fetchone()
                fid = f["id"] if f else conn.execute("SELECT id FROM files WHERE client_uid=%s", (uid,)).fetchone()["id"]
                db.audit(conn, p["id"], "file_add", "files", fid, {"kind": "video", "object": obj["id"], "shift": s["id"]})
    with db.pool.connection() as conn, conn.transaction():
        conn.execute("""INSERT INTO shift_videos (shift_id, wall, tag, file_id, reason, close_kept) VALUES (%s,%s,%s,%s,%s,%s)
                        ON CONFLICT (shift_id, wall, tag) DO UPDATE SET file_id=coalesce(EXCLUDED.file_id, shift_videos.file_id),
                          reason=CASE WHEN coalesce(EXCLUDED.file_id, shift_videos.file_id) IS NOT NULL THEN NULL ELSE EXCLUDED.reason END,
                          close_kept=shift_videos.close_kept OR EXCLUDED.close_kept""",
                     (s["id"], b.wall, b.tag, fid, None if fid else b.reason.strip(), b.close_kept))
        db.audit(conn, p["id"], "shift_video", "shifts", s["id"], {"wall": b.wall, "tag": b.tag, "file": fid, "reason": None if fid else b.reason})
        from . import photocheck   # видео дошло (или причина) — проверка смены заново
        photocheck.redo(conn, s["id"])
    return {"ok": True, "file_id": fid}


# ---------- большое видео без сжатия (HEAD 10.12) ----------
# «Видео большое (21 МБ), а этот телефон не смог его сжать» — видео стены не уходило совсем. Теперь телефон, который не сжал,
# шлёт оригинал: сервер выдаёт ссылку загрузки Google, телефон грузит прямо туда частями и в фоне (обрыв — продолжает с места),
# потом сообщает «готово», и видео встаёт к стене смены как обычное. Сервер сам файл не пропускает.
# HEAD 18.12 («загрузка видео очень медленная»): так теперь уходит ЛЮБОЕ видео смены, и сжатое тоже — прямо в Google, без
# base64 (+33 %) и без второго перегона «наш сервер → Google». add_video с video= остаётся для старых черновиков в телефонах.
MAX_ORIG = 1_000_000_000   # 1 ГБ: минута 4K с iPhone ~400 МБ, с запасом


class BigVideoIn(BaseModel):
    client_uid: UUID
    tag: str = Field(pattern="^(before|after)$")
    wall: int = Field(default=1, ge=1, le=WALLS)
    close_kept: bool = False
    wide: bool = False                   # кадр горизонтальный: принимаем с ⚠ (HEAD 27.12)
    name: str = Field(default="video.mp4", max_length=200)
    mime: str = Field(default="video/mp4", max_length=100)
    size: int = Field(gt=0, le=MAX_ORIG)


def _shift(conn, shift_uid: UUID, p: dict) -> dict:
    s = conn.execute("SELECT * FROM shifts WHERE client_uid=%s AND person_id=%s", (shift_uid, p["id"])).fetchone()
    if not s:
        raise HTTPException(404, "Смена не найдена")
    if s["status"] == "cancelled" or not s["object_id"] or s["kind"] != "work":
        raise HTTPException(400, "Видео добавляется к смене на объекте")
    return s


@router.post("/shifts/by-uid/{shift_uid}/video-big")
def big_start(shift_uid: UUID, b: BigVideoIn, request: Request, p: dict = Depends(active)):
    """Оригинал видео, который телефон не смог сжать: ссылка загрузки прямо в Google («МЕДИА / Отчёты» сделки)."""
    from .config import settings
    mime = b.mime.split(";")[0] if b.mime.startswith("video/") else "video/mp4"
    uid = uuid5(b.client_uid, "video")
    with db.pool.connection() as conn, conn.transaction():
        s = _shift(conn, shift_uid, p)
        old = conn.execute("SELECT file_id FROM shift_videos WHERE shift_id=%s AND wall=%s AND tag=%s", (s["id"], b.wall, b.tag)).fetchone()
        if old and old["file_id"]:
            return {"done": True, "repeat": True}
        obj = conn.execute("SELECT * FROM objects WHERE id=%s", (s["object_id"],)).fetchone()
        name = f"{datetime.now().strftime('%Y-%m-%d %H-%M')} {p['full_name']} — видео {TAG_RU[b.tag]} смены" + (f", стена {b.wall}" if b.wall > 1 else "")
        f = conn.execute("""INSERT INTO files (client_uid, object_id, kind, name, mime, size, note, status, uploaded_by)
                            VALUES (%s,%s,'photo',%s,%s,%s,%s,'uploading',%s) ON CONFLICT (client_uid) DO NOTHING RETURNING *""",
                         (uid, obj["id"], name, mime, b.size, f"видео {TAG_RU[b.tag]} смены", p["id"])).fetchone() \
            or conn.execute("SELECT * FROM files WHERE client_uid=%s", (uid,)).fetchone()
        if f["status"] == "ready":   # загрузка дошла, а «готово» потерялось — ставим к стене
            _bind(conn, p, s, b.wall, b.tag, f["id"], b.close_kept, b.wide)
            return {"done": True, "file_id": f["id"]}
        origin = request.headers.get("origin") or settings.public_origin
        try:
            d = drive.Drive()
            url = d.resumable(drive.folder_of(conn, obj, "photo", d), name + drive._ext(mime), mime, b.size, origin)
        except Exception as ex:  # noqa: BLE001
            raise drive.fail(ex)
        return {"file_id": f["id"], "upload_url": url}


class BigDoneIn(BaseModel):
    drive_id: str = Field(min_length=10, max_length=100)
    tag: str = Field(pattern="^(before|after)$")
    wall: int = Field(default=1, ge=1, le=WALLS)
    close_kept: bool = False
    wide: bool = False


@router.post("/shifts/by-uid/{shift_uid}/video-big/{file_id}/done")
def big_done(shift_uid: UUID, file_id: int, b: BigDoneIn, p: dict = Depends(active)):
    """Телефон догрузил оригинал: сверяем на Диске папку и размер, ставим видео к стене смены."""
    with db.pool.connection() as conn:
        s = _shift(conn, shift_uid, p)
        f = conn.execute("SELECT * FROM files WHERE id=%s AND uploaded_by=%s AND object_id=%s", (file_id, p["id"], s["object_id"])).fetchone()
        if not f:
            raise HTTPException(404, "Файл не найден")
        obj = conn.execute("SELECT * FROM objects WHERE id=%s", (s["object_id"],)).fetchone()
    if f["status"] != "ready":
        try:   # к Google — без открытого соединения с базой
            d = drive.Drive()
            m = d.meta(b.drive_id)
            with db.pool.connection() as conn:
                folder = drive.folder_of(conn, obj, "photo", d)
        except Exception as ex:  # noqa: BLE001
            raise drive.fail(ex)
        if folder not in m.get("parents", []) or int(m.get("size", -1)) != f["size"]:
            raise HTTPException(400, "Видео на Диске не совпало — отправь ещё раз")
    with db.pool.connection() as conn, conn.transaction():
        if f["status"] != "ready":
            conn.execute("UPDATE files SET drive_id=%s, status='ready' WHERE id=%s", (b.drive_id, file_id))
            db.audit(conn, p["id"], "file_add", "files", file_id, {"kind": "video", "object": obj["id"], "shift": s["id"], "orig": True})
        _bind(conn, p, s, b.wall, b.tag, file_id, b.close_kept, b.wide)
    return {"ok": True, "file_id": file_id}


def _bind(conn, p: dict, s: dict, wall: int, tag: str, fid: int, close_kept: bool, wide: bool = False) -> None:
    """Видео — к стене смены (как в add_video) и проверка смены заново."""
    conn.execute("""INSERT INTO shift_videos (shift_id, wall, tag, file_id, reason, close_kept, wide) VALUES (%s,%s,%s,%s,NULL,%s,%s)
                    ON CONFLICT (shift_id, wall, tag) DO UPDATE SET file_id=coalesce(shift_videos.file_id, EXCLUDED.file_id), reason=NULL,
                      wide=CASE WHEN shift_videos.file_id IS NULL THEN EXCLUDED.wide ELSE shift_videos.wide END,
                      close_kept=shift_videos.close_kept OR EXCLUDED.close_kept""", (s["id"], wall, tag, fid, close_kept, wide))
    db.audit(conn, p["id"], "shift_video", "shifts", s["id"], {"wall": wall, "tag": tag, "file": fid, "orig": True})
    from . import photocheck
    photocheck.redo(conn, s["id"])


def attach(conn, rows: list[dict]) -> None:
    """В «Проверке» и «Моих сменах»: x["videos"] = [{tag, url, file_id, prod, reason}]; x["video_req"] уже в строке."""
    from .files import sign
    ids = [r["id"] for r in rows]
    by = {}
    if ids:
        for v in conn.execute("""SELECT v.shift_id, v.wall, v.tag, v.file_id, v.reason, v.wide, f.review FROM shift_videos v LEFT JOIN files f ON f.id=v.file_id
                                 WHERE v.shift_id = ANY(%s) ORDER BY v.wall, v.tag DESC""", (ids,)).fetchall():
            by.setdefault(v["shift_id"], []).append({"wall": v["wall"], "tag": v["tag"], "file_id": v["file_id"], "reason": v["reason"], "wide": v["wide"],
                                                      "url": sign(v["file_id"], "content") if v["file_id"] else None,
                                                      "prod": v["review"] == "approved"})
        walls = {}   # фото ещё стен: {shift: [{wall, tag, url, full}]}
        for w in conn.execute("""SELECT shift_id, wall, tag, file_id FROM shift_photos WHERE shift_id = ANY(%s) AND wall IS NOT NULL
                                 ORDER BY wall, tag DESC, id""", (ids,)).fetchall():
            walls.setdefault(w["shift_id"], []).append({"wall": w["wall"], "tag": w["tag"], "url": sign(w["file_id"], "thumb"), "full": sign(w["file_id"], "content")})
    for r in rows:
        r["videos"] = by.get(r["id"], [])
        r["video_wait"] = waiting(r, r["videos"])
        after = [v for v in r["videos"] if v["tag"] == "after"]
        r["video_hold"] = bool(r.get("status") == "submitted" and r.get("video_req") and r.get("kind") == "work" and not any(v["file_id"] for v in after)
                               and any((v["reason"] or "").lower().startswith(LATER) for v in after))
        r["wall_photos"] = walls.get(r["id"], []) if ids else []


# ---------- «Дошлю сегодня» (HEAD 01.01: «Да, придерживать») ----------
# С 14.12 кнопку нажали 4 раза, видео не дослали ни разу. Смена с такой причиной не утверждается, пока видео не придёт или HEAD
# не отпустит её сам. Отпустил — причина начинается с FREED, дальше смена как все (и вечерний бот о ней не напоминает).
LATER = "дошлю сегодня"
FREED = "HEAD отпустил без видео"
HOLD_MSG = "Ждём видео «после»: сотрудник обещал дослать. Без видео — сначала «Отпустить без видео»"
HOLD_SQL = f"""({{s}}.video_req AND {{s}}.kind='work'
    AND EXISTS (SELECT 1 FROM shift_videos hv WHERE hv.shift_id={{s}}.id AND hv.tag='after' AND hv.file_id IS NULL AND lower(hv.reason) LIKE '{LATER}%%')
    AND NOT EXISTS (SELECT 1 FROM shift_videos hv WHERE hv.shift_id={{s}}.id AND hv.tag='after' AND hv.file_id IS NOT NULL))"""


def held(conn, sid: int) -> bool:
    return conn.execute(f"SELECT {HOLD_SQL.format(s='s')} AS h FROM shifts s WHERE s.id=%s", (sid,)).fetchone()["h"]


@router.post("/shift/{sid}/video-release")
def video_release(sid: int, p: dict = Depends(require_head)):
    """HEAD отпускает смену без обещанного видео: её снова можно утвердить."""
    with db.pool.connection() as conn, conn.transaction():
        s = conn.execute("SELECT id FROM shifts WHERE id=%s AND status='submitted' FOR UPDATE", (sid,)).fetchone()
        if not s:
            raise HTTPException(404, "Смены нет на проверке")
        if held(conn, sid):
            conn.execute("UPDATE shift_videos SET reason=left(%s || ' · ' || reason, 300) WHERE shift_id=%s AND tag='after' AND file_id IS NULL AND lower(reason) LIKE %s",
                         (FREED, sid, LATER + "%"))
            db.audit(conn, p["id"], "shift_video_release", "shifts", sid, {})
            from . import photocheck
            photocheck.redo(conn, sid)
    return {"ok": True}


def waiting(s: dict, videos: list[dict]) -> int:
    """Сколько видео «после» телефон ещё не догрузил (HEAD 05.12: без сети — в очереди телефона, дойдут сами)."""
    # HEAD 27.12: отметка ставится при каждом «Закончить» — прошёл час, а видео нет: больше не «грузится», пусть покажется «Дослать видео»
    sent = s.get("submitted_at")
    if sent and datetime.now(timezone.utc) - sent > WAIT:
        return 0
    return max(0, (s.get("video_wait") or 0) - sum(1 for v in videos if v["tag"] == "after"))


def flags(conn, s: dict) -> list[dict]:
    """Для photocheck: нет видео «до»/«после» у смены, где оно обязательно; «Не могу снять» — с причиной."""
    if not s.get("video_req"):
        return []
    have = {(v["wall"], v["tag"]): v for v in conn.execute("SELECT wall, tag, file_id, reason, close_kept, wide FROM shift_videos WHERE shift_id=%s",
                                                             (s["id"],)).fetchall()}
    walls = {1} | {w for w, _ in have} | {r["wall"] for r in conn.execute(   # стены, где что-то сняли «до» или «после»
        "SELECT DISTINCT wall FROM shift_photos WHERE shift_id=%s AND wall IS NOT NULL", (s["id"],)).fetchall()}
    many = len(walls) > 1
    wait = waiting(s, [{"tag": t} for _, t in have]) > 0
    out = []
    for n in sorted(walls):
        for tag in ("before", "after"):
            v = have.get((n, tag))
            if v and v["close_kept"]:
                out.append({"code": "close", "text": f"Фото {_wall(n, tag, many)} снято вблизи — просили переснять общим планом"})
    # HEAD 12.12: одно видео «после» на смену, но обязательное (раньше — на каждую стену); видео «до» — по желанию
    after = [v for (_, t), v in have.items() if t == "after" and v["file_id"]]
    if after:   # HEAD 27.12: горизонтальное принимаем, но с ⚠ — для рилс и сторис нужно вертикальное
        return out + ([{"code": "video_wide", "text": "Видео «после» горизонтальное — нужно вертикальное"}] if all(v["wide"] for v in after) else [])
    if wait:
        return out + [{"code": "video_wait", "text": "Видео «после» ещё не пришло с телефона"}]
    why = next((v["reason"] for (w, t), v in sorted(have.items()) if t == "after" and v["reason"] and v["reason"] != ONE_VIDEO), None)
    return out + [{"code": "video", "text": "Нет видео «после»" + (f": {why}" if why else "")}]


ONE_VIDEO = "одно видео на смену"   # стена 2+ с крупным фото: строка только ради отметки «вблизи», не причина


@router.post("/shift-media/{file_id}/prod")
def to_prod(file_id: int, p: dict = Depends(require_head)):
    """HEAD в «Проверке»: лучшее фото или видео смены — копией в «МЕДИА / Продакшн / Фото|Видео» (для маркетинга)."""
    with db.pool.connection() as conn, conn.transaction():
        f = conn.execute("""SELECT * FROM files WHERE id=%s AND status='ready' AND kind='photo' AND drive_id IS NOT NULL FOR UPDATE""",
                         (file_id,)).fetchone()
        if not f:
            raise HTTPException(404, "нет такого файла")
        from .media import approve   # 07.12: один путь в «Продакшн» (копия, отметка, лестница куратору)
        approve(conn, f, p)
    return {"ok": True, "prod": True}


class WallPhotoIn(BaseModel):
    client_uid: UUID
    wall: int = Field(ge=2, le=WALLS)    # стена 1 — фото «до/после» самой смены
    tag: str = Field(pattern="^(before|after)$")
    photo: str = Field(min_length=30, max_length=8_000_000)


@router.post("/shifts/by-uid/{shift_uid}/wall-photo")
def wall_photo(shift_uid: UUID, b: WallPhotoIn, p: dict = Depends(active)):
    """Фото «до»/«после» ещё одной стены смены (HEAD 03.12: «работа может вестись сразу на нескольких стенах»)."""
    from .work import _photo, _pre
    with db.pool.connection() as conn:
        s0 = conn.execute("SELECT object_id FROM shifts WHERE client_uid=%s AND person_id=%s AND status <> 'cancelled'",
                          (shift_uid, p["id"])).fetchone()
    pre = _pre(p, s0["object_id"], b.client_uid, "wall", b.photo, f"стена {b.wall} {TAG_RU[b.tag]}") if s0 else None
    with db.pool.connection() as conn, conn.transaction():
        s = conn.execute("SELECT * FROM shifts WHERE client_uid=%s AND person_id=%s", (shift_uid, p["id"])).fetchone()
        if not s:
            raise HTTPException(404, "Смена не найдена")
        if s["status"] == "cancelled" or not s["object_id"] or s["kind"] != "work":
            raise HTTPException(400, "Фото стены добавляется к смене на объекте")
        if conn.execute("""SELECT 1 FROM shift_photos sp JOIN files f ON f.id=sp.file_id WHERE sp.shift_id=%s AND f.client_uid=%s""",
                        (s["id"], uuid5(b.client_uid, "wall"))).fetchone():
            return {"ok": True, "repeat": True}
        fid = _photo(conn, p, s["object_id"], b.client_uid, "wall", b.photo, f"стена {b.wall} {TAG_RU[b.tag]}", pre)
        conn.execute("INSERT INTO shift_photos (shift_id, file_id, wall, tag) VALUES (%s,%s,%s,%s) ON CONFLICT DO NOTHING", (s["id"], fid, b.wall, b.tag))
        from . import photocheck
        photocheck.redo(conn, s["id"])
    return {"ok": True, "file_id": fid}


# ---------- «общий план» при съёмке (HEAD 03.12: «фотография стены до не должна быть просто близко сфотканной стенкой») ----------

FRAME_SCHEMA = {
    "type": "object",
    "properties": {
        "wide": {"type": "boolean", "description": "общий план: стена видна целиком (или почти целиком) и видно часть помещения — пол, потолок или соседние стены"},
        "hint": {"type": "string", "description": "если wide=false — одна короткая подсказка, как переснять, на «ты»; иначе пусто"},
    },
    "required": ["wide", "hint"],
    "additionalProperties": False,
}
FRAME_SYSTEM = ("Ты помогаешь художнику студии росписи стен ARTGAME снять фото-отчёт смены. Нужен ОБЩИЙ ПЛАН: стена, на которой работают, "
                "видна целиком или почти целиком, и видно немного помещения вокруг (пол, потолок, угол, соседняя стена, окно). "
                "Крупный план — когда в кадре только кусок стены или рисунка, нет краёв стены и ничего вокруг. "
                "Фасад здания или большой зал, снятый издалека, — это общий план. Сомневаешься — wide=true. Подсказка — до 80 знаков, по-русски.")


class FrameIn(BaseModel):
    photo: str = Field(min_length=30, max_length=8_000_000)


@router.post("/shifts/frame-check")
def frame_check(b: FrameIn, p: dict = Depends(active)):
    """Сразу после снимка «до»/«после»: общий план или крупный? Ничего не пишет. Нет ключа или Claude не ответил — ok
    (человека не держим; проверка смены потом всё равно посмотрит фото)."""
    from .config import settings
    if not settings.anthropic_key or not b.photo.startswith(("data:image/jpeg;base64,", "data:image/png;base64,")):
        return {"wide": True, "checked": False}
    import base64
    import io
    import json

    from PIL import Image

    from . import ai
    try:
        data, _ = drive.decode_data_url(b.photo)
        im = Image.open(io.BytesIO(data)).convert("RGB")
        im.thumbnail((768, 768))
        buf = io.BytesIO()
        im.save(buf, "JPEG", quality=80)
        r = ai.client(timeout=20).messages.create(
            model=ai.model("photo"), max_tokens=300,
            output_config={"effort": "low", "format": {"type": "json_schema", "schema": FRAME_SCHEMA}},
            system=FRAME_SYSTEM, messages=[{"role": "user", "content": [
                {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": base64.b64encode(buf.getvalue()).decode()}},
                {"type": "text", "text": "Это общий план стены?"}]}])
        ans = json.loads(next((x.text for x in r.content if x.type == "text"), "{}"))
    except Exception as ex:  # noqa: BLE001
        print(f"frame_check: {ex}", file=sys.stderr)
        return {"wide": True, "checked": False}
    wide = ans.get("wide") is not False
    return {"wide": wide, "checked": True,
            "hint": "" if wide else (str(ans.get("hint") or "").strip()[:120] or "Отойди дальше: нужна вся стена и немного помещения вокруг")}
