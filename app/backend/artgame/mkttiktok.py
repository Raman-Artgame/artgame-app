"""TikTok-агент (HEAD 04.12: «мы сможем настроить автоматическое ведение тикток?»).

Как работает. Публикация TikTok в контент-плане (канал «TikTok», рилс/видео) проходит обычный путь: черновик → «На утверждение» →
HEAD «Утверждаю». В день выхода агент сам кладёт готовый ролик (финал из «Медиа») в ЧЕРНОВИКИ TikTok через Content Posting API
(режим upload, право video.upload) и пишет SMM в бот: «ролик в черновиках — добавь трендовый звук, вставь подпись, жми Опубликовать».
Почему черновики, а не сразу в ленту: пока TikTok не проверил приложение (audit), всё, что публикуется напрямую, видно только автору;
трендовый звук через API не поставить. После проверки TikTok можно включить прямую публикацию — это отдельное «да» HEAD.
Когда ролик вышел, агент сам ставит «Вышло» и ссылку (статус публикации TikTok).

Вход: HEAD один раз жмёт «Подключить TikTok» → страница TikTok → «Разрешить». Ключи приложения — ARTGAME_TIKTOK_CLIENT_KEY и
ARTGAME_TIKTOK_CLIENT_SECRET (на сервере); токены (доступ на сутки, обновление на год) — в mkt_settings «tiktok_auth», агент
обновляет их сам. Ничего не публикуется без «Утверждаю» HEAD.
"""
import json
import math
import os
import secrets
import time
from datetime import datetime, timedelta, timezone
from urllib.parse import urlencode

import httpx
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

from . import db, notify
from .config import settings
from .work import active

router = APIRouter(prefix="/api")
TZ = notify.TZ
OPEN = "https://open.tiktokapis.com/v2"
AUTH = "https://www.tiktok.com/v2/auth/authorize/"
SCOPES = "user.info.basic,user.info.profile,video.upload"   # profile — чтобы знать @имя для ссылки на ролик
CHUNK = 10 * 1024 * 1024          # 10 МБ: TikTok принимает куски 5–64 МБ (последний до 128 МБ), меньше 5 МБ — одним куском
PENDING_MAX = 5                    # TikTok: не больше 5 неразобранных черновиков за сутки
KINDS = ("reels", "video")
PART = 32 * 1024 * 1024           # ролик с Диска берём частями; на соединение — PART_SEC
PART_SEC = 60
PART_TRIES = 3                    # столько раз подряд ни байта — хватит на этот проход
FETCH_SEC = 600                   # на скачивание всех роликов за один проход — не больше 10 минут


def _get(conn, key, dflt=None):
    r = conn.execute("SELECT value FROM mkt_settings WHERE key=%s", (key,)).fetchone()
    try:
        return json.loads(r["value"]) if r else dflt
    except ValueError:
        return dflt


def _put(conn, key, val):
    conn.execute("INSERT INTO mkt_settings (key, value) VALUES (%s,%s) ON CONFLICT (key) DO UPDATE SET value=EXCLUDED.value",
                 (key, json.dumps(val, ensure_ascii=False, default=str)))


def _app() -> tuple[str, str]:
    """Ключи приложения TikTok for Developers: HEAD вставляет их в «Площадках» (секрет назад не отдаём), иначе — из env."""
    with db.pool.connection() as conn:
        a = _get(conn, "tiktok_app") or {}
    return (a.get("key") or settings.tiktok_client_key, a.get("secret") or settings.tiktok_client_secret)


class KeysIn(BaseModel):
    client_key: str = Field(pattern=r"^[A-Za-z0-9]{8,40}$")
    client_secret: str = Field(pattern=r"^[A-Za-z0-9_-]{16,80}$")


def _redirect() -> str:
    return settings.public_origin.rstrip("/") + "/api/mkt/tiktok/callback"


def _token_req(data: dict) -> dict:
    ck, cs = _app()
    r = httpx.post(f"{OPEN}/oauth/token/", data={"client_key": ck, "client_secret": cs, **data}, timeout=30)
    j = r.json()
    if r.status_code != 200 or "access_token" not in j:
        raise RuntimeError(f"TikTok token: {j.get('error') or r.status_code} {j.get('error_description', '')}"[:200])
    now = time.time()
    return {"access": j["access_token"], "access_until": now + int(j.get("expires_in", 86400)) - 300,
            "refresh": j["refresh_token"], "refresh_until": now + int(j.get("refresh_expires_in", 31536000)),
            "open_id": j.get("open_id"), "scope": j.get("scope")}


TOKEN = _token_req   # тесты подменяют


def access(conn) -> str | None:
    """Действующий токен доступа; просрочен — обновляем сами (обновление живёт год, TikTok может выдать новое — храним его)."""
    a = _get(conn, "tiktok_auth")
    if not a:
        return None
    if a["access_until"] > time.time():
        return a["access"]
    if a["refresh_until"] < time.time():
        return None
    a = {**a, **TOKEN({"grant_type": "refresh_token", "refresh_token": a["refresh"]})}
    _put(conn, "tiktok_auth", a)
    return a["access"]


def _api(token: str, path: str, body: dict) -> dict:
    r = httpx.post(f"{OPEN}/{path}", json=body, timeout=60,
                   headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json; charset=UTF-8"})
    j = r.json()
    err = (j.get("error") or {})
    if err.get("code") not in (None, "ok"):
        raise RuntimeError(f"TikTok {path}: {err.get('code')} {err.get('message', '')}"[:300])
    return j.get("data") or {}


API = _api   # тесты подменяют


def _chunks(size: int) -> tuple[int, int]:
    """(размер куска, сколько кусков) по правилам TikTok: меньше 5 МБ или до 64 МБ — одним куском, хвост — в последний кусок."""
    if size <= 64 * 1024 * 1024:
        return size, 1
    return CHUNK, max(1, math.floor(size / CHUNK))


def _upload(url: str, path: str, mime: str, chunk: int, count: int):
    """Кусками прямо с диска: в памяти один кусок (23.12: ролик на 547 МБ целиком занял бы больше гигабайта)."""
    size = os.path.getsize(path)
    with open(path, "rb") as fh:
        for i in range(count):
            a = i * chunk
            b = size if i == count - 1 else a + chunk
            r = httpx.put(url, content=fh.read(b - a), timeout=300,
                          headers={"Content-Type": mime, "Content-Length": str(b - a), "Content-Range": f"bytes {a}-{b - 1}/{size}"})
            if r.status_code not in (201, 206):
                raise RuntimeError(f"TikTok загрузка куска {i + 1}/{count}: {r.status_code}")


PUT = _upload   # тесты подменяют


class Slow(Exception):
    """Диск отдаёт ролик слишком медленно: это не ошибка публикации, попробуем на следующем проходе."""


def _parts_dir():
    from .files import THUMBS
    d = THUMBS.parent / "artgame-tiktok"
    d.mkdir(parents=True, exist_ok=True)
    for p in d.glob("*.part"):   # ролик сняли с публикации — недокачанное не копим
        if time.time() - p.stat().st_mtime > 3 * 86400:
            p.unlink(missing_ok=True)
    return d


def pull(drive_id: str, path, until: float):
    """Файл с Диска → path частями, с докачкой (общее с vidview). Не успели к until — Slow, скачанное остаётся."""
    from . import drive
    d = drive.Drive()
    size, idle = int(d.meta(drive_id)["size"]), 0
    with path.open("ab") as fh:
        if fh.tell() > size:   # файл на Диске заменили
            fh.truncate(0)
            fh.seek(0)
        while (a := fh.tell()) < size:
            if time.monotonic() > until or idle >= PART_TRIES:
                raise Slow(f"скачано {a >> 20} из {size >> 20} МБ, продолжим на следующем проходе")
            end = min(until, time.monotonic() + PART_SEC)
            try:
                for chunk in d.stream(drive_id, f"bytes={a}-{min(a + PART, size) - 1}"):
                    fh.write(chunk)
                    if time.monotonic() > end:
                        break
            except httpx.TransportError as e:   # обрыв связи — продолжаем с того же места
                print("drive part:", type(e).__name__)
            idle = 0 if fh.tell() > a else idle + 1


def _video(file_id: int, until: float) -> tuple[str, str] | None:
    """Ролик с Google Диска → (файл на сервере, mime) или None (не видео). 23.12: одно соединение ползло 19 КБ/с и держало
    таймер часами. Берём частями по PART, медленное соединение через PART_SEC меняем на новое; скачанное не теряется и
    между проходами: не успели (Slow) — следующий продолжит с того же места. until — time.monotonic()."""
    with db.pool.connection() as conn:
        f = conn.execute("SELECT drive_id, mime FROM files WHERE id=%s AND status='ready'", (file_id,)).fetchone()
    if not f or not (f["mime"] or "").startswith("video/"):
        return None
    path = _parts_dir() / f"{file_id}.part"
    pull(f["drive_id"], path, until)
    return str(path), f["mime"]


FETCH = _video   # тесты подменяют


def _smm(conn, author_id: int) -> list:
    return conn.execute("""SELECT id, tg_id FROM people WHERE status='active' AND tg_id IS NOT NULL
                           AND (id=%s OR (role_code='marketer' AND ('tiktok' = ANY(coalesce(mkt_places, '{}')) OR mkt_job='lead')))""",
                        (author_id,)).fetchall()


def to_drafts(now: datetime | None = None) -> list[int]:
    """Утверждённые ролики TikTok, чей день настал, — в черновики TikTok. Не больше 5 неразобранных за сутки (правило TikTok)."""
    now = (now or datetime.now(timezone.utc)).astimezone(TZ)
    with db.pool.connection() as conn:
        token = access(conn)
        if not token:
            return []
        pending = conn.execute("""SELECT count(*) AS n FROM mkt_posts WHERE channel='tiktok' AND ext_id IS NOT NULL
                                  AND status='approved' AND updated_at > now() - interval '24 hours'""").fetchone()["n"]
        due = conn.execute("""SELECT id, title, caption, file_ids, author_id, sound FROM mkt_posts
                              WHERE channel='tiktok' AND kind = ANY(%s) AND status='approved' AND ext_id IS NULL AND pub_error IS NULL
                                AND plan_date <= %s ORDER BY plan_date, id LIMIT %s""",
                           (list(KINDS), now.date(), max(0, PENDING_MAX - pending))).fetchall()
    done, until = [], time.monotonic() + FETCH_SEC
    for p in due:
        path = None
        try:
            v = next((x for x in (FETCH(fid, until) for fid in (p["file_ids"] or [])) if x), None)
            if not v:
                raise RuntimeError("нет готового видео в «Финал»")
            path, mime = v
            size = os.path.getsize(path)
            chunk, count = _chunks(size)
            d = API(token, "post/publish/inbox/video/init/",
                    {"source_info": {"source": "FILE_UPLOAD", "video_size": size, "chunk_size": chunk, "total_chunk_count": count}})
            PUT(d["upload_url"], path, mime, chunk, count)
            with db.pool.connection() as conn:
                conn.execute("UPDATE mkt_posts SET ext_id=%s, updated_at=now() WHERE id=%s", (d["publish_id"], p["id"]))
                db.audit(conn, None, "tiktok_draft", "mkt_posts", p["id"], {"publish_id": d["publish_id"]})
                from . import mktclips
                hint = mktclips.sound_hint(conn)
                snd = "\n".join(x for x in (f"Звук: {p['sound']}" if p.get("sound") else "", f"В тренде сейчас: {hint}" if hint else "") if x)
                for x in _smm(conn, p["author_id"]):
                    notify.SEND(x["tg_id"], f"🎵 TikTok: «{p['title']}» лежит в черновиках TikTok.\n"
                                f"Открой TikTok → уведомление «Входящие» → добавь трендовый звук → вставь подпись → «Опубликовать».\n"
                                + (f"\n{snd}\n" if snd else "") + f"\nПодпись:\n{p['caption'] or p['title']}")
            done.append(p["id"])
        except Slow as e:
            print(f"tiktok {p['id']}: {e}")
        except Exception as e:  # noqa: BLE001
            with db.pool.connection() as conn:
                conn.execute("UPDATE mkt_posts SET pub_error=%s WHERE id=%s", (str(e)[:300], p["id"]))
        finally:
            if path:
                os.unlink(path)
    return done


def check() -> int:
    """Черновики, отправленные в TikTok: вышел ролик — «Вышло» и ссылка; отменили или ошибка — пишем причину."""
    with db.pool.connection() as conn:
        token = access(conn)
        if not token:
            return 0
        rows = conn.execute("""SELECT id, ext_id FROM mkt_posts WHERE channel='tiktok' AND status='approved' AND ext_id IS NOT NULL
                               AND pub_error IS NULL ORDER BY id LIMIT 25""").fetchall()
        who = (_get(conn, "tiktok_user") or {}).get("username")
    n = 0
    for r in rows:
        try:
            d = API(token, "post/publish/status/fetch/", {"publish_id": r["ext_id"]})
        except Exception:  # noqa: BLE001
            continue
        st, ids = d.get("status"), d.get("publicaly_available_post_id") or d.get("publicly_available_post_id") or []
        with db.pool.connection() as conn:
            if st == "PUBLISH_COMPLETE":
                url = f"https://www.tiktok.com/@{who}/video/{ids[0]}" if who and ids else None
                conn.execute("""UPDATE mkt_posts SET status='published', url=coalesce(%s, url), published_at=now(), updated_at=now()
                                WHERE id=%s AND status='approved'""", (url, r["id"]))
                n += 1
            elif st == "FAILED":
                conn.execute("UPDATE mkt_posts SET pub_error=%s WHERE id=%s", (f"TikTok: {d.get('fail_reason') or 'ошибка'}", r["id"]))
    return n


def run(now: datetime | None = None) -> dict:
    if not _app()[0] and TOKEN is _token_req:
        return {"api": "нет ключей приложения TikTok — ролики ждут подключения"}
    from . import mktclips
    out = {}
    for k, fn in (("sounds", lambda: len(mktclips.sounds())), ("mirror", lambda: mktclips.mirror()), ("cuts", lambda: mktclips.cuts()),
                  ("drafts", lambda: to_drafts(now)), ("published", check)):
        try:
            out[k] = fn()
        except Exception as e:  # noqa: BLE001
            out[k] = f"{type(e).__name__}: {str(e)[:120]}"
    return out


# ---------- экран и подключение ----------
def _see(p: dict):
    if p["role_code"] != "head" and not (p["role_code"] == "marketer" and "tiktok" in (p.get("mkt_places") or [])):
        raise HTTPException(403, "TikTok — у HEAD и у кого есть эта площадка")


@router.get("/mkt/tiktok")
def screen(p: dict = Depends(active)):
    _see(p)
    from . import bgjob
    job = bgjob.get("tiktok_cut")               # до постов: «готово» не должно обогнать сами нарезки
    with db.pool.connection() as conn:
        a = _get(conn, "tiktok_auth")
        posts = conn.execute("""SELECT id, title, plan_date, status, url, pub_error, ext_id IS NOT NULL AS in_drafts, agent, caption, file_ids,
                                       src_post, sound FROM mkt_posts
                                WHERE channel='tiktok' AND status<>'cancelled' AND plan_date >= current_date - 14
                                ORDER BY plan_date, id LIMIT 60""").fetchall()
        user = _get(conn, "tiktok_user")
        from . import marketing, mktclips
        posts = [{**x, "files": marketing._files(conn, x["file_ids"] or [])} for x in posts]
        clips = {**mktclips.cfg(conn), "last": _get(conn, "tiktok_clips_run"), "sounds": _get(conn, "tiktok_sounds")}
    clips["job"] = job
    return {"clips": clips, "keys": bool(_app()[0]), "redirect": _redirect(), "connected": bool(a and a.get("refresh_until", 0) > time.time()),
            "user": user, "posts": posts, "head": p["role_code"] == "head"}


class ClipsIn(BaseModel):
    mirror: bool
    cuts: bool
    per_week: int = Field(ge=0, le=14)


@router.post("/mkt/tiktok/clips")
def clips_cfg(b: ClipsIn, p: dict = Depends(active)):
    """HEAD: рилс Instagram → TikTok сам; нарезки из архива — вкл/выкл и сколько в неделю."""
    if p["role_code"] != "head":
        raise HTTPException(403, "настраивает HEAD")
    with db.pool.connection() as conn:
        _put(conn, "tiktok_clips", b.model_dump())
        db.audit(conn, p["id"], "tiktok_clips", "mkt_settings", None, b.model_dump())
    return {"ok": True}


@router.post("/mkt/tiktok/clips/run")
def clips_run(p: dict = Depends(active)):
    """HEAD: «Нарезать сейчас» — не ждать утреннего прохода."""
    if p["role_code"] != "head":
        raise HTTPException(403, "запускает HEAD")
    from . import bgjob, mktclips                # HEAD 07.12 «502»: нарезка — пара минут, идёт в фоне; итог — в «last»
    return bgjob.start("tiktok_cut", lambda: {**mktclips.cuts(force=True), "mirror": len(mktclips.mirror())})


@router.post("/mkt/tiktok/keys")
def keys(b: KeysIn, p: dict = Depends(active)):
    if p["role_code"] != "head":
        raise HTTPException(403, "ключи вставляет HEAD")
    with db.pool.connection() as conn:
        _put(conn, "tiktok_app", {"key": b.client_key, "secret": b.client_secret})
        db.audit(conn, p["id"], "tiktok_keys", "mkt_settings", None, {"client_key": b.client_key})
    return {"ok": True}


@router.post("/mkt/tiktok/connect")
def connect(p: dict = Depends(active)):
    """HEAD: ссылка «Подключить TikTok». Метка state живёт 15 минут и разовая."""
    if p["role_code"] != "head":
        raise HTTPException(403, "подключает HEAD")
    ck, _ = _app()
    if not ck:
        raise HTTPException(409, "нет ключей приложения TikTok — вставьте Client key и Client secret")
    st = secrets.token_urlsafe(24)
    with db.pool.connection() as conn:
        _put(conn, "tiktok_state", {"state": st, "until": time.time() + 900})
    return {"url": AUTH + "?" + urlencode({"client_key": ck, "scope": SCOPES, "response_type": "code",
                                           "redirect_uri": _redirect(), "state": st})}


def _page(text: str) -> HTMLResponse:
    return HTMLResponse(f"<!doctype html><meta charset=utf-8><meta name=viewport content='width=device-width'>"
                        f"<body style='font:16px system-ui;background:#111;color:#eee;padding:24px'><h2>ARTGAME · TikTok</h2><p>{text}</p>")


@router.get("/mkt/tiktok/callback", response_class=HTMLResponse)
def callback(code: str = "", state: str = "", error: str = ""):
    """Возврат со страницы TikTok. Без Telegram: пускаем только по разовой метке state, которую выдал HEAD."""
    with db.pool.connection() as conn:
        s = _get(conn, "tiktok_state") or {}
        _put(conn, "tiktok_state", {})
    if error or not code:
        return _page("TikTok не подключён: доступ не разрешили. Вернитесь в приложение и нажмите «Подключить TikTok» ещё раз.")
    if not s.get("state") or not secrets.compare_digest(s["state"].encode(), state.encode()) or s.get("until", 0) < time.time():
        return _page("Ссылка устарела. Вернитесь в приложение и нажмите «Подключить TikTok» ещё раз.")
    a = TOKEN({"grant_type": "authorization_code", "code": code, "redirect_uri": _redirect()})
    user = {}
    try:
        r = httpx.get(f"{OPEN}/user/info/", params={"fields": "open_id,username,display_name"}, timeout=30,
                      headers={"Authorization": f"Bearer {a['access']}"})
        user = (r.json().get("data") or {}).get("user") or {}
    except Exception:  # noqa: BLE001
        pass
    with db.pool.connection() as conn:
        _put(conn, "tiktok_auth", a)
        _put(conn, "tiktok_user", user)
        db.audit(conn, None, "tiktok_connected", "mkt_settings", None, {"user": user.get("username")})
    return _page(f"Готово: TikTok {('@' + user['username']) if user.get('username') else ''} подключён. Можно закрыть страницу.")


if __name__ == "__main__":
    db.open_pool()   # 23.12: без пула таймер падал каждые 15 минут с 04.12, работали только кнопки
    print(run())
