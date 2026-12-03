"""Видео «до» и «после» смены (HEAD 03.12.2026: «чтобы ребята делали фотографии и видео короткие до и после обязательно
каждый день… с подсказками»).

Видео ~10 с снимает приложение (запись сама останавливается), на телефоне оно маленькое (~1–3 МБ), уходит через офлайн-очередь
после «Начать» / «Закончить» и ложится в «МЕДИА / Отчёты» сделки рядом с фото. «Не могу снять» (камера не работает) —
причина вместо видео, смене ⚠ (photocheck). Бот напоминает, если видео «до» не дошло за час. В «Проверке» видео рядом с фото,
HEAD лучшее — «В Продакшн» (копия в «МЕДИА / Продакшн / Фото|Видео», для маркетинга).
"""
import sys
from datetime import datetime, timedelta
from uuid import UUID, uuid5

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from . import db, drive
from .deps import require_head
from .work import active

router = APIRouter(prefix="/api")

MAX_DATA = 30_000_000   # data URL: ~22 МБ видео — с запасом на «Открыть камеру телефона», своя запись — 1–3 МБ
REMIND_MIN = 60         # видео «до» не дошло за час после начала — напомнить (может лежать в очереди без сети)
TAG_RU = {"before": "до", "after": "после"}


class VideoIn(BaseModel):
    client_uid: UUID                     # у каждой отправки свой — повтор из офлайн-очереди не создаёт дубль
    tag: str = Field(pattern="^(before|after)$")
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
        if s["status"] not in ("open", "submitted") or not s["object_id"] or s["kind"] != "work":
            raise HTTPException(400, "Видео добавляется к смене на объекте, пока она не проверена")
        old = conn.execute("SELECT * FROM shift_videos WHERE shift_id=%s AND tag=%s", (s["id"], b.tag)).fetchone()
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
            name = f"{datetime.now().strftime('%Y-%m-%d %H-%M')} {p['full_name']} — видео {TAG_RU[b.tag]} смены"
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
        conn.execute("""INSERT INTO shift_videos (shift_id, tag, file_id, reason) VALUES (%s,%s,%s,%s)
                        ON CONFLICT (shift_id, tag) DO UPDATE SET file_id=coalesce(EXCLUDED.file_id, shift_videos.file_id),
                          reason=CASE WHEN EXCLUDED.file_id IS NOT NULL THEN NULL ELSE EXCLUDED.reason END""",
                     (s["id"], b.tag, fid, None if fid else b.reason.strip()))
        db.audit(conn, p["id"], "shift_video", "shifts", s["id"], {"tag": b.tag, "file": fid, "reason": None if fid else b.reason})
        from . import photocheck   # видео дошло (или причина) — проверка смены заново
        photocheck.redo(conn, s["id"])
    return {"ok": True, "file_id": fid}


def attach(conn, rows: list[dict]) -> None:
    """В «Проверке» и «Моих сменах»: x["videos"] = [{tag, url, file_id, prod, reason}]; x["video_req"] уже в строке."""
    from .files import sign
    ids = [r["id"] for r in rows]
    by = {}
    if ids:
        for v in conn.execute("""SELECT v.shift_id, v.tag, v.file_id, v.reason, f.review FROM shift_videos v LEFT JOIN files f ON f.id=v.file_id
                                 WHERE v.shift_id = ANY(%s) ORDER BY v.tag DESC""", (ids,)).fetchall():
            by.setdefault(v["shift_id"], []).append({"tag": v["tag"], "file_id": v["file_id"], "reason": v["reason"],
                                                      "url": sign(v["file_id"], "content") if v["file_id"] else None,
                                                      "prod": v["review"] == "approved"})
    for r in rows:
        r["videos"] = by.get(r["id"], [])


def flags(conn, s: dict) -> list[dict]:
    """Для photocheck: нет видео «до»/«после» у смены, где оно обязательно; «Не могу снять» — с причиной."""
    if not s.get("video_req"):
        return []
    have = {v["tag"]: v for v in conn.execute("SELECT tag, file_id, reason FROM shift_videos WHERE shift_id=%s", (s["id"],)).fetchall()}
    out = []
    for tag in ("before", "after"):
        v = have.get(tag)
        if v and v["file_id"]:
            continue
        out.append({"code": "video", "text": f"Нет видео «{TAG_RU[tag]}»" + (f": {v['reason']}" if v and v["reason"] else "")})
    return out


def remind(send, now: datetime) -> int:
    """Видео «до» не дошло за час после начала смены — человеку один раз: «открой приложение со связью / сними видео»."""
    sent = 0
    with db.pool.connection() as conn:
        rows = conn.execute(
            """SELECT s.id, s.started_at, pe.id AS pid, pe.tg_id, o.title FROM shifts s JOIN people pe ON pe.id=s.person_id
               JOIN objects o ON o.id=s.object_id
               WHERE s.video_req AND s.status='open' AND s.created_at < now() - make_interval(mins => %s)
                 AND s.created_at > now() - interval '1 day' AND pe.tg_id IS NOT NULL AND pe.status='active'
                 AND NOT EXISTS (SELECT 1 FROM shift_videos v WHERE v.shift_id=s.id AND v.tag='before')""", (REMIND_MIN,)).fetchall()
        for r in rows:
            key = f"shift_video:{r['id']}"
            if conn.execute("SELECT 1 FROM notices WHERE person_id=%s AND key=%s", (r["pid"], key)).fetchone():
                continue
            try:
                send(r["tg_id"], f"🎬 {r['title']}: видео «до» за сегодня не дошло. Если снял — открой приложение там, где есть связь, "
                                 "оно отправится само. Если нет — «Смена» → «Снять видео до» (10 секунд, вся стена).")
            except Exception as ex:  # noqa: BLE001
                print(f"shift_video {r['id']}: telegram {ex}", file=sys.stderr)
                continue
            conn.execute("INSERT INTO notices (person_id, key) VALUES (%s, %s) ON CONFLICT DO NOTHING", (r["pid"], key))
            conn.commit()
            sent += 1
    return sent


@router.post("/shift-media/{file_id}/prod")
def to_prod(file_id: int, p: dict = Depends(require_head)):
    """HEAD в «Проверке»: лучшее фото или видео смены — копией в «МЕДИА / Продакшн / Фото|Видео» (для маркетинга)."""
    with db.pool.connection() as conn, conn.transaction():
        f = conn.execute("""SELECT * FROM files WHERE id=%s AND status='ready' AND kind='photo' AND drive_id IS NOT NULL FOR UPDATE""",
                         (file_id,)).fetchone()
        if not f:
            raise HTTPException(404, "нет такого файла")
        if f["review"] == "approved":
            return {"ok": True, "prod": True}
        obj = conn.execute("SELECT * FROM objects WHERE id=%s", (f["object_id"],)).fetchone()
        mt = "video" if (f["mime"] or "").startswith("video/") else "photo"
        try:
            dr = drive.Drive()
            prod = dr.copy(f["drive_id"], drive.folder_of(conn, obj, "prod", dr, mt), drive.with_ext(f["name"], f["mime"]))
        except Exception as ex:  # noqa: BLE001
            raise drive.fail(ex)
        conn.execute("UPDATE files SET review='approved', reviewed_by=%s, reviewed_at=now(), prod_drive_id=%s WHERE id=%s", (p["id"], prod, file_id))
        db.audit(conn, p["id"], "media_review", "files", file_id, {"approve": True, "via": "review", "type": mt})
    return {"ok": True, "prod": True}
