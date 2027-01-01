"""Threads-агент (HEAD 03.12.2026: «Threads хочу агента… который полноценно вёл Threads»; карточка «Да, всё по плану»).

Каждые 10 минут (artgame-threads@):
  • ПЛАН: понедельник с 8:00 (или «Собрать неделю» HEAD) — Opus составляет план недели под пять столпов Книги бренда,
    рубрики и прошлую статистику, Sonnet пишет тексты (до 500 знаков, голос бренда, без цен и нейрослопа). Черновики
    ложатся в контент-план (канал Threads, «у HEAD»), HEAD получает одну карточку «✅ Утвердить все» или по одному.
  • ПУБЛИКАЦИЯ: утверждённое выходит само в день и время из плана (Threads API: контейнер → 30 с → публикация).
    Не утверждено — не выходит никогда. Через месяц можно разрешить автопубликацию для Закулисья и Вовлечения — отдельным «да».
  • КОММЕНТАРИИ: новые ответы под нашими постами — Haiku разбирает: спасибо/вопрос/заказ/спам и пишет черновик ответа.
    Ответ уходит по кнопке «Ответить» (HEAD или у кого есть площадка Threads). Цена, заказ, сроки — сразу МОП, сами не отвечаем.
  • СТАТИСТИКА: раз в день просмотры, лайки, ответы, репосты по постам 30 дней — в «Площадки» → Threads и в план недели.
Деньги — отдельный котёл 10 $ в месяц (mktbudget, ai.budget.threads). Вход (HEAD 04.12, аккаунт — основной artgame kz): HEAD один раз жмёт «Подключить Threads» → страница Threads → «Разрешить».
Долгий токен (60 дней) лежит в mkt_settings «threads_auth», агент продлевает его сам раз в неделю. Ключи приложения —
ARTGAME_THREADS_APP_ID / ARTGAME_THREADS_APP_SECRET на сервере. ARTGAME_THREADS_TOKEN — запасной путь.
Пост с фото/видео из «Медиа» (file_ids) выходит с картинкой, видео или каруселью (до 20); без файлов — текстом.
"""
import json
import secrets
import sys
import time
from datetime import date, datetime, timedelta, timezone
from urllib.parse import urlencode

import httpx
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

from . import bgjob, db, mktbudget, notify
from .config import settings
from .mktgen import BRAND
from .mktlib import PROJECT_ONLY
from .work import active

router = APIRouter(prefix="/api")
TZ = notify.TZ
GRAPH = "https://graph.threads.com"
API = GRAPH + "/v1.0"
AUTH = "https://threads.com/oauth/authorize"
SCOPES = "threads_basic,threads_content_publish,threads_read_replies,threads_manage_replies,threads_manage_insights,threads_keyword_search"
REFRESH_AFTER = 7 * 86400      # продлеваем раз в неделю (Threads: токен живёт 60 дней, продлевать можно через сутки)
MAX = 500                      # предел текста поста Threads
PLAN_HOUR = 8
SLOTS = ("12:30", "19:00")
PILLARS = ["Работы", "Экспертность", "Закулисье", "Продажа", "Вовлечение"]

PLAN_SCHEMA = {"type": "object", "properties": {"posts": {"type": "array", "items": {"type": "object", "properties": {
    "day": {"type": "integer"}, "slot": {"type": "integer"}, "pillar": {"type": "string", "enum": PILLARS},
    "topic": {"type": "string"}, "angle": {"type": "string"},
    "objects": {"type": "array", "items": {"type": "integer"}}, "media": {"type": "string", "enum": ["photo", "carousel", "video", "none"]},
    "photos": {"type": "array", "items": {"type": "integer"}}},
    "required": ["day", "slot", "pillar", "topic", "angle", "objects", "media", "photos"], "additionalProperties": False}},
    "why": {"type": "string"}}, "required": ["posts", "why"], "additionalProperties": False}
TEXT_SCHEMA = {"type": "object", "properties": {"texts": {"type": "array", "items": {"type": "object", "properties": {
    "n": {"type": "integer"}, "drafts": {"type": "array", "items": {"type": "string"}}, "text": {"type": "string"}},
    "required": ["n", "drafts", "text"], "additionalProperties": False}}},
    "required": ["texts"], "additionalProperties": False}
REPLY_SCHEMA = {"type": "object", "properties": {"kind": {"type": "string", "enum": ["thanks", "question", "order", "spam", "other"]},
    "draft": {"type": "string"}}, "required": ["kind", "draft"], "additionalProperties": False}

VOICE = """Ты ведёшь Threads студии ARTGAME (роспись стен, Казахстан). Пишешь как живой человек из команды, который
стоит у этой стены и показывает её другу. Не как маркетолог и не как нейросеть.

КАК ЗВУЧИТ (HEAD 04.12: «живо и классно, не нейро»):
- Одна мысль на пост. Конкретика вместо общих слов: деталь рисунка, цвет, что рядом со стеной, как на это смотрят люди.
- Коротко. Часто 1–3 предложения хватает. Разговорные обороты, можно начать с «короче», «вчера», «честно».
- Можно с юмором, самоиронией, лёгким спором. Можно закончить без вывода — просто оборвать мысль или задать настоящий вопрос.
- Пиши от «мы» или от конкретного человека команды, если он есть в контексте.
- Один пост — один язык: русский; казахский — только целиком казахский пост (рубрика Куаныша), без перевода в скобках.

ЗАПРЕЩЕНО (так пишет нейросеть, это сразу видно):
- Конструкции «не X, а Y», «X — это не про Y, это про Z», «не просто X, а…», «а не безликая…».
- Перечисления по три («быстро, красиво, надёжно»), списки городов/объектов подряд.
- Пафос и итоговые выводы в конце («Вот это и есть искусство», «Стена, которая помогает»).
- Рекламные призывы («Хотите так же? Пишите!», «Обсудим ваш проект»). Призыв — максимум раз в неделю и по-человечески.
- Слова: уникальный, атмосфера, пространство оживает, история, вдохновение, трансформация, идеально, магия.
- Двоеточие-интрига («Результат: …»), риторические вопросы подряд, эмодзи в начале.
- Номера объектов («№1347») и внутренние названия — пиши как человек: «ТЦ в Караганде».
НЕ ВЫДУМЫВАЙ ФАКТЫ. Пост читают клиенты, и это слова реальной студии. Случай с объекта, фраза заказчика, техника (кисть или печать),
срок, погода, люди, город — только если это есть в контексте или прямо видно на фото. Нет такого факта — пиши наблюдение, мнение или вопрос:
что видно на кадре, как это работает в помещении, о чём обычно спорят. Сочинённый «случай из жизни» — брак, даже если он живой и смешной.
Загадку с «правильным ответом» задавай, только если ответ есть в контексте.
Без хэштегов, максимум один эмодзи, и то редко. Никаких цен, скидок и сроков; цифры — только из контекста.

Перед ответом перечитай каждый текст и выкинь всё, что звучит как реклама или как сгенерированное.

КНИГА БРЕНДА (выжимка):
""" + BRAND


# ---------- Threads API ----------
def _http(method: str, url: str, params: dict) -> dict:
    r = httpx.request(method, url, params=params, timeout=60)
    j = r.json() if r.content else {}
    if r.status_code >= 300 or "error" in j:
        raise RuntimeError(f"Threads {r.status_code}: {str(j.get('error', j))[:200]}")
    return j


HTTP = _http         # тесты подменяют


def token() -> str:
    """Токен Threads: из входа кнопкой (продлевается сам раз в неделю), иначе запасной ARTGAME_THREADS_TOKEN."""
    with db.pool.connection() as conn:
        a = _get(conn, "threads_auth", None) or {}
    now = time.time()
    if a.get("token") and a.get("until", 0) > now:
        if now - a.get("at", 0) > REFRESH_AFTER:
            try:
                j = HTTP("GET", f"{GRAPH}/refresh_access_token", {"grant_type": "th_refresh_token", "access_token": a["token"]})
                a = {**a, "token": j["access_token"], "until": now + int(j.get("expires_in") or 60 * 86400), "at": now}
                with db.pool.connection() as conn:
                    _put(conn, "threads_auth", a)
            except Exception:  # noqa: BLE001 — старый ещё живой, попробуем в следующий раз
                pass
        return a["token"]
    return settings.threads_token


def has_token() -> bool:
    return bool(token())


def tapi(method: str, path: str, params: dict | None = None) -> dict:
    t = token()
    if not t:
        raise RuntimeError("Threads не подключён: HEAD жмёт «Подключить Threads» в «Площадках»")
    return HTTP(method, f"{API}/{path}", {**(params or {}), "access_token": t})


TAPI = tapi          # тесты подменяют
WAIT = 30            # секунд между контейнером и публикацией (рекомендация Threads)


def _ai(kind: str, system: str, user: str | list, schema: dict, max_tokens: int = 4000) -> dict:
    from . import ai
    r = ai.client(timeout=600).messages.create(     # Fable думает дольше; всё в фоне (bgjob), экран не ждёт
        model=ai.model(kind), max_tokens=max_tokens, output_config={"format": {"type": "json_schema", "schema": schema}},
        system=[{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}], messages=[{"role": "user", "content": user}])
    if r.stop_reason != "end_turn":                 # refusal, max_tokens, schema_enforcement_failed — ответ неполный, не берём
        raise RuntimeError(str(r.stop_reason))
    out = json.loads(next((b.text for b in r.content if b.type == "text"), "{}"))
    out["_usd"], out["_model"] = mktbudget.cost(r.model, r.usage), r.model
    return out


AI = _ai             # тесты подменяют


def _rec(conn, kind: str, out: dict):
    mktbudget.record(conn, kind, out.pop("_usd", 0), None, out.pop("_model", None))


def _get(conn, key, dflt):
    r = conn.execute("SELECT value FROM mkt_settings WHERE key=%s", (key,)).fetchone()
    try:
        return json.loads(r["value"]) if r else dflt
    except ValueError:
        return dflt


def _put(conn, key, val):
    conn.execute("INSERT INTO mkt_settings (key, value) VALUES (%s,%s) ON CONFLICT (key) DO UPDATE SET value=EXCLUDED.value",
                 (key, json.dumps(val, ensure_ascii=False, default=str)))


def _monday(d: date) -> date:
    return d - timedelta(days=d.weekday())


def _people_threads(conn) -> list:
    return conn.execute("""SELECT id, tg_id, role_code FROM people WHERE status='active' AND tg_id IS NOT NULL
                           AND (role_code='head' OR (role_code='marketer' AND 'threads' = ANY(coalesce(mkt_places, '{}'))))""").fetchall()


# ---------- план недели ----------
def context(conn, week: date) -> str:
    rub = [r["title"] for r in conn.execute("SELECT title FROM mkt_series WHERE active ORDER BY sort, id")]
    sh = [f"{r['title']} {r['share']}%" for r in conn.execute("SELECT title, share FROM mkt_pillars ORDER BY sort")]
    top = conn.execute("""SELECT m.title, m.pillar, s.views, s.likes, s.replies FROM mkt_posts m JOIN mkt_threads_stats s ON s.post_id=m.id
                          WHERE m.channel='threads' AND m.published_at >= now() - interval '35 days'
                          ORDER BY coalesce(s.views,0) DESC LIMIT 12""").fetchall()
    nope = [f"{r['title']} — {r['review_note']}" for r in conn.execute(
        """SELECT title, review_note FROM mkt_posts WHERE channel='threads' AND status IN ('rejected','cancelled') AND review_note IS NOT NULL AND review_note <> 'пересобрано' ORDER BY updated_at DESC LIMIT 12""")]
    objs = [f"№{r['id']} {r['title']}, {r['city'] or ''} (фото {r['ph']}, красивых {r['bt']}, видео {r['vi']})" for r in conn.execute(
        f"""SELECT o.id, o.title, o.city,
                   (SELECT count(*) FROM files f WHERE f.object_id=o.id AND {mktbeauty_ok()}) AS bt,
                   (SELECT count(*) FROM files f WHERE f.object_id=o.id AND f.status='ready' AND f.mime LIKE 'image/%%' AND f.kind IN ('media','photo') AND {PROJECT_ONLY}) AS ph,
                   (SELECT count(*) FROM files f WHERE f.object_id=o.id AND f.status='ready' AND f.mime LIKE 'video/%%' AND f.kind='media') AS vi
            FROM objects o WHERE o.done_on >= current_date - 60 AND o.publish_ok IS DISTINCT FROM false ORDER BY o.done_on DESC LIMIT 10""")]
    out = [f"Неделя с {week:%d.%m.%Y}. Слоты: 0 — {SLOTS[0]}, 1 — {SLOTS[1]}; дни 0–6 (пн–вс).",
           "Доли столпов за месяц: " + ", ".join(sh), "Рубрики команды: " + ", ".join(rub)]
    if objs:
        out.append("Сданные объекты (можно показывать; в скобках — сколько материала в «Медиа»; «красивых» — готовых работ, которые арт-директор пропустил в ленту: объект с 0 красивых не бери под фото-пост): " + "; ".join(objs))
    if top:
        out.append("Прошлые посты Threads (просмотры/лайки/ответы): " + "; ".join(
            f"«{r['title']}» [{r['pillar'] or '-'}] {r['views'] or 0}/{r['likes'] or 0}/{r['replies'] or 0}" for r in top))
    if nope:
        out.append("HEAD вернул (так не надо): " + "; ".join(nope))
    return "\n".join(out)


def per_day() -> int:
    """Постов Threads в день (HEAD 07.12: «пока по 1 посту каждый день, обкатаем — больше»). Меняется в mkt_settings threads_cfg."""
    try:
        with db.pool.connection() as conn:
            return max(1, min(2, int((_get(conn, "threads_cfg", None) or {}).get("per_day", 1))))
    except Exception:  # noqa: BLE001
        return 1


def write(conn, week: date, bank: list[dict] | None = None) -> list[dict]:
    """Fable — план и тексты (HEAD 18.12): на каждый пост 3 разных черновика, в пост — лучший, доведённый. HEAD 07.12: сначала фото-банк красивых кадров, посты пишутся ОТ фото.
    Возвращает [{day, slot, pillar, topic, text, media, objects, photos}]."""
    bank = bank or []
    ctx = context(conn, week)
    fb = "\n".join(f"Ф{x['id']} — №{x['object_id']} {x['title']}, {x['city'] or ''}: {x['descr'] or ''}" for x in bank)
    by_id = {x["id"]: x for x in bank}
    plan = AI("threads_plan", VOICE, ctx + ("\nФото-банк недели (красивые готовые работы, отобраны арт-директором; номер Ф — для photos):\n" + fb if fb else "\nФото-банк пуст: посты без фото (media none) или видео объекта.")
              + f"\nСоставь план на неделю: ровно {per_day()} пост(а) в день, всего {7 * per_day()} — HEAD 07.12: «лучше меньше, но качественно». Баланс столпов, разные форматы (мысль, история "
              "с объекта, вопрос к аудитории, разбор ошибки клиента, закулисье). topic — до 60 знаков, angle — чем зацепит.\n"
              "Threads — визуальная лента: у большинства постов должна быть картинка. ФОТО ТОЛЬКО ИЗ ФОТО-БАНКА (HEAD 07.12): "
              "photos — номера Ф (только число): media photo — 1 кадр, carousel — 2–4 кадра ОДНОГО объекта. Пост пишется от фото: "
              "его тема — то, что на этих кадрах по описанию. Нельзя: эскиз, процесс, «слева/справа», другой объект или город, "
              "если этого нет на кадрах. Пост-мысль или вопрос с фото — кадр как настроение, в тексте не описывай того, чего на нём нет, "
              "и объект не называй. Каждый кадр — один раз за неделю, один объект — только в одном посте недели (HEAD 29.12: «одинаковые фото, "
              "такого не должно быть»). Вопрос «роспись или печать?» и угадайки по кадру — только если ответ точно есть в описании. video — готовый ролик объекта: objects — номер объекта "
              "(только если видео > 0), photos пусто. none — чистый текст, photos пусто (не больше трети постов). "
              "HEAD 04.12: называть наш объект — не больше одного поста из шести.", PLAN_SCHEMA, 32000)
    _rec(conn, "threads_plan", plan)
    posts = plan["posts"][:7 * per_day()]
    _fix_photos(posts, by_id)
    from . import mktbeauty
    pics = mktbeauty.images(conn, [i for p in posts for i in p["photos"]])     # автор видит сами кадры, а не пересказ (HEAD 29.12)
    ask = (ctx + f"\nНапиши тексты постов по плану (до {MAX} знаков каждый, n — номер). У постов с фото кадры приложены: посмотри на них "
           "и пиши только про то, что на них видно; несколько кадров — читатель листает их в этом же порядке. У постов без фото не ссылайся на кадр."
           "\nНа каждый пост сначала 3 по-настоящему разных черновика (drafts): "
           "другой заход, другая деталь, другая длина. Потом выбери тот, что сильнее цепляет и меньше всего похож на рекламу и нейросеть, "
           "проверь, что в нём нет ни одного выдуманного факта, доведи его и положи в text (HEAD 18.12: «чтобы сразу были классные варианты»):\n")
    content = [{"type": "text", "text": ask}]
    for i, p in enumerate(posts):
        d = [by_id[f]["descr"] or "" for f in p["photos"]]
        content.append({"type": "text", "text": f"{i}. [{p['pillar']}] {p['topic']} — {p['angle']}" + (f" | на фото: {'; '.join(d)}" if d else " | без фото" if p["media"] == "none" else "")})
        content += [mktbeauty.image_block(pics[f]) for f in p["photos"] if f in pics]
    txt = AI("threads_post", VOICE, content, TEXT_SCHEMA, 48000)
    _rec(conn, "threads_post", txt)
    by = {t["n"]: t["text"].strip()[:MAX] for t in txt["texts"]}
    return [{**p, "text": by[i]} for i, p in enumerate(posts) if by.get(i)]


WRITE = write


def _fix_photos(posts: list[dict], by_id: dict):
    """План → чистые кадры ДО текстов: только из банка, один объект на пост, объект и кадр — один раз за неделю (HEAD 29.12)."""
    seen: set[int] = set()
    for p in posts:
        if p.get("media") not in ("photo", "carousel"):
            p["photos"] = []
            p.setdefault("media", "none")
            continue
        ids = [i for i in dict.fromkeys(p.get("photos") or []) if i in by_id and by_id[i]["object_id"] not in seen]
        ids = [i for i in ids if by_id[i]["object_id"] == by_id[ids[0]]["object_id"]][:1 if p["media"] == "photo" else 4]
        p["photos"] = ids
        if ids:
            seen.add(by_id[ids[0]]["object_id"])
        else:
            p["media"] = "none"


REWRITE_SCHEMA = {"type": "object", "properties": {"text": {"type": "string"}}, "required": ["text"], "additionalProperties": False}


def rewrite(conn, text: str, why: str, fids: list[int]) -> str | None:
    """Текст не совпал с фото — переписывает та же самая сильная модель, глядя на кадры (раньше правил Sonnet, выходило сухо). Не вышло — None."""
    from . import mktbeauty
    if not mktbudget.can(conn, "threads_fix"):
        return None
    pics = mktbeauty.images(conn, fids)
    try:
        out = AI("threads_post", VOICE, [mktbeauty.image_block(pics[i]) for i in fids if i in pics] + [{"type": "text", "text":
                 f"Это кадры поста. Текст с ними не совпал: {why}\nТекст:\n{text}\n\nПерепиши под то, что видно на кадрах, до {MAX} знаков. "
                 "Живость и заход сохрани, опись кадра («на белой стене… слева…») не делай."}], REWRITE_SCHEMA, 16000)
    except Exception as e:  # noqa: BLE001
        print("threads rewrite:", str(e)[:120])
        return None
    _rec(conn, "threads_post", out)
    return (out.get("text") or "").strip()[:MAX] or None


ARCHIVE_NICE = 4     # кадры из архива — только красивые по автометкам (из 5)
REUSE_DAYS = 120     # кадр из архива не повторяем в Threads 4 месяца


def mktbeauty_ok() -> str:
    from . import mktbeauty
    return f"{mktbeauty.HARD} AND (f.ai_tags->>'beauty')::int >= {mktbeauty.BEAUTY_MIN} AND f.ai_tags->>'art_kind' = 'готовая работа'"


def pick_archive(conn, n: int, skip: set[int]) -> list[int]:
    """HEAD 04.12: «у нас огромная куча фото с объектов» — кадры всего архива «Медиа». HEAD 07.12: только красивые готовые
    работы — отбор арт-директора (mktbeauty), эскизы, процесс и рабочие фото не берём."""
    from . import mktbeauty
    return mktbeauty.pick(conn, n, skip)


def pick_media(conn, oids: list[int], media: str, skip: set[int] | None = None) -> list[int]:
    """Фото/видео к посту из «Медиа» (HEAD 04.12: «полноценно, с фотографиями»). Объект указан — его красивые готовые
    кадры (HEAD 07.12: не до/процесс, не эскизы); красивых у объекта нет — лучшие кадры архива."""
    from . import mktbeauty
    oids = [int(o) for o in oids or [] if o][:5]
    skip = skip or set()
    if media == "none":
        return []
    n = 1 if media == "photo" else 4
    if media == "video" and oids:
        r = conn.execute(f"""SELECT f.id FROM files f WHERE f.object_id = ANY(%s) AND f.status='ready' AND f.kind='media'
                             AND f.mime LIKE 'video/%%' AND f.review IS DISTINCT FROM 'rejected' AND {PROJECT_ONLY}
                             AND coalesce(f.ai_tags->>'ok', 'true') <> 'false' AND coalesce(f.ai_tags->>'stage', '') <> 'до'
                             ORDER BY f.review = 'approved' DESC, coalesce((f.ai_tags->>'nice')::int, 2) DESC, f.created_at DESC LIMIT 1""",
                         (oids,)).fetchone()
        if r:
            return [r["id"]]
    if media not in ("photo", "carousel", "video") or (media == "video" and not oids):
        return []
    got = mktbeauty.pick(conn, n, skip, oids) if oids else []
    return got or mktbeauty.pick(conn, n, skip)


def plan_week(today: date | None = None, by: int | None = None, redo: bool = False) -> dict:
    today = today or datetime.now(TZ).date()
    week = _monday(today)
    with db.pool.connection() as conn:
        if redo:                                         # «Собрать заново»: неутверждённые черновики недели — в «отменено» (не удаляем)
            conn.execute("""UPDATE mkt_posts SET status='cancelled', review_note=coalesce(review_note, 'пересобрано'), updated_at=now()
                            WHERE agent='threads' AND status IN ('pending','draft','rejected') AND plan_date >= %s AND plan_date < %s""",
                         (week, week + timedelta(days=7)))
        if conn.execute("SELECT 1 FROM mkt_posts WHERE agent='threads' AND plan_date >= %s AND plan_date < %s AND status<>'cancelled' LIMIT 1",
                        (week, week + timedelta(days=7))).fetchone():
            return {"ok": True, "skip": "план недели уже есть"}
        if not mktbudget.can(conn, "threads_plan"):
            return {"ok": False, "error": "бюджет Threads на месяц исчерпан"}
        head = conn.execute("SELECT id FROM people WHERE role_code='head' AND status='active' ORDER BY id LIMIT 1").fetchone()
        if not head:
            return {"ok": False, "error": "нет HEAD"}
        from . import mktbeauty
        bank = mktbeauty.bank(conn, 18)                  # HEAD 07.12: сначала красивые кадры, потом тексты от них
        try:
            posts = WRITE(conn, week, bank)
        except Exception as e:  # noqa: BLE001
            _put(conn, "threads_run", {"at": datetime.now(timezone.utc), "ok": False, "error": f"{type(e).__name__}: {str(e)[:150]}"})
            return {"ok": False, "error": type(e).__name__}
        ids, ready, used, shown = [], [], set(), set()
        by_id = {x["id"]: x for x in bank}
        limit, per = per_day(), {}
        for p in posts:                                  # кадры поста и проверка «текст ↔ фото» — до записи, вне транзакции
            d = week + timedelta(days=max(0, min(6, p["day"])))
            at = SLOTS[1 if p["slot"] else 0]
            if d < today or (d == today and at <= datetime.now(TZ).strftime("%H:%M")):
                continue
            if per.get(d, 0) >= limit:                   # норма в день (HEAD 07.12): лишнее не ставим
                continue
            per[d] = per.get(d, 0) + 1
            media, objs = p.get("media") or "none", p.get("objects") or []
            oid = None
            if media in ("photo", "carousel"):
                fids = [i for i in dict.fromkeys(p.get("photos") or []) if i in by_id and by_id[i]["object_id"] not in shown]
                if fids:
                    oid = by_id[fids[0]]["object_id"]
                    fids = [i for i in fids if by_id[i]["object_id"] == oid][:1 if media == "photo" else 4]   # один объект на пост
                    shown.add(oid)                                          # и один пост на объект за неделю
            elif media == "video":
                fids = pick_media(conn, objs, "video", used)
                oid = objs[0] if fids else None
                img = {x["id"]: x["object_id"] for x in conn.execute(
                    "SELECT id, object_id FROM files WHERE id = ANY(%s) AND mime LIKE 'image/%%'", (fids,))}
                if img:                                   # ролика не нашлось, взяли фото: правила те же, что у фото-поста
                    media, oid = "photo", img[fids[0]]
                    fids = [] if oid in shown else [i for i in fids if img.get(i) == oid]
                    shown.add(oid)
            else:
                fids = []
            text, note = p["text"], None
            if fids and media != "video":
                chk = mktbeauty.CHECK(conn, text, fids)
                if chk.get("match") is False:
                    new = rewrite(conn, text, chk.get("why") or "", fids)
                    if new:
                        text, note = new, "текст подогнан под фото"
            used.update(fids)
            oid = oid if oid and conn.execute("SELECT 1 FROM objects WHERE id=%s", (oid,)).fetchone() else None
            ready.append((p, d, at, fids, oid, text, note))
        with conn.transaction():
            auto = bool((_get(conn, "threads_auto", None) or {}).get("on"))   # HEAD 04.12: «полная автоматика»
            for p, d, at, fids, oid, text, note in ready:
                ids.append(conn.execute("""INSERT INTO mkt_posts (title, channel, kind, plan_date, at_time, caption, pillar, agent, status, submitted_at, author_id,
                                                                  file_ids, object_id, reviewed_by, reviewed_at)
                                           VALUES (%s,'threads',%s,%s,%s,%s,%s,'threads',%s,now(),%s,%s,%s,%s,%s) RETURNING id""",
                                        (p["topic"][:200], "carousel" if len(fids) > 1 else "post", d, at, text, p["pillar"],
                                         "approved" if auto else "pending", head["id"], fids, oid,
                                         head["id"] if auto else None, datetime.now(timezone.utc) if auto else None)).fetchone()["id"])
            db.audit(conn, by, "threads_plan", data={"week": str(week), "n": len(ids)})
            _put(conn, "threads_run", {"at": datetime.now(timezone.utc), "ok": True, "week": week, "n": len(ids)})
        heads = conn.execute("SELECT tg_id FROM people WHERE role_code='head' AND status='active' AND tg_id IS NOT NULL").fetchall()
    app_btn = [{"text": "Открыть приложение", "web_app": {"url": settings.public_origin.rstrip('/') + '/'}}]
    for h in heads:
        try:
            if auto:
                notify.SEND(h["tg_id"], f"🧵 Threads: план недели с {week:%d.%m} — {len(ids)} постов, выйдут сами в 12:30 и 19:00 "
                                        "(полная автоматика). Не нравится пост — открой «Площадки» → Threads и сними его до выхода.", [app_btn])
            else:
                notify.SEND(h["tg_id"], f"🧵 Threads: план недели с {week:%d.%m} — {len(ids)} постов, черновики «у HEAD» в контент-плане.\n"
                                        "Выходит только утверждённое, в день и время из плана.",
                            [[{"text": f"✅ Утвердить все {len(ids)}", "callback_data": f"thr_all_{week:%Y%m%d}"}], app_btn])
        except Exception as ex:  # noqa: BLE001
            print("threads notify:", str(ex)[:120])
    return {"ok": True, "n": len(ids), "week": str(week)}


def approve_all(week: date, me: dict) -> int:
    from .marketing import ReviewIn, post_review
    with db.pool.connection() as conn:
        ids = [r["id"] for r in conn.execute("""SELECT id FROM mkt_posts WHERE agent='threads' AND status='pending'
                                                AND plan_date >= %s AND plan_date < %s""", (week, week + timedelta(days=7)))]
    n = 0
    for i in ids:
        try:
            post_review(i, ReviewIn(approve=True), me)
            n += 1
        except HTTPException:
            pass
    return n


# ---------- публикация ----------
def _media(ids: list[int]) -> list[dict]:
    """Фото и видео публикации из «Медиа» — по подписанной ссылке сервера (Threads сам скачивает файл по адресу)."""
    if not ids:
        return []
    from .files import sign
    with db.pool.connection() as conn:
        rows = conn.execute("""SELECT id, mime FROM files WHERE id = ANY(%s) AND status='ready'
                               AND (mime LIKE 'image/%%' OR mime LIKE 'video/%%')""", (ids,)).fetchall()
    by = {r["id"]: r for r in rows}
    base = settings.public_origin.rstrip("/")
    return [{"video": by[i]["mime"].startswith("video/"), "url": base + sign(i, "content")} for i in ids if i in by][:20]


def _one(m: dict, extra: dict) -> str:
    return TAPI("POST", "me/threads", {**extra, **({"media_type": "VIDEO", "video_url": m["url"]} if m["video"]
                                                    else {"media_type": "IMAGE", "image_url": m["url"]})})["id"]


def _container(p: dict) -> str:
    text = (p["caption"] or "")[:MAX]
    media = _media(list(p.get("file_ids") or []))
    if not media:
        return TAPI("POST", "me/threads", {"media_type": "TEXT", "text": text})["id"]
    if len(media) == 1:
        return _one(media[0], {"text": text})
    kids = [_one(m, {"is_carousel_item": "true"}) for m in media]
    for k in kids:
        _ready(k)
    return TAPI("POST", "me/threads", {"media_type": "CAROUSEL", "children": ",".join(kids), "text": text})["id"]


def _ready(cid: str, tries: int = 20):
    """Видео Threads обрабатывает не сразу: ждём FINISHED (до ~5 минут), ошибка — в pub_error."""
    for _ in range(tries):
        st = TAPI("GET", cid, {"fields": "status,error_message"})
        if st.get("status") in (None, "FINISHED", "PUBLISHED"):
            return
        if st.get("status") in ("ERROR", "EXPIRED"):
            raise RuntimeError(f"Threads не принял файл: {st.get('error_message') or st['status']}")
        time.sleep(WAIT / 2 if WAIT else 0)
    raise RuntimeError("Threads долго обрабатывает видео — попробую в следующий раз")


LATE_FROM, LATE_TO = SLOTS[0], "21:00"     # опоздавшие — только днём
LATE_GAP = 4                               # и не ближе стольких часов к другому посту


def _due(conn, now: datetime) -> list[dict]:
    """Что выпустить сейчас. Сегодняшние — в своё время. Опоздавшие (утверждены после даты плана) — по одному в день, старые первыми,
    не впритык к другим: 29.12 HEAD утвердил четыре прошлых поста, и они вышли разом."""
    sql = "SELECT id, caption, file_ids FROM mkt_posts WHERE channel='threads' AND status='approved' AND ext_id IS NULL AND pub_error IS NULL AND "
    due = conn.execute(sql + "plan_date = %s AND coalesce(at_time, '00:00') <= %s ORDER BY at_time, id LIMIT 5",
                       (now.date(), now.strftime("%H:%M"))).fetchall()
    if due or not LATE_FROM <= now.strftime("%H:%M") <= LATE_TO:
        return due
    gap = timedelta(hours=LATE_GAP)
    day = now.replace(hour=0, minute=0, second=0, microsecond=0)
    if conn.execute("""SELECT 1 FROM mkt_posts WHERE channel='threads' AND (published_at > %s
                       OR (published_at >= %s AND plan_date < %s)) LIMIT 1""", (now - gap, day, now.date())).fetchone():
        return []
    soon = (now + gap).strftime("%H:%M") if (now + gap).date() == now.date() else "23:59"
    if conn.execute("SELECT 1 FROM mkt_posts WHERE channel='threads' AND status='approved' AND ext_id IS NULL AND pub_error IS NULL "
                    "AND plan_date = %s AND at_time <= %s LIMIT 1", (now.date(), soon)).fetchone():
        return []                                # скоро сегодняшний по плану — он важнее
    return conn.execute(sql + "plan_date < %s ORDER BY plan_date, at_time, id LIMIT 1", (now.date(),)).fetchall()


def publish(now: datetime | None = None) -> list[int]:
    now = (now or datetime.now(timezone.utc)).astimezone(TZ)
    with db.pool.connection() as conn:
        due = _due(conn, now)
    if not due or TAPI is tapi and not has_token():
        return []
    made, done = [], []
    for p in due:
        try:
            made.append((p["id"], _container(p)))
        except Exception as e:  # noqa: BLE001
            with db.pool.connection() as conn:
                conn.execute("UPDATE mkt_posts SET pub_error=%s WHERE id=%s", (str(e)[:300], p["id"]))
    if made and WAIT:
        time.sleep(WAIT)
    for pid, cid in made:
        try:
            _ready(cid)
            mid = TAPI("POST", "me/threads_publish", {"creation_id": cid})["id"]
            link = TAPI("GET", mid, {"fields": "permalink"}).get("permalink")
            with db.pool.connection() as conn:
                conn.execute("""UPDATE mkt_posts SET status='published', ext_id=%s, url=%s, published_at=now(), updated_at=now()
                                WHERE id=%s AND status='approved'""", (mid, link, pid))
                db.audit(conn, None, "threads_published", "mkt_posts", pid, {"media": mid})
            done.append(pid)
        except Exception as e:  # noqa: BLE001
            with db.pool.connection() as conn:
                conn.execute("UPDATE mkt_posts SET pub_error=%s WHERE id=%s", (str(e)[:300], pid))
    return done


# ---------- комментарии ----------
def replies(now: datetime | None = None) -> int:
    with db.pool.connection() as conn:
        posts = conn.execute("""SELECT id, title, caption, ext_id FROM mkt_posts WHERE channel='threads' AND ext_id IS NOT NULL
                                AND published_at >= now() - interval '14 days'""").fetchall()
        me = _get(conn, "threads_me", None)
    if not posts:
        return 0
    if not me:
        me = TAPI("GET", "me", {"fields": "id,username"}).get("username")
        with db.pool.connection() as conn:
            _put(conn, "threads_me", me)
    new = 0
    for p in posts:
        try:
            got = TAPI("GET", f"{p['ext_id']}/replies", {"fields": "id,text,username,timestamp"}).get("data") or []
        except Exception as e:  # noqa: BLE001
            print("threads replies:", str(e)[:120])
            continue
        for r in got:
            if r.get("username") == me:
                continue
            with db.pool.connection() as conn:
                if conn.execute("SELECT 1 FROM mkt_threads_replies WHERE id=%s", (r["id"],)).fetchone():
                    continue
                kind, draft = "other", ""
                if mktbudget.can(conn, "threads_reply"):
                    try:
                        a = AI("threads_reply", VOICE + "\nРазбери комментарий под нашим постом. kind: thanks — спасибо/восторг, question — вопрос "
                               "по делу, order — цена/заказ/сроки/«сколько стоит», spam — спам/реклама/оскорбления, other. draft — короткий ответ "
                               "на «вы», тепло, по делу, до 200 знаков; для order — «Спасибо! Напишите нам в директ Instagram или WhatsApp — "
                               "менеджер посчитает» без цифр; для spam — пусто.",
                               f"Пост: {p['caption']}\nКомментарий @{r.get('username')}: {r.get('text')}", REPLY_SCHEMA, 600)
                        _rec(conn, "threads_reply", a)
                        kind, draft = a["kind"], a["draft"].strip()[:MAX]
                    except Exception as e:  # noqa: BLE001
                        print("threads reply ai:", str(e)[:120])
                st = "skip" if kind == "spam" else "mop" if kind == "order" else "new"
                conn.execute("""INSERT INTO mkt_threads_replies (id, post_id, username, text, at, kind, draft, status)
                                VALUES (%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING""",
                             (r["id"], p["id"], r.get("username"), (r.get("text") or "")[:2000], r.get("timestamp"), kind, draft, st))
                new += 1
                if st != "skip":
                    _ask(conn, r, p, kind, draft)
    return new


def _ask(conn, r: dict, p: dict, kind: str, draft: str):
    rows = [[{"text": "Ответить", "callback_data": f"thr_r_{r['id']}"}, {"text": "Не отвечать", "callback_data": f"thr_x_{r['id']}"}]]
    head = "💰 Спрашивают про заказ" if kind == "order" else "💬 Комментарий"
    text = f"🧵 {head} в Threads под «{p['title']}»\n@{r.get('username')}: {r.get('text')}\n\nЧерновик ответа:\n{draft or '—'}"
    who = list(_people_threads(conn))
    if kind == "order":
        who += conn.execute("SELECT id, tg_id, role_code FROM people WHERE status='active' AND role_code IN ('mop','mop_vip') AND tg_id IS NOT NULL").fetchall()
    for w in {x["tg_id"]: x for x in who}.values():
        try:
            notify.SEND(w["tg_id"], text, rows if w["role_code"] in ("head", "marketer") else None)
        except Exception as ex:  # noqa: BLE001
            print("threads ask:", str(ex)[:120])


def send_replies() -> int:
    """Ответы, на которые нажали «Ответить» (status go → sent)."""
    with db.pool.connection() as conn:
        rows = conn.execute("SELECT id, draft FROM mkt_threads_replies WHERE status='new' AND sent_at IS NULL AND by_id IS NOT NULL LIMIT 5").fetchall()
    made = []
    for r in rows:
        try:
            made.append((r["id"], TAPI("POST", "me/threads", {"media_type": "TEXT", "text": r["draft"][:MAX], "reply_to_id": r["id"]})["id"]))
        except Exception as e:  # noqa: BLE001
            with db.pool.connection() as conn:
                conn.execute("UPDATE mkt_threads_replies SET status='fail', draft=draft || %s WHERE id=%s", (f"\n[ошибка: {str(e)[:120]}]", r["id"]))
    if made and WAIT:
        time.sleep(WAIT)
    for rid, cid in made:
        try:
            TAPI("POST", "me/threads_publish", {"creation_id": cid})
            st = "sent"
        except Exception:  # noqa: BLE001
            st = "fail"
        with db.pool.connection() as conn:
            conn.execute("UPDATE mkt_threads_replies SET status=%s, sent_at=now() WHERE id=%s", (st, rid))
    return len(made)


def on_button(chat_id: int, data: str):
    if not (data or "").startswith(("thr_all_", "thr_r_", "thr_x_")):
        return None
    with db.pool.connection() as conn:
        me = conn.execute("SELECT * FROM people WHERE tg_id=%s AND status='active'", (chat_id,)).fetchone()
        ok = me and (me["role_code"] == "head" or "threads" in (me.get("mkt_places") or []))
    if not ok:
        return ("Threads — не ваша площадка", None)
    if data.startswith("thr_all_"):
        if me["role_code"] != "head":
            return ("Утверждает только HEAD", None)
        n = approve_all(datetime.strptime(data[8:], "%Y%m%d").date(), me)
        return (f"Утверждено: {n}. Выйдут сами по плану" if n else "Нечего утверждать", None)
    rid = data[6:]
    with db.pool.connection() as conn, conn.transaction():
        r = conn.execute("SELECT * FROM mkt_threads_replies WHERE id=%s FOR UPDATE", (rid,)).fetchone()
        if not r or r["status"] not in ("new", "mop") or r["by_id"]:
            return ("Уже решено", None)
        if data.startswith("thr_x_"):
            conn.execute("UPDATE mkt_threads_replies SET status='skip', by_id=%s WHERE id=%s", (me["id"], rid))
            return ("Не отвечаем", None)
        if not (r["draft"] or "").strip():
            return ("Нет черновика — ответьте в Threads сами", None)
        conn.execute("UPDATE mkt_threads_replies SET status='new', by_id=%s WHERE id=%s", (me["id"], rid))
    return ("Ответ уйдёт в течение 10 минут", None)


# ---------- статистика ----------
def stats() -> int:
    with db.pool.connection() as conn:
        posts = conn.execute("""SELECT id, ext_id FROM mkt_posts WHERE channel='threads' AND ext_id IS NOT NULL
                                AND published_at >= now() - interval '30 days'""").fetchall()
    n = 0
    for p in posts:
        try:
            data = TAPI("GET", f"{p['ext_id']}/insights", {"metric": "views,likes,replies,reposts,quotes"}).get("data") or []
        except Exception as e:  # noqa: BLE001
            print("threads stats:", str(e)[:120])
            continue
        v = {d["name"]: ((d.get("values") or [{}])[0].get("value") if d.get("values") else (d.get("total_value") or {}).get("value")) for d in data}
        with db.pool.connection() as conn:
            conn.execute("""INSERT INTO mkt_threads_stats (post_id, views, likes, replies, reposts, quotes) VALUES (%s,%s,%s,%s,%s,%s)
                            ON CONFLICT (post_id) DO UPDATE SET views=EXCLUDED.views, likes=EXCLUDED.likes, replies=EXCLUDED.replies,
                            reposts=EXCLUDED.reposts, quotes=EXCLUDED.quotes, fetched_at=now()""",
                         (p["id"], v.get("views"), v.get("likes"), v.get("replies"), v.get("reposts"), v.get("quotes")))
        n += 1
    return n


def run(now: datetime | None = None) -> dict:
    now = (now or datetime.now(timezone.utc)).astimezone(TZ)
    out: dict = {}
    if now.weekday() == 0 and now.hour >= PLAN_HOUR:
        out["plan"] = plan_week(now.date())
    if TAPI is tapi and not has_token():
        out["api"] = "нет токена Threads — план пишется, публикация ждёт токен"
        return out
    from . import mktthunt
    for k, fn in (("published", lambda: publish(now)), ("replies", lambda: replies(now)), ("sent", send_replies),
                  ("hunt", lambda: mktthunt.hunt(now)), ("hunt_sent", mktthunt.send), ("hunt_watch", mktthunt.watch)):
        try:
            out[k] = fn()
        except Exception as e:  # noqa: BLE001
            out[k] = f"{type(e).__name__}: {str(e)[:120]}"
    with db.pool.connection() as conn:
        due = _get(conn, "threads_stats_day", None) != str(now.date()) and now.hour >= 6
        if due:
            _put(conn, "threads_stats_day", str(now.date()))
    if due:
        out["stats"] = stats()
    return out


# ---------- экран ----------
def _see(p: dict):
    if p["role_code"] != "head" and not (p["role_code"] == "marketer" and "threads" in (p.get("mkt_places") or [])):
        raise HTTPException(403, "Threads — у HEAD и у кого есть эта площадка")


def _now() -> datetime:
    """Сейчас по Алматы; в тестах подменяется, чтобы экран показывал неделю теста."""
    return datetime.now(TZ)


@router.get("/mkt/threads")
def screen(p: dict = Depends(active)):
    _see(p)
    week = _monday(_now().date())
    job = bgjob.get("threads_run")              # до постов: «готово» не должно обогнать сами посты недели
    with db.pool.connection() as conn:
        posts = conn.execute("""SELECT m.id, m.title, m.caption, m.plan_date, m.at_time, m.status, m.pillar, m.url, m.pub_error, m.review_note, m.file_ids,
                                       s.views, s.likes, s.replies, s.reposts
                                FROM mkt_posts m LEFT JOIN mkt_threads_stats s ON s.post_id=m.id
                                WHERE m.channel='threads' AND m.status<>'cancelled' AND m.plan_date >= %s - 7 AND m.plan_date < %s + 14
                                ORDER BY m.plan_date, m.at_time, m.id""", (week, week)).fetchall()
        reps = conn.execute("""SELECT r.*, m.title FROM mkt_threads_replies r LEFT JOIN mkt_posts m ON m.id=r.post_id
                               WHERE r.status IN ('new','mop') AND r.by_id IS NULL ORDER BY r.at DESC NULLS LAST LIMIT 30""").fetchall()
        from .marketing import _files
        posts = [{**{k: v for k, v in x.items() if k != "file_ids"}, "files": _files(conn, list(x["file_ids"] or []))} for x in posts]
        return {"posts": posts, "replies": reps, "week": week, "token": has_token(), "keys": bool(_app()[0]), "redirect": _redirect(), "user": _get(conn, "threads_user", None), "head": p["role_code"] == "head",
                "auto": bool((_get(conn, "threads_auto", None) or {}).get("on")), "run": _get(conn, "threads_run", None), "job": job, "budget": mktbudget.state(conn, "threads")}


class AutoIn(BaseModel):
    on: bool


@router.post("/mkt/threads/auto")
def set_auto(b: AutoIn, p: dict = Depends(active)):
    """HEAD 04.12: «сами пишем, выкладываем — полная автоматика». Вкл — план недели сразу «утверждён» и выходит сам; можно снять пост до выхода."""
    if p["role_code"] != "head":
        raise HTTPException(403, "включает HEAD")
    with db.pool.connection() as conn:
        _put(conn, "threads_auto", {"on": b.on})
        db.audit(conn, p["id"], "threads_auto", data={"on": b.on})
        if b.on:                                         # то, что уже ждёт HEAD, — тоже в путь
            conn.execute("""UPDATE mkt_posts SET status='approved', reviewed_by=%s, reviewed_at=now(), updated_at=now()
                            WHERE agent='threads' AND status='pending' AND plan_date >= current_date""", (p["id"],))
    return {"ok": True}


@router.post("/mkt/threads/posts/{pid}/hold")
def hold(pid: int, p: dict = Depends(active)):
    """Снять пост до выхода (не удаляем — в «отменено»)."""
    _see(p)
    with db.pool.connection() as conn:
        r = conn.execute("""UPDATE mkt_posts SET status='cancelled', review_note='снят до выхода', updated_at=now()
                            WHERE id=%s AND agent='threads' AND status IN ('approved','pending') AND ext_id IS NULL RETURNING id""", (pid,)).fetchone()
    if not r:
        raise HTTPException(409, "уже вышел или снят")
    return {"ok": True}


class RunIn(BaseModel):
    redo: bool = False


@router.post("/mkt/threads/run")
def run_now(b: RunIn | None = None, p: dict = Depends(active)):
    if p["role_code"] != "head":
        raise HTTPException(403, "собирает неделю HEAD")
    # HEAD 07.12: «нажал, вышел — и всё заново», «502» — неделя пишется в фоне, экран спрашивает готовность
    return bgjob.start("threads_run", lambda: plan_week(by=p["id"], redo=bool(b and b.redo)))


@router.post("/mkt/threads/approve")
def approve_now(p: dict = Depends(active)):
    if p["role_code"] != "head":
        raise HTTPException(403, "утверждает только HEAD")
    return {"n": approve_all(_monday(_now().date()), p)}


def _photos_pick(n: int) -> dict:
    from . import mktbeauty
    with db.pool.connection() as conn:
        return {"ids": mktbeauty.pick(conn, n)}


@router.get("/mkt/threads/photos")
def photos_preview(n: int = 12, more: int = 0, p: dict = Depends(active)):
    """«Отбор фото» (HEAD 07.12): какие кадры арт-директор сейчас дал бы в Threads — посмотреть до сборки недели.
    Арт-директор смотрит до минуты — отбор идёт в фоне и сохраняется: ушёл и вернулся — результат на месте.
    more=1 («Другие кадры») — новый отбор; пока идёт, повтор не запускает второй."""
    if p["role_code"] != "head":
        raise HTTPException(403, "смотрит HEAD")
    from .marketing import _files
    j = bgjob.get("threads_photos")
    if more or not j or j.get("status") == "error" and not bgjob.running(j):
        j = bgjob.start("threads_photos", _photos_pick, max(1, min(n, 20)))
    if j.get("status") != "done":
        return {"status": j["status"], "error": j.get("error"), "items": []}
    with db.pool.connection() as conn:
        ids = j["result"]["ids"]
        tags = {r["id"]: r["ai_tags"] or {} for r in conn.execute("SELECT id, ai_tags FROM files WHERE id = ANY(%s)", (ids,))}
        return {"status": "done", "at": j.get("done_at"), "items": [
            {**f, "beauty": tags.get(f["id"], {}).get("beauty"), "why": tags.get(f["id"], {}).get("beauty_why")}
            for f in _files(conn, ids) if tags.get(f["id"], {}).get("beauty") != 0]}       # «Не то» — сразу пропадает


@router.post("/mkt/threads/photos/{fid}/bad")
def photo_bad(fid: int, p: dict = Depends(active)):
    """«Не то»: HEAD снимает кадр — больше в Threads не попадёт (beauty=0, оценку не пересчитываем)."""
    if p["role_code"] != "head":
        raise HTTPException(403, "снимает HEAD")
    with db.pool.connection() as conn:
        r = conn.execute("""UPDATE files SET ai_tags = coalesce(ai_tags, '{}'::jsonb) || '{"beauty": 0, "beauty_why": "HEAD: не то"}'::jsonb
                            WHERE id=%s RETURNING id""", (fid,)).fetchone()
        if not r:
            raise HTTPException(404, "нет файла")
        db.audit(conn, p["id"], "threads_photo_bad", data={"file_id": fid})
    return {"ok": True}


class ReplyIn(BaseModel):
    action: str                                      # send | skip
    text: str | None = Field(default=None, max_length=MAX)


@router.post("/mkt/threads/replies/{rid}")
def reply_set(rid: str, b: ReplyIn, p: dict = Depends(active)):
    _see(p)
    with db.pool.connection() as conn, conn.transaction():
        r = conn.execute("SELECT * FROM mkt_threads_replies WHERE id=%s FOR UPDATE", (rid,)).fetchone()
        if not r or r["by_id"]:
            raise HTTPException(409, "уже решено")
        if b.action == "skip":
            conn.execute("UPDATE mkt_threads_replies SET status='skip', by_id=%s WHERE id=%s", (p["id"], rid))
        else:
            t = (b.text or r["draft"] or "").strip()
            if not t:
                raise HTTPException(400, "пустой ответ")
            conn.execute("UPDATE mkt_threads_replies SET status='new', draft=%s, by_id=%s WHERE id=%s", (t, p["id"], rid))
        db.audit(conn, p["id"], "threads_reply", data={"id": rid, "action": b.action})
    return {"ok": True}


# ---------- вход кнопкой (HEAD 04.12) ----------
def _app() -> tuple[str, str]:
    """Ключи «Threads API» приложения ARTGAME App: HEAD вставляет их в «Площадках» (секрет назад не отдаём), иначе — из env."""
    with db.pool.connection() as conn:
        a = _get(conn, "threads_app", None) or {}
    return (a.get("id") or settings.threads_app_id, a.get("secret") or settings.threads_app_secret)


class KeysIn(BaseModel):
    app_id: str = Field(pattern=r"^\d{6,25}$")
    app_secret: str = Field(pattern=r"^[0-9a-fA-F]{16,64}$")


@router.post("/mkt/threads/keys")
def keys(b: KeysIn, p: dict = Depends(active)):
    if p["role_code"] != "head":
        raise HTTPException(403, "ключи вставляет HEAD")
    with db.pool.connection() as conn:
        _put(conn, "threads_app", {"id": b.app_id, "secret": b.app_secret})
        db.audit(conn, p["id"], "threads_keys", "mkt_settings", None, {"app_id": b.app_id})
    return {"ok": True}


def _redirect() -> str:
    return settings.public_origin.rstrip("/") + "/api/mkt/threads/callback"


@router.post("/mkt/threads/connect")
def connect(p: dict = Depends(active)):
    """HEAD: ссылка «Подключить Threads». Метка state разовая, живёт 15 минут."""
    if p["role_code"] != "head":
        raise HTTPException(403, "подключает HEAD")
    app_id, _ = _app()
    if not app_id:
        raise HTTPException(409, "сначала вставь ключи Threads API")
    st = secrets.token_urlsafe(24)
    with db.pool.connection() as conn:
        _put(conn, "threads_state", {"state": st, "until": time.time() + 900})
    return {"url": AUTH + "?" + urlencode({"client_id": app_id, "redirect_uri": _redirect(), "scope": SCOPES,
                                           "response_type": "code", "state": st})}


def _page(text: str) -> HTMLResponse:
    return HTMLResponse(f"<!doctype html><meta charset=utf-8><meta name=viewport content='width=device-width'>"
                        f"<body style='font:16px system-ui;background:#111;color:#eee;padding:24px'><h2>ARTGAME · Threads</h2><p>{text}</p>")


@router.get("/mkt/threads/callback", response_class=HTMLResponse)
def callback(code: str = "", state: str = "", error: str = ""):
    """Возврат со страницы Threads. Без Telegram: пускаем только по разовой метке state, которую выдал HEAD."""
    with db.pool.connection() as conn:
        s = _get(conn, "threads_state", None) or {}
        _put(conn, "threads_state", {})
    if error or not code:
        return _page("Threads не подключён: доступ не разрешили. Вернитесь в приложение и нажмите «Подключить Threads» ещё раз.")
    if not s.get("state") or not secrets.compare_digest(s["state"].encode(), state.encode()) or s.get("until", 0) < time.time():
        return _page("Ссылка устарела. Вернитесь в приложение и нажмите «Подключить Threads» ещё раз.")
    app_id, secret = _app()
    try:
        short = HTTP("POST", f"{GRAPH}/oauth/access_token", {"client_id": app_id, "client_secret": secret,
                                                             "grant_type": "authorization_code", "redirect_uri": _redirect(), "code": code.split("#")[0]})
        long = HTTP("GET", f"{GRAPH}/access_token", {"grant_type": "th_exchange_token", "client_secret": secret,
                                                     "access_token": short["access_token"]})
    except Exception as e:  # noqa: BLE001
        return _page(f"Threads не выдал доступ: {str(e)[:160]}. Нажмите «Подключить Threads» ещё раз.")
    now = time.time()
    a = {"token": long["access_token"], "until": now + int(long.get("expires_in") or 60 * 86400), "at": now, "user_id": short.get("user_id")}
    user = {}
    try:
        user = HTTP("GET", f"{API}/me", {"fields": "id,username", "access_token": a["token"]})
    except Exception:  # noqa: BLE001
        pass
    with db.pool.connection() as conn:
        _put(conn, "threads_auth", a)
        _put(conn, "threads_user", {"username": user.get("username")})
        db.audit(conn, None, "threads_connected", "mkt_settings", None, {"user": user.get("username")})
    return _page(f"Готово: Threads {('@' + user['username']) if user.get('username') else ''} подключён. Можно закрыть страницу.")


if __name__ == "__main__":
    db.open_pool()
    print(json.dumps(run(), ensure_ascii=False, default=str))
    sys.exit(0)
