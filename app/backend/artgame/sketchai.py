"""ИИ-черновики эскизов по брифу (HEAD 03.12.2026: «конструктор эскизов, чтобы по собранной информации делались вариации»).

Два шага. Claude («арт-директор», ai.model("sketch")) смотрит фото стены, бриф клиента, понравившиеся карточки колоды
и пишет 3 разные идеи: название и суть по-русски для дизайнера и задание модели картинок по-английски.
Модель картинок (OpenAI или Google, ключ ARTGAME_OPENAI_KEY / ARTGAME_GOOGLE_AI_KEY) рисует каждую идею поверх фото стены.
Нет ключа картинок — дизайнер получает только идеи словами.

Правила: черновик — подсказка дизайнеру, не эскиз клиенту (клиенту показывает только МОП, решение HEAD); букв и логотипов
модель не рисует; цен нет. Файлы — в папку сделки «ДИЗАЙН» (files.kind='ai'). Модели и лимит — в «Значениях»:
ai.model.sketch, ai.sketch.provider (openai|google), ai.image.model.openai / .google, ai.sketch.quality (черновик, low) / ai.sketch.quality_final (high), ai.sketch.month_usd (потолок $ в месяц).

Квота (HEAD 03.12 «чтобы ребята думали сами и не стоило огромных денег»): на задание ai.sketch.task_pics картинок (3) и
ai.sketch.task_finals чистовиков (1). Больше — дизайнер просит, разрешает только HEAD лично (HEAD 03.12; +more_pics / more_finals).
Обучение (HEAD 03.12 «учиться — основной плюс»): в «3 идеи по брифу» и «Ещё похожих» Claude видит эскизы наших прошлых
сделок той же отрасли, которые клиент утвердил, и идеи, которые дизайнеры отметили «Беру».

Пилот (python -m artgame.sketchai pilot): 10 прошлых сделок, одни и те же идеи рисуют обе модели, дизайнеры голосуют вслепую.
"""
import base64
import io
import json
import random
import threading
from pathlib import Path
from uuid import uuid4

import httpx
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from . import ai, constants, db, drive, files
from .config import settings
from .design import ALL, need
from .designtasks import ensure_object, mine
from .work import active

router = APIRouter(prefix="/api")

_HERE = Path(__file__).resolve()
REFS = json.loads(_HERE.with_name("brief_refs.json").read_text(encoding="utf-8"))
GPT = json.loads(_HERE.with_name("gpt_prompts.json").read_text(encoding="utf-8"))   # библиотека промптов для ChatGPT по стилям
# картинки колоды: на сервере — web/brief рядом с backend/, в репозитории — frontend/public/brief
IMG_DIRS = (_HERE.parents[2] / "web" / "brief", _HERE.parents[2] / "frontend" / "public" / "brief")
IMAGE_MODEL = {"openai": "gpt-image-2", "google": "gemini-3.1-flash-image"}
KEY = {"openai": "openai_key", "google": "google_ai_key"}
MAX_SIDE = 1536    # фото стены ужимаем перед отправкой: дешевле и быстрее
MAX_REFS = 3
LABELS = {"cat": "Отрасль", "sub": "Подкатегория", "place": "Помещение", "where": "Где стены", "surf": "Из чего стены",
          "obst": "Что есть на стенах", "who": "Для кого", "mood": "Настроение", "style": "Стиль", "colors": "Цвета",
          "likes": "Понравились примеры", "nos": "Не понравились примеры", "pal": "Палитра", "subj": "Сюжеты",
          "skip": "Чего НЕ надо", "same": "Несколько стен", "tlang": "Язык надписей", "size": "Размер",
          "idea": "Идея клиента", "must": "Обязательно", "avoid": "Избегать", "ttext": "Текст на стене", "when": "Срок"}

# В тестах подменяется на синхронный вызов
RUN = lambda fn, *a: threading.Thread(target=fn, args=a, daemon=True).start()  # noqa: E731


def _val(key: str, default):
    try:
        with db.pool.connection() as conn:
            v = constants.latest(conn).get(key)
    except Exception:  # noqa: BLE001 — нет базы/снимка: по умолчанию
        v = None
    return default if v in (None, "") else v


def _has(prov: str | None) -> bool:
    return bool(prov in KEY and getattr(settings, KEY[prov]))


def providers() -> list[str]:
    """Какими моделями рисуем черновики. «Значения» ai.sketch.provider: both (по умолчанию, HEAD 03.12 «и гпт и гугл») —
    каждая идея в двух исполнениях, у кого есть ключ; openai или google — одна модель (нет ключа — другая)."""
    want = str(_val("ai.sketch.provider", "both")).strip().lower()
    if want not in KEY:
        return [p for p in KEY if _has(p)]
    return [next(p for p in [want] + [x for x in KEY if x != want] if _has(p))] if any(_has(p) for p in KEY) else []


def provider() -> str | None:
    """Основная модель: правки, свой запрос."""
    return next(iter(providers()), None)


def final_provider() -> str | None:
    """«Чистовик» — хорошая модель в высоком качестве: OpenAI, если есть ключ (ai.sketch.provider_final)."""
    want = str(_val("ai.sketch.provider_final", "openai")).strip().lower()
    return want if _has(want) else provider()


def image_model(prov: str) -> str:
    return str(_val(f"ai.image.model.{prov}", IMAGE_MODEL[prov])).strip() or IMAGE_MODEL[prov]


# ---------- что знаем о задании ----------

def shrink(data: bytes) -> bytes:
    """Любое фото → JPEG не больше MAX_SIDE по длинной стороне."""
    from PIL import Image, ImageOps
    im = ImageOps.exif_transpose(Image.open(io.BytesIO(data))).convert("RGB")
    im.thumbnail((MAX_SIDE, MAX_SIDE))
    out = io.BytesIO()
    im.save(out, "JPEG", quality=85)
    return out.getvalue()


def _download(drive_id: str) -> bytes:
    return b"".join(drive.Drive().stream(drive_id))


def wall_photo(conn, deal_id: int) -> bytes | None:
    """Фото стены: отмеченное «Стена» (HEAD 04.12), потом от клиента из брифа, потом материалы МОП/дизайнера; для старых сделок —
    самое раннее фото объекта. Отмеченные «Логотип» и «Пример» стеной не бывают — они идут отдельно (brief_extras)."""
    f = conn.execute("""SELECT drive_id FROM files WHERE object_id=%s AND status='ready' AND drive_id IS NOT NULL
                          AND mime LIKE 'image/%%' AND kind IN ('brief','photo') AND coalesce(brief_role, 'wall') = 'wall'
                        ORDER BY (brief_role='wall') DESC NULLS LAST, (kind='brief') DESC, (note='от клиента') DESC,
                                 CASE WHEN kind='brief' THEN -extract(epoch FROM created_at) ELSE extract(epoch FROM created_at) END
                        LIMIT 1""", (deal_id,)).fetchone()
    if not f:
        return None
    try:
        return shrink(_download(f["drive_id"]))
    except Exception as ex:  # noqa: BLE001 — без фото стены идеи всё равно будут
        print("sketchai wall:", ex)
        return None


def ref_images(cb: dict) -> list[bytes]:
    out = []
    for name in (cb or {}).get("likes") or []:
        r = REFS["likes"].get(name)
        if not r:
            continue
        for d in IMG_DIRS:
            p = d / f"{r['img']}.jpg"
            if p.exists():
                out.append(p.read_bytes())
                break
        if len(out) >= MAX_REFS:
            break
    return out


def brief_text(t: dict, deal_title: str = "") -> str:
    lines = [f"Сделка: {deal_title or t.get('deal_title') or ''}".strip(), f"Город: {t.get('city') or ''}", f"Задание: {t.get('title') or ''}"]
    if t.get("note"):
        lines.append(f"ТЗ от менеджера: {t['note']}")
    for k, v in (t.get("brief") or {}).items():
        lines.append(f"ТЗ, {k}: {', '.join(v)}")
    cb = t.get("client_brief") or {}
    for k, v in cb.items():
        if k in ("lang", "name", "phone", "budget", "by"):
            continue
        if k == "walls":
            v = "; ".join(f"{w.get('zone') or 'стена'} {w.get('size') or ''}".strip() for w in v)
        elif k in ("likes", "nos"):
            v = "; ".join(f"{x} ({REFS['likes'][x]['d']})" if x in REFS["likes"] else x for x in v)
        elif k == "pal":
            v = ", ".join(f"{x} {' '.join(REFS['pals'].get(x, []))}".strip() for x in v)
        elif isinstance(v, list):
            v = ", ".join(v)
        lines.append(f"{LABELS.get(k, k)}: {v}")
    return "\n".join(x for x in lines if not x.endswith(": "))


MAX_EXTRAS = 3   # логотипов и примеров из материалов в один запрос


def brief_extras(conn, deal_id: int) -> list[tuple[str, bytes]]:
    """Материалы с меткой «Логотип» / «Пример» (HEAD 04.12): [(role, jpeg)], сначала логотипы."""
    out = []
    for f in conn.execute("""SELECT drive_id, brief_role FROM files WHERE object_id=%s AND status='ready' AND drive_id IS NOT NULL
                               AND mime LIKE 'image/%%' AND kind='brief' AND brief_role IN ('logo','ref')
                             ORDER BY (brief_role='logo') DESC, created_at DESC LIMIT %s""", (deal_id, MAX_EXTRAS)).fetchall():
        try:
            out.append((f["brief_role"], shrink(_download(f["drive_id"]))))
        except Exception as ex:  # noqa: BLE001
            print("sketchai extra:", ex)
    return out


# ---------- Claude: идеи ----------

SCHEMA = {
    "type": "object",
    "properties": {"concepts": {"type": "array", "items": {"type": "object", "properties": {
        "title": {"type": "string", "description": "название идеи по-русски, 2–5 слов"},
        "idea": {"type": "string", "description": "суть для дизайнера по-русски, 1–2 предложения: сюжет, композиция, цвета"},
        "prompt": {"type": "string", "description": "задание модели картинок по-английски"},
    }, "required": ["title", "idea", "prompt"], "additionalProperties": False}}},
    "required": ["concepts"],
    "additionalProperties": False,
}

SYSTEM = """Ты арт-директор студии ARTGAME (Казахстан): роспись стен вручную и печать на стенах настенным принтером.
По брифу клиента и фото стены придумай идеи настенного изображения. Дизайнер возьмёт лучшую и доведёт сам.

Правила:
- Идеи заметно разные: одна спокойная и надёжная, одна смелая, одна неожиданная — если не сказано иначе.
- Учитывай отрасль, для кого, настроение, палитру (цвета даны HEX), понравившиеся и не понравившиеся примеры, «чего НЕ надо».
- Реально исполнимо росписью или печатью на этой стене: двери, окна, розетки не закрашиваем поверх.
- Никаких букв, слов и цифр на картинке: их потом ставит дизайнер. Если клиенту нужен текст — оставь под него чистое место и скажи об этом в idea.
- Логотипы не выдумывай. Если дана картинка «Логотип клиента» — это не стена и не стиль: перенеси на стену именно этот логотип, точно, без искажений и новых букв, там и того размера, как просит бриф (если просит «крупно» — крупно). В prompt прямо скажи, какой по счёту картинкой идёт логотип и что его надо воспроизвести точно.
- Картинки «Пример от команды» — образец манеры или сюжета, не стена.
- Цены и сроки не упоминай.
- prompt пиши по-английски, подробно (60–120 слов): «Edit the first image (photo of the wall): paint a mural on the wall surface …», сохрани ракурс, перспективу, свет, мебель и всё вокруг стены, роспись только на стене, фотореалистичный вид готовой работы. Следующие картинки (если есть) — примеры стиля, который понравился клиенту: бери от них манеру, не копируй.
- Если фото стены нет — prompt описывает вид готовой стены в интерьере этой отрасли.
- Если даны эскизы и идеи студии из прошлых сделок — это опыт: что клиенты утверждают и дизайнеры берут. Держи этот уровень, но идеи придумывай новые под этот бриф."""


# Прайс поставщиков в $ (не константы ARTGAME — цены OpenAI/Google/Anthropic на 03.12.2026). Нужен только для счётчика
# расходов HEAD; поменять без программиста — ключи «Значений» ai.price.<provider>.<quality> ($ за картинку).
IMAGE_PRICE = {("openai", "low"): 0.006, ("openai", "medium"): 0.053, ("openai", "high"): 0.211, ("google", "low"): 0.067,
               ("google", "medium"): 0.067, ("google", "high"): 0.067}
CLAUDE_PRICE = {"claude-haiku": (0.10, 0.50), "claude-sonnet": (2.0, 10.0), "claude-opus": (4.0, 20.0)}   # $ за 1 млн токенов вход/выход
MONTH_USD = 40      # потолок в месяц на все картинки (ai.sketch.month_usd) — как лимит в кабинете OpenAI
TASK_PICS, TASK_FINALS = 3, 1   # квота на задание (ai.sketch.task_pics / ai.sketch.task_finals)
TASK_FIXES = 2                  # «Поправить словами» сверх квоты картинок (ai.sketch.task_fixes; HEAD 03.12 «да»)
MORE_PICS, MORE_FINALS = 3, 1   # «Разрешить ещё» HEAD (ai.sketch.more_pics / ai.sketch.more_finals)
LEARN_IMAGES, LEARN_IDEAS = 2, 5   # сколько утверждённых эскизов и идей «Беру» показывать Claude в пример


def image_cost(prov: str, quality: str) -> float:
    return float(_val(f"ai.price.{prov}.{quality}", IMAGE_PRICE.get((prov, quality), 0.07)))


def quality(final: bool = False) -> str:
    """Черновики — дёшево (low), «Чистовик» — high. Меняется в «Значениях»: ai.sketch.quality / ai.sketch.quality_final."""
    return str(_val("ai.sketch.quality_final" if final else "ai.sketch.quality", "high" if final else "low")).strip()


def concepts(ctx: str, wall: bytes | None, refs: list[bytes], n: int, base: dict | None = None, ask: str | None = None,
             own: str | None = None, learn: dict | None = None, extras: list | None = None) -> tuple[list[dict], float]:
    """Идеи от Claude и их стоимость в $. base+ask — правка; base — вариации; own — свой запрос дизайнера;
    learn — опыт студии (утверждённые клиентами эскизы прошлых сделок и идеи «Беру»)."""
    content: list = []
    if wall:
        content += [{"type": "text", "text": "Картинка дизайнера (основа):" if own else "Фото стены:"}, _img(wall)]
    # порядок картинок как у модели картинок: основа, потом логотипы/примеры команды, потом примеры клиента
    no = 1 if wall else 0
    for role, x in extras or []:
        no += 1
        content += [{"type": "text", "text": f"Картинка {no} — {'Логотип клиента' if role == 'logo' else 'Пример от команды'}:"}, _img(x)]
    if refs:
        content.append({"type": "text", "text": "Примеры, которые понравились клиенту:"})
        content += [_img(r) for r in refs]
    learn = learn or {}
    if learn.get("images"):
        content.append({"type": "text", "text": "Наши эскизы, которые клиенты утвердили в похожих сделках (уровень и манера студии, "
                                                "не копировать и не отправлять модели картинок):"})
        content += [_img(x) for x in learn["images"]]
    task = f"Бриф:\n{ctx}\n\n"
    if learn.get("ideas"):
        task += "Идеи, которые наши дизайнеры брали в работу в похожих сделках:\n" + "\n".join(f"- {x}" for x in learn["ideas"]) + "\n\n"
    if own:
        task += (f"Запрос дизайнера: {own}\nСделай ровно то, что просит дизайнер (бриф — только фон). "
                 f"{'Первая картинка — его основа: правь её. ' if wall else ''}Дай {n} идею.")
    elif base and ask:
        task += (f"Дизайнер просит поправить идею «{base['title']}» ({base['idea']}): {ask}\n"
                 f"Прежнее задание модели: {base['prompt']}\nПервая картинка — прежний черновик: правь его, остальное сохрани. "
                 f"Дай {n} исправленную идею.")
    elif base:
        task += f"Дизайнеру понравилась идея «{base['title']}» ({base['idea']}). Дай {n} новые вариации этой идеи — та же суть, другие композиция и детали."
    else:
        task += f"Дай {n} разные идеи."
    content.append({"type": "text", "text": task})
    model = ai.model("sketch")
    r = ai.client(timeout=120).messages.create(
        model=model, max_tokens=6000, system=SYSTEM,
        output_config={"effort": "medium", "format": {"type": "json_schema", "schema": SCHEMA}},
        messages=[{"role": "user", "content": content}])
    if r.stop_reason == "refusal":
        raise RuntimeError("ИИ отказался")
    pin, pout = next((v for k, v in CLAUDE_PRICE.items() if model.startswith(k)), (2.0, 10.0))
    u = getattr(r, "usage", None)
    cost = ((getattr(u, "input_tokens", 0) or 0) * pin + (getattr(u, "output_tokens", 0) or 0) * pout) / 1e6 if u else 0.0
    out = json.loads(next((b.text for b in r.content if b.type == "text"), "{}")).get("concepts") or []
    return [{k: str(c.get(k) or "").strip()[:2000] for k in ("title", "idea", "prompt")} for c in out if c.get("prompt")][:n], cost


def _img(data: bytes) -> dict:
    return {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": base64.b64encode(data).decode()}}


# ---------- модель картинок ----------

def render(prov: str, prompt: str, images: list[bytes], q: str = "low") -> bytes:
    """Картинка по заданию; images[0] — фото стены (или черновик для правки), дальше примеры стиля. Возвращает JPEG."""
    key, model = getattr(settings, KEY[prov]), image_model(prov)
    if prov == "openai":
        h = {"Authorization": f"Bearer {key}"}
        form = {"model": model, "prompt": prompt, "size": "1536x1024", "quality": q, "n": "1", "output_format": "jpeg"}
        if images:
            r = httpx.post("https://api.openai.com/v1/images/edits", headers=h, data=form, timeout=240,
                           files=[("image[]", (f"{i}.jpg", b, "image/jpeg")) for i, b in enumerate(images)])
        else:
            r = httpx.post("https://api.openai.com/v1/images/generations", headers=h, json=form, timeout=240)
        if r.status_code >= 400:
            raise RuntimeError(f"OpenAI {r.status_code}: {r.text[:300]}")
        return shrink(base64.b64decode(r.json()["data"][0]["b64_json"]))
    parts = [{"text": prompt}] + [{"inline_data": {"mime_type": "image/jpeg", "data": base64.b64encode(b).decode()}} for b in images]
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    body = {"contents": [{"parts": parts}], "generationConfig": {"responseModalities": ["IMAGE"], "imageConfig": {"aspectRatio": "3:2"}}}
    r = httpx.post(url, headers={"x-goog-api-key": key}, json=body, timeout=240)
    if r.status_code == 400:   # формат настройки размера у Google менялся — без неё тоже рисует
        body["generationConfig"] = {"responseModalities": ["TEXT", "IMAGE"]}
        r = httpx.post(url, headers={"x-goog-api-key": key}, json=body, timeout=240)
    if r.status_code >= 400:
        raise RuntimeError(f"Google {r.status_code}: {r.text[:300]}")
    for c in r.json().get("candidates") or []:
        for p in (c.get("content") or {}).get("parts") or []:
            d = p.get("inlineData") or p.get("inline_data")
            if d and d.get("data"):
                return shrink(base64.b64decode(d["data"]))
    raise RuntimeError("Google не вернул картинку")


def save(conn, row: dict, jpeg: bytes) -> int:
    """Черновик в папку сделки «ДИЗАЙН» и в files (kind='ai')."""
    ensure_object(conn, row["deal_id"])
    obj = conn.execute("SELECT * FROM objects WHERE id=%s", (row["deal_id"],)).fetchone()
    name = f"{row['deal_id']} ИИ-{'чистовик' if row.get('mode') == 'final' else 'черновик'} {row['id']}"
    drive_id = drive.save_photo(conn, obj, name, "data:image/jpeg;base64," + base64.b64encode(jpeg).decode(), kind="ai")
    return conn.execute("""INSERT INTO files (client_uid, object_id, kind, name, mime, size, drive_id, note, uploaded_by)
                           VALUES (%s,%s,'ai',%s,'image/jpeg',%s,%s,'ИИ-черновик',%s) RETURNING id""",
                        (uuid4(), row["deal_id"], name + ".jpg", len(jpeg), drive_id, row["created_by"])).fetchone()["id"]


def draw(row_id: int, prov: str, images: list[bytes]):
    with db.pool.connection() as conn:
        row = conn.execute("SELECT * FROM design_ai_drafts WHERE id=%s", (row_id,)).fetchone()
    q = row["quality"] or quality()
    try:
        jpeg = render(prov, row["prompt"], images, q)
        with db.pool.connection() as conn, conn.transaction():
            fid = save(conn, row, jpeg)
            conn.execute("""UPDATE design_ai_drafts SET status='done', file_id=%s, quality=%s, cost_usd=cost_usd+%s, updated_at=now()
                            WHERE id=%s""", (fid, q, image_cost(prov, q), row_id))
    except Exception as ex:  # noqa: BLE001 — одна картинка не вышла, остальные рисуем
        print("sketchai draw:", ex)
        with db.pool.connection() as conn:
            conn.execute("UPDATE design_ai_drafts SET status='error', error=%s, updated_at=now() WHERE id=%s",
                         ("Картинка не получилась — попробуйте ещё раз", row_id))


def _fail(ids: list[int], msg: str):
    with db.pool.connection() as conn:
        conn.execute("UPDATE design_ai_drafts SET status='error', error=%s, updated_at=now() WHERE id = ANY(%s)", (msg, ids))


def _cats(cb: dict) -> list[str]:
    v = (cb or {}).get("cat") or []
    return [v] if isinstance(v, str) else [str(x) for x in v]


def experience(conn, t: dict) -> dict:
    """Опыт студии для идей: эскизы прошлых сделок, утверждённые клиентом (сначала той же отрасли), и идеи «Беру»."""
    cats = _cats(t.get("client_brief") or {})
    same = """((jsonb_typeof(x.client_brief->'cat')='array' AND x.client_brief->'cat' ?| %(c)s::text[]) OR x.client_brief->>'cat' = ANY(%(c)s))"""
    a = {"c": cats, "deal": t["deal_id"], "tid": t["id"]}
    files_ = conn.execute(f"""SELECT f.drive_id FROM files f JOIN design_tasks x ON x.deal_id=f.object_id
                              WHERE f.kind='design' AND f.status='ready' AND f.approved_at IS NOT NULL AND f.drive_id IS NOT NULL
                                AND f.mime LIKE 'image/%%' AND f.object_id<>%(deal)s
                              GROUP BY f.id ORDER BY bool_or({same}) DESC, f.approved_at DESC LIMIT {int(float(_val('ai.sketch.learn_images', LEARN_IMAGES)))}""",
                           a).fetchall()
    ideas = conn.execute(f"""SELECT d.title, d.idea FROM design_ai_drafts d JOIN design_tasks x ON x.id=d.task_id
                             WHERE d.mark='pick' AND d.mode<>'final' AND d.task_id<>%(tid)s AND {same}
                             ORDER BY d.updated_at DESC LIMIT {LEARN_IDEAS}""", a).fetchall() if cats else []
    images = []
    for f in files_:
        try:
            images.append(shrink(_download(f["drive_id"])))
        except Exception as ex:  # noqa: BLE001 — без примера идеи всё равно будут
            print("sketchai learn:", ex)
    return {"images": images, "ideas": [f"{x['title']}: {x['idea']}" for x in ideas]}


FINAL_PROMPT = ("Re-render this exact image in high quality: keep the composition, the wall, the mural, colours and every detail "
                "the same; only make it sharper and cleaner, like a finished photo of the completed work. No text, no logos.")


def work(ids: list[int], own_img: bytes | None = None):
    """Пачка черновиков: идеи от Claude одним вызовом, потом картинки по одной. «Чистовик» — без Claude, перерисовка в high."""
    with db.pool.connection() as conn:
        rows = conn.execute("SELECT * FROM design_ai_drafts WHERE id = ANY(%s) ORDER BY id", (ids,)).fetchall()
        first = rows[0]
        t = conn.execute("SELECT * FROM design_tasks WHERE id=%s", (first["task_id"],)).fetchone()
        parent = conn.execute("SELECT * FROM design_ai_drafts WHERE id=%s", (first["parent_id"],)).fetchone() if first["parent_id"] else None
        pfile = conn.execute("SELECT drive_id FROM files WHERE id=%s", (parent["file_id"],)).fetchone() if parent and parent["file_id"] else None
        wall = wall_photo(conn, first["deal_id"])
        extras = brief_extras(conn, first["deal_id"])
        learn = experience(conn, t) if first["mode"] in ("brief", "more") else {}
    mode = first["mode"]
    prov = first["provider"] if _has(first["provider"]) else (final_provider() if mode == "final" else provider())
    pimg = None
    if mode in ("fix", "final") and pfile:
        try:
            pimg = shrink(_download(pfile["drive_id"]))
        except Exception as ex:  # noqa: BLE001
            print("sketchai parent:", ex)
    if mode == "final":
        if not (prov and pimg):
            return _fail(ids, "Нет картинки черновика — чистовик не из чего сделать")
        with db.pool.connection() as conn:
            conn.execute("""UPDATE design_ai_drafts SET title=%s, idea=%s, prompt=%s, status='drawing', provider=%s, model=%s, quality=%s
                            WHERE id=%s""", (parent["title"], parent["idea"], FINAL_PROMPT, prov, image_model(prov), quality(True), first["id"]))
        return draw(first["id"], prov, [pimg])
    refs = [] if mode == "own" else ref_images(t.get("client_brief") or {})
    base_img = own_img if mode == "own" else pimg if mode == "fix" else None
    # обе модели: строки идут «идея 1 — openai, идея 1 — google, идея 2 — …»; одна идея от Claude на k строк
    k = max(1, len({r["provider"] for r in rows if r["provider"]}))
    try:
        ideas, cost = concepts(brief_text(t), base_img or (None if own_img or mode == "fix" else wall), refs, len(rows) // k,
                               base=parent, ask=first["ask"] if mode == "fix" else None, own=first["ask"] if mode == "own" else None,
                               learn=learn, extras=extras)
    except Exception as ex:  # noqa: BLE001
        print("sketchai concepts:", ex)
        return _fail(ids, "ИИ не ответил — попробуйте ещё раз")
    done = rows[:len(ideas) * k]
    with db.pool.connection() as conn:
        for i, row in enumerate(done):
            c = ideas[i // k]
            rp = row["provider"] if _has(row["provider"]) else prov
            conn.execute("""UPDATE design_ai_drafts SET title=%s, idea=%s, prompt=%s, status=%s, provider=%s, model=%s, quality=%s,
                                   cost_usd=%s, learned=%s, updated_at=now() WHERE id=%s""",
                         (c["title"], c["idea"], c["prompt"], "drawing" if rp else "idea", rp, image_model(rp) if rp else None,
                          quality() if rp else None, round(cost / max(1, len(done)), 4),
                          len(learn.get("images") or []) + len(learn.get("ideas") or []), row["id"]))
    if len(done) < len(rows):
        _fail([r["id"] for r in rows[len(done):]], "ИИ дал меньше идей")
    if not prov:
        return
    # правка — поверх прежнего черновика; свой запрос — поверх картинки дизайнера (если приложил) или стены; иначе — фото стены
    images = [x for x in [base_img or (wall if mode != "own" or not own_img else None)] if x] + [x for _, x in extras] + refs
    for row in done:
        draw(row["id"], row["provider"] if _has(row["provider"]) else prov, images)


# ---------- API: задание дизайнера ----------

def _can(conn, p: dict, tid: int) -> dict:
    need(p)
    t = conn.execute("SELECT * FROM design_tasks WHERE id=%s AND status='active'", (tid,)).fetchone()
    if not t:
        raise HTTPException(404, "Нет такой задачи")
    if p["role_code"] not in ALL and not mine(conn, t, p["id"]):
        raise HTTPException(403, "Это задача другого дизайнера")
    return t


def _out(r: dict, f: dict | None, head: bool) -> dict:
    out = {k: r[k] for k in ("id", "parent_id", "ask", "mode", "quality", "title", "idea", "status", "mark", "error", "learned", "prompt")}
    out["batch"] = str(r["batch"])
    out["at"] = r["created_at"].isoformat()
    if f:
        lk = files.links(f)
        out["url"], out["thumb"] = lk.get("url"), lk.get("thumb")
    if head:   # кто рисовал и сколько стоило — только HEAD (пилот вслепую)
        out["provider"] = r["provider"]
        out["cost"] = float(r["cost_usd"] or 0)
    return out


def _list(conn, where: str, arg, head: bool) -> list[dict]:
    rows = conn.execute(f"""SELECT d.*, f.id AS f_id FROM design_ai_drafts d LEFT JOIN files f ON f.id=d.file_id
                            WHERE {where} ORDER BY d.id""", (arg,)).fetchall()
    fs = {f["id"]: f for f in conn.execute("SELECT * FROM files WHERE id = ANY(%s)", ([r["f_id"] for r in rows if r["f_id"]],)).fetchall()}
    return [_out(r, fs.get(r["f_id"]), head) for r in rows]


def month_spent(conn) -> float:
    return float(conn.execute("""SELECT coalesce(sum(cost_usd),0) AS s FROM design_ai_drafts
                                 WHERE created_at >= date_trunc('month', now() AT TIME ZONE 'Asia/Almaty') AT TIME ZONE 'Asia/Almaty'""").fetchone()["s"])


def month_cap() -> float:
    return float(_val("ai.sketch.month_usd", MONTH_USD))


def _int(key: str, default: int) -> int:
    try:
        return max(0, int(float(_val(key, default))))
    except (TypeError, ValueError):
        return default


def quota(conn, t: dict) -> dict:
    """Квота задания: сколько картинок и чистовиков нарисовано (ошибки и идеи словами не считаются) и сколько можно."""
    r = conn.execute("""SELECT count(*) FILTER (WHERE mode NOT IN ('final','fix','gpt')) AS pics, count(*) FILTER (WHERE mode='final') AS finals,
                               count(*) FILTER (WHERE mode='fix') AS fixes
                        FROM design_ai_drafts WHERE task_id=%s AND status IN ('queued','drawing','done')""", (t["id"],)).fetchone()
    k = max(1, len(providers()))   # обе модели: каждая идея — две картинки, квота в идеях × число моделей
    fx = _int("ai.sketch.task_fixes", TASK_FIXES)   # правки сначала из своих 2, дальше — из квоты картинок
    return {"pics": r["pics"] + max(0, r["fixes"] - fx), "fixes": min(r["fixes"], fx), "fixes_max": fx, "pics_max": (_int("ai.sketch.task_pics", TASK_PICS) + (t.get("ai_extra_pics") or 0)) * k,
            "finals": r["finals"], "finals_max": _int("ai.sketch.task_finals", TASK_FINALS) + (t.get("ai_extra_finals") or 0),
            "asked": t["ai_ask_at"].isoformat() if t.get("ai_ask_at") else None, "ask_note": t.get("ai_ask_note") or ""}


@router.get("/design/tasks/{tid}/ai-sketches")
def task_list(tid: int, p: dict = Depends(active)):
    with db.pool.connection() as conn:
        t = _can(conn, p, tid)
        items = _list(conn, "d.task_id=%s", tid, p["role_code"] == "head")
        gpt = [x for x in items if x["mode"] == "gpt"]
        items = [x for x in items if x["mode"] != "gpt"]
        has_wall = conn.execute("""SELECT 1 FROM files WHERE object_id=%s AND status='ready' AND kind IN ('brief','photo')
                                     AND mime LIKE 'image/%%' LIMIT 1""", (t["deal_id"],)).fetchone() is not None
        spent = month_spent(conn)
        q = quota(conn, t)
    cap = month_cap()
    return {"on": bool(settings.anthropic_key), "images": provider() is not None, "wall": has_wall,
            "brief": bool(t["client_brief"] or t["note"] or t["brief"]), "full": spent >= cap, "items": items, "quota": q,
            "gpt": ({"prompt": gpt[-1]["prompt"], "title": gpt[-1]["title"], "at": gpt[-1]["at"]} if gpt else None),
            "fit": fit_styles(t.get("client_brief") or {}),
            "grant": p["role_code"] == "head",
            **({"spent": round(spent, 2), "cap": cap} if p["role_code"] == "head" else {})}


class GenIn(BaseModel):
    from_id: int | None = None
    ask: str | None = Field(default=None, max_length=1000)
    mode: str | None = None                                   # own — свой запрос; final — чистовик черновика
    image: str | None = Field(default=None, max_length=8_000_000)   # своя картинка-основа (data URL), только для own


@router.post("/design/tasks/{tid}/ai-sketches")
def task_generate(tid: int, b: GenIn, p: dict = Depends(active)):
    """«3 идеи по брифу» / «Ещё 3 похожих» (from_id) / «Поправить словами» (from_id + ask) / «Свой запрос» (mode=own, ask, image?)
    / «Чистовик» (mode=final, from_id). Потолок расходов в месяц — ai.sketch.month_usd."""
    if not settings.anthropic_key:
        raise HTTPException(503, "ИИ-черновики включатся, когда на сервере будет ключ Claude")
    ask = (b.ask or "").strip() or None
    mode = b.mode if b.mode in ("own", "final") else "fix" if ask and b.from_id else "more" if b.from_id else "brief"
    if mode == "brief" and ask:
        raise HTTPException(400, "Правка — к конкретному черновику")
    if mode == "own" and (not ask or len(ask) < 3):
        raise HTTPException(400, "Напишите, что нарисовать")
    if mode in ("final",) and not b.from_id:
        raise HTTPException(400, "Чистовик — из конкретного черновика")
    if mode in ("final", "fix", "own") and not provider():
        raise HTTPException(503, "Картинки включатся, когда на сервере будет ключ модели картинок")
    own_img = None
    if mode == "own" and b.image:
        if not b.image.startswith(("data:image/jpeg;base64,", "data:image/png;base64,")):
            raise HTTPException(400, "Картинка — JPEG или PNG")
        try:
            own_img = shrink(drive.decode_data_url(b.image)[0])
        except Exception:  # noqa: BLE001
            raise HTTPException(400, "Не получилось открыть картинку")
    provs = providers()
    k = max(1, len(provs)) if mode in ("brief", "more") else 1
    n = 3 if mode in ("brief", "more") else 1
    with db.pool.connection() as conn, conn.transaction():
        t = _can(conn, p, tid)
        conn.execute("SELECT id FROM design_tasks WHERE id=%s FOR UPDATE", (tid,))
        if conn.execute("SELECT 1 FROM design_ai_drafts WHERE task_id=%s AND status IN ('queued','drawing')", (tid,)).fetchone():
            raise HTTPException(409, "ИИ ещё рисует прошлое — подождите минуту")
        if provider() and month_spent(conn) >= month_cap():
            raise HTTPException(400, "Лимит ИИ-картинок на этот месяц исчерпан — скажите HEAD")
        q = quota(conn, t)
        if provider() and mode == "final" and q["finals"] >= q["finals_max"]:
            raise HTTPException(400, f"Чистовиков на это задание {q['finals']} из {q['finals_max']} — попросите ещё у HEAD")
        if provider() and mode == "fix" and q["fixes"] < q["fixes_max"]:
            pass   # правка из своих
        elif provider() and mode != "final":
            n = min(n, (q["pics_max"] - q["pics"]) // k)
            if n <= 0:
                raise HTTPException(400, f"Картинок на это задание {q['pics']} из {q['pics_max']} — попросите ещё у HEAD")
        if b.from_id and not conn.execute("SELECT 1 FROM design_ai_drafts WHERE id=%s AND task_id=%s AND status='done'" if mode in ("final", "fix")
                                          else "SELECT 1 FROM design_ai_drafts WHERE id=%s AND task_id=%s", (b.from_id, tid)).fetchone():
            raise HTTPException(404, "Нет такого черновика")
        batch = uuid4()
        if mode in ("brief", "more"):
            plan = [pr for _ in range(n) for pr in (provs or [None])]
        elif mode == "fix":   # правка — той же моделью, что рисовала черновик
            pp = conn.execute("SELECT provider FROM design_ai_drafts WHERE id=%s", (b.from_id,)).fetchone()["provider"]
            plan = [pp if _has(pp) else provider()]
        else:
            plan = [final_provider() if mode == "final" else provider()]
        ids = [conn.execute("""INSERT INTO design_ai_drafts (task_id, deal_id, batch, parent_id, ask, mode, provider, created_by)
                               VALUES (%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id""",
                            (tid, t["deal_id"], batch, b.from_id, ask, mode, pr, p["id"])).fetchone()["id"] for pr in plan]
        db.audit(conn, p["id"], "design_ai_sketch", "design_tasks", tid, {"deal": t["deal_id"], "n": len(ids), "mode": mode, "from": b.from_id})
    RUN(work, ids, own_img)
    return task_list(tid, p)


class MoreIn(BaseModel):
    note: str | None = Field(default=None, max_length=500)
    grant: bool | None = None          # HEAD: True — разрешить ещё, False — отказать


@router.post("/design/tasks/{tid}/ai-more")
def ask_more(tid: int, b: MoreIn, p: dict = Depends(active)):
    """Дизайнер: «Попросить ещё» (квота кончилась). HEAD лично (03.12 «не главный дизайнер, а лично я»): «Разрешить ещё» / «Не сейчас»."""
    with db.pool.connection() as conn, conn.transaction():
        t = _can(conn, p, tid)
        if b.grant is None:
            conn.execute("UPDATE design_tasks SET ai_ask_at=now(), ai_ask_by=%s, ai_ask_note=%s WHERE id=%s",
                         (p["id"], (b.note or "").strip() or None, tid))
        else:
            if p["role_code"] != "head":
                raise HTTPException(403, "Разрешает только HEAD")
            if b.grant:
                conn.execute("""UPDATE design_tasks SET ai_extra_pics=ai_extra_pics+%s, ai_extra_finals=ai_extra_finals+%s,
                                       ai_ask_at=NULL, ai_ask_by=NULL, ai_ask_note=NULL WHERE id=%s""",
                             (_int("ai.sketch.more_pics", MORE_PICS), _int("ai.sketch.more_finals", MORE_FINALS), tid))
            else:
                conn.execute("UPDATE design_tasks SET ai_ask_at=NULL, ai_ask_by=NULL, ai_ask_note=NULL WHERE id=%s", (tid,))
        db.audit(conn, p["id"], "design_ai_more", "design_tasks", tid, {"grant": b.grant, "deal": t["deal_id"]})
    return task_list(tid, p)


@router.get("/design/ai-asks")
def asks(p: dict = Depends(active)):
    """HEAD на доске: кто просит ещё ИИ-картинок."""
    if p["role_code"] != "head":
        raise HTTPException(403, "Только для HEAD")
    with db.pool.connection() as conn:
        rows = conn.execute("""SELECT t.*, pe.full_name AS who FROM design_tasks t LEFT JOIN people pe ON pe.id=t.ai_ask_by
                                WHERE t.ai_ask_at IS NOT NULL AND t.status='active' ORDER BY t.ai_ask_at""").fetchall()
        return {"items": [{"task_id": t["id"], "deal_id": t["deal_id"], "title": t["title"], "who": t["who"] or "",
                           "note": t["ai_ask_note"] or "", **{k: v for k, v in quota(conn, t).items() if k != "ask_note"}} for t in rows]}


NO_CAT = "Без отрасли"
CAT_SQL = """CASE jsonb_typeof(x.client_brief->'cat') WHEN 'array' THEN x.client_brief->'cat'->>0 WHEN 'string' THEN x.client_brief->>'cat' END"""


@router.get("/design/ai-library")
def library(cat: str | None = None, p: dict = Depends(active)):
    """Библиотека по отраслям (HEAD 03.12 «вариации хранятся в базе, используем ещё и ещё, по категориям»):
    эскизы, которые утвердил клиент, и ИИ-вариации прошлых заданий. Смотреть и брать снова — бесплатно, без нового рисования."""
    need(p)
    with db.pool.connection() as conn:
        rows = conn.execute(f"""
            SELECT * FROM (
              SELECT DISTINCT ON (f.id) 'approved' AS src, f.id AS file_id, f.object_id AS deal_id, coalesce(x.title, o.title, '') AS title,
                     '' AS idea, NULL::text AS mark, f.approved_at AS at, coalesce({CAT_SQL}, %(no)s) AS cat
              FROM files f LEFT JOIN design_tasks x ON x.deal_id=f.object_id LEFT JOIN objects o ON o.id=f.object_id
              WHERE f.kind='design' AND f.status='ready' AND f.approved_at IS NOT NULL AND f.mime LIKE 'image/%%'
              ORDER BY f.id, (x.client_brief IS NOT NULL) DESC
            ) a
            UNION ALL
            SELECT 'ai', d.file_id, d.deal_id, d.title, d.idea, d.mark, d.created_at, coalesce({CAT_SQL}, %(no)s)
            FROM design_ai_drafts d LEFT JOIN design_tasks x ON x.id=d.task_id
            WHERE d.status='done' AND d.file_id IS NOT NULL AND coalesce(d.mark,'')<>'no'""", {"no": NO_CAT}).fetchall()
        cats: dict = {}
        for r in rows:
            c = cats.setdefault(r["cat"], {"cat": r["cat"], "approved": 0, "ai": 0})
            c[r["src"]] += 1
        pick = [r for r in rows if r["cat"] == cat] if cat else []
        fs = {f["id"]: f for f in conn.execute("SELECT * FROM files WHERE id = ANY(%s)", ([r["file_id"] for r in pick],)).fetchall()}
    order = {"approved": 0, "ai": 1}
    pick.sort(key=lambda r: (order[r["src"]], r["mark"] != "pick", -r["at"].timestamp()))
    items = []
    for r in pick[:120]:
        lk = files.links(fs[r["file_id"]]) if r["file_id"] in fs else {}
        items.append({"src": r["src"], "deal_id": r["deal_id"], "title": r["title"], "idea": r["idea"], "mark": r["mark"],
                      "id": r["file_id"], "url": lk.get("url"), "thumb": lk.get("thumb"), "at": r["at"].isoformat()})
    return {"cats": sorted(cats.values(), key=lambda c: (c["cat"] == NO_CAT, -(c["approved"] + c["ai"]))), "items": items}


# ---------- промпты для ChatGPT (HEAD 03.12) ----------

def fit_styles(cb: dict) -> list[str]:
    """Стили библиотеки по лайкам клиента в брифе: чем больше лайков в семействе, тем выше; без брифа — пусто."""
    likes, nos = set(cb.get("likes") or []), set(cb.get("nos") or [])
    score = {s["id"]: len(likes & set(s["cards"])) - len(nos & set(s["cards"])) for s in GPT["styles"]}
    return [k for k, v in sorted(score.items(), key=lambda kv: -kv[1]) if v > 0]


GPT_SCHEMA = {"type": "object", "properties": {
    "title": {"type": "string", "description": "о чём промпт, 2–6 слов по-русски"},
    "prompt": {"type": "string", "description": "готовый промпт для ChatGPT по-русски"}},
    "required": ["title", "prompt"], "additionalProperties": False}

GPT_SYSTEM = """Ты арт-директор студии ARTGAME (Казахстан, роспись и печать на стенах). Дизайнер работает в ChatGPT (подписка Plus,
рисует картинки). Напиши ему ОДИН готовый промпт для ChatGPT по-русски, который он скопирует целиком и приложит фото стены.

Правила:
- Начни с базовой части (дана ниже) — про фото стены, ракурс и «без букв».
- Возьми заготовку стиля и задачи и ЗАПОЛНИ все [скобки] по брифу клиента: отрасль, для кого, сюжеты, палитра (дай HEX), чего не надо, размеры стен. Если в брифе чего-то нет — выбери разумно сам; в ответе не должно остаться ни одной [скобки].
- Конкретно и зримо: что в центре, что по краям, масштаб, сколько свободного фона. 80–180 слов.
- Учитывай фото стены (если есть): двери, окна, мебель — роспись их не перекрывает.
- Цены и сроки не упоминай. Текст на стене — только если клиент просил, и точной фразой."""


def gpt_prompt(ctx: str, wall: bytes | None, style: dict | None, task: dict, ask: str | None) -> tuple[dict, float]:
    content: list = []
    if wall:
        content += [{"type": "text", "text": "Фото стены:"}, _img(wall)]
    txt = f"Бриф:\n{ctx}\n\nБазовая часть:\n{GPT['base']}\n\nЗадача «{task['name']}»:\n{task['prompt']}\n"
    if style:
        txt += f"\nСтиль «{style['name']}» — {style['look']} Палитра стиля: {style['pal']}.\nЗаготовка стиля:\n{style['prompt']}\n"
    else:
        txt += "\nСтиль выбери сам по брифу (из понравившихся клиенту примеров).\n"
    if ask:
        txt += f"\nДизайнер добавляет: {ask}\n"
    content.append({"type": "text", "text": txt})
    model = ai.model("sketch")
    r = ai.client(timeout=90).messages.create(model=model, max_tokens=2000, system=GPT_SYSTEM,
                                              output_config={"effort": "low", "format": {"type": "json_schema", "schema": GPT_SCHEMA}},
                                              messages=[{"role": "user", "content": content}])
    if r.stop_reason == "refusal":
        raise RuntimeError("ИИ отказался")
    pin, pout = next((v for k, v in CLAUDE_PRICE.items() if model.startswith(k)), (2.0, 10.0))
    u = getattr(r, "usage", None)
    cost = ((getattr(u, "input_tokens", 0) or 0) * pin + (getattr(u, "output_tokens", 0) or 0) * pout) / 1e6 if u else 0.0
    out = json.loads(next((b.text for b in r.content if b.type == "text"), "{}"))
    return {"title": str(out.get("title") or "").strip()[:200], "prompt": str(out.get("prompt") or "").strip()[:4000]}, cost


@router.get("/design/gpt-prompts")
def gpt_library(p: dict = Depends(active)):
    """Библиотека промптов для ChatGPT: стили (реально разные семейства), заготовки задач, советы."""
    need(p)
    return GPT


class GptIn(BaseModel):
    style: str | None = None
    task: str | None = None
    ask: str | None = Field(default=None, max_length=1000)


@router.post("/design/tasks/{tid}/gpt-prompt")
def task_gpt(tid: int, b: GptIn, p: dict = Depends(active)):
    """«📋 Промпт для ChatGPT»: Claude собирает промпт по брифу, стилю и задаче. Квоту картинок не тратит (≈$0,01)."""
    if not settings.anthropic_key:
        raise HTTPException(503, "Промпты включатся, когда на сервере будет ключ Claude")
    style = next((s for s in GPT["styles"] if s["id"] == b.style), None) if b.style else None
    task = next((x for x in GPT["tasks"] if x["id"] == (b.task or "wall")), None)
    if (b.style and not style) or not task:
        raise HTTPException(400, "Нет такого стиля или задачи")
    with db.pool.connection() as conn:
        t = _can(conn, p, tid)
        if month_spent(conn) >= month_cap():
            raise HTTPException(400, "Лимит ИИ на этот месяц исчерпан — скажите HEAD")
        wall = wall_photo(conn, t["deal_id"])
    try:
        out, cost = gpt_prompt(brief_text(t), wall, style, task, (b.ask or "").strip() or None)
    except Exception as ex:  # noqa: BLE001
        print("sketchai gpt:", ex)
        raise HTTPException(502, "ИИ не ответил — попробуйте ещё раз")
    if not out["prompt"]:
        raise HTTPException(502, "ИИ не ответил — попробуйте ещё раз")
    with db.pool.connection() as conn, conn.transaction():
        conn.execute("""INSERT INTO design_ai_drafts (task_id, deal_id, batch, ask, mode, title, idea, prompt, status, cost_usd, created_by)
                        VALUES (%s,%s,%s,%s,'gpt',%s,%s,%s,'idea',%s,%s)""",
                     (tid, t["deal_id"], uuid4(), (b.ask or "").strip() or None, out["title"], f"{(style or {}).get('name', 'стиль по брифу')} · {task['name']}",
                      out["prompt"], round(cost, 4), p["id"]))
        db.audit(conn, p["id"], "design_gpt_prompt", "design_tasks", tid, {"style": b.style, "task": task["id"]})
    return task_list(tid, p)


@router.get("/design/ai-usage")
def usage(p: dict = Depends(active)):
    """Счётчик для HEAD (03.12 «точно ли хватит лимита?»): кто сколько картинок сделал и на сколько $ — этот и прошлый месяц."""
    if p["role_code"] not in ("head", "lead_designer"):
        raise HTTPException(403, "Счётчик ИИ — для HEAD и Главного дизайнера")
    with db.pool.connection() as conn:
        rows = conn.execute("""
            SELECT to_char(d.created_at AT TIME ZONE 'Asia/Almaty', 'YYYY-MM') AS ym, pe.full_name AS who,
                   count(*) FILTER (WHERE d.file_id IS NOT NULL) AS pics, count(*) FILTER (WHERE d.mode='final' AND d.file_id IS NOT NULL) AS finals,
                   count(*) FILTER (WHERE d.mark='pick') AS picked, count(DISTINCT d.task_id) AS tasks, round(sum(d.cost_usd), 2) AS usd
            FROM design_ai_drafts d JOIN people pe ON pe.id=d.created_by
            WHERE d.created_at >= date_trunc('month', now()) - interval '1 month'
            GROUP BY 1, 2 ORDER BY 1 DESC, usd DESC""").fetchall()
        models = conn.execute("""
            SELECT d.provider, count(*) FILTER (WHERE d.file_id IS NOT NULL AND d.mode<>'final') AS pics,
                   count(*) FILTER (WHERE d.mark='pick') AS picked, count(*) FILTER (WHERE d.mark='no') AS rejected,
                   round(sum(d.cost_usd), 2) AS usd
            FROM design_ai_drafts d
            WHERE d.provider IS NOT NULL AND d.pilot IS NULL AND d.created_at >= date_trunc('month', now()) - interval '1 month'
            GROUP BY 1 ORDER BY 1""").fetchall()
        spent = month_spent(conn)
    out = {"spent": round(spent, 2), "cap": month_cap(), "rows": [{**r, "usd": float(r["usd"] or 0)} for r in rows]}
    if p["role_code"] == "head":   # какая модель чаще идёт в работу — только HEAD (дизайнеры выбирают вслепую)
        out["models"] = [{**m, "usd": float(m["usd"] or 0)} for m in models]
    return out


class MarkIn(BaseModel):
    mark: str | None = None


@router.post("/design/ai-sketches/{did}/mark")
def mark(did: int, b: MarkIn, p: dict = Depends(active)):
    """«Беру в работу» / «Не подходит» — дизайнеру для себя, HEAD видит, что из ИИ реально пригодилось."""
    if b.mark not in ("pick", "no", None):
        raise HTTPException(400, "pick или no")
    with db.pool.connection() as conn, conn.transaction():
        r = conn.execute("SELECT * FROM design_ai_drafts WHERE id=%s AND task_id IS NOT NULL", (did,)).fetchone()
        if not r:
            raise HTTPException(404, "Нет такого черновика")
        _can(conn, p, r["task_id"])
        conn.execute("UPDATE design_ai_drafts SET mark=%s, updated_at=now() WHERE id=%s", (b.mark, did))
        db.audit(conn, p["id"], "design_ai_mark", "design_ai_drafts", did, {"mark": b.mark})
    return task_list(r["task_id"], p)


# ---------- пилот: две модели вслепую ----------

@router.get("/design/ai-pilot")
def pilot_list(p: dict = Depends(active)):
    """Пилот: по сделке — утверждённый эскиз (если есть) и черновики обеих моделей вперемешку; голос дизайнера — 👍/👎."""
    need(p)
    head = p["role_code"] == "head"
    with db.pool.connection() as conn:
        tag = conn.execute("SELECT pilot FROM design_ai_drafts WHERE pilot IS NOT NULL ORDER BY id DESC LIMIT 1").fetchone()
        if not tag:
            return {"pilot": None, "deals": []}
        tag = tag["pilot"]
        items = _list(conn, "d.pilot=%s AND d.status='done'", tag, head)
        raw = {r["id"]: r for r in conn.execute("SELECT id, deal_id, provider FROM design_ai_drafts WHERE pilot=%s", (tag,)).fetchall()}
        mine_v = {r["draft_id"]: r["vote"] for r in conn.execute(
            "SELECT draft_id, vote FROM design_ai_votes v JOIN design_ai_drafts d ON d.id=v.draft_id WHERE d.pilot=%s AND v.person_id=%s", (tag, p["id"])).fetchall()}
        votes = conn.execute("""SELECT d.provider, sum((v.vote=1)::int) AS up, sum((v.vote=-1)::int) AS down, count(DISTINCT v.person_id) AS people
                                FROM design_ai_votes v JOIN design_ai_drafts d ON d.id=v.draft_id WHERE d.pilot=%s GROUP BY d.provider""", (tag,)).fetchall()
        finals = {r["object_id"]: files.links(r) for r in conn.execute(
            """SELECT DISTINCT ON (object_id) * FROM files WHERE kind='design' AND status='ready' AND mime LIKE 'image/%%'
               AND object_id = ANY(%s) ORDER BY object_id, created_at DESC""", (list({r["deal_id"] for r in raw.values()}),)).fetchall()}
        titles = {r["id"]: r["name"] for r in conn.execute("SELECT id, title AS name FROM objects WHERE id = ANY(%s)", (list({r["deal_id"] for r in raw.values()}),)).fetchall()}
    deals: dict = {}
    for x in items:
        x["vote"] = mine_v.get(x["id"], 0)
        deals.setdefault(raw[x["id"]]["deal_id"], []).append(x)
    out = []
    for did, xs in sorted(deals.items()):
        random.Random(did * 7919).shuffle(xs)   # порядок постоянный, но модели вперемешку
        out.append({"deal_id": did, "title": titles.get(did) or "", "final": (finals.get(did) or {}).get("thumb"), "items": xs})
    res = {"pilot": tag, "deals": out}
    if head:
        res["score"] = [dict(v) for v in votes]
    return res


class VoteIn(BaseModel):
    vote: int


@router.post("/design/ai-pilot/{did}/vote")
def pilot_vote(did: int, b: VoteIn, p: dict = Depends(active)):
    need(p)
    if b.vote not in (-1, 0, 1):
        raise HTTPException(400, "-1, 0 или 1")
    with db.pool.connection() as conn, conn.transaction():
        if not conn.execute("SELECT 1 FROM design_ai_drafts WHERE id=%s AND pilot IS NOT NULL", (did,)).fetchone():
            raise HTTPException(404, "Нет такого черновика")
        if b.vote:
            conn.execute("""INSERT INTO design_ai_votes (draft_id, person_id, vote) VALUES (%s,%s,%s)
                            ON CONFLICT (draft_id, person_id) DO UPDATE SET vote=excluded.vote, at=now()""", (did, p["id"], b.vote))
        else:
            conn.execute("DELETE FROM design_ai_votes WHERE draft_id=%s AND person_id=%s", (did, p["id"]))
    return {"ok": True}


def pick_deals(conn, n: int) -> list[int]:
    """Прошлые сделки, где есть и фото объекта/стены, и картинка эскиза — самые свежие."""
    return [r["id"] for r in conn.execute("""
        SELECT o.id FROM objects o
        WHERE o.id > 0
          AND EXISTS (SELECT 1 FROM files f WHERE f.object_id=o.id AND f.kind IN ('brief','photo') AND f.status='ready' AND f.mime LIKE 'image/%%')
          AND EXISTS (SELECT 1 FROM files f WHERE f.object_id=o.id AND f.kind='design' AND f.status='ready' AND f.mime LIKE 'image/%%')
          AND NOT EXISTS (SELECT 1 FROM design_ai_drafts d WHERE d.deal_id=o.id AND d.pilot IS NOT NULL)
        ORDER BY o.id DESC LIMIT %s""", (n,)).fetchall()]


def pilot(deal_ids: list[int], tag: str = "p1", per: int = 3) -> dict:
    """Одни и те же идеи Claude рисуют обе модели. Нужны оба ключа картинок. Возвращает счётчики."""
    provs = [x for x in KEY if getattr(settings, KEY[x])]
    if not settings.anthropic_key or not provs:
        raise SystemExit("нужен ключ Claude и хотя бы один ключ картинок")
    with db.pool.connection() as conn:
        head = conn.execute("SELECT id FROM people WHERE role_code='head' ORDER BY id LIMIT 1").fetchone()["id"]
    done = 0
    for did in deal_ids:
        with db.pool.connection() as conn:
            t = conn.execute("SELECT * FROM design_tasks WHERE deal_id=%s ORDER BY (client_brief IS NOT NULL) DESC, id DESC LIMIT 1", (did,)).fetchone()
            obj = conn.execute("SELECT * FROM objects WHERE id=%s", (did,)).fetchone()
            wall = wall_photo(conn, did)
        t = dict(t or {"title": "", "city": "", "note": "", "brief": {}, "client_brief": {}})
        refs = ref_images(t.get("client_brief") or {})
        try:
            ideas, _ = concepts(brief_text(t, (obj or {}).get("title") or ""), wall, refs, per)
        except Exception as ex:  # noqa: BLE001
            print(f"{did}: идеи не получились: {ex}")
            continue
        batch = uuid4()
        for prov in provs:
            for c in ideas:
                with db.pool.connection() as conn:
                    rid = conn.execute("""INSERT INTO design_ai_drafts (deal_id, pilot, batch, title, idea, prompt, provider, model, quality, status, created_by)
                                          VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,'drawing',%s) RETURNING id""",
                                       (did, tag, batch, c["title"], c["idea"], c["prompt"], prov, image_model(prov), "medium", head)).fetchone()["id"]
                draw(rid, prov, [x for x in [wall] if x] + refs)
                done += 1
        print(f"{did}: {len(ideas)} идей × {len(provs)} модели")
    return {"deals": len(deal_ids), "drafts": done, "providers": provs}


if __name__ == "__main__":   # python -m artgame.sketchai pilot [n|id,id,…]
    import sys
    db.open_pool(settings.database_url)
    arg = sys.argv[2] if len(sys.argv) > 2 else "10"
    with db.pool.connection() as conn:
        ids = [int(x) for x in arg.split(",")] if "," in arg or int(arg) > 100 else pick_deals(conn, int(arg))
    print("сделки:", ids)
    print(pilot(ids))
