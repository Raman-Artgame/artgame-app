"""Отбор красивых кадров для Threads (HEAD 07.12: «фотографии вообще не понимает, что красиво а что не красиво, эскизы
и готовые рисунки вообще не отличает»).

Раньше Threads брал кадры только по автометке Haiku «nice ≥ 4». Haiku смотрит на кадр мельком: эскиз на экране и готовую
стену путает, «красиво» понимает как «резко и светло». Теперь три ступени:
  1. Жёсткий фильтр по автометкам: только «после» (готовая стена на объекте), не эскиз, не картина, не команда/люди,
     не документ; кадр годный, про объект, объект можно показывать.
  2. Арт-директор на Sonnet (ai.model.mktbeauty) смотрит каждый такой кадр один раз: что это (готовая работа на объекте /
     эскиз или макет / процесс / другое) и красота 1–10 по строгим правилам. Оценка в files.ai_tags (beauty, art_kind,
     beauty_why) — второй раз за кадр не платим. В пост — только «готовая работа» с красотой ≥ BEAUTY_MIN.
  3. Первыми — кадры, которые HEAD сам отправил в «Продакшн» (review='approved'): это его вкус.
HEAD может снять кадр кнопкой «Не то» в «Отборе фото» — beauty=0, больше в Threads не попадёт.
ПОВТОРЫ (HEAD 29.12: «Одинаковые фото. Такого не должно быть»): один объект часто снят серией — ракурс тот же, файлы разные.
bank() убирает их в два шага: отпечаток картинки (пересжатие, тот же файл) и глаза Sonnet (та же стена с чуть другого места).
Похожее на то, что уже было в Threads за REUSE_DAYS, тоже не берём; объект возвращается в ленту не раньше OBJ_DAYS.
Оценка идёт из котла Threads (10 $/мес): около 0,003 $ за кадр. Ежечасно после автометок — до RATE_PER_RUN кадров.
"""
import json
import random

from psycopg.types.json import Jsonb

from . import db, mktbudget
from .mktlib import PROJECT_ONLY

BEAUTY_MIN = 8          # из 10: в Threads только то, что не стыдно поставить на обложку
RATE_PER_RUN = 60       # сколько кадров арт-директор смотрит за час (после автометок)
RATE_IN_PICK = 16       # сколько неоценённых досмотреть прямо при сборке поста, если оценённых не хватает
REUSE_DAYS = 120        # кадр не повторяем в Threads 4 месяца
OBJ_DAYS = 45           # объект, который уже был в Threads, — не раньше чем через полтора месяца
NEAR = 10               # из 64 бит: отпечатки ближе — тот же кадр (как в photocheck, но строже к повторам: ложное совпадение тут не страшно)
SERIES = 6              # сколько кадров объекта показываем глазам, чтобы выбрать до 3 разных

# Жёсткий фильтр: готовая стена на объекте по автометкам, HEAD её не отклонял, объект показывать можно.
HARD = f"""f.kind='media' AND f.status='ready' AND f.mkt_hidden_at IS NULL AND f.mime LIKE 'image/%%' AND {PROJECT_ONLY}
           AND f.review IS DISTINCT FROM 'rejected' AND coalesce(f.ai_tags->>'ok', 'true') <> 'false'
           AND f.ai_tags->>'stage' = 'после'
           AND coalesce(f.ai_tags->>'shot', '') NOT IN ('эскиз', 'картина', 'команда', 'люди в кадре', 'экран или документ')
           AND (coalesce((f.ai_tags->>'nice')::int, 0) >= 4 OR f.review = 'approved')"""

SCHEMA = {
    "type": "object",
    "properties": {
        "art_kind": {"type": "string", "enum": ["готовая работа", "эскиз или макет", "процесс", "другое"]},
        "beauty": {"type": "integer"},
        "why": {"type": "string"},
    },
    "required": ["art_kind", "beauty", "why"],
    "additionalProperties": False,
}
SYSTEM = """Ты арт-директор ARTGAME — студии ручной росписи стен и настенной печати. Отбираешь фото для соцсети Threads:
туда идёт только то, чем студия гордится. Будь строгим: из десяти рабочих фото с объекта красивых обычно одно-два.

art_kind — что на кадре:
- «готовая работа» — законченная роспись или печать на настоящей стене в помещении или на фасаде, снятая с объекта;
- «эскиз или макет» — рисунок на бумаге или планшете, цифровой макет, визуализация, мокап, коллаж, эскиз на экране,
  фото распечатки эскиза, роспись, вставленная в фото помещения программой (ровные края, нет теней и фактуры стены);
- «процесс» — работа не закончена: леса, стремянки, малярный скотч, плёнка, вёдра, краски, контур без цвета, художник красит;
- «другое» — всё прочее.

beauty — красота кадра для ленты, 1–10:
- 9–10: работа как в портфолио — вся роспись видна, ровный ракурс без перекоса, хороший свет, чистое помещение без мусора
  и случайных предметов, цвета живые, кадр хочется сохранить;
- 7–8: хороший кадр, но есть мелочь: чуть завален, обрезан край работы, тусклый свет, лишний предмет;
- 4–6: обычное рабочее фото: телефон наспех, пол-работы в кадре, блики, тени, тёмно, беспорядок;
- 1–3: плохо видно работу, мусор, темно, смазано, сильный перекос, в кадре в основном не роспись.
Не завышай: «резко и светло» — ещё не красиво. Красиво — когда видно мастерство и место выглядит дорого.
why — одна короткая фраза по-русски, почему такая оценка."""


def thumb(f: dict) -> bytes | None:
    from . import mediatag
    return mediatag.THUMB(f)


def ask(img_b64: str) -> dict:
    from . import ai
    r = ai.client(timeout=60).messages.create(
        model=ai.model("mktbeauty"), max_tokens=300,
        output_config={"effort": "low", "format": {"type": "json_schema", "schema": SCHEMA}},
        system=[{"type": "text", "text": SYSTEM, "cache_control": {"type": "ephemeral"}}],
        messages=[{"role": "user", "content": [
            {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": img_b64}},
            {"type": "text", "text": "Оцени кадр."}]}])
    if r.stop_reason == "refusal":
        raise RuntimeError("refusal")
    out = json.loads(next((b.text for b in r.content if b.type == "text"), "{}"))
    out["_usd"], out["_model"] = mktbudget.cost(r.model, r.usage), r.model
    return out


THUMB, ASK = thumb, ask      # тесты подменяют


def rate(conn, ids: list[int]) -> int:
    """Арт-директор смотрит кадры без оценки. Возвращает, сколько оценил. Кончился бюджет Threads — молча стоп."""
    from .mediatag import _jpeg
    done = 0
    for f in conn.execute("""SELECT id, drive_id, mime, size FROM files WHERE id = ANY(%s) AND drive_id IS NOT NULL
                             AND NOT coalesce(ai_tags, '{}'::jsonb) ? 'beauty'""", (ids,)).fetchall():
        if not mktbudget.can(conn, "threads_beauty"):
            break
        try:
            data = THUMB(f)
            img = _jpeg(data) if data else None
            if not img:
                continue
            a = ASK(img)
        except Exception:  # noqa: BLE001 — один кадр не ломает отбор
            continue
        b = max(1, min(10, int(a.get("beauty") or 1)))
        conn.execute("UPDATE files SET ai_tags = coalesce(ai_tags, '{}'::jsonb) || %s WHERE id=%s",
                     (Jsonb({"beauty": b, "art_kind": a.get("art_kind"), "beauty_why": (a.get("why") or "")[:160]}), f["id"]))
        mktbudget.record(conn, "threads_beauty", a.get("_usd", 0), None, a.get("_model"))
        done += 1
    return done


# Пост был в Threads или HEAD его удалил/вернул — кадр израсходован. «Собрать заново» — нет: те кадры никто не видел в ленте.
SPENT = "m.channel='threads' AND (m.status<>'cancelled' OR m.review_note IS DISTINCT FROM 'пересобрано')"


def _pool(conn, oids: list[int] | None, skip: set[int], rated: bool, limit: int) -> list[dict]:
    obj = "AND f.object_id = ANY(%(oids)s)" if oids else ""
    cond = ("(f.ai_tags->>'beauty')::int >= %(min)s AND f.ai_tags->>'art_kind' = 'готовая работа'" if rated
            else "NOT f.ai_tags ? 'beauty'")
    return conn.execute(f"""SELECT f.id, f.object_id FROM files f JOIN objects o ON o.id=f.object_id
                            WHERE {HARD} {obj} AND {cond} AND o.publish_ok IS DISTINCT FROM false
                              AND NOT (f.id = ANY(%(skip)s))
                              AND NOT EXISTS (SELECT 1 FROM mkt_posts m WHERE {SPENT}
                                              AND f.id = ANY(m.file_ids) AND m.plan_date >= current_date - %(days)s)
                            ORDER BY (f.review = 'approved') DESC, coalesce((f.ai_tags->>'beauty')::int, 0) DESC,
                                     coalesce((f.ai_tags->>'nice')::int, 0) DESC, random()
                            LIMIT %(lim)s""",
                        {"oids": oids or [], "min": BEAUTY_MIN, "skip": list(skip) or [0], "days": REUSE_DAYS, "lim": limit}).fetchall()


def pick(conn, n: int, skip: set[int] | None = None, oids: list[int] | None = None) -> list[int]:
    """n красивых кадров готовых работ: разные объекты, кадры HEAD из «Продакшна» первыми. Не хватает оценённых —
    досматриваем до RATE_IN_PICK новых. Красивых нет — пусто (лучше пост без фото, чем «фаршмак»)."""
    skip = skip or set()
    def chosen():
        out, seen = [], set()
        for r in _pool(conn, oids, skip, True, 200):
            if oids and len(oids) == 1 or r["object_id"] not in seen:   # один объект — можно несколько кадров с него
                out.append(r)
                seen.add(r["object_id"])
        if n > 1 and oids and len(oids) == 1:                   # серия с одного объекта — без одинаковых кадров (HEAD 29.12)
            return distinct(conn, [r["id"] for r in out[:SERIES]])[:n]
        top = [r["id"] for r in out[: max(n * 3, n)]]
        random.shuffle(top)                                     # не одни и те же лучшие каждую неделю
        return top[:n]
    got = chosen()
    if len(got) < n:
        fresh = [r["id"] for r in _pool(conn, oids, skip, False, RATE_IN_PICK)]
        if fresh and rate(conn, fresh):
            got = chosen()
    return got


def run(limit: int = RATE_PER_RUN) -> dict:
    """Ежечасно после автометок: арт-директор заранее смотрит новые кадры-кандидаты, чтобы сборка недели не ждала."""
    with db.pool.connection() as conn:
        ids = [r["id"] for r in _pool(conn, None, set(), False, limit)]
        return {"rated": rate(conn, ids) if ids else 0, "left": conn.execute(
            f"SELECT count(*) AS c FROM files f JOIN objects o ON o.id=f.object_id WHERE {HARD} AND NOT f.ai_tags ? %(b)s", {"b": "beauty"}).fetchone()["c"]}


def images(conn, fids: list[int]) -> dict[int, str]:
    """{id: jpeg base64} превью кадров; не открылось — кадра в ответе нет."""
    from .mediatag import _jpeg
    out = {}
    for f in conn.execute("SELECT id, drive_id, mime, size FROM files WHERE id = ANY(%s) AND drive_id IS NOT NULL", (fids,)).fetchall():
        try:
            data = THUMB(f)
            img = _jpeg(data) if data else None
        except Exception:  # noqa: BLE001 — Диск не отдал один кадр
            img = None
        if img:
            out[f["id"]] = img
    return out


def image_block(b64: str) -> dict:
    return {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": b64}}


def _prints(conn, fids: list[int]) -> dict[int, int]:
    """Отпечатки кадров (files.ai_tags.dh): считаем один раз по превью."""
    import base64
    import io

    from PIL import Image

    from .photocheck import dhash
    out = {r["id"]: int(r["dh"]) for r in conn.execute(
        "SELECT id, ai_tags->>'dh' AS dh FROM files WHERE id = ANY(%s) AND ai_tags ? 'dh'", (fids,))}
    for i, b in images(conn, [i for i in fids if i not in out]).items():
        out[i] = dhash(Image.open(io.BytesIO(base64.b64decode(b))))
        conn.execute("UPDATE files SET ai_tags = coalesce(ai_tags, '{}'::jsonb) || %s WHERE id=%s", (Jsonb({"dh": str(out[i])}), i))
    return out


def near(a: int, b: int) -> bool:
    return ((a ^ b) & ((1 << 64) - 1)).bit_count() <= NEAR


DIFF_SCHEMA = {"type": "object", "properties": {"keep": {"type": "array", "items": {"type": "integer"}}}, "required": ["keep"], "additionalProperties": False}
DIFF_SYSTEM = """Ты фоторедактор. Тебе показывают кадры одного объекта студии росписи, они пронумерованы и идут от лучшего к худшему.
Выбери кадры для карусели так, чтобы каждый следующий показывал НОВОЕ: другую стену, другой рисунок, крупную деталь или общий вид всего
помещения. Одна и та же стена с тем же рисунком, снятая чуть левее, правее, ближе, светлее или иначе обрезанная, — это ПОВТОР:
оставь только один, лучший. Сомневаешься — считай повтором. keep — номера оставленных кадров, лучший первым, не больше трёх.
Все кадры одинаковые — в keep ровно один номер."""


def differ(conn, imgs: list[str]) -> list[int]:
    """Глаза (Sonnet): какие из кадров объекта действительно разные. Возвращает индексы. Нет бюджета или ошибка — только первый."""
    from . import ai
    if not mktbudget.can(conn, "threads_check"):
        return [0]
    content = [x for n, b in enumerate(imgs) for x in ({"type": "text", "text": f"Кадр {n}"}, image_block(b))]
    r = ai.client(timeout=90).messages.create(
        model=ai.model("mktbeauty"), max_tokens=2000,
        output_config={"effort": "low", "format": {"type": "json_schema", "schema": DIFF_SCHEMA}},
        system=[{"type": "text", "text": DIFF_SYSTEM, "cache_control": {"type": "ephemeral"}}],
        messages=[{"role": "user", "content": content}])
    mktbudget.record(conn, "threads_check", mktbudget.cost(r.model, r.usage), None, r.model)
    if r.stop_reason != "end_turn":
        return [0]
    return json.loads(next((b.text for b in r.content if b.type == "text"), "{}")).get("keep") or [0]


DIFFER = differ      # тесты подменяют


def distinct(conn, ids: list[int], used: list[int] = ()) -> list[int]:
    """Кадры одного объекта без повторов, до 3, порядок — от лучшего. used — отпечатки того, что уже было в Threads.
    Не смогли сравнить — оставляем один кадр: лучше одно фото, чем три одинаковых."""
    prints = _prints(conn, ids)
    out = []
    for i in ids:
        h = prints.get(i)
        if h is not None and (any(near(h, u) for u in used) or any(near(h, prints[o]) for o in out if o in prints)):
            continue
        out.append(i)
    if len(out) < 2:
        return out
    imgs = images(conn, out)
    seen = [i for i in out if i in imgs]
    if len(seen) < 2:
        return out[:1]
    try:
        keep = DIFFER(conn, [imgs[i] for i in seen])
    except Exception:  # noqa: BLE001
        keep = [0]
    return [seen[k] for k in dict.fromkeys(keep) if 0 <= k < len(seen)][:3] or seen[:1]


def bank(conn, n: int = 18, skip: set[int] | None = None) -> list[dict]:
    """Фото-банк недели (HEAD 07.12: «текст не совпадает с фото»): сначала выбираем красивые кадры, потом агент пишет посты
    ОТ них. До 3 РАЗНЫХ кадров с объекта (HEAD 29.12), разные объекты, кадры HEAD из «Продакшна» первыми. Мало оценённых — досматриваем.
    Объекты, которые недавно были в Threads, — в конец очереди: только если новых не хватает."""
    skip = skip or set()
    pool = _pool(conn, None, skip, True, 300)
    if len(pool) < n * 2:
        fresh = [r["id"] for r in _pool(conn, None, skip, False, 40)]
        if fresh and rate(conn, fresh):
            pool = _pool(conn, None, skip, True, 300)
    recent = {r["object_id"] for r in conn.execute(
        f"""SELECT DISTINCT f.object_id FROM mkt_posts m JOIN files f ON f.id = ANY(m.file_ids)
            WHERE {SPENT} AND m.plan_date >= current_date - %s""", (OBJ_DAYS,))}
    was = [r["id"] for r in conn.execute(
        f"""SELECT DISTINCT f.id FROM mkt_posts m JOIN files f ON f.id = ANY(m.file_ids)
            WHERE {SPENT} AND m.plan_date >= current_date - %s AND f.mime LIKE 'image/%%'""", (REUSE_DAYS,))]
    used = list(_prints(conn, was).values())
    groups: dict[int, list[int]] = {}
    for r in pool:                                   # порядок: кадры HEAD, красота, случай
        g = groups.setdefault(r["object_id"], [])
        if len(g) < SERIES:
            g.append(r["id"])
    order = sorted(groups, key=lambda o: o in recent)     # sorted устойчив: внутри — прежний порядок
    ids: list[int] = []
    for o in order:
        if len(ids) >= n:
            break
        ids += distinct(conn, groups[o], used)
    info = {r["id"]: r for r in conn.execute("""SELECT f.id, f.object_id, o.title, o.city, f.ai_tags->>'desc' AS descr,
                                                       f.ai_tags->>'beauty_why' AS why
                                                FROM files f JOIN objects o ON o.id=f.object_id WHERE f.id = ANY(%s)""", (ids,))}
    return [info[i] for i in ids[:n]]


CHECK_SCHEMA = {"type": "object", "properties": {"match": {"type": "boolean"}, "why": {"type": "string"}},
                "required": ["match", "why"], "additionalProperties": False}
CHECK_SYSTEM = """Ты редактор Threads студии росписи стен ARTGAME. Тебе показывают фото поста и его текст.
Проверь: текст говорит о том, что видно на фото? Если текст про эскиз, а на фото готовая стена; про коридор, а на фото фасад;
про конкретный объект или город, а на фото другое; про «слева/справа» или «второй кадр», а такого кадра нет — это НЕ совпадает.
match=true — совпадает, why пусто. match=false — why: одной фразой, что именно в тексте не так. Сам текст не переписывай."""


def check(conn, text: str, fids: list[int]) -> dict:
    """Проверка «текст ↔ фото» вторыми глазами (Sonnet): {match, why}. Переписывает не она, а автор текста — самая сильная модель
    (HEAD 29.12). Ошибка или нет бюджета — {match: None}."""
    from . import ai
    imgs = images(conn, fids) if mktbudget.can(conn, "threads_check") else {}
    if not imgs:
        return {"match": None, "why": ""}
    r = ai.client(timeout=90).messages.create(
        model=ai.model("mktbeauty"), max_tokens=2000,
        output_config={"effort": "low", "format": {"type": "json_schema", "schema": CHECK_SCHEMA}},
        system=[{"type": "text", "text": CHECK_SYSTEM, "cache_control": {"type": "ephemeral"}}],
        messages=[{"role": "user", "content": [image_block(imgs[i]) for i in fids if i in imgs] + [{"type": "text", "text": "Текст поста:\n" + text}]}])
    mktbudget.record(conn, "threads_check", mktbudget.cost(r.model, r.usage), None, r.model)
    if r.stop_reason != "end_turn":
        return {"match": None, "why": ""}
    return json.loads(next((b.text for b in r.content if b.type == "text"), "{}"))


CHECK = check        # тесты подменяют
