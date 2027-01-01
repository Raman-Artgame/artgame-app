"""Постоянные рубрики «Идей» и генератор сценариев (HEAD 03.12.2026).

HEAD: «в идеях ещё продумать полноценно рубрики разные перманентно и добавить генераторы сценариев». Рубрика (`mkt_series`)
привязана к человеку в кадре: Раман — основатель и экспертность, Ангелина — лицо ARTGAME, Куаныш — казахский и т. д.
Генератор: выбрали рубрику, человека и (по желанию) объект → Claude пишет сценарий рилс: зацепка на 3 секунды, кадры,
текст в кадре, звук, призыв. Сохраняется обычной идеей (черновик → «На утверждение» → HEAD → «В съёмку»).
Модель — ai.model.scenario в «Значениях» (по умолчанию Opus 5.5, HEAD 03.12: «тренды и сценарии на опусе», «чтобы шлак не снимали»). Перед сценарием модель
читает выжимку Книги бренда (brand_brief.md): голос, нейрослоп, шот-лист, пять столпов. Цен и обещаний клиенту не пишет.
"""
import json
from pathlib import Path

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from pydantic import BaseModel, Field

from . import db, mktbudget
from .marketing import IDEA_JOBS, _job, _mkt
from .work import active

router = APIRouter(prefix="/api")

CONCEPT = {
    "type": "object",
    "properties": {"title": {"type": "string"}, "idea": {"type": "string"}, "hook": {"type": "string"},
                   "format": {"type": "string"}, "score": {"type": "integer"}, "weak": {"type": "string"}},
    "required": ["title", "idea", "hook", "format", "score", "weak"],
    "additionalProperties": False,
}
SCHEMA = {
    "type": "object",
    "properties": {
        "concepts": {"type": "array", "items": CONCEPT},      # HEAD 07.12 «такое себе»: сначала 3 разные задумки, честная оценка
        "best": {"type": "integer"},
        "title": {"type": "string"},
        "hook": {"type": "string"},
        "shots": {"type": "array", "items": {"type": "string"}},
        "on_screen": {"type": "string"},
        "voice": {"type": "string"},
        "sound": {"type": "string"},
        "cta": {"type": "string"},
        "tips": {"type": "string"},
        "pillar": {"type": "string", "enum": ["Работы", "Экспертность", "Закулисье", "Продажа", "Вовлечение"]},
        "why": {"type": "string"},
    },
    "required": ["concepts", "best", "title", "hook", "shots", "on_screen", "voice", "sound", "cta", "tips", "pillar", "why"],
    "additionalProperties": False,
}
BRAND = (Path(__file__).with_name("brand_brief.md")).read_text(encoding="utf-8")
SYSTEM = """Ты креативный продюсер ARTGAME (художественная роспись стен, Казахстан). Пишешь сценарии вертикальных рилс 15–40 с.
Планка (HEAD): «стильно и кайфово», уровень брендов с сильной подачей. Обычный агентский сценарий («показываем процесс,
до/после, призыв подписаться») — провал: HEAD такое возвращает.

КАК РАБОТАТЬ
1. Придумай 3 РАЗНЫЕ задумки (concepts) — разные форматы, не вариации одной. Для каждой: title, idea (суть в 1–2 фразах:
   что зритель увидит и почему досмотрит), hook (первые 1–2 секунды дословно: кадр + фраза/текст), format (из списка ниже
   или свой), score 1–10 по критериям, weak (честно: чем задумка слабее, чем могла бы быть).
2. Критерии оценки: (а) хук останавливает палец за 1 с — вопрос, конфликт, неожиданный кадр, обещание результата;
   (б) есть напряжение и развязка — зритель ждёт, чем кончится; (в) это мог снять только ARTGAME, а не любая студия;
   (г) снимается одним выездом на телефон; (д) хочется переслать другу или сохранить. Банальщина — максимум 5.
3. best — номер самой сильной (0, 1 или 2). Её распиши полностью. Если все слабее 8 — переделай задумку, прежде чем писать.

ФОРМАТЫ, КОТОРЫЕ РАБОТАЮТ (бери как основу, не как шаблон)
- «Угадай, что будет»: старт с пустой/убитой стены и вопроса зрителю, ответ — в последнем кадре.
- Обратный отсчёт / таймлапс с ритмом под бит, где каждый удар — новый слой.
- «Ошибка, которую делают все»: эксперт за 3 фразы разбирает частую ошибку заказчиков.
- Реакция: заказчик/прохожий/ребёнок впервые видит стену — честная эмоция крупно.
- POV: «ты художник ARTGAME и тебе дали стену 40 м² за 3 дня» — от первого лица, кадры руками.
- Деталь → общий план: 5 с макро (мазок, фактура, капля), резкий отъезд на всю стену.
- Миф/правда, «сколько это стоит и почему» (без цифр цен), «что внутри банки краски».
- Мини-история человека: один человек, одна мысль, один кадр результата.
- Тренд-звук + неожиданная подача (обыграть популярный формат, но под роспись).

ПРАВИЛА
- Никаких цен, скидок и обещаний сроков. Факты — только из данных ниже; нет факта — место «[м²]», «[дней]».
- Людей называй по имени. Кадры конкретные: что в кадре, как движется камера, сколько секунд.
- Реплики живые, разговорные, как человек говорит, а не как пресс-релиз. Без «не просто X, а Y», без троек прилагательных,
  без «погрузитесь», «уникальный», «атмосфера», «преобразить пространство», «вдохнуть жизнь».
- Текст в кадре — до 7 слов на плашку. Призыв — не «пишите в директ», а действие под задумку (сохрани, угадай в комментах…).
- Если язык рубрики казахский — реплики и текст в кадре на казахском, рядом русский перевод в скобках.

ОТВЕТ — JSON: concepts, best, и для лучшей: title (до 60 знаков), hook, shots (4–7 кадров: «0–2 с: …»),
on_screen (тексты в кадре по порядку), voice (что говорит человек, дословно; если без голоса — «без голоса»),
sound (звук или тип трека), cta, tips (2–3 совета снимающему), pillar, why (почему это узнаётся как ARTGAME).

ПРИМЕР УРОВНЯ (не копировать):
title: «Стена, которую все проходили мимо» · hook: 0–1 с — серая бетонная стена подъезда, голос Ангелины: «Этой стене
40 лет. Через три дня здесь будут фотографироваться». · дальше: 3 кадра процесса под нарастающий бит, на каждый удар —
скачок дней «день 1 / день 2 / день 3», последний кадр — соседка останавливается и фотографирует стену. cta: «Какую стену
в своём городе ты бы отдал нам? Пиши в комменты».

КНИГА БРЕНДА (выжимка):
""" + BRAND


def _client():
    from . import ai
    return ai


def generate(ctx: str) -> dict:
    """Один вызов Claude. Тесты подменяют GENERATE."""
    ai = _client()
    r = ai.client(timeout=300).messages.create(
        model=ai.model("scenario"), max_tokens=16000, thinking={"type": "adaptive"},
        output_config={"format": {"type": "json_schema", "schema": SCHEMA}},
        system=[{"type": "text", "text": SYSTEM, "cache_control": {"type": "ephemeral"}}],
        messages=[{"role": "user", "content": ctx}],
    )
    if r.stop_reason == "refusal":
        raise RuntimeError("ИИ отказался писать сценарий")
    out = json.loads(next((b.text for b in r.content if b.type == "text"), "{}"))
    out["_usd"], out["_model"] = mktbudget.cost(r.model, r.usage), r.model
    return out


GENERATE = generate


def as_text(s: dict) -> str:
    """Сценарий одним текстом — так он ляжет в идею, в папку съёмки и человеку в бот."""
    shots = "\n".join(f"{i}. {x}" for i, x in enumerate(s.get("shots") or [], 1))
    voice = f"Говорит: {s['voice']}\n" if s.get("voice") and s["voice"] != "без голоса" else ""
    return (f"Зацепка: {s.get('hook', '')}\n\nКадры:\n{shots}\n\n{voice}Текст в кадре: {s.get('on_screen', '')}\n"
            f"Звук: {s.get('sound', '')}\nПризыв: {s.get('cta', '')}\n\nСоветы: {s.get('tips', '')}"
            + (f"\n\nСтолп: {s['pillar']}. {s.get('why', '')}" if s.get("pillar") else "")).strip()


@router.get("/mkt/series")
def series(p: dict = Depends(active)):
    _mkt(p)
    with db.pool.connection() as conn:
        rows = conn.execute("""SELECT s.*, pe.full_name AS person,
                                      (SELECT count(*) FROM mkt_ideas i WHERE i.series_id=s.id AND i.status NOT IN ('dropped','rejected')) AS ideas
                               FROM mkt_series s LEFT JOIN people pe ON pe.id=s.person_id WHERE s.active ORDER BY s.sort, s.id""").fetchall()
        people = conn.execute("""SELECT id, full_name, on_camera FROM people WHERE status='active'
                                 ORDER BY on_camera IS NULL, full_name""").fetchall()
        bud = mktbudget.state(conn)
    return {"items": rows, "people": people, "head": p["role_code"] == "head", "budget": bud}


class SeriesIn(BaseModel):
    person_id: int | None = None
    about: str | None = Field(default=None, max_length=1000)
    on_camera: str | None = Field(default=None, max_length=200)


@router.post("/mkt/series/{sid}")
def series_set(sid: int, b: SeriesIn, p: dict = Depends(active)):
    """HEAD: кто в кадре у рубрики и его «роль в кадре»."""
    if p["role_code"] != "head":
        raise HTTPException(403, "рубрики меняет HEAD")
    with db.pool.connection() as conn, conn.transaction():
        s = conn.execute("SELECT * FROM mkt_series WHERE id=%s", (sid,)).fetchone()
        if not s:
            raise HTTPException(404)
        conn.execute("UPDATE mkt_series SET person_id=%s, about=coalesce(%s, about) WHERE id=%s", (b.person_id, b.about, sid))
        if b.person_id and b.on_camera is not None:
            conn.execute("UPDATE people SET on_camera=%s WHERE id=%s", (b.on_camera.strip() or None, b.person_id))
        db.audit(conn, p["id"], "mkt_series_set", "mkt_series", sid, b.model_dump())
    return {"ok": True}


def _facts(conn, oid: int) -> str:
    """Реальные факты объекта для сценария: площадь и дни по сменам, сколько людей, что на фото. Без цен."""
    f = conn.execute("""SELECT round(sum(area_m2)) AS m2, count(DISTINCT started_at::date) AS days, count(DISTINCT person_id) AS crew
                        FROM shifts WHERE object_id=%s AND status='approved'""", (oid,)).fetchone()
    kinds = [r["k"] for r in conn.execute("""SELECT ai_tags->>'art_kind' AS k, count(*) FROM files
                                             WHERE object_id=%s AND ai_tags ? 'art_kind' GROUP BY 1 ORDER BY 2 DESC LIMIT 3""", (oid,))]
    notes = [r["note"] for r in conn.execute("""SELECT note FROM shifts WHERE object_id=%s AND status='approved' AND length(note) > 15
                                                ORDER BY started_at LIMIT 4""", (oid,))]
    out = []
    if f and f["m2"]:
        out.append(f"расписано ~{f['m2']} м²")
    if f and f["days"]:
        out.append(f"{f['days']} рабочих дней, художников {f['crew']}")
    if kinds:
        out.append("на фото: " + ", ".join(kinds))
    if notes:
        out.append("из отчётов смен: " + " / ".join(n[:120] for n in notes))
    return "; ".join(out)


class GenIn(BaseModel):
    series_id: int
    person_id: int | None = None
    object_id: int | None = None
    hint: str | None = Field(default=None, max_length=500)   # «про зимнюю роспись», «ответ на вопрос клиента»
    seen: list[str] = Field(default_factory=list, max_length=10)   # «Ещё вариант»: уже предложенные названия — не повторять
    nope: str | None = Field(default=None, max_length=300)   # «👎 Не то»: что не понравилось в прошлом варианте
    bg: bool = False          # HEAD 07.12 «нажимал, а он нигде не появлялся»: экран не ждёт ответа Opus, а спрашивает готовность


def _job_put(key: str, val: dict):
    with db.pool.connection() as conn:
        conn.execute("INSERT INTO mkt_settings (key, value) VALUES (%s,%s) ON CONFLICT (key) DO UPDATE SET value=EXCLUDED.value",
                     ("scn:" + key, json.dumps(val, ensure_ascii=False, default=str)))


def _bg(job: str, b: GenIn, p: dict):
    """Сценарий в фоне: готовый сразу ложится в «Идеи» черновиком — не теряется, даже если экран закрыли."""
    try:
        out = gen(b.model_copy(update={"bg": False}), p)
        with db.pool.connection() as conn:
            r = conn.execute("""INSERT INTO mkt_ideas (title, text, kind, object_id, series_id, person_id, status, author_id)
                                VALUES (%s,%s,'reels',%s,%s,%s,'new',%s) RETURNING id""",
                             ((out.get("title") or "Сценарий")[:200], out["text"], out.get("object_id"), out.get("series_id"), out.get("person_id"), p["id"])).fetchone()
            db.audit(conn, p["id"], "mkt_idea_save", "mkt_ideas", r["id"], {"title": out.get("title"), "status": "new", "auto": True})
        _job_put(job, {"status": "done", **out, "idea_id": r["id"]})
    except HTTPException as e:
        _job_put(job, {"status": "error", "error": str(e.detail)})
    except Exception as e:  # noqa: BLE001
        _job_put(job, {"status": "error", "error": f"генератор недоступен: {type(e).__name__}"})


@router.get("/mkt/scenario/{job}")
def gen_status(job: str, p: dict = Depends(active)):
    _job(p, IDEA_JOBS, "идеи")
    with db.pool.connection() as conn:
        r = conn.execute("SELECT value FROM mkt_settings WHERE key=%s", ("scn:" + job,)).fetchone()
    if not r:
        raise HTTPException(404, "нет такой задачи")
    return json.loads(r["value"])


@router.post("/mkt/scenario")
def gen(b: GenIn, p: dict = Depends(active), bg: BackgroundTasks = None):
    _job(p, IDEA_JOBS, "идеи")
    if b.bg and bg is not None:
        import secrets
        job = secrets.token_hex(8)
        _job_put(job, {"status": "running"})
        bg.add_task(_bg, job, b, p)
        return {"job": job}
    with db.pool.connection() as conn:
        mktbudget.need(conn, "scenario")
        s = conn.execute("SELECT * FROM mkt_series WHERE id=%s AND active", (b.series_id,)).fetchone()
        if not s:
            raise HTTPException(404, "нет такой рубрики")
        pid = b.person_id or s["person_id"]
        who = conn.execute("SELECT full_name, on_camera FROM people WHERE id=%s", (pid,)).fetchone() if pid else None
        obj = conn.execute("SELECT id, title, city FROM objects WHERE id=%s", (b.object_id,)).fetchone() if b.object_id else None
        facts = _facts(conn, obj["id"]) if obj else ""
        trends = [f"{r['title']} — {r['adapt'] or ''}" for r in conn.execute(
            """SELECT title, adapt FROM mkt_trends WHERE status IN ('like','taken') ORDER BY id DESC LIMIT 5""")]
        # учимся на решениях HEAD: что он утвердил и что вернул в этой рубрике
        liked = [r["title"] for r in conn.execute("""SELECT title FROM mkt_ideas WHERE series_id=%s AND status IN ('approved','work','done')
                                                     ORDER BY updated_at DESC LIMIT 8""", (s["id"],))]
        nope = [r["title"] + (f" (причина: {r['review_note']})" if r.get("review_note") else "") for r in conn.execute(
            """SELECT title, review_note FROM mkt_ideas WHERE series_id=%s AND status IN ('rejected','dropped')
               ORDER BY updated_at DESC LIMIT 5""", (s["id"],))]
    ctx = [f"Рубрика: «{s['title']}» — {s['about']}", f"Язык: {'казахский' if s['lang'] == 'kz' else 'русский'}"]
    if who:
        ctx.append(f"В кадре: {who['full_name']}" + (f" ({who['on_camera']})" if who["on_camera"] else ""))
    elif s["person_hint"]:
        ctx.append(f"В кадре: {s['person_hint']}")
    if obj:
        ctx.append(f"Объект: {obj['title']}, {obj['city'] or ''}")
        if facts:
            ctx.append("Факты объекта (из смен и фото): " + facts)
    else:
        ctx.append("Место: не на объекте — студия, мастерская, улица или фотостудия (выбери сам, что лучше подходит)")
    if b.hint:
        ctx.append(f"Пожелание: {b.hint}")
    if trends:
        ctx.append("Тренды, которые понравились HEAD (можно опереться на формат): " + "; ".join(trends))
    if liked:
        ctx.append("HEAD утверждал в этой рубрике (держись этого уровня, но не повторяй): " + "; ".join(liked))
    if nope:
        ctx.append("HEAD отклонял (так не надо): " + "; ".join(nope))
    if b.seen:
        ctx.append("Уже предложено, нужен другой вариант: " + "; ".join(b.seen))
    if b.nope:
        ctx.append(f"Прошлый вариант не понравился: {b.nope}. Учти и сделай заметно лучше.")
    try:
        out = GENERATE("\n".join(ctx))
    except Exception as e:  # noqa: BLE001 — нет ключа или сеть: экран покажет понятную причину
        raise HTTPException(502, f"генератор недоступен: {type(e).__name__}")
    with db.pool.connection() as conn:
        db.audit(conn, p["id"], "mkt_idea_generate", "mkt_series", s["id"], {"object_id": b.object_id, "person_id": pid, "title": out.get("title")})
        mktbudget.record(conn, "scenario", out.pop("_usd", 0), p["id"], out.pop("_model", None))
        bud = mktbudget.state(conn)
    return {**out, "text": as_text(out), "series_id": s["id"], "person_id": pid, "object_id": b.object_id, "budget": bud}
