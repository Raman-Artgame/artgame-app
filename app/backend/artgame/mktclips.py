"""TikTok сам (HEAD 04.12.2026: «автоматические нарезки, чтобы он предлагал — не только наши рилс, но и в целом видосики,
которые у нас есть, и всё в черновик с описанием, хештегами после утверждения. А рилс, которые утверждаются для инсты, тоже
автоматически в черновиках»).

1. Рилс Instagram → TikTok. HEAD утвердил рилс для Instagram — агент сам ставит такой же ролик в TikTok (канал tiktok, статус
   «утверждено», тот же день выхода, src_post = рилс). Подпись — под TikTok: коротко, с крючком и хэштегами. Дальше обычный путь
   TikTok-агента: в день выхода — в черновики TikTok, SMM добавляет звук и жмёт «Опубликовать».
2. Нарезки из архива. Раз в сутки агент держит в плане PER_WEEK нарезок на ближайшую неделю. HEAD 29.12.2026: «рваные одинаковые
   кадры и нет логики» — раньше весь ролик резался по секунде из ОДНОГО видео. Теперь ролик — история одного ПРОЕКТА:
   — берём 3–8 разных видео проекта (повторы файла отсекаем по размеру), в каждом ищем спокойные куски 2–3 с: без смаза, рывков
     камеры и темноты (sharp/shake по кадрам, numpy), похожие картинки — один раз;
   — Claude выбирает 4–8 планов и порядок: зацепка → было/процесс → детали → финал; код проверяет (story): не больше 2 планов из
     одного видео и не подряд, без похожих, в конце — готовая стена;
   — готовый ролик Claude смотрит ещё раз глазами зрителя (tiktok_check); плохо — пересборка с замечанием (до TRIES раз), всё равно плохо — не показываем.
   Нет материала на историю — нарезки нет. Готовые смонтированные ролики (03 ВЫШЛО, рилс) — целиком, не режем.
   Монтаж — ffmpeg: вертикаль 1080×1920, без звука (трендовый звук ставят в TikTok), крючок текстом на первом плане. Готовый
   ролик — в «02 КОНТЕНТ / 00 В работе», публикация TikTok «на утверждение». После «Утверждаю» HEAD — в черновики TikTok.
Выключатели — в «Площадках» → TikTok (mkt_settings tiktok_clips: mirror, cuts, per_week). Бюджет — общий котёл ИИ маркетинга.
"""
import base64
import json
import os
import random
import shutil
import subprocess
import tempfile
import textwrap
import uuid
from datetime import date, datetime, timedelta

import numpy as np

from . import db, mktbudget, notify

TZ = notify.TZ
DEFAULT = {"mirror": True, "cuts": True, "per_week": 4}
FRESH_DAYS = 3               # рилс Instagram, утверждённые за последние дни (старые не тащим)
REUSE_DAYS = 120             # видео не было в публикациях 4 месяца
OBJ_DAYS = 30                # второй ролик по тому же проекту — не раньше чем через месяц
MIN_LEN, MAX_LEN = 7, 30     # готовый вертикальный ролик такой длины берём целиком
FRAMES = 10                  # кадров готового ролика — посмотреть, годится ли
BPM = 120                    # сетка склеек: доля 0,5 с; первый план и середина — 2 с, финал — 3 с
BEAT = 60 / BPM
SHOT, LAST = 4 * BEAT, 6 * BEAT
SHOTS = (4, 8)
SRC = (3, 8)                 # из скольких разных видео проекта собираем
MAX_SRC = 250 * 1024 * 1024  # больше — не качаем
MAX_SUM = 700 * 1024 * 1024  # все видео одного ролика вместе (место на диске)
SCAN = 60                    # смотрим первые N секунд видео
FPS = 5                      # кадров в секунду на разбор смаза и тряски
SAME = 0.62                  # картинки похожи сильнее — это повтор
TRIES = 3                    # сборок одного ролика с замечаниями, потом — не показываем
VER = 2                      # способ сборки; сменился — старые нарезки «на утверждении» снимаем
SKIP_VER = 3                 # правила отбора; сменились — прошлые отказы не считаем
PASS = 6                     # оценка зрителя из 10, с которой ролик показываем HEAD
PER_RUN = 2                  # монтаж тяжёлый: не больше 2 нарезок за проход
FONT = next((f for f in ("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", "/usr/share/fonts/dejavu/DejaVuSans-Bold.ttf")
             if os.path.exists(f)), None)

VOICE = """Ты ведёшь TikTok студии росписи стен ARTGAME (Казахстан, Алматы и Астана). Пишешь подпись к ролику.
Как пишем: по-русски, живо, как человек из команды, без канцелярита и рекламных штампов («уникальный», «качественно»,
«под ключ», «звоните»), без «не X, а Y», без списков. 1–2 короткие строки: первая цепляет (вопрос, факт, момент из ролика).
Номера объектов, цены, сроки, имена клиентов не пишем. Хэштеги — 4–6: #роспись #росписьстен #муралы #artgame и город, если он
известен (#алматы #астана), плюс один по теме ролика. Ничего не выдумывай о том, чего нет в описании."""

CAP_SCHEMA = {"type": "object", "properties": {"caption": {"type": "string"}, "hashtags": {"type": "array", "items": {"type": "string"}}},
              "required": ["caption", "hashtags"], "additionalProperties": False}
ROLES = ["зацепка", "было", "процесс", "деталь", "финал"]
_TEXT = {"usable": {"type": "boolean"}, "why": {"type": "string"}, "title": {"type": "string"}, "caption": {"type": "string"},
         "hashtags": {"type": "array", "items": {"type": "string"}}, "sound": {"type": "string"}}
CUT_SCHEMA = {"type": "object", "properties": {
    **_TEXT, "story": {"type": "string"}, "hook": {"type": "string"},
    "shots": {"type": "array", "items": {"type": "object", "properties": {"id": {"type": "string"}, "role": {"type": "string", "enum": ROLES}},
                                          "required": ["id", "role"], "additionalProperties": False}}},
    "required": [*_TEXT, "story", "hook", "shots"], "additionalProperties": False}
WHOLE_SCHEMA = {"type": "object", "properties": _TEXT, "required": list(_TEXT), "additionalProperties": False}
CHECK_SCHEMA = {"type": "object", "properties": {"drop": {"type": "array", "items": {"type": "integer"}}, "logic": {"type": "boolean"},
                                                 "score": {"type": "integer"}, "why": {"type": "string"}}, "required": ["drop", "logic", "score", "why"],
                "additionalProperties": False}
_FIELDS = """title — 3–6 слов, что в ролике (для плана). caption и hashtags — по правилам подписи.
sound — какой звук ставить: настроение и темп одной строкой (например «энергичный бит ~120 BPM, без слов»)."""
CUT_RULES = """Ты монтируешь короткий ролик для TikTok об одном нашем проекте. Ниже — готовые куски из разных видео этого проекта: у каждого
имя (буква — видео, цифра — кусок) и картинка: слева начало куска, справа конец. Смаз и тряска уже отсеяны.
Собери ИСТОРИЮ, понятную без слов, из 4–8 кусков (shots, в порядке показа) и напиши её одной фразой в story.
- Первый кусок («зацепка») — самый необычный или красивый кадр, на нём хочется остановиться.
- Дальше ход работы: «было» → «процесс» → «деталь»; что раньше в жизни, то раньше в ролике. Нет «было» — начинай с процесса.
- Последний («финал») — готовая стена целиком или самый сильный вид. Не человек спиной, не пустой угол, не оборудование.
- Каждый следующий кадр показывает НОВОЕ: другой рисунок, другой план (общий ↔ крупный) или другое действие. Одно и то же дважды не бери.
- Из одного видео — не больше двух кусков, и не подряд.
Не хватает разного материала, непонятно, что происходит, в кадре экран, документы, лица клиентов или мусор вместо росписи —
usable=false. why пиши всегда: почему годится или чего именно не хватило.
hook — текст на экран на первом плане, до 40 знаков, по-русски, без кавычек и эмодзи; только то, что видно в ролике (или пусто).
""" + _FIELDS
WHOLE_RULES = """Это кадры уже смонтированного ролика ARTGAME по порядку. usable=true — если его не стыдно выложить в TikTok: про роспись,
есть начало и конец, резко и светло, нет дат, цен и акций, которые устарели.
""" + _FIELDS
CHECK_RULES = """Ты смотришь ролик студии росписи глазами зрителя TikTok. На картинках планы по порядку (у каждого — начало и конец).
Это живая съёмка с объекта, не реклама: розетка, плинтус, бетонный пол, леса, край двери, люди за работой — нормально, не придирайся.
Спокойный план, где начало и конец похожи, — тоже нормально.
drop — номера планов, без которых ролик лучше: второй из двух с ОДНИМ И ТЕМ ЖЕ рисунком в том же ракурсе (общий вид и крупная деталь — разное;
процесс и готовое — разное); смазанный или тёмный; тот, где рисунка почти не видно. Нет таких — пустой список.
logic — если выкинуть drop, порядок понятен: цепляет, показывает работу или разные росписи и заканчивается готовой стеной.
score — 1–10 за то, что останется: 10 — досмотрю и отправлю другу, 6 — не стыдно выложить, 3 — каша.
why — одной фразой, что главное исправить (или что хорошо)."""


def _get(conn, key, dflt=None):
    r = conn.execute("SELECT value FROM mkt_settings WHERE key=%s", (key,)).fetchone()
    try:
        return json.loads(r["value"]) if r else dflt
    except ValueError:
        return dflt


def _put(conn, key, val):
    conn.execute("INSERT INTO mkt_settings (key, value) VALUES (%s,%s) ON CONFLICT (key) DO UPDATE SET value=EXCLUDED.value",
                 (key, json.dumps(val, ensure_ascii=False, default=str)))


def cfg(conn) -> dict:
    return {**DEFAULT, **(_get(conn, "tiktok_clips") or {})}


def _ai(kind: str, system: str, content, schema: dict, max_tokens: int = 16000) -> dict:
    from . import ai
    # думает модель внутри того же max_tokens: 1500 обрывали ответ на полуслове (29.12) — потолок с запасом, глубина — effort
    r = ai.client(timeout=300).messages.create(
        model=ai.model(kind), max_tokens=max_tokens, output_config={"effort": "medium", "format": {"type": "json_schema", "schema": schema}},
        system=[{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}], messages=[{"role": "user", "content": content}])
    if r.stop_reason == "refusal":
        raise RuntimeError("refusal")
    if r.stop_reason == "max_tokens":
        raise RuntimeError("ответ оборван: max_tokens")
    out = json.loads(next((b.text for b in r.content if b.type == "text"), "{}"))
    out["_usd"], out["_model"] = mktbudget.cost(r.model, r.usage), r.model
    return out


AI = _ai   # тесты подменяют


def _rec(conn, kind: str, out: dict):
    mktbudget.record(conn, kind, out.pop("_usd", 0), None, out.pop("_model", None))


def _tags(tags: list) -> str:
    seen, out = set(), []
    for t in tags or []:
        t = "#" + str(t).strip().lstrip("#").replace(" ", "")
        if len(t) > 1 and t.lower() not in seen:
            seen.add(t.lower())
            out.append(t)
    return " ".join(out[:6])


def caption_of(cap: str, tags: list) -> str:
    return (cap.strip() + ("\n\n" + _tags(tags) if tags else "")).strip()


def _head(conn):
    return conn.execute("SELECT id, tg_id FROM people WHERE role_code='head' AND status='active' ORDER BY id LIMIT 1").fetchone()


# ---------- 1. Рилс Instagram → TikTok ----------

def mirror(today: date | None = None) -> list[int]:
    today = today or datetime.now(TZ).date()
    with db.pool.connection() as conn:
        if not cfg(conn)["mirror"]:
            return []
        rows = conn.execute("""SELECT p.* FROM mkt_posts p
                               WHERE p.channel='instagram' AND p.kind='reels' AND p.status IN ('approved','published')
                                 AND p.reviewed_at > now() - make_interval(days => %s) AND coalesce(p.plan_date, %s) >= %s - 1
                                 AND EXISTS (SELECT 1 FROM files f WHERE f.id = ANY(p.file_ids) AND f.mime LIKE 'video/%%' AND f.status='ready')
                                 AND NOT EXISTS (SELECT 1 FROM mkt_posts t WHERE t.src_post = p.id)
                               ORDER BY p.id LIMIT 10""", (FRESH_DAYS, today, today)).fetchall()
    ids = []
    for p in rows:
        cap = p["caption"] or ""
        with db.pool.connection() as conn:
            if mktbudget.can(conn, "tiktok_caption"):
                try:
                    out = AI("tiktok_caption", VOICE, f"Рилс «{p['title']}».\nПодпись в Instagram:\n{p['caption'] or '—'}\n\n"
                                                      "Перепиши подпись под TikTok.", CAP_SCHEMA)
                    _rec(conn, "tiktok_caption", out)
                    cap = caption_of(out["caption"], out["hashtags"])
                except Exception as ex:  # noqa: BLE001
                    print("tiktok caption:", str(ex)[:120])
            vid = [f["id"] for f in conn.execute("SELECT id FROM files WHERE id = ANY(%s) AND mime LIKE 'video/%%' AND status='ready'",
                                                  (p["file_ids"],)).fetchall()]
            r = conn.execute("""INSERT INTO mkt_posts (title, channel, kind, plan_date, caption, file_ids, src_ids, object_id, pillar,
                                                       rubric_id, agent, status, author_id, submitted_at, reviewed_by, reviewed_at,
                                                       review_note, src_post)
                                VALUES (%s,'tiktok','reels',%s,%s,%s,%s,%s,%s,%s,'tiktok','approved',%s,now(),%s,now(),
                                        'утверждено для Instagram — тот же ролик в TikTok',%s)
                                ON CONFLICT DO NOTHING RETURNING id""",
                             (p["title"], max(p["plan_date"] or today, today), cap, vid[:1], p["src_ids"] or [], p["object_id"], p["pillar"],
                              p["rubric_id"], p["author_id"], p["reviewed_by"], p["id"])).fetchone()
            if r:
                db.audit(conn, None, "tiktok_mirror", "mkt_posts", r["id"], {"from": p["id"]})
                ids.append(r["id"])
    return ids


# ---------- 3. Трендовые звуки недели ----------

SOUNDS_SCHEMA = {"type": "object", "properties": {"items": {"type": "array", "items": {"type": "object", "properties": {
    "title": {"type": "string"}, "artist": {"type": "string"}, "mood": {"type": "string"}, "why": {"type": "string"}},
    "required": ["title", "artist", "mood", "why"], "additionalProperties": False}}}, "required": ["items"], "additionalProperties": False}
SOUNDS_ASK = """Найди в интернете, какие звуки (треки) сейчас в тренде в TikTok в Казахстане и СНГ — за последние 1–2 недели.
Нужны такие, что подходят под ролики студии росписи стен (было → стало, процесс, таймлапс) с монтажом под бит ~120 BPM и
доступны бизнес-аккаунтам (коммерческая музыкальная библиотека TikTok, Creative Center). Верни 5 штук: название, исполнитель,
настроение и темп одной строкой, почему подходит. Только то, что нашёл в источниках, без выдумок."""


def _search(system: str, ask: str) -> dict:
    """Claude с поиском в сети: ищет, потом отдаёт JSON по схеме."""
    from . import ai
    c = ai.client(timeout=300)
    r = c.messages.create(model=ai.model("tiktok_sounds"), max_tokens=4000, system=system,
                          tools=[{"type": "web_search_20260209", "name": "web_search", "max_uses": 5}],
                          messages=[{"role": "user", "content": ask}])
    found = "\n".join(b.text for b in r.content if b.type == "text")
    usd = mktbudget.cost(r.model, r.usage)
    r2 = c.messages.create(model=ai.model("tiktok_sounds"), max_tokens=1500, output_config={"format": {"type": "json_schema", "schema": SOUNDS_SCHEMA}},
                           messages=[{"role": "user", "content": "Сведи найденное в список:\n\n" + found}])
    out = json.loads(next((b.text for b in r2.content if b.type == "text"), "{}"))
    out["_usd"], out["_model"] = usd + mktbudget.cost(r2.model, r2.usage), r2.model
    return out


SEARCH = _search   # тесты подменяют


def sounds(today: date | None = None, force: bool = False) -> list:
    """Раз в неделю — список трендовых звуков для SMM (в карточке TikTok и в сообщении «ролик в черновиках»)."""
    today = today or datetime.now(TZ).date()
    with db.pool.connection() as conn:
        have = _get(conn, "tiktok_sounds") or {}
        if not force and have.get("day") and (today - date.fromisoformat(have["day"])).days < 7:
            return have.get("items") or []
        if not mktbudget.can(conn, "tiktok_sounds"):
            return have.get("items") or []
    try:
        out = SEARCH(VOICE, SOUNDS_ASK)
    except Exception as ex:  # noqa: BLE001
        print("tiktok sounds:", str(ex)[:160])
        return have.get("items") or []
    with db.pool.connection() as conn:
        _rec(conn, "tiktok_sounds", out)
        items = (out.get("items") or [])[:5]
        _put(conn, "tiktok_sounds", {"day": str(today), "items": items})
    return items


def sound_hint(conn) -> str:
    items = (_get(conn, "tiktok_sounds") or {}).get("items") or []
    return "; ".join(f"{x['title']} — {x['artist']}" for x in items[:3])


# ---------- 2. Нарезки из архива ----------

def _probe(path: str) -> dict:
    """Размер — как видит зритель: у телефонов вертикаль записана поворотом (rotation), без него 1080×1920 читается как 1920×1080."""
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                        "stream=width,height:stream_side_data=rotation:format=duration", "-of", "json", path],
                       capture_output=True, text=True, timeout=60)
    j = json.loads(r.stdout or "{}")
    s = (j.get("streams") or [{}])[0]
    w, h = int(s.get("width") or 0), int(s.get("height") or 0)
    rot = next((d["rotation"] for d in s.get("side_data_list") or [] if "rotation" in d), 0)
    if round(abs(float(rot))) % 180 == 90:
        w, h = h, w
    return {"w": w, "h": h, "dur": float((j.get("format") or {}).get("duration") or 0)}


def _jpg(path: str, ts: list[float]) -> bytes | None:
    """Кадры в эти секунды — одной картинкой рядом."""
    args = [x for t in ts for x in ("-ss", f"{t:.2f}", "-i", path)]
    n = len(ts)
    flt = "".join(f"[{i}:v]scale=-2:640,setsar=1[f{i}];" for i in range(n)) + "".join(f"[f{i}]" for i in range(n)) + \
          (f"hstack={n}[v]" if n > 1 else "null[v]")
    r = subprocess.run(["ffmpeg", "-v", "error", *args, "-filter_complex", flt, "-map", "[v]", "-frames:v", "1", "-q:v", "5",
                        "-f", "image2pipe", "-c:v", "mjpeg", "-"], capture_output=True, timeout=120)
    return r.stdout or None


def _img(jpg: bytes) -> dict:
    return {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": base64.b64encode(jpg).decode()}}


def _gray(path: str, m: dict) -> np.ndarray:
    """Первые SCAN секунд, FPS кадров в секунду, серые, короткая сторона 160."""
    w, h = (160, round(160 * m["h"] / m["w"] / 2) * 2) if m["h"] >= m["w"] else (round(160 * m["w"] / m["h"] / 2) * 2, 160)
    r = subprocess.run(["ffmpeg", "-v", "error", "-t", str(SCAN), "-i", path, "-an", "-vf", f"fps={FPS},scale={w}:{h}", "-pix_fmt", "gray",
                        "-f", "rawvideo", "-"], capture_output=True, timeout=600)
    n = len(r.stdout) // (w * h)
    return np.frombuffer(r.stdout[:n * w * h], np.uint8).reshape(n, h, w)


def _sharp(f: np.ndarray) -> float:
    f = f.astype(np.float32)
    return float((4 * f[1:-1, 1:-1] - f[:-2, 1:-1] - f[2:, 1:-1] - f[1:-1, :-2] - f[1:-1, 2:]).var())


def _shift(a: np.ndarray, b: np.ndarray) -> tuple[float, float]:
    """Насколько сдвинулась камера между кадрами (доля короткой стороны), по фазовой корреляции."""
    win = np.outer(np.hanning(a.shape[0]), np.hanning(a.shape[1]))
    fa, fb = np.fft.rfft2((a - a.mean()) * win), np.fft.rfft2((b - b.mean()) * win)
    x = fa * np.conj(fb)
    c = np.fft.irfft2(x / (np.abs(x) + 1e-6), s=a.shape)
    y, x = np.unravel_index(int(c.argmax()), c.shape)
    h, w = a.shape
    return (y - h if y > h // 2 else y) / min(a.shape), (x - w if x > w // 2 else x) / min(a.shape)


def _thumb(f: np.ndarray) -> np.ndarray:
    """Отпечаток картинки 24×24 — сравнить, не то же ли самое."""
    h, w = f.shape
    t = f[:h // 24 * 24, :w // 24 * 24].reshape(24, h // 24, 24, w // 24).mean(axis=(1, 3))
    t = t - t.mean()
    return t / (np.linalg.norm(t) + 1e-6)


def same(a: dict, b: dict) -> bool:
    """Похожи начало, середина или конец — зритель увидит одно и то же."""
    return max(float((x * y).sum()) for x in a["th"] for y in b["th"]) > SAME


def windows(path: str, m: dict, n: int = 3) -> list[dict]:
    """Спокойные куски видео: [{t, len, th}] — резко, светло, камера не дёргается; разные по картинке; лучшие n по порядку времени."""
    g = _gray(path, m)
    if len(g) < SHOT * FPS:
        return []
    sharp = np.array([_sharp(f) for f in g])
    light = g.mean(axis=(1, 2))
    f32 = g.astype(np.float32)
    mv = np.array([(0.0, 0.0)] + [_shift(f32[i], f32[i + 1]) for i in range(len(g) - 1)]) * FPS     # скорость камеры, кадров в секунду
    speed = np.hypot(mv[:, 0], mv[:, 1])
    jerk = np.r_[0, np.hypot(*np.diff(mv, axis=0).T)]
    good = np.percentile(sharp, 80)
    out = []
    for size in (LAST, SHOT):
        k = round(size * FPS)
        for i in range(0, len(g) - k + 1, 2):
            sl = slice(i, i + k)
            if not 45 < light[sl].mean() < 235 or sharp[sl].min() < 0.3 * good or np.percentile(speed[i + 1:i + k], 90) > 0.8 \
                    or np.percentile(jerk[i + 1:i + k], 90) > 0.7:
                continue
            q = round(SHOT * FPS)                                     # самые спокойные 2 с внутри — для планов середины
            calm = [sharp[j:j + q].mean() / (good + 1e-6) - speed[j + 1:j + q].mean() - jerk[j + 1:j + q].mean() for j in range(i, i + k - q + 1)]
            out.append({"t": round(i / FPS, 2), "t2": round((i + int(np.argmax(calm))) / FPS, 2), "len": size, "th": [_thumb(g[j]) for j in (i, i + k // 2, i + k - 1)],
                        "score": sharp[sl].mean() / (good + 1e-6) - speed[i + 1:i + k].mean() - jerk[i + 1:i + k].mean() + (0.2 if size == LAST else 0)})
    best = []
    for x in sorted(out, key=lambda x: -x["score"]):
        if len(best) < n and all(x["t"] >= y["t"] + y["len"] or y["t"] >= x["t"] + x["len"] for y in best) and not any(same(x, y) for y in best):
            best.append(x)
    return sorted(best, key=lambda x: x["t"])


def _esc(s: str) -> str:
    return s.replace("\\", "\\\\").replace("'", "’").replace(":", "\\:").replace("%", "\\%")


def _wrap(hook: str, width: int = 20) -> list[str]:
    """Крючок в 1–3 ровные строки: 40 знаков в одну строку на 1080 не влезают."""
    hook = " ".join(hook[:60].split())
    n = len(textwrap.wrap(hook, width))
    return next((x for w in range(max(1, len(hook) // max(n, 1)), width) if len(x := textwrap.wrap(hook, w, break_long_words=False)) == n
                 and max(map(len, x)) <= width), textwrap.wrap(hook, width))[:3]


def _vf(hook: str = "") -> str:
    """Вертикаль 1080×1920: вертикальное видео — заполнить кадр; горизонтальное — по центру на размытой копии."""
    vf = ("[0:v]split=2[a][b];[a]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,boxblur=20:2[bg];"
          "[b]scale=1080:1920:force_original_aspect_ratio=decrease[fg];[bg][fg]overlay=(W-w)/2:(H-h)/2,setsar=1,fps=30")
    if hook and FONT:
        for i, line in enumerate(_wrap(hook)):
            vf += (f",drawtext=fontfile={FONT}:text='{_esc(line)}':fontsize=72:fontcolor=white:borderw=5:bordercolor=black"
                   f":x=(w-text_w)/2:y=h*0.16+{i * 92}")
    return vf + "[v]"


def _enc(args: list, dst: str):
    r = subprocess.run(["ffmpeg", "-v", "error", "-y", *args, "-map", "[v]", "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "21",
                        "-pix_fmt", "yuv420p", "-r", "30", "-movflags", "+faststart", dst], capture_output=True, text=True, timeout=600)
    if r.returncode != 0 or not os.path.exists(dst):
        raise RuntimeError("ffmpeg: " + (r.stderr or "")[-200:])


def story(shots: list[dict], wins: dict[str, dict]) -> tuple[list[dict], str]:
    """Проверка порядка от Claude кодом: (планы, почему не годится). Повторы и лишнее из одного видео выкидываем; последний план не трогаем."""
    pick = [{**wins[x["id"]], "id": x["id"], "role": x.get("role")} for x in shots or [] if x.get("id") in wins]
    if not pick:
        return [], "нет ни одного куска из списка"
    out, last = [], pick[-1]
    for x in pick[:-1]:
        used = [y for y in [*out, last] if y["src"] == x["src"]]
        if len(used) >= 2 or (out and out[-1]["src"] == x["src"]) or any(same(x, y) for y in [*out, last]):
            continue
        out.append(x)
    out = out[:SHOTS[1] - 1]
    while out and out[-1]["src"] == last["src"]:
        out.pop()
    out.append(last)
    if len(out) < SHOTS[0] or len({x["src"] for x in out}) < SRC[0]:
        return [], (f"после отсева одинаковых картинок и лишнего из одного видео осталось {len(out)} планов из {len({x['src'] for x in out})} видео, "
                    f"нужно хотя бы {SHOTS[0]} из {SRC[0]}: остались {', '.join(x['id'] for x in out)}")
    return out, ""


def plan(shots: list[dict]) -> list[tuple[str, float, float]]:
    """(файл, с какой секунды, сколько): планы — самые спокойные 2 с куска, финал — весь кусок (3 с, если он длинный)."""
    return [(x["path"], x["t"], x["len"]) if i == len(shots) - 1 else (x["path"], x["t2"], SHOT) for i, x in enumerate(shots)]


def render(dst: str, cuts: list[tuple[str, float, float]], hook: str = "") -> None:
    """Монтаж под бит: каждый план — кусок своего видео в общей вертикали, потом склейка без перекодирования. Без звука."""
    tmp = os.path.dirname(dst)
    parts = []
    for i, (src, t, ln) in enumerate(cuts):
        part = os.path.join(tmp, f"p{i:02d}.mp4")
        # ровно ln×30 кадров — иначе склейки «плывут» на кадр и уходят с бита
        _enc(["-ss", f"{t:.2f}", "-t", f"{ln + 0.5:.2f}", "-i", src, "-filter_complex", _vf(hook if i == 0 else ""),
              "-frames:v", str(round(ln * 30))], part)
        parts.append(part)
    lst = os.path.join(tmp, "list.txt")
    with open(lst, "w") as fh:
        fh.writelines(f"file '{p}'\n" for p in parts)
    r = subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", lst, "-c", "copy", "-movflags", "+faststart", dst],
                       capture_output=True, text=True, timeout=300)
    if r.returncode != 0 or not os.path.exists(dst):
        raise RuntimeError("ffmpeg concat: " + (r.stderr or "")[-200:])


def _videos(conn, cond: str, args: tuple = ()) -> list[dict]:
    """Годные видео архива: не скрыты и не возвращены HEAD, про роспись, показ не запрещён, 4 месяца не были в публикациях."""
    from .mktlib import PROJECT_ONLY
    return conn.execute(f"""SELECT f.id, f.drive_id, f.name, f.mime, f.size, f.object_id, f.ai_tags, f.src_folder, o.title AS obj, o.city
                            FROM files f LEFT JOIN objects o ON o.id = f.object_id
                            WHERE f.status='ready' AND f.mime LIKE 'video/%%' AND f.drive_id IS NOT NULL AND f.size BETWEEN 1 AND %s
                              AND f.mkt_hidden_at IS NULL AND f.review IS DISTINCT FROM 'rejected' AND {PROJECT_ONLY}
                              AND coalesce(f.ai_tags->>'ok', 'true') <> 'false' AND o.publish_ok IS DISTINCT FROM false
                              AND NOT EXISTS (SELECT 1 FROM mkt_posts p WHERE (f.id = ANY(p.src_ids) OR f.id = ANY(p.file_ids))
                                              AND p.created_at > now() - make_interval(days => %s) AND p.status NOT IN ('rejected','cancelled'))
                              AND {cond} ORDER BY f.id""", (MAX_SRC, REUSE_DAYS, *args)).fetchall()


def _tag(f: dict, k: str, dflt=None):
    return (f.get("ai_tags") or {}).get(k) or dflt


def _no_skip(entity: str, col: str) -> str:
    """Недавно посмотрели и не вышло — месяц не тратим на это деньги снова."""
    return (f"NOT EXISTS (SELECT 1 FROM audit_log a WHERE a.action='tiktok_cut_skip' AND a.entity='{entity}' AND a.entity_id={col}::text "
            f"AND a.data->>'v'='{SKIP_VER}' AND a.at > now() - interval '{OBJ_DAYS} days')")


def projects(conn, n: int) -> list[list[dict]]:
    """Проекты, где есть из чего собрать историю: 3–8 разных видео, есть готовая стена; с процессом — первыми."""
    rows = _videos(conn, f"""f.kind='media' AND f.object_id <> 0 AND f.media_type IS DISTINCT FROM 'reels'
                             AND NOT EXISTS (SELECT 1 FROM mkt_posts q WHERE q.agent='tiktok_cut' AND q.object_id=f.object_id
                                             AND q.created_at > now() - interval '{OBJ_DAYS} days' AND q.status <> 'cancelled')
                             AND {_no_skip('objects', 'f.object_id')}""")
    by, seen = {}, set()
    for f in rows:
        if (f["object_id"], f["size"]) in seen:          # тот же файл, залитый дважды (в «Медиа» каждый пятый)
            continue
        seen.add((f["object_id"], f["size"]))
        by.setdefault(f["object_id"], []).append(f)
    out = []
    for fs in by.values():
        random.shuffle(fs)
        fs.sort(key=lambda f: -int(_tag(f, "nice", 3)))
        done = [f for f in fs if _tag(f, "stage") in ("после", "готово")]
        work = [f for f in fs if f not in done]
        pick, total = [], 0
        for f in [x for p in zip(done + [None] * len(fs), work + [None] * len(fs)) for x in p if x]:   # готовое и процесс — через одно
            if len(pick) < SRC[1] and total + f["size"] <= MAX_SUM:
                pick.append(f)
                total += f["size"]
        if done and len(pick) >= SRC[0]:
            out.append((bool(work), sum(int(_tag(f, "nice", 3)) for f in pick) / len(pick), pick))
    random.shuffle(out)
    out.sort(key=lambda x: (-x[0], -x[1]))
    return [x[2] for x in out[:n]]


def candidates(conn, n: int) -> list[dict]:
    """Готовые смонтированные ролики (рилс, 03 ВЫШЛО) — целиком. Свои нарезки (pub без папки) и бренд-паки не берём."""
    rows = _videos(conn, """(f.media_type='reels' OR f.kind='pub') AND (f.kind='media' OR f.src_folder IS NOT NULL)
                            AND f.kind IN ('media','src','pub') AND coalesce(f.src_folder, '') NOT LIKE '01 БРЕНД%%'
                            AND coalesce((f.ai_tags->>'nice')::int, 3) >= 3
                            AND """ + _no_skip("files", "f.id"))
    random.shuffle(rows)
    rows.sort(key=lambda f: -int(_tag(f, "nice", 3)))
    return rows[:n]


def _download(f: dict, path: str):
    from . import drive
    with open(path, "wb") as fh:
        for chunk in drive.Drive().stream(f["drive_id"]):
            fh.write(chunk)


def _upload(name: str, path: str) -> str:
    from . import drive
    from .marketing import _work_folder
    d = drive.Drive()
    with open(path, "rb") as fh:
        return d.upload(_work_folder(d, datetime.now(TZ)), name, fh.read(), "video/mp4")


DOWNLOAD, UPLOAD, RENDER = _download, _upload, render   # тесты подменяют


def _slots(conn, today: date, n: int) -> list[date]:
    """Свободные дни ближайших двух недель (через день), где ещё нет нарезки."""
    busy = {r["plan_date"] for r in conn.execute("""SELECT plan_date FROM mkt_posts WHERE channel='tiktok' AND agent='tiktok_cut'
                                                     AND status IN ('pending','approved') AND plan_date >= %s""", (today,)).fetchall()}
    days = [today + timedelta(days=i) for i in range(1, 15) if (today + timedelta(days=i)) not in busy]
    return (days[::2] + days[1::2])[:n]


def _skip(eid: int, entity: str, why: str):
    with db.pool.connection() as conn:
        db.audit(conn, None, "tiktok_cut_skip", entity, eid, {"why": (why or "")[:2000], "v": SKIP_VER})


def _ask(kind: str, system: str, content: list, schema: dict) -> dict:
    out = AI(kind, system, content, schema)
    with db.pool.connection() as conn:
        _rec(conn, kind, out)
    return out


def _publish(dst: str, day: date, head: dict, out: dict, srcs: list[dict], note: str) -> int:
    f = srcs[0]
    name = f"tiktok_{day.isoformat()}_{f['id']}.mp4"
    drive_id, size = UPLOAD(name, dst), os.path.getsize(dst)
    with db.pool.connection() as conn, conn.transaction():
        nf = conn.execute("""INSERT INTO files (client_uid, object_id, kind, name, mime, size, drive_id, status, uploaded_by, media_type, note)
                             VALUES (%s, 0, 'pub', %s, 'video/mp4', %s, %s, 'ready', %s, 'reels', %s) RETURNING id""",
                          (uuid.uuid4(), name, size, drive_id, head["id"], note[:300])).fetchone()
        r = conn.execute("""INSERT INTO mkt_posts (title, channel, kind, plan_date, caption, file_ids, src_ids, object_id, agent, status,
                                                   author_id, submitted_at, sound)
                            VALUES (%s,'tiktok','reels',%s,%s,%s,%s,%s,'tiktok_cut','pending',%s,now(),%s) RETURNING id""",
                         (f"Нарезка: {(out.get('title') or f['name'])[:80]}", day, caption_of(out["caption"], out["hashtags"]), [nf["id"]],
                          [x["id"] for x in srcs], f["object_id"] or None, head["id"], out.get("sound") or f"трендовый, ~{BPM} BPM")).fetchone()
        db.audit(conn, None, "tiktok_cut", "mkt_posts", r["id"], {"src": [x["id"] for x in srcs], "note": note[:200]})
        return r["id"]


def cut_project(fs: list[dict], day: date, head: dict, notes: str = "") -> int | None:
    """Ролик-история из нескольких видео одного проекта. None — не из чего или получилось слабо."""
    oid = fs[0]["object_id"]
    tmp = tempfile.mkdtemp(prefix="ttcut")
    try:
        wins, content = {}, [{"type": "text", "text": f"Город: {fs[0]['city'] or 'не знаю'}.{notes}"}]
        for k, f in enumerate(fs):
            path = os.path.join(tmp, f"src{k}")
            DOWNLOAD(f, path)
            m = _probe(path)
            ws = windows(path, m) if m["w"] and m["h"] else []
            if not ws:
                os.unlink(path)
                continue
            letter = "ABCDEFGH"[k]
            content.append({"type": "text", "text": f"Видео {letter}: {_tag(f, 'desc', 'без описания')} (этап: {_tag(f, 'stage', 'не понять')}, "
                                                    f"{'вертикальное' if m['h'] >= m['w'] else 'горизонтальное'})"})
            for i, w in enumerate(ws, 1):
                jpg = _jpg(path, [w["t2"] + 0.1, w["t2"] + SHOT - 0.2])
                if jpg:
                    wins[f"{letter}{i}"] = {**w, "src": k, "path": path}
                    content += [{"type": "text", "text": f"{letter}{i}"}, _img(jpg)]
        if len({w["src"] for w in wins.values()}) < SRC[0] or len(wins) < SHOTS[0]:
            _skip(oid, "objects", f"спокойных кусков {len(wins)} — на историю мало")
            return None
        dst, remark, log = os.path.join(tmp, "cut.mp4"), "", []
        for _ in range(TRIES):
            out = _ask("tiktok_cut", VOICE + "\n\n" + CUT_RULES, content + ([{"type": "text", "text": remark}] if remark else []), CUT_SCHEMA)
            if not out.get("usable"):
                _skip(oid, "objects", " · ".join([*log, "не годится: " + (out.get("why") or "без причины")]))
                return None
            shots, why = story(out.get("shots"), wins)
            if shots:
                ask = [x for i, w in enumerate(shots, 1) for x in
                       ({"type": "text", "text": f"План {i}"}, _img(_jpg(w["path"], [w["t2"] + 0.1, w["t2"] + SHOT - 0.2])))]
                chk = _ask("tiktok_check", CHECK_RULES, ask + [{"type": "text", "text": f"Задумка: {out.get('story')}. Текст на первом плане: "
                                                                                        f"{out.get('hook') or '—'}"}], CHECK_SCHEMA)
                left = [w for i, w in enumerate(shots, 1) if i not in (chk.get("drop") or [])]      # лишнее убираем сами, без пересборки
                if chk.get("logic") and (chk.get("score") or 0) >= PASS and len(left) >= SHOTS[0] and len({w["src"] for w in left}) >= SRC[0]:
                    shots = left
                    break
                why = f"{chk.get('why') or 'слабо'} (оценка {chk.get('score')}, лишние планы: {chk.get('drop') or 'нет'})"
            ids = ", ".join(x.get("id", "") for x in out.get("shots") or [])
            log.append(f"{ids}: {why}")
            remark = ("Твои прошлые варианты и что в них не так:\n" + "\n".join(log) + f"\nИсправь именно это: замени или убери слабый план, "
                      f"поменяй порядок, возьми другие куски из списка. Хватит и {SHOTS[0]} планов. usable=false — только если хороших кусков правда нет.")
        else:
            _skip(oid, "objects", " · ".join(log))
            return None
        cuts_ = plan(shots)
        RENDER(dst, cuts_, out.get("hook") or "")
        used = [fs[k] for k in dict.fromkeys(w["src"] for w in shots)]
        return _publish(dst, day, head, out, used, f"история из {len(used)} видео проекта: {len(shots)} планов, "
                                                   f"{sum(c[2] for c in cuts_):.0f} с, оценка {chk['score']}/10. {out.get('story') or ''}")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def take_whole(f: dict, day: date, head: dict) -> int | None:
    """Готовый смонтированный ролик 7–30 с, вертикальный — как есть, только подпись под TikTok."""
    tmp = tempfile.mkdtemp(prefix="ttcut")
    try:
        src = os.path.join(tmp, "src")
        DOWNLOAD(f, src)
        m = _probe(src)
        if not (MIN_LEN <= m["dur"] <= MAX_LEN and m["h"] > m["w"]):
            return None
        content = [{"type": "text", "text": f"Ролик: {_tag(f, 'desc', f['name'])}. Город: {f['city'] or 'не знаю'}. Длина {m['dur']:.0f} с."}]
        for i in range(FRAMES):
            jpg = _jpg(src, [m["dur"] * (i + 0.5) / FRAMES])
            if jpg:
                content.append(_img(jpg))
        out = _ask("tiktok_cut", VOICE + "\n\n" + WHOLE_RULES, content, WHOLE_SCHEMA)
        if not out.get("usable"):
            _skip(f["id"], "files", out.get("why"))
            return None
        dst = os.path.join(tmp, "cut.mp4")
        RENDER(dst, [(src, 0.0, m["dur"])], "")
        return _publish(dst, day, head, out, [f], f"готовый ролик целиком, {m['dur']:.0f} с, из файла {f['id']}")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _drop_old(conn):
    """Способ сборки сменился (VER) — старые нарезки, которые ещё ждут HEAD, снимаем («отменено», ролик остаётся на Диске)."""
    if (_get(conn, "tiktok_clips_ver") or 1) >= VER:
        return
    ids = [r["id"] for r in conn.execute("""UPDATE mkt_posts SET status='cancelled', review_note='снято: нарезки собираем по-новому (HEAD 29.12)',
                                            updated_at=now() WHERE agent='tiktok_cut' AND status='pending' RETURNING id""").fetchall()]
    _put(conn, "tiktok_clips_ver", VER)
    if ids:
        db.audit(conn, None, "tiktok_cut_drop", "mkt_posts", None, {"ids": ids})


def _notes(conn) -> str:
    """Замечания HEAD к прошлым нарезкам — агент их помнит."""
    rows = conn.execute("""SELECT review_note FROM mkt_posts WHERE agent='tiktok_cut' AND status='rejected' AND coalesce(review_note, '') <> ''
                           ORDER BY reviewed_at DESC NULLS LAST LIMIT 5""").fetchall()
    return " Замечания руководителя к прошлым роликам: " + "; ".join(r["review_note"][:150] for r in rows) + "." if rows else ""


def cuts(today: date | None = None, force: bool = False) -> dict:
    """Держит в плане per_week нарезок на ближайшие две недели. Раз в сутки (или по кнопке HEAD)."""
    today = today or datetime.now(TZ).date()
    if not shutil.which("ffmpeg"):
        return {"cuts": "нет ffmpeg на сервере"}
    with db.pool.connection() as conn:
        _drop_old(conn)
        c = cfg(conn)
        last = _get(conn, "tiktok_clips_run") or {}
        if not c["cuts"] or (not force and last.get("day") == str(today)):
            return {"cuts": 0}
        have = conn.execute("""SELECT count(*) AS n FROM mkt_posts WHERE channel='tiktok' AND agent='tiktok_cut'
                               AND status IN ('pending','approved') AND plan_date BETWEEN %s AND %s""",
                            (today, today + timedelta(days=14))).fetchone()["n"]
        need = min(PER_RUN, max(0, int(c["per_week"]) * 2 - have))
        head = _head(conn)
        if not need or not head:
            _put(conn, "tiktok_clips_run", {"day": str(today), "n": 0})
            return {"cuts": 0}
        days = _slots(conn, today, need)
        notes = _notes(conn)
        # истории проектов — первыми; не хватило — готовый ролик целиком
        pool = [(cut_project, (x,), {"notes": notes}) for x in projects(conn, need * 3)] + [(take_whole, (x,), {}) for x in candidates(conn, need)]
    made, tried = [], 0
    for fn, a, kw in pool:
        if len(made) >= len(days) or tried >= need * 3:
            break
        with db.pool.connection() as conn:
            if not mktbudget.can(conn, "tiktok_cut"):
                break
        tried += 1
        try:
            pid = fn(*a, days[len(made)], head, **kw)
            if pid:
                made.append(pid)
        except Exception as ex:  # noqa: BLE001
            print("tiktok cut:", fn.__name__, str(ex)[:160])
    with db.pool.connection() as conn:
        _put(conn, "tiktok_clips_run", {"day": str(today), "n": len(made), "at": datetime.now(TZ).strftime("%d.%m %H:%M")})
    if made and head and head["tg_id"]:
        try:
            from .config import settings
            notify.SEND(head["tg_id"], f"🎵 TikTok: {len(made)} новых нарезок из нашего архива ждут «Утверждаю». После «Утверждаю» "
                                       "в свой день ролик сам ляжет в черновики TikTok с подписью и хэштегами.",
                        [[{"text": "Открыть приложение", "web_app": {"url": settings.public_origin.rstrip('/') + '/'}}]])
        except Exception as ex:  # noqa: BLE001
            print("tiktok cut notify:", str(ex)[:120])
    return {"cuts": len(made)}
