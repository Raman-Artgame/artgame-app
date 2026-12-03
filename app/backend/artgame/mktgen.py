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

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from . import db, mktbudget
from .marketing import IDEA_JOBS, _job, _mkt
from .work import active

router = APIRouter(prefix="/api")

SCHEMA = {
    "type": "object",
    "properties": {
        "title": {"type": "string"},
        "hook": {"type": "string"},
        "shots": {"type": "array", "items": {"type": "string"}},
        "on_screen": {"type": "string"},
        "sound": {"type": "string"},
        "cta": {"type": "string"},
        "tips": {"type": "string"},
        "pillar": {"type": "string", "enum": ["Работы", "Экспертность", "Закулисье", "Продажа", "Вовлечение"]},
        "why": {"type": "string"},
    },
    "required": ["title", "hook", "shots", "on_screen", "sound", "cta", "tips", "pillar", "why"],
    "additionalProperties": False,
}
BRAND = (Path(__file__).with_name("brand_brief.md")).read_text(encoding="utf-8")
SYSTEM = """Ты креативный продюсер ARTGAME. Пишешь сценарии коротких вертикальных видео (рилс 15–45 с) для Instagram.
Планка: стильно, живо, «кайфово» — уровень брендов с сильной подачей, а не шаблон агентства. Сценарий снимается на телефон
за один выезд нашей командой и проходит тест публикации из Книги бренда ниже. Если идея слабая или похожа на любой другой
бренд — выбрось её и придумай сильнее: лучше одна точная находка, чем пять общих слов.
Правила: никаких цен, скидок и обещаний сроков; не выдумывай факты про объект (если факта нет — оставь место «[м², дни]»);
людей называй по имени; текст в кадре — короткий; фразы из списка нейрослопа запрещены.
Если язык рубрики казахский — реплики и текст в кадре на казахском, рядом русский перевод в скобках.
Ответ — JSON: title (название до 60 знаков), hook (что происходит и звучит в первые 2–3 секунды), shots (4–7 кадров: «0–3 с: …»),
on_screen (текст в кадре), sound (звук: голос, звук процесса или тип трека), cta (призыв в конце, без «пишите в директ»),
tips (2–3 совета снимающему по шот-листу), pillar (столп контента), why (одна фраза: почему это узнаётся как ARTGAME).

КНИГА БРЕНДА (выжимка):
""" + BRAND


def _client():
    from . import ai
    return ai


def generate(ctx: str) -> dict:
    """Один вызов Claude. Тесты подменяют GENERATE."""
    ai = _client()
    r = ai.client(timeout=150).messages.create(
        model=ai.model("scenario"), max_tokens=8000,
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
    return (f"Зацепка: {s.get('hook', '')}\n\nКадры:\n{shots}\n\nТекст в кадре: {s.get('on_screen', '')}\n"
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


class GenIn(BaseModel):
    series_id: int
    person_id: int | None = None
    object_id: int | None = None
    hint: str | None = Field(default=None, max_length=500)   # «про зимнюю роспись», «ответ на вопрос клиента»
    seen: list[str] = Field(default_factory=list, max_length=10)   # «Ещё вариант»: уже предложенные названия — не повторять
    nope: str | None = Field(default=None, max_length=300)   # «👎 Не то»: что не понравилось в прошлом варианте


@router.post("/mkt/scenario")
def gen(b: GenIn, p: dict = Depends(active)):
    _job(p, IDEA_JOBS, "идеи")
    with db.pool.connection() as conn:
        mktbudget.need(conn, "scenario")
        s = conn.execute("SELECT * FROM mkt_series WHERE id=%s AND active", (b.series_id,)).fetchone()
        if not s:
            raise HTTPException(404, "нет такой рубрики")
        pid = b.person_id or s["person_id"]
        who = conn.execute("SELECT full_name, on_camera FROM people WHERE id=%s", (pid,)).fetchone() if pid else None
        obj = conn.execute("SELECT id, title, city FROM objects WHERE id=%s", (b.object_id,)).fetchone() if b.object_id else None
        # учимся на решениях HEAD: что он утвердил и что вернул в этой рубрике
        liked = [r["title"] for r in conn.execute("""SELECT title FROM mkt_ideas WHERE series_id=%s AND status IN ('approved','work','done')
                                                     ORDER BY updated_at DESC LIMIT 8""", (s["id"],))]
        nope = [r["title"] for r in conn.execute("""SELECT title FROM mkt_ideas WHERE series_id=%s AND status IN ('rejected','dropped')
                                                    ORDER BY updated_at DESC LIMIT 5""", (s["id"],))]
    ctx = [f"Рубрика: «{s['title']}» — {s['about']}", f"Язык: {'казахский' if s['lang'] == 'kz' else 'русский'}"]
    if who:
        ctx.append(f"В кадре: {who['full_name']}" + (f" ({who['on_camera']})" if who["on_camera"] else ""))
    elif s["person_hint"]:
        ctx.append(f"В кадре: {s['person_hint']}")
    if obj:
        ctx.append(f"Объект: №{obj['id']} {obj['title']}, {obj['city'] or ''}")
    else:
        ctx.append("Место: не на объекте — студия, мастерская, улица или фотостудия (выбери сам, что лучше подходит)")
    if b.hint:
        ctx.append(f"Пожелание: {b.hint}")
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
