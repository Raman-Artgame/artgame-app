"""«✨ Подсказать» в редакторе сторис (HEAD 03.12.2026: «давай кнопку подсказать тоже сделаем»).

Фото уже в кадре → Haiku смотрит на него вместе с выжимкой Книги бренда и списком пака: какую рамку взять, какие 1–2
элемента поставить (до трёх стикеров на кадр), короткий текст в голосе бренда, шрифт и цвет. Редактор сам ставит
предложенное слоями — всё можно подвинуть, убрать или переписать. Цен и обещаний не пишет. Считается в общем бюджете
ИИ маркетинга (mktbudget, 15 $ в месяц): одна подсказка ≈ 0,002 $.
"""
import json

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from . import db, mktbudget
from .marketing import _mkt
from .mktgen import BRAND
from .work import active

router = APIRouter(prefix="/api")

SCHEMA = {
    "type": "object",
    "properties": {
        "frame": {"type": "string"},                                   # id рамки или ""
        "elements": {"type": "array", "items": {"type": "string"}},    # id элементов, 0–2
        "text": {"type": "string"},                                    # 2–6 слов, можно две строки через \n
        "font": {"type": "string", "enum": ["compacta", "onest", "script"]},
        "color": {"type": "string", "enum": ["#FFFFFF", "#0D0B0C", "#E60041"]},
        "place": {"type": "string", "enum": ["top", "middle", "bottom"]},
        "why": {"type": "string"},
    },
    "required": ["frame", "elements", "text", "font", "color", "place", "why"],
    "additionalProperties": False,
}
SYSTEM = """Ты дизайнер сторис ARTGAME. Смотришь на фото и собираешь сторис 9:16 из пака бренда.
Правила: главный герой — работа на фото, её не закрывать; один главный акцент и до двух мелких; не больше двух элементов;
регистр «чистый» (кейс, B2B, интерьер) или «уличный» (граффити, спорт, HoReCa, процесс) — не смешивать.
Текст: 2–6 слов, факт или живая фраза мастера, без нейрослопа, без цен, скидок и сроков, без эмодзи. Если на фото процесс —
можно «В процессе», город или техника; если готово — факт или короткая реакция. Не выдумывай цифры: нет факта — не пиши цифру.
Шрифт: compacta — заголовок капсом (уличный), onest — спокойный текст (чистый), script — рукописная приписка.
Цвет: белый на тёмном фото, чёрный на светлом, малиновый — только акцент. place — где текст не закроет работу.
frame — id рамки из списка или "" (без рамки, если фото само сильное). elements — id из списка, только если усиливают.
why — одна фраза, почему так.

КНИГА БРЕНДА (выжимка):
""" + BRAND


class SuggestIn(BaseModel):
    image: str = Field(max_length=900_000)                 # jpeg base64 без префикса, редактор ужимает до 768 px
    frames: list[dict] = Field(default_factory=list, max_length=60)     # [{id, title}]
    elements: list[dict] = Field(default_factory=list, max_length=400)
    hint: str | None = Field(default=None, max_length=300)


def ask(b: SuggestIn) -> dict:
    from . import ai
    lst = lambda xs: "; ".join(f"{x.get('id')} — {x.get('title')}" for x in xs)[:9000]  # noqa: E731
    r = ai.client(timeout=60).messages.create(
        model=ai.model("storyhint"), max_tokens=800,
        output_config={"effort": "low", "format": {"type": "json_schema", "schema": SCHEMA}},
        system=[{"type": "text", "text": SYSTEM, "cache_control": {"type": "ephemeral"}}],
        messages=[{"role": "user", "content": [
            {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": b.image}},
            {"type": "text", "text": f"Рамки: {lst(b.frames) or 'нет'}\nЭлементы: {lst(b.elements)}"
                                     + (f"\nПожелание: {b.hint}" if b.hint else "")}]}])
    if r.stop_reason == "refusal":
        raise RuntimeError("refusal")
    out = json.loads(next((x.text for x in r.content if x.type == "text"), "{}"))
    out["_usd"], out["_model"] = mktbudget.cost(r.model, r.usage), r.model
    return out


ASK = ask   # тесты подменяют


@router.post("/mkt/story/suggest")
def suggest(b: SuggestIn, p: dict = Depends(active)):
    _mkt(p)
    with db.pool.connection() as conn:
        mktbudget.need(conn, "story")
    try:
        out = ASK(b)
    except Exception as e:  # noqa: BLE001
        raise HTTPException(502, f"подсказка недоступна: {type(e).__name__}")
    ids_f = {x.get("id") for x in b.frames}
    ids_e = {x.get("id") for x in b.elements}
    out["frame"] = out.get("frame") if out.get("frame") in ids_f else ""          # только то, что реально есть в паке
    out["elements"] = [x for x in (out.get("elements") or []) if x in ids_e][:2]
    with db.pool.connection() as conn:
        mktbudget.record(conn, "story", out.pop("_usd", 0), p["id"], out.pop("_model", None))
        out["budget"] = mktbudget.state(conn)
    return out
