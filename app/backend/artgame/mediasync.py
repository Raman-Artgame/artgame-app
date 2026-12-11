"""Подтяжка «МЕДИА» сделок с Диска в «Маркетинг → Медиа» (HEAD 26.11: «сейчас всё докладываем и раскладываем в продакшн
по 25–26 году, чтобы у них уже что-то было сгруппировано»).

«Медиа» видит только карточки файлов в базе, а то, что положено на Диск руками (Продакшн 2025–26, перенос с Яндекса), карточек
не имеет. Здесь приложение само читает папки сделки и заводит карточки:
  МЕДИА / Продакшн / Фото, Видео → утверждено (review='approved', как одобренное HEAD);
  МЕДИА / Рилс                    → рилс, утверждено;
  МЕДИА / Отчёты                  → без решения (review пусто: в «Медиа» видно, в очередь HEAD не попадает).
На Диске ничего не создаётся и не двигается: папок, которых нет, просто нет. Уже известные файлы (drive_id или копия
в «Продакшн» — prod_drive_id) второй раз не заводятся. Дата — съёмки из EXIF, иначе более ранняя из «создан/изменён» на Диске.
"""
import re
import logging
import uuid
from datetime import datetime, timedelta, timezone

import httpx
from fastapi import APIRouter, Depends, HTTPException

from . import db, drive
from .promo import _system_person
from .work import active

router = APIRouter(prefix="/api")
FRESH = timedelta(hours=12)
log = logging.getLogger(__name__)
MAX_PER_OBJECT = 3000
# (путь внутри «МЕДИА», тип по умолчанию, отметка HEAD)
PLACES = (("Продакшн/Фото", "photo", "approved"), ("Продакшн/Видео", "video", "approved"),
          ("Рилс", "reels", "approved"), ("Отчёты", None, None))
# HEAD 03.12: «подтянуть все фотографии и видео, что есть на Диске… в проектах» — кроме мест выше читаются остальные
# папки «МЕДИА» (Видео, Фото, …) и «ДИЗАЙН / Фото объекта». Без решения HEAD, в очередь «Продакшн» не попадают.
EXTRA = (("ДИЗАЙН", "Фото объекта"),)
FIELDS = "nextPageToken,files(id,name,mimeType,size,createdTime,modifiedTime,imageMediaMetadata/time)"


def _ls(d: drive.Drive, parent: str) -> list[dict]:
    out, token = [], None
    while True:
        r = drive._retry(httpx.get, drive.API, headers=d.h, timeout=30,
                         params={**drive.ALL, "corpora": "allDrives", "pageSize": 1000, "fields": FIELDS,
                                 "q": f"'{parent}' in parents and trashed = false", **({"pageToken": token} if token else {})})
        r.raise_for_status()
        j = r.json()
        out += j.get("files", [])
        token = j.get("nextPageToken")
        if not token:
            return out


def _sub(items: list[dict], name: str) -> str | None:
    for f in items:
        if f.get("mimeType") == drive.FOLDER and f["name"].strip().casefold() == name.casefold():
            return f["id"]
    return None


def _when(f: dict) -> datetime | None:
    t = (f.get("imageMediaMetadata") or {}).get("time")
    if t and re.match(r"\d{4}:\d\d:\d\d \d\d:\d\d:\d\d", t):
        try:
            return datetime.strptime(t[:19], "%Y:%m:%d %H:%M:%S").replace(tzinfo=timezone(timedelta(hours=5)))
        except ValueError:
            pass
    ts = [datetime.fromisoformat(f[k].replace("Z", "+00:00")) for k in ("createdTime", "modifiedTime") if f.get(k)]
    return min(ts) if ts else None


def media_type(mime: str, default: str | None) -> str | None:
    if mime.startswith("image/"):
        return "photo"
    if mime.startswith("video/"):
        return "reels" if default == "reels" else "video"
    return None


def walk(d: drive.Drive, root: str) -> list[tuple[dict, str, str, str | None]]:
    """Файлы «МЕДИА» сделки: (файл Диска, путь, тип, отметка). Внутри места — до двух уровней подпапок."""
    items = _ls(d, root)
    media = _sub(items, "МЕДИА")
    extra = walk_extra(d, root, items)
    if not media:
        return extra
    top = _ls(d, media)
    out = []
    for path, default, review in PLACES:
        parts, fid, items = path.split("/"), media, top
        for part in parts:
            fid = _sub(items, part)
            if not fid:
                break
            items = _ls(d, fid)
        if not fid:
            continue
        queue, depth = [(items, path)], 0
        while queue and depth < 3 and len(out) < MAX_PER_OBJECT:
            nxt = []
            for its, pth in queue:
                for f in its:
                    if f.get("mimeType") == drive.FOLDER:
                        if depth < 2:
                            nxt.append((_ls(d, f["id"]), f"{pth}/{f['name']}"))
                        continue
                    t = media_type(f.get("mimeType") or "", default)
                    if t:
                        out.append((f, pth, t, review))
            queue, depth = nxt, depth + 1
    # остальные папки «МЕДИА», которых нет в PLACES (например «Видео» с перенесёнными роликами)
    known_top = {pl.split("/")[0].casefold() for pl, _, _ in PLACES}
    rest = [(f["id"], f["name"]) for f in top if f.get("mimeType") == drive.FOLDER and f["name"].strip().casefold() not in known_top]
    prod = _sub(top, "Продакшн")
    if prod:
        inner = {pl.split("/")[1].casefold() for pl, _, _ in PLACES if pl.startswith("Продакшн/")}
        rest += [(f["id"], "Продакшн/" + f["name"]) for f in _ls(d, prod)
                 if f.get("mimeType") == drive.FOLDER and f["name"].strip().casefold() not in inner]
    out += _plain(d, rest, len(out))
    return out + extra


def _plain(d: drive.Drive, folders: list[tuple[str, str]], have: int, prefix: str = "") -> list:
    """Фото и видео папок без отметки HEAD (до двух уровней подпапок): (файл, путь, тип, None)."""
    out, queue, depth = [], [(fid, prefix + name) for fid, name in folders], 0
    while queue and depth < 3 and have + len(out) < MAX_PER_OBJECT:
        nxt = []
        for fid, pth in queue:
            for f in _ls(d, fid):
                if f.get("mimeType") == drive.FOLDER:
                    if depth < 2:
                        nxt.append((f["id"], f"{pth}/{f['name']}"))
                    continue
                t = media_type(f.get("mimeType") or "", None)
                if t:
                    out.append((f, pth, t, None))
        queue, depth = nxt, depth + 1
    return out


def walk_extra(d: drive.Drive, root: str, items: list[dict] | None = None) -> list:
    """«ДИЗАЙН / Фото объекта» сделки: фото стены «до» и с объекта. Путь в карточке — от корня сделки (не «МЕДИА/»)."""
    items = _ls(d, root) if items is None else items
    out = []
    for top, sub in EXTRA:
        t = _sub(items, top)
        s = t and _sub(_ls(d, t), sub)
        if s:
            out += [(f, path, typ, rv) for f, path, typ, rv in _plain(d, [(s, f"{top}/{sub}")], 0)]
    return out


def sync_object(conn, obj: dict, found: list) -> int:
    """Завести карточки на найденные файлы «МЕДИА» сделки (found — из walk, Диск читается без соединения с базой),
    которых в базе ещё нет. Возвращает, сколько добавлено."""
    who = _system_person(conn)
    if not who or obj["id"] == 0:
        return 0
    # HEAD 06.12 (1389): файл Диска, уже заведённый в любой сделке (в т.ч. перенесённый в свою сделку после ошибки
    # раскладки), второй раз не заводим — иначе чужой кадр возвращается в старую сделку при следующей подтяжке.
    ids = [f["id"] for f, *_ in found]
    known = set()
    for r in conn.execute("""SELECT drive_id, prod_drive_id FROM files
                             WHERE object_id=%s OR drive_id = ANY(%s) OR prod_drive_id = ANY(%s)""", (obj["id"], ids, ids)):
        known.update(x for x in (r["drive_id"], r["prod_drive_id"]) if x)
    added = 0
    for f, path, t, review in found:
        if f["id"] in known:
            continue
        known.add(f["id"])
        conn.execute("""INSERT INTO files (client_uid, object_id, kind, name, mime, size, drive_id, note, status, uploaded_by,
                                           media_type, review, created_at)
                        VALUES (%s, %s, 'media', %s, %s, %s, %s, %s, 'ready', %s, %s, %s, coalesce(%s, now()))
                        ON CONFLICT (client_uid) DO NOTHING""",
                     (uuid.uuid5(uuid.NAMESPACE_URL, "drive:" + f["id"]), obj["id"], f["name"], f.get("mimeType"),
                      int(f["size"]) if f.get("size") else None, f["id"], "Диск: " + (path if path.startswith("ДИЗАЙН/") else "МЕДИА/" + path), who, t, review, _when(f)))
        added += 1
    conn.execute("UPDATE objects SET media_synced_at=now() WHERE id=%s", (obj["id"],))
    return added


def run_objects(limit: int = 15) -> dict:
    """Подтянуть «МЕДИА» и «Фото объекта» давно не сверенных сделок, по `limit` за вызов."""
    limit = max(1, min(limit, 40))
    with db.pool.connection() as conn:
        objs = conn.execute("""SELECT * FROM objects WHERE id <> 0 AND drive_folder IS NOT NULL
                                 AND (media_synced_at IS NULL OR media_synced_at < now() - %s)
                               ORDER BY media_synced_at NULLS FIRST, id DESC LIMIT %s""", (FRESH, limit)).fetchall()
    d, added, errors = drive.Drive(), 0, []
    for o in objs:
        try:
            found = walk(d, o["drive_folder"])
            with db.pool.connection() as conn, conn.transaction():
                added += sync_object(conn, o, found)
        except Exception as ex:  # noqa: BLE001 — одна сделка с ошибкой Диска не останавливает остальные
            # 04.12: сделка 705 с ошибкой считалась сверенной на 12 ч и осталась с нулём файлов. Теперь — в журнал с номером,
            # и повтор через час (не сразу: иначе ночной проход крутит одну и ту же сделку).
            errors.append({"object_id": o["id"], "error": ex.__class__.__name__})
            log.warning("mediasync: сделка %s — %s: %s", o["id"], ex.__class__.__name__, str(ex)[:200])
            with db.pool.connection() as conn:
                conn.execute("UPDATE objects SET media_synced_at = now() - %s + interval '1 hour' WHERE id=%s", (FRESH, o["id"]))
    with db.pool.connection() as conn:
        left = conn.execute("""SELECT count(*) AS n FROM objects WHERE id <> 0 AND drive_folder IS NOT NULL
                                 AND (media_synced_at IS NULL OR media_synced_at < now() - %s)""", (FRESH,)).fetchone()["n"]
    return {"done": len(objs), "added": added, "left": left, "errors": errors}


@router.post("/mkt/library/sync")
def sync_batch(limit: int = 15, p: dict = Depends(active)):
    """HEAD: подтянуть «МЕДИА» сделок с Диска частями — давно не сверенные сделки, по `limit` за вызов. Экран зовёт, пока left > 0."""
    if p["role_code"] != "head":
        raise HTTPException(403, "только HEAD")
    return run_objects(limit)


# ---------- «02 КОНТЕНТ» и «03 ВЫШЛО»: материал маркетинга не по сделкам (HEAD 30.11: «чтобы они работали только с приложения») ----------
# Рубрики Диска (≈900 исходников) и готовые ролики (≈110) лежали только на Диске — агентству нужен был доступ к папкам.
# Теперь приложение заводит на них карточки: 02 КОНТЕНТ → исходник (`src`) с меткой рубрики по имени папки,
# 03 ВЫШЛО → готовое (`pub`). На Диске ничего не создаётся и не двигается. «00 В работе» и «Реклама» ведёт само приложение —
# их не читаем (там файлы публикаций и копии креативов). Повтор ничего не дублирует: файл узнаётся по drive_id.
SKIP_TOP = ("00 в работе", "реклама")
SKIP_PREFIX = ("пак элементов",)   # 01 БРЕНД: пак — это плашки для редактора сторис («Бренд → Пак»), не съёмка
UNITS_PER_CALL = 3
MAX_DEPTH = 4


def _units(d: drive.Drive) -> list[tuple[str, str, str, str]]:
    """Части для подтяжки по порядку: (id папки, путь, вид, корень). Файлы прямо в корне «03 ВЫШЛО» — отдельная часть."""
    out = []
    from .brand import BRAND_ID
    for root, title, kind in ((drive.MKT_CONTENT_ID, "02 КОНТЕНТ", "src"), (drive.MKT_READY_ID, "03 ВЫШЛО", "pub"),
                              (BRAND_ID, "01 БРЕНД", "src")):   # HEAD 03.12: и футажи бренда — «всё, что есть в маркетинге»
        items = _ls(d, root)
        for f in sorted(items, key=lambda x: x["name"]):
            n = f["name"].strip().casefold()
            if f.get("mimeType") == drive.FOLDER and n not in SKIP_TOP and not n.startswith(SKIP_PREFIX):
                out.append((f["id"], f"{title}/{f['name']}", kind, root))
        if any(f.get("mimeType") != drive.FOLDER for f in items):
            out.append((root, title, kind, "files-only"))
    return out


def walk_unit(d: drive.Drive, fid: str, path: str, files_only: bool = False) -> list[tuple[dict, str]]:
    """Все фото и видео части с подпапками (до MAX_DEPTH уровней): (файл Диска, путь папки)."""
    out, queue = [], [(fid, path, 0)]
    while queue:
        cur, pth, depth = queue.pop(0)
        for f in _ls(d, cur):
            if f.get("mimeType") == drive.FOLDER:
                if not files_only and depth < MAX_DEPTH:
                    queue.append((f["id"], f"{pth}/{f['name']}", depth + 1))
            elif media_type(f.get("mimeType") or "", None):
                out.append((f, pth))
        if files_only:
            break
    return out


def sync_drive_unit(conn, kind: str, found: list) -> int:
    """Завести карточки маркетинга на файлы части. Рубрика — первая папка пути, совпавшая с рубрикой приложения."""
    from .mktlib import rubrics, same_rubric
    who = _system_person(conn)
    if not who:
        return 0
    rubs = rubrics(conn)
    known = {r["drive_id"] for r in conn.execute(
        "SELECT drive_id FROM files WHERE drive_id = ANY(%s) OR prod_drive_id = ANY(%s)",
        ([f["id"] for f, _ in found], [f["id"] for f, _ in found])).fetchall()}
    added = 0
    for f, path in found:
        if f["id"] in known:
            continue
        if path.startswith("01 БРЕНД") and (f.get("mimeType") or "").startswith("video/"):
            continue   # HEAD 04.12: видео «Бренда» (старые ролики 2024, переходы, уроки CapCut) остаются на Диске, в приложении не нужны
        known.add(f["id"])
        segs = path.split("/")[1:]
        rub = next((r["id"] for s in segs for r in rubs if same_rubric(r["title"], s)), None)
        t = media_type(f.get("mimeType") or "", "reels" if kind == "pub" else None)
        row = conn.execute("""INSERT INTO files (client_uid, object_id, kind, name, mime, size, drive_id, note, status, uploaded_by,
                                                 media_type, src_folder, created_at)
                              VALUES (%s, 0, %s, %s, %s, %s, %s, %s, 'ready', %s, %s, %s, coalesce(%s, now()))
                              ON CONFLICT (client_uid) DO NOTHING RETURNING id""",
                           (uuid.uuid5(uuid.NAMESPACE_URL, "drive:" + f["id"]), kind, f["name"], f.get("mimeType"),
                            int(f["size"]) if f.get("size") else None, f["id"], "Диск: " + path, who, t, path, _when(f))).fetchone()
        if row and rub:
            conn.execute("INSERT INTO file_tags (file_id, rubric_id, set_by) VALUES (%s,%s,%s) ON CONFLICT DO NOTHING", (row["id"], rub, who))
        added += 1 if row else 0
    return added


def run_units(cursor: int = 0, d: drive.Drive | None = None) -> dict:
    """Подтянуть «02 КОНТЕНТ», «03 ВЫШЛО» и «01 БРЕНД» частями по UNITS_PER_CALL папок."""
    d = d or drive.Drive()
    units = _units(d)
    cursor = max(0, cursor)
    added, errors = 0, []
    for fid, path, kind, root in units[cursor:cursor + UNITS_PER_CALL]:
        try:
            found = walk_unit(d, fid, path, files_only=root == "files-only")
            with db.pool.connection() as conn, conn.transaction():
                added += sync_drive_unit(conn, kind, found)
        except Exception as ex:  # noqa: BLE001 — одна папка с ошибкой Диска не останавливает остальные
            errors.append({"folder": path, "error": ex.__class__.__name__})
    nxt = cursor + UNITS_PER_CALL
    return {"added": added, "next": nxt if nxt < len(units) else None, "total": len(units), "errors": errors}


@router.post("/mkt/library/sync_drive")
def sync_drive(cursor: int = 0, p: dict = Depends(active)):
    """HEAD: подтянуть папки маркетинга частями. Экран зовёт, пока next не пуст."""
    if p["role_code"] != "head":
        raise HTTPException(403, "только HEAD")
    return run_units(cursor)


def nightly() -> dict:
    """Каждую ночь (HEAD 03.12: «подтянуть всё», кнопку жать не нужно): все сделки и все папки маркетинга.
    Диск только читается. Итог пишется в mkt_settings media_sync — экран «Медиа» показывает, когда было и сколько нового."""
    import json
    added, errors = 0, []
    for _ in range(500):
        r = run_objects(40)
        added += r["added"]; errors += r["errors"]
        if not r["left"] or not r["done"]:
            break
    d, cur = drive.Drive(), 0
    while cur is not None:
        r = run_units(cur, d)
        added += r["added"]; errors += r["errors"]; cur = r["next"]
    res = {"at": datetime.now(timezone.utc).isoformat(), "added": added, "errors": len(errors), "failed": errors[:20]}
    print("mediasync errors:", errors[:20] or "нет", flush=True)
    with db.pool.connection() as conn:
        conn.execute("""INSERT INTO mkt_settings (key, value) VALUES ('media_sync', %s)
                        ON CONFLICT (key) DO UPDATE SET value=excluded.value""", (json.dumps(res),))
    return res


if __name__ == "__main__":
    db.open_pool()
    print(nightly())
