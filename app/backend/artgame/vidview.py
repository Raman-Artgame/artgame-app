"""Лёгкая копия тяжёлого видео для просмотра в приложении (HEAD 27.12: «Да, делать лёгкую копию»).

Рилс 258 МБ на 64 с — это 32 Мбит/с, до телефона доходит 3–4: видео не открывалось. Таймер artgame-vidview@ (раз в минуту)
берёт тяжёлые видео по одному: оригинал с Диска → ffmpeg 720p, до 30 к/с, ~2 Мбит/с → кэш сервера (THUMBS/../previews).
Порядок: что открыли и ждут → готовое для публикаций → новое за 3 дня. Старый архив сам не пережимается, только когда откроют.
Оригинал на Диске не трогаем: /content (скачать, Threads, TikTok) отдаёт его, как раньше.
Экран спрашивает GET /files/{id}/view (подпись та же, что у content) → что играть: ready | wait | orig.
"""
import json
import os
import shutil
import subprocess
import sys
import time

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

from . import db, files

router = APIRouter(prefix="/api")

MB = 1024 * 1024
HEAVY = 10 * MB                # легче — играет и так
WAIT = 40 * MB                 # тяжелее — пока копии нет, показываем «готовим», а не бесконечную загрузку
OK_RATE = 3_000_000            # бит/с: файл большой, но поток лёгкий (длинное видео) — копия не нужна
TRIES = 3
RUN_SEC = 1200                 # один проход таймера
FF_SEC = 1500                  # одно видео
CACHE_MAX = 10 * 1024 * MB     # старое (давно не открывали) убираем
FREE_MIN = 3 * 1024 * MB       # столько места на диске сервера оставляем всегда


def _dir():
    d = files.THUMBS.parent / "previews"
    d.mkdir(parents=True, exist_ok=True)
    return d


def path_of(file_id: int):
    return _dir() / f"{file_id}.mp4"


def _heavy(f: dict) -> bool:
    return (f["mime"] or "").startswith("video/") and int(f["size"] or 0) >= HEAVY


@router.get("/files/{file_id}/view")
def view(file_id: int, exp: int, sig: str):
    """Что играть. Копии ещё нет — ставим видео первым в очередь."""
    files.check_sig(file_id, "content", exp, sig)
    f = files._ready(file_id)
    orig = {"state": "orig", "size": f["size"]}
    if not _heavy(f) or f["preview"] in ("skip", "fail"):
        return orig
    if f["preview"] == "ready":
        try:
            os.utime(path_of(file_id))   # недавно смотрели — из кэша уйдёт последним
            return {"state": "ready", "size": f["size"], "url": files.sign(file_id, "preview")}
        except OSError:
            pass   # файла в кэше нет — сделаем заново
    if not shutil.which("ffmpeg"):
        return orig
    if f["preview"] or not f["preview_want_at"]:
        with db.pool.connection() as conn:
            conn.execute("UPDATE files SET preview=NULL, preview_want_at=now() WHERE id=%s", (file_id,))
    return {**orig, "state": "wait"} if int(f["size"]) >= WAIT else orig


@router.get("/files/{file_id}/preview")
def preview(file_id: int, exp: int, sig: str):
    files.check_sig(file_id, "preview", exp, sig)
    p = path_of(file_id)
    if not p.is_file():
        raise HTTPException(404, "no preview")
    return FileResponse(p, media_type="video/mp4", headers={"Cache-Control": "private, max-age=3600"})   # Range — внутри FileResponse


def _fetch(f: dict, path, until: float):
    from . import mkttiktok
    mkttiktok.pull(f["drive_id"], path, until)


FETCH = _fetch   # тесты подменяют


def _light(src) -> bool:
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=codec_name:format=bit_rate", "-of", "json", str(src)],
                       capture_output=True, text=True, timeout=60)
    j = json.loads(r.stdout or "{}")
    if not j.get("streams"):
        raise RuntimeError("не видео: " + (r.stderr or "")[-200:])
    rate = str((j.get("format") or {}).get("bit_rate") or "")
    return j["streams"][0].get("codec_name") == "h264" and rate.isdigit() and int(rate) <= OK_RATE


def _encode(src, dst):
    """Короткая сторона до 720, не больше 30 к/с, moov в начале — играет сразу."""
    vf = "scale='if(gt(iw,ih),-2,trunc(min(720,iw)/2)*2)':'if(gt(iw,ih),trunc(min(720,ih)/2)*2,-2)',setsar=1"
    r = subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(src), "-map", "0:v:0", "-map", "0:a:0?", "-vf", vf, "-fpsmax", "30",
                        "-c:v", "libx264", "-preset", "veryfast", "-crf", "25", "-maxrate", "2200k", "-bufsize", "4400k", "-pix_fmt", "yuv420p",
                        "-threads", "2", "-c:a", "aac", "-b:a", "96k", "-ac", "2", "-movflags", "+faststart", "-f", "mp4", str(dst)],
                       capture_output=True, text=True, timeout=FF_SEC)
    if r.returncode or not dst.is_file() or not dst.stat().st_size:
        raise RuntimeError("ffmpeg: " + (r.stderr or "")[-200:])


def _next(skip: list[int]) -> dict | None:
    with db.pool.connection() as conn:
        return conn.execute("""SELECT id, drive_id, size FROM files
                               WHERE status='ready' AND drive_id IS NOT NULL AND mime LIKE 'video/%%' AND size >= %s
                                 AND preview IS NULL AND preview_tries < %s AND NOT id = ANY(%s)
                                 AND (preview_want_at IS NOT NULL OR created_at > now() - interval '3 days'
                                      OR (kind='pub' AND created_at > now() - interval '30 days'))
                               ORDER BY preview_want_at DESC NULLS LAST, kind='pub' DESC, created_at DESC LIMIT 1""",
                            (HEAVY, TRIES, skip)).fetchone()


def _set(file_id: int, state: str):
    with db.pool.connection() as conn:
        conn.execute("UPDATE files SET preview=%s WHERE id=%s", (state, file_id))


def clean():
    """Кэш не растёт без предела: давно не открывали — убираем; недокачанное старше суток — тоже."""
    for p in _dir().iterdir():
        if p.suffix != ".mp4" and time.time() - p.stat().st_mtime > 86400:
            p.unlink(missing_ok=True)
    ps = sorted(((p.stat().st_mtime, p.stat().st_size, p) for p in _dir().glob("*.mp4")), key=lambda x: x[0])
    total = sum(s for _, s, _ in ps)
    for _, s, p in ps:
        if total <= CACHE_MAX:
            break
        _set(int(p.stem), "gone")
        p.unlink(missing_ok=True)
        total -= s


def run() -> dict:
    from .mkttiktok import Slow
    out, seen, until = {"ready": 0, "skip": 0, "errors": []}, [], time.monotonic() + RUN_SEC
    if not shutil.which("ffmpeg"):
        return {**out, "errors": ["нет ffmpeg на сервере"]}
    clean()
    while time.monotonic() < until and (f := _next(seen)):
        seen.append(f["id"])
        src, tmp = _dir() / f"{f['id']}.src", _dir() / f"{f['id']}.tmp"
        if shutil.disk_usage(_dir()).free < int(f["size"]) + FREE_MIN:
            out["errors"].append(f"{f['id']}: мало места")
            continue
        try:
            FETCH(f, src, until)
            if _light(src):
                state = "skip"
            else:
                _encode(src, tmp)
                state = "ready" if tmp.stat().st_size < int(f["size"]) else "skip"
            if state == "ready":
                tmp.replace(path_of(f["id"]))
            _set(f["id"], state)
            out[state] += 1
        except Slow as e:      # Диск отдаёт медленно — скачанное остаётся, продолжим в следующий проход
            out["errors"].append(f"{f['id']}: {e}")
            continue
        except Exception as e:  # noqa: BLE001 — одно битое видео не останавливает остальные
            out["errors"].append(f"{f['id']}: {type(e).__name__} {e}"[:300])
            with db.pool.connection() as conn:
                conn.execute("""UPDATE files SET preview_tries=preview_tries+1,
                                preview=CASE WHEN preview_tries+1 >= %s THEN 'fail' END WHERE id=%s""", (TRIES, f["id"]))
        tmp.unlink(missing_ok=True)
        src.unlink(missing_ok=True)
    return out


if __name__ == "__main__":     # таймер artgame-vidview@
    db.open_pool()
    r = run()
    if any(r.values()):
        print(json.dumps(r, ensure_ascii=False), file=sys.stderr)
