"""Файлы объектов: фото, дизайн, документы, чеки. Хранятся на Диске, работа — только через приложение.

Кто видит: фото и дизайн — все активные; документы — HEAD, МОП, главные; чеки — HEAD и проверяющие (в расходах).
Кто грузит: фото — все; дизайн — зона «Дизайн» или HEAD; документы — HEAD, МОП, главные.
Ссылки на просмотр подписаны и живут 12 часов (картинке в <img> заголовок не передать).
"""
import fcntl
import hashlib
import hmac
import os
import tempfile
import re
import sys
import time
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import quote
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import Response, StreamingResponse
from pydantic import BaseModel, Field

from . import db, drive
from .config import settings
from .work import active

router = APIRouter(prefix="/api")

DOC_ROLES = {"head", "mop", "mop_vip", "artist_pro", "lead_artist", "print_master", "lead_designer"}   # Про — выше Главного (HEAD 09.11)
KINDS = ("photo", "design", "doc", "media", "brief")   # brief — материалы к ТЗ дизайнеру (HEAD 26.11)
PROD = {"lead_artist", "artist_pro", "print_master", "lead_designer", "head"}   # «Продакшн» (HEAD 08.11; Главный дизайнер — 10.11)
TTL = 12 * 3600
MAX_PHOTO = 8_000_000
MAX_BIG = 2_000_000_000  # 2 ГБ на файл дизайна


def can_see(p: dict, kind: str) -> bool:
    if kind in ("photo", "design", "media", "brief"):
        return True
    if kind == "doc":
        return p["role_code"] in DOC_ROLES
    return p["role_code"] == "head"


def can_prod(p: dict) -> bool:
    """«Продакшн»: роль из PROD или переключатель «Оплачиваемые рилс» у человека (HEAD 09.11: Глеб)."""
    return p["role_code"] in PROD or bool(p.get("reels"))


def can_upload(p: dict, kind: str) -> bool:
    if kind == "photo":
        return True
    # дизайнер — по роли, а не только по зоне «design» (01.12, Глеб: «Файлы пачкой» → «no access», зоны у него не было)
    designer = p["role_code"] in ("lead_designer", "designer_asst") or "design" in (p.get("zones") or [])
    if kind == "design":
        return p["role_code"] == "head" or designer
    if kind == "brief":   # фото стен, развёртки, примеры: МОП из «Нужен дизайн», дизайнер из задачи
        return p["role_code"] in ("head", "mop", "mop_vip") or designer
    if kind == "media":
        return can_prod(p) or p["role_code"] == "marketer"   # маркетинг кладёт снятое в папку сделки (HEAD 14.11)
    return p["role_code"] in DOC_ROLES


def _key() -> bytes:
    return hashlib.sha256(b"artgame-files:" + settings.bot_token.encode()).digest()


def sign(file_id: int, what: str, now: float | None = None) -> str:
    exp = int((now or time.time()) + TTL)
    sig = hmac.new(_key(), f"{file_id}:{what}:{exp}".encode(), hashlib.sha256).hexdigest()[:32]
    return f"/api/files/{file_id}/{what}?exp={exp}&sig={sig}"


def check_sig(file_id: int, what: str, exp: int, sig: str):
    good = hmac.new(_key(), f"{file_id}:{what}:{exp}".encode(), hashlib.sha256).hexdigest()[:32]
    if exp < time.time() or not hmac.compare_digest(good, sig):
        raise HTTPException(403, "link expired")


def links(f: dict) -> dict:
    out = {k: f.get(k) for k in ("id", "object_id", "kind", "name", "mime", "size", "note", "status", "created_at",
                                 "media_type", "review", "review_note", "brief_role", "uploaded_by")}
    out["by"] = f.get("by")
    out["approved_at"] = f["approved_at"].isoformat() if f.get("approved_at") else None   # эскиз «В работу» (эстафета, HEAD 26.11)
    if f["status"] == "ready":
        out["url"] = sign(f["id"], "content")
        out["thumb"] = sign(f["id"], "thumb") if (f["mime"] or "").startswith("image/") else None
        # кадр видео (HEAD 24.11, «Продакшн»): Диск делает его сам через несколько минут после загрузки; нет — на экране значок ▶
        out["poster"] = sign(f["id"], "thumb") if (f["mime"] or "").startswith("video/") or f.get("media_type") in ("video", "reels") else None
    return out


def get_object(conn, object_id: int) -> dict:
    o = conn.execute("SELECT * FROM objects WHERE id=%s", (object_id,)).fetchone()
    if not o:
        raise HTTPException(404, "no object")
    if o["id"] == 0:  # «Офис / без объекта» — только для трат, своей папки на Диске нет (HEAD 08.11)
        raise HTTPException(400, "files need a deal")
    return o


@router.get("/objects")
def objects(p: dict = Depends(active)):
    with db.pool.connection() as conn:
        return conn.execute(
            """SELECT o.id, o.title, o.city, o.status,
                      count(f.id) FILTER (WHERE f.kind='photo')  AS photos,
                      count(f.id) FILTER (WHERE f.kind='design') AS designs
               FROM objects o LEFT JOIN files f ON f.object_id=o.id AND f.status='ready'
               WHERE o.status='active' AND o.id<>0 GROUP BY o.id ORDER BY o.id DESC""").fetchall()


@router.get("/objects/{object_id}/files")
def object_files(object_id: int, kind: str = "photo", p: dict = Depends(active)):
    if kind not in KINDS or not can_see(p, kind):
        raise HTTPException(403, "no access")
    with db.pool.connection() as conn:
        get_object(conn, object_id)
        # фото отменённой смены в галерею объекта не попадают (HEAD 14.11: Индира отменила смену, внесённую не на тот объект,
        # а её фото остались в 1611). Файлы не удаляются — остаются на Диске и у смены.
        rows = conn.execute("""SELECT f.*, pe.full_name AS by FROM files f JOIN people pe ON pe.id=f.uploaded_by
                               WHERE f.object_id=%s AND f.kind=%s AND f.status='ready'
                                 AND NOT (EXISTS (SELECT 1 FROM shifts s LEFT JOIN shift_photos sp ON sp.shift_id=s.id
                                                  WHERE s.status='cancelled' AND (s.photo_before=f.id OR s.photo_after=f.id OR sp.file_id=f.id))
                                          AND NOT EXISTS (SELECT 1 FROM shifts s LEFT JOIN shift_photos sp ON sp.shift_id=s.id
                                                  WHERE s.status<>'cancelled' AND (s.photo_before=f.id OR s.photo_after=f.id OR sp.file_id=f.id)))
                               ORDER BY (f.approved_at IS NOT NULL) DESC, f.created_at DESC""",
                            (object_id, kind)).fetchall()
    return [links(f) for f in rows]


class PhotoIn(BaseModel):
    client_uid: UUID
    data: str = Field(max_length=MAX_PHOTO)
    note: str | None = None


def _photo_name(p: dict, obj_id: int, note: str | None) -> str:
    return f"{obj_id} {p['full_name']} {time.strftime('%Y-%m-%d %H-%M-%S')}" + (f" {note}" if note else "")


def preupload(p: dict, object_id: int | None, client_uid, data_url: str | None, note: str | None = None) -> dict | None:
    """Фото — на Диск ДО транзакции (HEAD 16.11 «приложение зависает»): пока файл идёт к Google, соединение с базой
    свободно. Результат передаётся в store_photo(pre=…). Нечего грузить или фото уже есть — None."""
    if not object_id or not data_url or len(data_url) < 30:
        return None
    if not data_url.startswith(("data:image/jpeg;base64,", "data:image/png;base64,")):
        raise HTTPException(400, "bad photo")
    with db.pool.connection() as conn:
        if conn.execute("SELECT 1 FROM files WHERE client_uid=%s", (client_uid,)).fetchone():
            return None
        obj = get_object(conn, object_id)
    name = _photo_name(p, object_id, note)
    data, mime = drive.decode_data_url(data_url)
    try:
        drive_id = drive.save_photo(None, obj, name, data_url, kind="photo")
    except Exception as ex:
        raise drive.fail(ex)
    return {"uid": str(client_uid), "object_id": object_id, "name": name, "drive_id": drive_id, "size": len(data), "mime": mime}


def store_photo(conn, p: dict, obj: dict, client_uid, data_url: str, note: str | None = None, pre: dict | None = None) -> dict:
    """Фото с объекта → МЕДИА / Отчёты сделки + карточка файла. Повтор с тем же client_uid не создаёт дубль.
    pre — фото уже на Диске (preupload): здесь только короткая запись в базу."""
    if not data_url.startswith(("data:image/jpeg;base64,", "data:image/png;base64,")):
        raise HTTPException(400, "bad photo")
    dup = conn.execute("SELECT * FROM files WHERE client_uid=%s", (client_uid,)).fetchone()
    if dup:
        return dup
    if pre and pre["uid"] == str(client_uid) and pre["object_id"] == obj["id"]:
        name, mime, drive_id, size = pre["name"], pre["mime"], pre["drive_id"], pre["size"]
    else:
        data, mime = drive.decode_data_url(data_url)
        size = len(data)
        name = _photo_name(p, obj["id"], note)
        try:
            drive_id = drive.save_photo(conn, obj, name, data_url, kind="photo")
        except Exception as ex:
            raise drive.fail(ex)
    f = conn.execute("""INSERT INTO files (client_uid, object_id, kind, name, mime, size, drive_id, note, uploaded_by)
                        VALUES (%s,%s,'photo',%s,%s,%s,%s,%s,%s) ON CONFLICT (client_uid) DO NOTHING RETURNING *""",
                     (client_uid, obj["id"], name, mime, size, drive_id, note, p["id"])).fetchone()
    if not f:
        return conn.execute("SELECT * FROM files WHERE client_uid=%s", (client_uid,)).fetchone()
    db.audit(conn, p["id"], "file_add", "files", f["id"], {"kind": "photo", "object": obj["id"]})
    return f


@router.post("/objects/{object_id}/photos")
def add_photo(object_id: int, body: PhotoIn, p: dict = Depends(active)):
    """Фото с объекта: сжато на телефоне, может прийти из офлайн-очереди."""
    pre = preupload(p, object_id, body.client_uid, body.data, body.note)
    with db.pool.connection() as conn, conn.transaction():
        f = store_photo(conn, p, get_object(conn, object_id), body.client_uid, body.data, body.note, pre=pre)
        return links({**f, "by": p["full_name"]})


class UploadIn(BaseModel):
    client_uid: UUID
    kind: str
    media_type: str | None = None   # «Продакшн»: photo | video | reels
    name: str = Field(min_length=1, max_length=200)
    mime: str = "application/octet-stream"
    size: int = Field(gt=0, le=MAX_BIG)
    note: str | None = None


def own_prod(p: dict, f: dict) -> bool:
    """HEAD 18.12 («загрузка очень медленная»): своё фото/видео HEAD сразу идёт в «Продакшн» (07.12). Раньше файл ложился в
    «Отчёты», а после загрузки Диск копировал его в «Продакшн» — для видео в сотни МБ это ещё десятки секунд ожидания на
    телефоне и двойное место на Диске. Теперь своё HEAD грузится прямо в «МЕДИА / Продакшн / Фото|Видео», без копии."""
    return (f["kind"] == "media" and f.get("media_type") in ("photo", "video") and f.get("review") == "pending"
            and p["role_code"] == "head" and not p.get("_view_as"))


@router.post("/objects/{object_id}/uploads")
def start_upload(object_id: int, body: UploadIn, request: Request, p: dict = Depends(active)):
    """Большой файл (дизайн, документ, видео): сервер выдаёт ссылку, телефон грузит прямо в Google."""
    crew = False
    if body.kind == "media" and not can_upload(p, body.kind) and not p.get("_view_as"):
        # HEAD 30.11: продакшн может загрузить любой из бригады объекта — файл ждёт подтверждения куратора ГИП (prodladder)
        with db.pool.connection() as conn:
            crew = bool(conn.execute("SELECT 1 FROM object_crew WHERE object_id=%s AND person_id=%s", (object_id, p["id"])).fetchone()
                        or db.is_gip(conn, object_id, p["id"]))
            gip = crew and db.is_gip(conn, object_id, p["id"])
        if not crew:
            raise HTTPException(403, "no access")
        crew = not gip
    elif body.kind not in KINDS or not can_upload(p, body.kind):
        raise HTTPException(403, "Нет прав загружать сюда такие файлы — напиши HEAD")
    media = body.kind == "media"
    if media and body.media_type not in ("photo", "video", "reels"):
        raise HTTPException(400, "bad media_type")
    if media and body.media_type == "reels" and not can_prod(p):   # рилс в «Продакшн» оплачивается команде; агентство готовое грузит в публикацию
        raise HTTPException(400, "готовый рилс загрузи в публикацию: «План → + Публикация → Загрузить готовое»")
    origin = request.headers.get("origin") or settings.public_origin
    with db.pool.connection() as conn, conn.transaction():
        obj = get_object(conn, object_id)
        if body.kind == "design":
            # Малика 10.12: «из-за долгой загрузки не было видно, загружает ли он файл — один эскиз добавила несколько раз».
            # Тот же файл (имя и размер) в эскизах сделки за 3 дня — второй раз не добавляем.
            same = conn.execute("""SELECT id FROM files WHERE object_id=%s AND kind='design' AND status='ready' AND name=%s AND size=%s
                                   AND created_at > now() - interval '3 days' AND client_uid<>%s LIMIT 1""",
                                (object_id, body.name, body.size, body.client_uid)).fetchone()
            if same:
                return {"file_id": same["id"], "done": True, "dup": True}
        f = conn.execute("""INSERT INTO files (client_uid, object_id, kind, name, mime, size, note, status, uploaded_by, media_type, review, gip_ok)
                            VALUES (%s,%s,%s,%s,%s,%s,%s,'uploading',%s,%s,%s,%s) ON CONFLICT (client_uid) DO NOTHING RETURNING *""",
                         (body.client_uid, object_id, body.kind, body.name, body.mime, body.size, body.note, p["id"],
                          body.media_type if media else None, "pending" if media else None, False if crew else None)).fetchone()
        if not f:
            f = conn.execute("SELECT * FROM files WHERE client_uid=%s", (body.client_uid,)).fetchone()
            if f["status"] == "ready":
                return {"file_id": f["id"], "done": True}
        try:
            d = drive.Drive()
            url = d.resumable(drive.folder_of(conn, obj, "prod" if own_prod(p, f) else body.kind, d, body.media_type),
                              body.name, body.mime, body.size, origin)
        except Exception as ex:
            raise drive.fail(ex)
        return {"file_id": f["id"], "upload_url": url}


class DoneIn(BaseModel):
    drive_id: str = Field(min_length=10, max_length=100)


@router.post("/files/{file_id}/done")
def finish_upload(file_id: int, body: DoneIn, p: dict = Depends(active)):
    """Телефон закончил загрузку. Сервер сверяет, что файл лёг в нужную папку и размер совпал."""
    with db.pool.connection() as conn, conn.transaction():
        f = conn.execute("SELECT * FROM files WHERE id=%s AND uploaded_by=%s", (file_id, p["id"])).fetchone()
        if not f:
            raise HTTPException(404)
        if f["status"] == "ready":
            return links({**f, "by": p["full_name"]})
        obj = get_object(conn, f["object_id"])
        try:
            d = drive.Drive()
            m = d.meta(body.drive_id)
            own = own_prod(p, f)
            folder = drive.folder_of(conn, obj, "prod" if own else f["kind"], d, f.get("media_type"))
            if own and folder not in m.get("parents", []):   # начато до 18.12 — файл в «Отчётах», дальше копия, как раньше
                own, folder = False, drive.folder_of(conn, obj, f["kind"], d, f.get("media_type"))
        except Exception as ex:
            raise drive.fail(ex)
        if folder not in m.get("parents", []) or int(m.get("size", -1)) != f["size"]:
            raise HTTPException(400, "file mismatch")
        f = conn.execute("UPDATE files SET drive_id=%s, status='ready', mime=%s WHERE id=%s RETURNING *",
                         (body.drive_id, m.get("mimeType") or f["mime"], file_id)).fetchone()
        db.audit(conn, p["id"], "file_add", "files", file_id, {"kind": f["kind"], "object": f["object_id"]})
        if f["kind"] == "media" and p["role_code"] == "head" and not p.get("_view_as") and f.get("review") == "pending":
            # HEAD 07.12: «почему моё видео ждёт HEAD?» — своё HEAD не утверждает сам себе: с любой кнопки сразу в «Продакшн»
            from .media import approve
            try:
                with conn.transaction():
                    approve(conn, f, p, via="head_upload", in_prod=own)
                f = conn.execute("SELECT * FROM files WHERE id=%s", (file_id,)).fetchone()
            except Exception as ex:  # noqa: BLE001 — Диск не скопировал: файл загружен, останется в ленте «В Продакшн»
                print(f"head upload {file_id}: {ex}", file=sys.stderr)
        if f["kind"] == "media" and f.get("gip_ok") is not False:   # продакшн пришёл — лестница куратору стоп (HEAD 30.11)
            from . import prodladder
            prodladder.arrived(conn, f["object_id"])
        return links({**f, "by": p["full_name"]})


@router.post("/files/{file_id}/archive")
def archive(file_id: int, p: dict = Depends(active)):
    """Убрать из ленты: автор или HEAD; лишний эскиз — ещё и Главный дизайнер (Малика 10.12). На Диске файл остаётся."""
    with db.pool.connection() as conn, conn.transaction():
        f = conn.execute("SELECT id, kind, object_id, uploaded_by, approved_at FROM files WHERE id=%s", (file_id,)).fetchone()
        if not f or not (f["uploaded_by"] == p["id"] or p["role_code"] == "head"
                         or (f["kind"] == "design" and p["role_code"] == "lead_designer")):
            raise HTTPException(403)
        if f["kind"] == "design" and f["approved_at"]:
            raise HTTPException(409, "Этот эскиз отмечен «В работу» — его видят МОП и бригада. Сначала «Снять», потом убрать.")
        row = conn.execute("UPDATE files SET status='archived' WHERE id=%s RETURNING id, kind, object_id", (file_id,)).fetchone()
        if row["kind"] == "media" and row["object_id"]:   # 06.12: убрали последний продакшн — проект снова его ждёт
            from . import prodladder
            prodladder.recheck(conn, row["object_id"])
        db.audit(conn, p["id"], "file_archive", "files", file_id, {"kind": f["kind"], "object": f["object_id"]})
    return {"ok": True}


def _ready(file_id: int) -> dict:
    with db.pool.connection() as conn:
        f = conn.execute("SELECT * FROM files WHERE id=%s AND drive_id IS NOT NULL", (file_id,)).fetchone()
    if not f:
        raise HTTPException(404)
    return f


def _range(h: str | None, size: int) -> tuple[int, int] | None:
    """«bytes=a-b» / «bytes=a-» / «bytes=-n» → (a, b) включительно; чужое или кривое — None (отдаём целиком)."""
    m = re.fullmatch(r"bytes=(\d*)-(\d*)", (h or "").strip())
    if not m or size <= 0 or (not m[1] and not m[2]):
        return None
    a, b = (int(m[1]), int(m[2]) if m[2] else size - 1) if m[1] else (max(0, size - int(m[2])), size - 1)
    return (a, min(b, size - 1)) if a <= b and a < size else None


@router.get("/files/{file_id}/content")
def content(file_id: int, exp: int, sig: str, request: Request, dl: int = 0):
    """Файл с Диска через сервер. dl=1 — скачать (attachment), иначе открыть в приложении; Range — для видео."""
    check_sig(file_id, "content", exp, sig)
    f = _ready(file_id)
    name = f["name"] or "file"
    ascii_name = name.encode("ascii", "ignore").decode().replace('"', "") or "file"
    disp = f'{"attachment" if dl else "inline"}; filename="{ascii_name}"; filename*=UTF-8\'\'{quote(name)}'
    hdr = {"Content-Disposition": disp, "Cache-Control": "private, max-age=3600", "Accept-Ranges": "bytes"}
    size = int(f["size"] or 0)
    rng = _range(request.headers.get("range"), size)
    if rng:
        a, b = rng
        return StreamingResponse(drive.Drive().stream(f["drive_id"], f"bytes={a}-{b}"), status_code=206, media_type=f["mime"] or "application/octet-stream",
                                 headers={**hdr, "Content-Range": f"bytes {a}-{b}/{size}", "Content-Length": str(b - a + 1)})
    return StreamingResponse(drive.Drive().stream(f["drive_id"]), media_type=f["mime"] or "application/octet-stream", headers=hdr)


THUMBS = Path(os.environ.get("ARTGAME_THUMB_DIR") or Path(tempfile.gettempdir()) / "artgame-thumbs")


OWN_MAX_BYTES = 60 * 1024 * 1024    # своя миниатюра: файл не больше 60 МБ
OWN_WAIT = 5                        # ждём очередь не дольше 5 с (23.12, было 20: ожидание занимало все потоки API) — иначе значок файла, превью в следующий показ
NONE_TTL = 6 * 3600                 # «превью сделать нельзя» помним 6 часов, чтобы не качать файл при каждом показе


@contextmanager
def _own_turn(wait: float):
    """По одной тяжёлой картинке на весь сервис: файловый замок общий для обоих процессов uvicorn (23.12: замок внутри
    процесса пускал две сразу, и вместе они выбирали всю память). → True — наша очередь, False — не дождались."""
    THUMBS.mkdir(parents=True, exist_ok=True)
    with (THUMBS / ".own.lock").open("a") as fh:
        end = time.monotonic() + wait
        while True:
            try:
                fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() >= end:
                    yield False
                    return
                time.sleep(0.1)
        yield True   # замок снимется, когда файл закроется


def _own_thumb(drive_id: str, size: int | None, p: Path) -> bytes | None:
    """Диск миниатюру не дал (HEAD 22.11: PNG эскизов «@100x» на 470 млн точек — пусто) — делаем сами отдельным процессом
    (artgame.thumb_worker). Не вышло — ставим отметку, чтобы не повторять при каждом показе карточки."""
    import subprocess
    none = p.with_suffix(".none")
    try:
        if time.time() - none.stat().st_mtime < NONE_TTL:
            return None
    except OSError:
        pass
    if size and size > OWN_MAX_BYTES:
        return None
    with _own_turn(OWN_WAIT) as mine:
        if not mine:
            return None
        try:
            if p.stat().st_size:   # пока ждали очередь, соседний запрос уже сделал
                return p.read_bytes()
        except OSError:
            pass
        src, dst = p.with_suffix(f".{os.getpid()}.src"), p.with_suffix(f".{os.getpid()}.out.jpg")
        try:
            n = 0
            with src.open("wb") as fh:
                for chunk in drive.Drive().stream(drive_id):
                    n += len(chunk)
                    if n > OWN_MAX_BYTES:
                        raise ValueError("file too big")
                    fh.write(chunk)
            r = subprocess.run([sys.executable, "-m", "artgame.thumb_worker", str(src), str(dst)], capture_output=True, timeout=120,
                               cwd=str(Path(__file__).resolve().parent.parent), env={**os.environ, "VIPS_CONCURRENCY": "1"})
            if r.returncode or not dst.is_file() or not dst.stat().st_size:
                raise ValueError((r.stderr or r.stdout or b"").decode(errors="replace")[-300:] or "no output")
            return dst.read_bytes()
        except Exception as e:  # noqa: BLE001 — не картинка, слишком большая, Диск недоступен: будет значок файла
            print("own thumb:", drive_id, e, file=sys.stderr)
            try:
                none.write_bytes(b"")
            except OSError:
                pass
            return None
        finally:
            for t in (src, dst):
                try:
                    t.unlink()
                except OSError:
                    pass


def _thumb_cached(drive_id: str, mime: str | None = None, size: int | None = None) -> bytes | None:
    """Миниатюра с Диска — один раз, дальше с диска сервера (HEAD 16.11 «приложение зависает»: галерея каждый раз
    дёргала Диск дважды на каждое фото). Файл на Диске не меняется — id тот же, миниатюра та же."""
    p = THUMBS / (re.sub(r"[^A-Za-z0-9_-]", "", drive_id) + ".jpg")
    try:
        if p.stat().st_size:
            return p.read_bytes()
    except OSError:
        pass
    own = (mime or "").startswith("image/")
    try:   # видео: кадра у Диска ещё нет — не спрашиваем его при каждом показе, только раз в 10 минут
        skip = time.time() - p.with_suffix(".none").stat().st_mtime < (NONE_TTL if own else 600)
    except OSError:
        skip = False
    if skip:
        return None
    data = drive.Drive().thumbnail(drive_id)
    if not data and own:
        data = _own_thumb(drive_id, size, p)
    elif not data:
        try:
            THUMBS.mkdir(parents=True, exist_ok=True)
            p.with_suffix(".none").touch()
        except OSError:
            pass
    if data:
        try:
            THUMBS.mkdir(parents=True, exist_ok=True)
            tmp = p.with_suffix(f".{os.getpid()}.tmp")
            tmp.write_bytes(data)
            tmp.replace(p)
        except OSError:
            pass
    return data


@router.get("/files/{file_id}/thumb")
def thumb(file_id: int, exp: int, sig: str):
    check_sig(file_id, "thumb", exp, sig)
    f = _ready(file_id)
    data = _thumb_cached(f["drive_id"], f.get("mime"), f.get("size"))
    if data is None:
        raise HTTPException(404, "no thumbnail")
    return Response(data, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=86400"})
