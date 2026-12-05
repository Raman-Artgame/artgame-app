"""TikTok сам (HEAD 04.12.2026: «автоматические нарезки, чтобы он предлагал — не только наши рилс, но и в целом видосики,
которые у нас есть, и всё в черновик с описанием, хештегами после утверждения. А рилс, которые утверждаются для инсты, тоже
автоматически в черновиках»).

1. Рилс Instagram → TikTok. HEAD утвердил рилс для Instagram — агент сам ставит такой же ролик в TikTok (канал tiktok, статус
   «утверждено», тот же день выхода, src_post = рилс). Подпись — под TikTok: коротко, с крючком и хэштегами. Дальше обычный путь
   TikTok-агента: в день выхода — в черновики TikTok, SMM добавляет звук и жмёт «Опубликовать».
2. Нарезки из архива. Раз в сутки агент держит в плане PER_WEEK нарезок на ближайшую неделю. Берёт видео «Медиа» (красота ≥ 3,
   без «не годится», клиент не запретил показ, не было в публикациях 4 месяца), смотрит кадры по времени и выбирает лучший кусок
   7–30 с (Claude по кадрам). Монтаж — ffmpeg: вертикаль 1080×1920 (горизонталь — по центру на размытом фоне), без звука
   (трендовый звук ставят в TikTok), крючок текстом первые 3 с. Готовый ролик — в «02 КОНТЕНТ / 00 В работе», публикация TikTok
   «на утверждение» с подписью и хэштегами. После «Утверждаю» HEAD — в черновики TikTok, как любой утверждённый ролик.
Выключатели — в «Площадках» → TikTok (mkt_settings tiktok_clips: mirror, cuts, per_week). Бюджет — общий котёл ИИ маркетинга.
"""
import base64
import json
import os
import random
import shutil
import subprocess
import tempfile
import uuid
from datetime import date, datetime, timedelta

from . import db, mktbudget, notify

TZ = notify.TZ
DEFAULT = {"mirror": True, "cuts": True, "per_week": 4}
FRESH_DAYS = 3               # рилс Instagram, утверждённые за последние дни (старые не тащим)
REUSE_DAYS = 120             # видео не было в публикациях 4 месяца
MIN_LEN, MAX_LEN = 7, 30     # готовый вертикальный ролик такой длины берём целиком
FRAMES = 16                  # кадров на ролик — из них агент собирает монтаж
BPM = 120                    # сетка склеек: доля 0,5 с; план — 2 доли, первый и последний — 4
BEAT = 60 / BPM
SHOTS = (8, 15)
MAX_SRC = 400 * 1024 * 1024  # больше — не качаем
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
CUT_SCHEMA = {"type": "object", "properties": {
    "usable": {"type": "boolean"}, "why": {"type": "string"}, "whole": {"type": "boolean"},
    "shots": {"type": "array", "items": {"type": "number"}},
    "hook": {"type": "string"}, "title": {"type": "string"}, "caption": {"type": "string"},
    "hashtags": {"type": "array", "items": {"type": "string"}}, "sound": {"type": "string"}},
    "required": ["usable", "why", "whole", "shots", "hook", "title", "caption", "hashtags", "sound"], "additionalProperties": False}
CUT_RULES = """Это кадры одного нашего видео (у каждого — секунда). Собери из них монтаж для TikTok ПОД БИТ: shots — 8–15 моментов
(секунды из списка или между ними), в порядке показа. Каждый план идёт 1 с, первый и последний — 2 с, склейки ложатся на бит
120 BPM, звук SMM поставит трендовый. Порядок — история: цепляющий первый кадр (лучший вид или «было»), процесс (руки, кисть,
краска крупно), финал — лучший вид готовой стены. Не бери почти одинаковые соседние кадры.
Не годится (usable=false): размыто, темно, тряска, экран/документы, разговоры команды, лица клиентов, ничего не происходит.
whole=true — только если ролик уже смонтирован (вертикальный, до 30 с, видно склейки и титры): тогда берём его целиком.
hook — текст на экран на первые 2 секунды, до 40 знаков, по-русски, без кавычек и эмодзи (или пусто).
title — 3–6 слов, что в ролике (для плана). caption и hashtags — по правилам подписи.
sound — какой звук ставить: настроение и темп одной строкой (например «энергичный бит ~120 BPM, без слов»)."""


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


def _ai(kind: str, system: str, content, schema: dict, max_tokens: int = 1500) -> dict:
    from . import ai
    r = ai.client(timeout=150).messages.create(
        model=ai.model(kind), max_tokens=max_tokens, output_config={"format": {"type": "json_schema", "schema": schema}},
        system=[{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}], messages=[{"role": "user", "content": content}])
    if r.stop_reason == "refusal":
        raise RuntimeError("refusal")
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
                                                      "Перепиши подпись под TikTok.", CAP_SCHEMA, 600)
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
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height:format=duration",
                        "-of", "json", path], capture_output=True, text=True, timeout=60)
    j = json.loads(r.stdout or "{}")
    s = (j.get("streams") or [{}])[0]
    return {"w": int(s.get("width") or 0), "h": int(s.get("height") or 0), "dur": float((j.get("format") or {}).get("duration") or 0)}


def _frames(path: str, dur: float, tmp: str) -> list[tuple[float, bytes]]:
    out = []
    step = dur / (FRAMES + 1)
    for i in range(1, FRAMES + 1):
        t = round(step * i, 1)
        jpg = os.path.join(tmp, f"f{i}.jpg")
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", str(t), "-i", path, "-frames:v", "1", "-vf", "scale=360:-2", "-q:v", "5", jpg],
                       capture_output=True, timeout=60)
        if os.path.exists(jpg):
            with open(jpg, "rb") as fh:
                out.append((t, fh.read()))
    return out


def _esc(s: str) -> str:
    return s.replace("\\", "\\\\").replace("'", "’").replace(":", "\\:").replace("%", "\\%")


def _vf(hook: str = "") -> str:
    """Вертикаль 1080×1920: вертикальное видео — заполнить кадр; горизонтальное — по центру на размытой копии."""
    vf = ("[0:v]split=2[a][b];[a]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,boxblur=20:2[bg];"
          "[b]scale=1080:1920:force_original_aspect_ratio=decrease[fg];[bg][fg]overlay=(W-w)/2:(H-h)/2,setsar=1,fps=30")
    if hook and FONT:
        vf += (f",drawtext=fontfile={FONT}:text='{_esc(hook[:40])}':fontsize=64:fontcolor=white:borderw=4:bordercolor=black"
               f":x=(w-text_w)/2:y=h*0.16")
    return vf + "[v]"


def _enc(args: list, dst: str):
    r = subprocess.run(["ffmpeg", "-v", "error", "-y", *args, "-map", "[v]", "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "21",
                        "-pix_fmt", "yuv420p", "-r", "30", "-movflags", "+faststart", dst], capture_output=True, text=True, timeout=600)
    if r.returncode != 0 or not os.path.exists(dst):
        raise RuntimeError("ffmpeg: " + (r.stderr or "")[-200:])


def plan(shots: list[float], dur: float) -> list[tuple[float, float]]:
    """Планы монтажа под бит: (с какой секунды, сколько). Первый и последний — 4 доли, остальные — 2 доли."""
    ts = [max(0.0, min(float(t), dur - 4 * BEAT)) for t in shots][:SHOTS[1]]
    return [(t, (4 if i in (0, len(ts) - 1) else 2) * BEAT) for i, t in enumerate(ts)]


def render(src: str, dst: str, cuts: list[tuple[float, float]], hook: str = "") -> None:
    """Монтаж под бит: каждый план — отдельный кусок той же вертикали, потом склейка без перекодирования. Без звука."""
    tmp = os.path.dirname(dst)
    parts = []
    for i, (t, ln) in enumerate(cuts):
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


def candidates(conn, n: int) -> list[dict]:
    rows = conn.execute("""SELECT f.id, f.drive_id, f.name, f.mime, f.size, f.object_id, f.ai_tags, f.src_folder, o.title AS obj, o.city
                           FROM files f LEFT JOIN objects o ON o.id = f.object_id
                           WHERE (f.kind='media' OR (f.kind IN ('src','pub') AND f.src_folder IS NOT NULL   -- папка «Маркетинг»: 02 КОНТЕНТ и 03 ВЫШЛО (HEAD 04.12)
                                  AND f.src_folder NOT LIKE '01 БРЕНД%%'))                -- свои нарезки (без src_folder) и бренд-паки не режем
                             AND f.status='ready' AND f.mime LIKE 'video/%%' AND f.drive_id IS NOT NULL
                             AND coalesce(f.size, 0) BETWEEN 1 AND %s
                             AND coalesce((f.ai_tags->>'nice')::int, 3) >= 3 AND coalesce(f.ai_tags->>'ok', 'true') <> 'false'
                             AND o.publish_ok IS DISTINCT FROM false
                             AND NOT EXISTS (SELECT 1 FROM mkt_posts p WHERE (f.id = ANY(p.src_ids) OR f.id = ANY(p.file_ids))
                                             AND p.created_at > now() - make_interval(days => %s) AND p.status <> 'rejected')
                           ORDER BY coalesce((f.ai_tags->>'nice')::int, 3) DESC, random() LIMIT %s""",
                        (MAX_SRC, REUSE_DAYS, n * 4)).fetchall()
    random.shuffle(rows)
    rows.sort(key=lambda r: -int((r["ai_tags"] or {}).get("nice") or 3))
    return rows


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


def cut_one(f: dict, day: date, head: dict) -> int | None:
    tmp = tempfile.mkdtemp(prefix="ttcut")
    try:
        src = os.path.join(tmp, "src")
        DOWNLOAD(f, src)
        m = _probe(src)
        if m["dur"] < MIN_LEN:
            return None
        desc = (f["ai_tags"] or {}).get("desc") or f["name"]
        if f.get("src_folder"):
            desc += f" (папка маркетинга: {f['src_folder']})"
        city = f["city"] or ""
        ready = m["dur"] <= MAX_LEN and m["h"] >= m["w"]
        content = [{"type": "text", "text": f"Видео: {desc}. Город: {city or 'не знаю'}. Длина {m['dur']:.0f} с, "
                                            f"{'вертикальное' if m['h'] >= m['w'] else 'горизонтальное'}."}]
        for t, jpg in _frames(src, m["dur"], tmp):
            content.append({"type": "text", "text": f"{t} с"})
            content.append({"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": base64.b64encode(jpg).decode()}})
        with db.pool.connection() as conn:
            out = AI("tiktok_cut", VOICE + "\n\n" + CUT_RULES, content, CUT_SCHEMA)
            _rec(conn, "tiktok_cut", out)
        cuts = [(0.0, m["dur"])] if (out.get("whole") and ready) else plan(out.get("shots") or [], m["dur"])
        if not out.get("usable") or (len(cuts) < SHOTS[0] and not (out.get("whole") and ready)):
            with db.pool.connection() as conn:
                db.audit(conn, None, "tiktok_cut_skip", "files", f["id"], {"why": (out.get("why") or "мало планов")[:200]})
            return None
        dst = os.path.join(tmp, "cut.mp4")
        whole = bool(out.get("whole") and ready)
        RENDER(src, dst, cuts, "" if whole else (out.get("hook") or ""))
        length = sum(ln for _, ln in cuts)
        name = f"tiktok_{day.isoformat()}_{f['id']}.mp4"
        drive_id = UPLOAD(name, dst)
        size = os.path.getsize(dst)
        with db.pool.connection() as conn, conn.transaction():
            nf = conn.execute("""INSERT INTO files (client_uid, object_id, kind, name, mime, size, drive_id, status, uploaded_by, media_type, note)
                                 VALUES (%s, 0, 'pub', %s, 'video/mp4', %s, %s, 'ready', %s, 'reels', %s) RETURNING id""",
                              (uuid.uuid4(), name, size, drive_id, head["id"], f"монтаж под бит {BPM} BPM: {len(cuts)} планов, {length:.0f} с, из файла {f['id']}")).fetchone()
            title = (out.get("title") or desc)[:80]
            r = conn.execute("""INSERT INTO mkt_posts (title, channel, kind, plan_date, caption, file_ids, src_ids, object_id, agent, status,
                                                       author_id, submitted_at)
                                VALUES (%s,'tiktok','reels',%s,%s,%s,%s,%s,'tiktok_cut','pending',%s,now()) RETURNING id""",
                             (f"Нарезка: {title}", day, caption_of(out["caption"], out["hashtags"]), [nf["id"]], [f["id"]],
                              f["object_id"] or None, head["id"])).fetchone()
            conn.execute("UPDATE mkt_posts SET sound=%s WHERE id=%s", (out.get("sound") or f"трендовый, ~{BPM} BPM", r["id"]))
            db.audit(conn, None, "tiktok_cut", "mkt_posts", r["id"], {"src": f["id"], "shots": len(cuts), "sec": round(length, 1)})
            return r["id"]
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def cuts(today: date | None = None, force: bool = False) -> dict:
    """Держит в плане per_week нарезок на ближайшие две недели. Раз в сутки (или по кнопке HEAD)."""
    today = today or datetime.now(TZ).date()
    if not shutil.which("ffmpeg"):
        return {"cuts": "нет ffmpeg на сервере"}
    with db.pool.connection() as conn:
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
        pool = candidates(conn, need)
    made, tried = [], 0
    for f in pool:
        if len(made) >= len(days) or tried >= need * 3:
            break
        with db.pool.connection() as conn:
            if not mktbudget.can(conn, "tiktok_cut"):
                break
        tried += 1
        try:
            pid = cut_one(f, days[len(made)], head)
            if pid:
                made.append(pid)
        except Exception as ex:  # noqa: BLE001
            print("tiktok cut:", f["id"], str(ex)[:160])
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
