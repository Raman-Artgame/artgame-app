"""Threads-агент: охота за заказами (HEAD 04.12: «было бы классно, чтобы он автоматически искал и писал комментарии»).

Дважды в день (10:00 и 17:00 Астаны, тот же таймер artgame-threads@) ищет свежие чужие посты по словам — «ищу художника»,
«роспись стен», «кто расписывает»… (настройка mkt_settings «threads_hunt», меняет HEAD). Sonnet разбирает найденное:
ищут ли исполнителя росписи/оформления в Казахстане, насколько уверенно (0–10), и пишет короткий живой комментарий
от artgame.kz — без цен, без ссылок, зовёт в директ.

Сам отвечает только уверенным (score ≥ min_score) и не больше per_day в сутки — чтобы Threads не счёл аккаунт спамером.
Остальное подходящее — карточкой в бот HEAD/SMM: «💬 Ответить» / «Не надо». Обо всём, что ушло само, — сводка в бот.
Поиск по чужим постам Threads отдаёт только после проверки приложения Meta (право threads_keyword_search);
до неё API находит лишь наши посты — агент это видит и молчит.
"""
import time
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from . import db, mktbudget, mktthreads as mt, notify
from .work import active

router = APIRouter(prefix="/api")
HOURS = (10, 17)
DEFAULT = {"words": ["ищу художника", "роспись стен", "расписать стену", "кто расписывает", "граффити на заказ",
                     "художник астана", "художник алматы", "оформить стену", "мурал"],
           "auto": True, "per_day": 3, "min_score": 9}
CODE = "ТРЕДС"          # слово для директа: заявка засчитывается каналу «Threads: отклики» (mktsrc)
WATCH_DAYS = 7          # сколько дней следим за ответом под нашим комментарием
ONE_USER_DAYS = 30    # одному человеку — не чаще раза в месяц (HEAD 04.12: «аккуратно»)
FRESH_HOURS = 48     # отвечаем только на свежие посты
SCHEMA = {"type": "object", "properties": {"items": {"type": "array", "items": {"type": "object", "properties": {
    "n": {"type": "integer"}, "kind": {"type": "string", "enum": ["client", "artist", "other"]},
    "score": {"type": "integer"}, "draft": {"type": "string"}}, "required": ["n", "kind", "score", "draft"], "additionalProperties": False}}},
    "required": ["items"], "additionalProperties": False}
TASK = """Ниже чужие посты из Threads, найденные поиском. Для каждого (n — номер) реши:
kind: client — человек/бизнес ищет, кто распишет стену, сделает граффити, мурал, оформит интерьер, кафе, школу, фасад;
artist — ищут художника на работу/в команду (тоже повод откликнуться: мы студия художников); other — всё остальное
(сами художники рекламируются, мемы, новости, вне Казахстана, вакансии без росписи).
score 0–10 — насколько это реальный заказ для ARTGAME в Казахстане сейчас (10 — прямо ищут исполнителя росписи в КЗ).
draft — комментарий от artgame.kz, если kind не other: 1–2 коротких предложения, по-человечески, по сути их поста,
без цен, сроков, ссылок и хэштегов, без «мы лучшие». Позови в директ Instagram @artgame.kz и естественно попроси написать
слово «ТРЕДС» (так менеджер поймёт, откуда человек) — одной фразой, без нажима. Для other — пусто.
Аккуратно (HEAD 04.12): это живые люди, многие ищут художников через Threads — никакого спама. Каждый комментарий —
про их конкретную задачу, своими словами; не повторяй формулировки прошлых комментариев (список ниже). Если в посте уже
откликнулись десятки художников или человек просит «без студий» — score не выше 4."""


def anchor(conn) -> int:
    """Служебная публикация-якорь канала: держит слово «ТРЕДС» живым в «Откуда заявки» (в плане не видна)."""
    r = conn.execute("SELECT id FROM mkt_posts WHERE agent='threads_hunt' AND status<>'cancelled' ORDER BY id LIMIT 1").fetchone()
    if r:
        conn.execute("UPDATE mkt_posts SET created_at=now() WHERE id=%s", (r["id"],))
        return r["id"]
    head = conn.execute("SELECT id FROM people WHERE role_code='head' AND status='active' ORDER BY id LIMIT 1").fetchone()
    return conn.execute("""INSERT INTO mkt_posts (title, channel, kind, caption, status, agent, author_id, code)
                           VALUES ('Threads: отклики на «ищу художника»', 'threads', 'post', 'Комментарии агента под чужими постами',
                                   'draft', 'threads_hunt', %s, %s) RETURNING id""", (head["id"], CODE)).fetchone()["id"]


def cfg(conn) -> dict:
    return {**DEFAULT, **(mt._get(conn, "threads_hunt", None) or {})}


def _search(q: str, me: str | None) -> list[dict]:
    since = int((datetime.now(timezone.utc) - timedelta(days=3)).timestamp())
    data = mt.TAPI("GET", "keyword_search", {"q": q, "search_type": "RECENT", "limit": 25, "since": since,
                                              "fields": "id,text,username,permalink,timestamp"}).get("data") or []
    return [p for p in data if p.get("text") and p.get("username") and p.get("username") != me]


def hunt(now: datetime | None = None, force: bool = False) -> dict:
    now = (now or datetime.now(timezone.utc)).astimezone(mt.TZ)
    with db.pool.connection() as conn:
        c = cfg(conn)
        slot = f"{now.date()} {max([h for h in HOURS if h <= now.hour] or [-1])}"
        if not force and (now.hour < HOURS[0] or mt._get(conn, "threads_hunt_slot", None) == slot):
            return {"skip": "не время"}
        mt._put(conn, "threads_hunt_slot", slot)
        try:
            anchor(conn)
        except Exception as e:  # noqa: BLE001
            print("threads hunt anchor:", str(e)[:120])
        me = (mt._get(conn, "threads_user", None) or {}).get("username")
        if not mktbudget.can(conn, "threads_hunt"):
            return {"skip": "бюджет Threads на месяц исчерпан"}
    found: dict[str, dict] = {}
    for q in c["words"][:15]:
        try:
            for p in _search(q, me):
                found.setdefault(p["id"], {**p, "query": q})
        except Exception as e:  # noqa: BLE001
            return {"error": f"поиск: {str(e)[:150]}"}
    with db.pool.connection() as conn:
        seen = {r["id"] for r in conn.execute("SELECT id FROM mkt_threads_hunt WHERE id = ANY(%s)", (list(found),))}
    fresh = datetime.now(timezone.utc) - timedelta(hours=FRESH_HOURS)
    def _new(p):
        try:
            return datetime.fromisoformat(str(p.get("timestamp")).replace("+0000", "+00:00")) >= fresh
        except ValueError:
            return True
    with db.pool.connection() as conn:
        recent = {r["username"] for r in conn.execute("""SELECT username FROM mkt_threads_hunt WHERE status IN ('sent','go','asked')
                                                          AND created_at >= now() - %s * interval '1 day'""", (ONE_USER_DAYS,))}
        last = [r["draft"] for r in conn.execute("SELECT draft FROM mkt_threads_hunt WHERE status='sent' ORDER BY sent_at DESC LIMIT 12")]
    new = [p for k, p in found.items() if k not in seen and p["username"] not in recent and _new(p)][:40]
    if not new:
        return {"found": len(found), "new": 0}
    lst = "\n\n".join(f"{i}. @{p['username']}: {p['text'][:600]}" for i, p in enumerate(new))
    prev = ("\n\nПрошлые наши комментарии (не повторяй):\n" + "\n".join(f"- {d}" for d in last)) if last else ""
    out = mt.AI("threads_hunt", mt.VOICE, TASK + prev + "\n\n" + lst, SCHEMA, 6000)
    with db.pool.connection() as conn:
        mt._rec(conn, "threads_hunt", out)
        by = {x["n"]: x for x in out.get("items") or []}
        for i, p in enumerate(new):
            x = by.get(i) or {"kind": "other", "score": 0, "draft": ""}
            ok = x["kind"] != "other" and (x.get("draft") or "").strip()
            conn.execute("""INSERT INTO mkt_threads_hunt (id, username, text, permalink, at, query, kind, score, draft, status)
                            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT (id) DO NOTHING""",
                         (p["id"], p["username"], p["text"][:2000], p.get("permalink"), p.get("timestamp"), p["query"], x["kind"],
                          max(0, min(10, int(x.get("score") or 0))), (x.get("draft") or "").strip()[:mt.MAX], "new" if ok else "skip"))
    return {"found": len(found), "new": len(new), **decide(now)}


def _sent_today(conn, now) -> int:
    start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    return conn.execute("SELECT count(*) AS n FROM mkt_threads_hunt WHERE auto AND sent_at >= %s", (start,)).fetchone()["n"]


def decide(now) -> dict:
    """Уверенные — сам (в пределах лимита дня), остальные подходящие — карточкой в бот."""
    with db.pool.connection() as conn:
        c = cfg(conn)
        rows = conn.execute("SELECT * FROM mkt_threads_hunt WHERE status='new' ORDER BY score DESC, created_at").fetchall()
        left = max(0, int(c["per_day"]) - _sent_today(conn, now)) if c["auto"] else 0
        auto, ask = [], []
        users: set[str] = set()
        for r in rows:
            if r["username"] in users:
                conn.execute("UPDATE mkt_threads_hunt SET status='skip' WHERE id=%s", (r["id"],))
                continue
            users.add(r["username"])
            if left > 0 and r["score"] >= int(c["min_score"]) and r["kind"] == "client":
                conn.execute("UPDATE mkt_threads_hunt SET status='go', auto=true WHERE id=%s", (r["id"],))
                auto.append(r)
                left -= 1
            elif r["score"] >= 5:
                conn.execute("UPDATE mkt_threads_hunt SET status='asked' WHERE id=%s", (r["id"],))
                ask.append(r)
            else:
                conn.execute("UPDATE mkt_threads_hunt SET status='skip' WHERE id=%s", (r["id"],))
        who = list(mt._people_threads(conn))
    sent = send()
    for w in who:
        for r in ask[:8]:
            _say(w["tg_id"], f"🔎 Threads: @{r['username']} — «{r['text'][:300]}»\n\nОтвет от artgame.kz:\n{r['draft']}",
                 [[{"text": "💬 Ответить", "callback_data": f"thh_{r['id']}"}, {"text": "Не надо", "callback_data": f"thhx_{r['id']}"}]]
                 + ([[{"text": "Открыть пост", "url": r["permalink"]}]] if r.get("permalink") else []))
        if sent:
            _say(w["tg_id"], "🔎 Threads: ответил сам под постами —\n" + "\n".join(f"• @{r['username']}: {r['draft']}" for r in auto[:sent]), None)
    return {"auto": sent, "asked": len(ask)}


def _say(tg, text, rows):
    try:
        notify.SEND(tg, text, rows)
    except Exception as e:  # noqa: BLE001
        print("threads hunt notify:", str(e)[:120])


def send() -> int:
    """Отправить комментарии со статусом go (сам или по кнопке)."""
    with db.pool.connection() as conn:
        rows = conn.execute("SELECT id, draft FROM mkt_threads_hunt WHERE status='go' LIMIT 10").fetchall()
    made = []
    for r in rows:
        try:
            made.append((r["id"], mt.TAPI("POST", "me/threads", {"media_type": "TEXT", "text": r["draft"][:mt.MAX], "reply_to_id": r["id"]})["id"]))
        except Exception as e:  # noqa: BLE001
            with db.pool.connection() as conn:
                conn.execute("UPDATE mkt_threads_hunt SET status='fail', draft=draft || %s WHERE id=%s", (f"\n[ошибка: {str(e)[:120]}]", r["id"]))
    if made and mt.WAIT:
        time.sleep(mt.WAIT)
    n = 0
    for hid, cid in made:
        try:
            rid = mt.TAPI("POST", "me/threads_publish", {"creation_id": cid})["id"]
            with db.pool.connection() as conn:
                conn.execute("UPDATE mkt_threads_hunt SET status='sent', reply_id=%s, sent_at=now() WHERE id=%s", (rid, hid))
            n += 1
        except Exception as e:  # noqa: BLE001
            with db.pool.connection() as conn:
                conn.execute("UPDATE mkt_threads_hunt SET status='fail', draft=draft || %s WHERE id=%s", (f"\n[ошибка: {str(e)[:120]}]", hid))
    return n


def watch() -> int:
    """Человек ответил под нашим комментарием — тёплый лид: МОП и HEAD получают карточку со ссылкой (HEAD 04.12: канал продаж)."""
    with db.pool.connection() as conn:
        rows = conn.execute("""SELECT * FROM mkt_threads_hunt WHERE status='sent' AND answered_at IS NULL AND reply_id IS NOT NULL
                               AND sent_at >= now() - %s * interval '1 day'""", (WATCH_DAYS,)).fetchall()
    n = 0
    for r in rows:
        try:
            data = mt.TAPI("GET", f"{r['reply_id']}/replies", {"fields": "id,text,username,timestamp"}).get("data") or []
        except Exception as e:  # noqa: BLE001
            print("threads hunt watch:", str(e)[:120])
            continue
        ans = [x for x in data if x.get("username") == r["username"] and x.get("text")]
        if not ans:
            continue
        with db.pool.connection() as conn:
            conn.execute("UPDATE mkt_threads_hunt SET answer=%s, answered_at=now() WHERE id=%s", (ans[0]["text"][:1000], r["id"]))
            who = list(mt._people_threads(conn)) + conn.execute(
                "SELECT id, tg_id, role_code FROM people WHERE status='active' AND role_code IN ('mop','mop_vip') AND tg_id IS NOT NULL").fetchall()
        for w in {x["tg_id"]: x for x in who}.values():
            _say(w["tg_id"], f"🔥 Threads: @{r['username']} ответил(а) на наш комментарий —\n«{ans[0]['text'][:400]}»\n\n"
                             f"Их пост: «{r['text'][:200]}»\nОтветьте в Threads и позовите в директ.",
                 [[{"text": "Открыть пост", "url": r["permalink"]}]] if r.get("permalink") else None)
        n += 1
    return n


def on_button(chat_id: int, data: str):
    if not (data or "").startswith(("thh_", "thhx_")):
        return None
    with db.pool.connection() as conn, conn.transaction():
        me = conn.execute("SELECT * FROM people WHERE tg_id=%s AND status='active'", (chat_id,)).fetchone()
        if not (me and (me["role_code"] == "head" or "threads" in (me.get("mkt_places") or []))):
            return ("Threads — не ваша площадка", None)
        hid = data.split("_", 1)[1]
        r = conn.execute("SELECT * FROM mkt_threads_hunt WHERE id=%s FOR UPDATE", (hid,)).fetchone()
        if not r or r["status"] != "asked":
            return ("Уже решено", None)
        if data.startswith("thhx_"):
            conn.execute("UPDATE mkt_threads_hunt SET status='skip', by_id=%s WHERE id=%s", (me["id"], hid))
            return ("Не отвечаем", None)
        conn.execute("UPDATE mkt_threads_hunt SET status='go', by_id=%s WHERE id=%s", (me["id"], hid))
    return ("Комментарий уйдёт в течение 10 минут", None)


# ---------- экран и настройка (HEAD) ----------
class HuntIn(BaseModel):
    words: list[str] = Field(default_factory=list, max_length=15)
    auto: bool = True
    per_day: int = Field(3, ge=0, le=10)
    min_score: int = Field(9, ge=7, le=10)


@router.get("/mkt/threads/hunt")
def screen(p: dict = Depends(active)):
    mt._see(p)
    with db.pool.connection() as conn:
        rows = conn.execute("""SELECT id, username, text, permalink, kind, score, draft, status, auto, sent_at, answer, answered_at, created_at FROM mkt_threads_hunt
                               WHERE status IN ('asked','go','sent','fail') ORDER BY created_at DESC LIMIT 40""").fetchall()
        st = conn.execute("""SELECT count(*) FILTER (WHERE created_at >= now() - interval '30 days') AS found,
                                    count(*) FILTER (WHERE status='sent' AND sent_at >= now() - interval '30 days') AS sent,
                                    count(*) FILTER (WHERE answered_at >= now() - interval '30 days') AS answered
                             FROM mkt_threads_hunt""").fetchone()
        a = conn.execute("SELECT id FROM mkt_posts WHERE agent='threads_hunt' AND status<>'cancelled' LIMIT 1").fetchone()
        st["leads"] = conn.execute("SELECT count(*) AS n FROM mkt_lead_src WHERE post_id=%s AND at >= now() - interval '30 days'",
                                   (a["id"],)).fetchone()["n"] if a else 0
        return {"cfg": cfg(conn), "items": rows, "stats": st, "code": CODE, "head": p["role_code"] == "head"}


@router.post("/mkt/threads/hunt/cfg")
def set_cfg(b: HuntIn, p: dict = Depends(active)):
    if p["role_code"] != "head":
        raise HTTPException(403, "настраивает HEAD")
    words = [w.strip().lower()[:60] for w in b.words if w.strip()] or DEFAULT["words"]
    with db.pool.connection() as conn:
        mt._put(conn, "threads_hunt", {"words": words, "auto": b.auto, "per_day": b.per_day, "min_score": b.min_score})
        db.audit(conn, p["id"], "threads_hunt_cfg", data={"auto": b.auto, "per_day": b.per_day})
    return {"ok": True}


class AddIn(BaseModel):
    text: str = Field(min_length=10, max_length=2000)
    url: str = Field("", max_length=300)
    username: str = Field("", max_length=60)


@router.post("/mkt/threads/hunt/add")
def add(b: AddIn, p: dict = Depends(active)):
    """Пока Meta не открыла поиск: SMM сам нашёл пост, вставил текст — агент пишет комментарий, SMM публикует руками (HEAD 04.12)."""
    mt._see(p)
    import hashlib
    hid = "m" + hashlib.sha1((b.url or b.text).encode()).hexdigest()[:16]
    with db.pool.connection() as conn:
        if conn.execute("SELECT 1 FROM mkt_threads_hunt WHERE id=%s", (hid,)).fetchone():
            raise HTTPException(409, "этот пост уже разобран")
        if not mktbudget.can(conn, "threads_hunt"):
            raise HTTPException(409, "бюджет Threads на месяц исчерпан")
        last = [r["draft"] for r in conn.execute("SELECT draft FROM mkt_threads_hunt WHERE status='sent' ORDER BY sent_at DESC LIMIT 12")]
        anchor(conn)
    prev = ("\n\nПрошлые наши комментарии (не повторяй):\n" + "\n".join(f"- {d}" for d in last)) if last else ""
    user = (b.username or "").lstrip("@") or "автор"
    out = mt.AI("threads_hunt", mt.VOICE, TASK + prev + f"\n\n0. @{user}: {b.text[:1500]}", SCHEMA, 2000)
    x = (out.get("items") or [{}])[0]
    with db.pool.connection() as conn:
        mt._rec(conn, "threads_hunt", out)
        conn.execute("""INSERT INTO mkt_threads_hunt (id, username, text, permalink, query, kind, score, draft, status, by_id)
                        VALUES (%s,%s,%s,%s,'вручную',%s,%s,%s,'asked',%s)""",
                     (hid, user, b.text, b.url or None, x.get("kind") or "other", int(x.get("score") or 0), (x.get("draft") or "").strip()[:mt.MAX], p["id"]))
    return {"id": hid, "kind": x.get("kind"), "score": x.get("score"), "draft": x.get("draft")}


@router.post("/mkt/threads/hunt/{hid}")
def act(hid: str, b: dict, p: dict = Depends(active)):
    mt._see(p)
    with db.pool.connection() as conn, conn.transaction():
        r = conn.execute("SELECT status FROM mkt_threads_hunt WHERE id=%s FOR UPDATE", (hid,)).fetchone()
        if not r or r["status"] != "asked":
            raise HTTPException(409, "уже решено")
        go = b.get("action") == "send"
        text = (b.get("text") or "").strip()[:mt.MAX]
        manual = hid.startswith("m")          # найден руками: id поста Threads не знаем — SMM публикует сам и жмёт «Отправил»
        conn.execute("""UPDATE mkt_threads_hunt SET status=%s, by_id=%s, draft=coalesce(nullif(%s,''), draft),
                        sent_at=CASE WHEN %s THEN now() END WHERE id=%s""",
                     ("sent" if go and manual else "go" if go else "skip", p["id"], text, go and manual, hid))
    return {"ok": True}
