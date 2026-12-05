"""Помощник конструктора КП: правки словами (HEAD 04.12.2026: «чтобы можно было словами что-то написать, чтобы добавилось
или убралось из КП… чтобы агент помогал и подхватывал»).

МОП пишет «добавь позицию роспись колонн 4 шт по 50 000», «убери лист О нас», «срок 10 дней», «ещё 2 фото» —
Claude (ai.model("kpassist"), по умолчанию Haiku — HEAD 04.12: «чтобы помощники не много денег тратили») возвращает список правок, страница места МОП (place_kp.js) применяет
их к полям конструктора, как будто их вписал человек, и показывает, что поменялось, с кнопкой «Вернуть как было».

Правило КП (HEAD 04.12): в КП — только то, что сказал человек. Поэтому сервер проверяет ответ ИИ: числа (кол-во, цены,
срок, предоплата, гарантия) должны быть в тексте человека; слова в текстовых полях — в тексте человека или уже в КП.
Что не прошло проверку — не применяется, человеку пишем «впишите сами». Фото ИИ не придумывает: «ещё 2 фото» добавляет
два места под фото, загружает их человек. Без сети помощник недоступен (страница так и пишет), ручная правка остаётся.
Цена — по токенам из ответа, в audit_log (kp_assist, usd). Лимит — ai.kpassist.day_limit в «Значениях» (по умолчанию 200
правок в день на человека)."""
import json
import re

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from . import constants, db, mktbudget, places
from .config import settings

router = APIRouter(prefix="/api")

TEXT = {"client": "заказчик", "object": "объект", "service": "вид работ", "num": "номер КП", "concept": "название концепции",
        "desc": "описание концепции", "tech": "техника", "size": "размер стены", "inc": "что входит в стоимость (по строке на пункт)",
        "var1": "название варианта 1", "var2": "название варианта 2"}
NUMS = {"days": "срок, от … дней", "advance": "предоплата, %", "warranty": "гарантия, мес."}
DATES = {"date": "дата КП", "valid": "действует до"}
FLAGS = {"coating": "в стоимость входит защитное покрытие", "signed": "подпись и печать", "vat": "цены с НДС 16%",
         "ai": "метка «ИИ-концепт» на визуализациях"}
FIELDS = {**TEXT, **NUMS, **DATES, **FLAGS}
UNITS = ["м²", "шт.", "пог. м", "услуга", "компл."]
PAGES = {"sketch": "лист «Эскиз и визуализация»", "about": "лист «О нас»", "photos": "лист «Фото работ» (доп. фото)"}
MAX_ITEMS = 4
DAY_LIMIT = 200

_n = lambda t: {"type": [t, "null"]}  # noqa: E731
SCHEMA = {
    "type": "object", "additionalProperties": False, "required": ["reply", "ops"],
    "properties": {
        "reply": {"type": "string"},
        "ops": {"type": "array", "items": {
            "type": "object", "additionalProperties": False,
            "required": ["op", "field", "value", "n", "name", "sub", "qty", "unit", "price", "variant", "page", "count"],
            "properties": {
                "op": {"type": "string", "enum": ["set", "add_item", "edit_item", "remove_item", "hide_page", "show_page", "photos", "mode"]},
                "field": {"type": ["string", "null"], "enum": [*FIELDS, None]},
                "value": _n("string"), "n": _n("integer"), "name": _n("string"), "sub": _n("string"),
                "qty": _n("string"), "unit": {"type": ["string", "null"], "enum": [*UNITS, None]}, "price": _n("string"),
                "variant": _n("integer"), "page": {"type": ["string", "null"], "enum": [*PAGES, None]}, "count": _n("integer"),
            }}},
    },
}

SYSTEM = f"""Ты — помощник менеджера студии росписи стен ARTGAME (Казахстан) в конструкторе коммерческого предложения (КП).
Менеджер пишет словами, что поменять в КП. Ты возвращаешь список правок (ops) и короткий ответ reply по-русски (1–2 фразы: что сделал, что не смог).

Главное правило: в КП попадает ТОЛЬКО то, что написал менеджер. Ничего не придумывай: ни техник, ни материалов, ни сроков,
ни описаний, ни цен, ни количества. Не хватает данных (например, «добавь позицию» без цены) — сделай что можно, а в reply
попроси дописать. Не понимаешь просьбу — ops пустой, в reply переспроси.

Правки:
- set: field + value. Поля: {', '.join(f'{k} — {v}' for k, v in FIELDS.items())}.
  Числа (days, advance, warranty) — только цифры. Даты (date, valid) — YYYY-MM-DD («до конца месяца» = последний день текущего месяца).
  Флаги (coating, signed, vat, ai) — "true" или "false". Убрать текст поля — value "". Поле inc — строки через \\n.
- add_item: новая позиция: name, sub (пояснение или null), qty (число), unit ({', '.join(UNITS)}), price (цена за единицу, число), variant (0 — в оба итога; обычно 0).
  Позиций в КП не больше {MAX_ITEMS}.
- edit_item: n (номер позиции с 1) и только меняемые поля (остальные null).
- remove_item: n.
- hide_page / show_page: page — {', '.join(f'{k} ({v})' for k, v in PAGES.items())}. Лист расчёта убрать нельзя.
- photos: count — сколько всего мест под дополнительные фото работ (лист «Фото работ»). «Ещё 2 фото» = текущее + 2. Фото загружает менеджер сам — скажи это в reply.
- mode: value "own" (своё КП: свои позиции и единицы) или "tpl" (из расчёта, м²).
Цены и количество — числа без пробелов и валюты, как написал менеджер («50 тыс» = 50000). НДС не пересчитывай.
Не заполняй поля, у которых op их не использует: ставь null."""


class AssistIn(BaseModel):
    text: str = Field(min_length=2, max_length=2000)
    state: dict = Field(default_factory=dict)


def _limit() -> int:
    with db.pool.connection() as conn:
        v = constants.latest(conn).get("ai.kpassist.day_limit")
    try:
        return int(float(v)) if v else DAY_LIMIT
    except (TypeError, ValueError):
        return DAY_LIMIT


def numbers(text: str) -> set[float]:
    """Все числа в тексте человека: «240 000», «1,5», «50 тыс», «50к», «1,2 млн»."""
    out = set()
    for m in re.finditer(r"(\d[\d\s ]*(?:[.,]\d+)?)\s*(тыс\w*|т\.|к\b|k\b|млн\w*)?", text.lower()):
        raw = re.sub(r"[\s ]", "", m.group(1)).replace(",", ".")
        try:
            x = float(raw)
        except ValueError:
            continue
        out.add(x)
        for part in re.split(r"[\s ]+", m.group(1).strip()):   # «2 шт по 50000» склеилось бы в 250000
            try:
                out.add(float(part.replace(",", ".")))
            except ValueError:
                pass
        mul = (m.group(2) or "")
        if mul.startswith(("тыс", "т.", "к", "k")):
            out.add(x * 1000)
        elif mul.startswith("млн"):
            out.add(x * 1e6)
    return out


def _num(v) -> float | None:
    try:
        return float(str(v).replace(" ", "").replace(" ", "").replace(",", "."))
    except (TypeError, ValueError):
        return None


def _stems(t: str) -> set[str]:
    return {w[:5] for w in re.findall(r"[а-яёәғқңөұүһіa-z0-9]{3,}", str(t).lower())}


def _state_text(state: dict) -> str:
    return json.dumps(state, ensure_ascii=False)


def check(ops: list[dict], text: str, state: dict) -> tuple[list[dict], list[str]]:
    """Оставить правки, где всё взято из слов человека (или уже есть в КП). Возвращает (правки, что отклонено)."""
    nums, words = numbers(text), _stems(text) | _stems(_state_text(state))
    known = {_num(x) for x in re.findall(r"\d+(?:[.,]\d+)?", _state_text(state))}
    items = list(state.get("items") or [])
    count = len(items)
    good, bad = [], []

    def num_ok(v):
        x = _num(v)
        return x is not None and x > 0 and (x in nums or x in known)

    def text_ok(v):
        st = _stems(v)
        return not st or len(st & words) / len(st) >= 0.7

    for o in ops:
        op = o.get("op")
        if op == "set":
            f, v = o.get("field"), o.get("value")
            if f not in FIELDS or v is None:
                continue
            v = str(v).strip()
            if f in NUMS and v and not (num_ok(v) and _num(v) in nums):
                bad.append(f"{FIELDS[f]}: «{v}» нет в вашем тексте")
                continue
            if f in DATES and v and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", v):
                bad.append(f"{FIELDS[f]}: не понял дату")
                continue
            if f in FLAGS and v not in ("true", "false"):
                continue
            if f in TEXT and v and not text_ok(v):
                bad.append(f"{FIELDS[f]}: впишите сами — в вашем тексте этого нет")
                continue
            good.append({"op": "set", "field": f, "value": v})
        elif op in ("add_item", "edit_item"):
            it = {k: o.get(k) for k in ("name", "sub", "qty", "unit", "price", "variant") if o.get(k) is not None}
            if op == "edit_item" and not (isinstance(o.get("n"), int) and 1 <= o["n"] <= count):
                bad.append("не понял, какую позицию поменять")
                continue
            if op == "add_item" and count >= MAX_ITEMS:
                bad.append(f"в КП уже {MAX_ITEMS} позиции — больше не помещается")
                continue
            for k in ("qty", "price"):
                if k in it and not num_ok(it[k]):
                    bad.append(f"{'количество' if k == 'qty' else 'цена'} «{it[k]}» — нет в вашем тексте")
                    it.pop(k)
            for k in ("name", "sub"):
                if k in it and not text_ok(it[k]):
                    bad.append(f"«{it[k]}» — нет в вашем тексте")
                    it.pop(k)
            if it.get("unit") not in UNITS:
                it.pop("unit", None)
            if it.get("variant") not in (0, 1, 2):
                it.pop("variant", None)
            if op == "add_item":
                if not it.get("name"):
                    continue
                count += 1
                good.append({"op": "add_item", **it})
            elif it:
                good.append({"op": "edit_item", "n": o["n"], **it})
        elif op == "remove_item":
            if isinstance(o.get("n"), int) and 1 <= o["n"] <= count:
                count -= 1
                good.append({"op": "remove_item", "n": o["n"]})
        elif op in ("hide_page", "show_page"):
            if o.get("page") in PAGES:
                good.append({"op": op, "page": o["page"]})
        elif op == "photos":
            if isinstance(o.get("count"), int) and 0 <= o["count"] <= 24:
                good.append({"op": "photos", "count": o["count"]})
        elif op == "mode":
            if o.get("value") in ("own", "tpl"):
                good.append({"op": "mode", "value": o["value"]})
    # удаление позиций — с конца, чтобы номера не съезжали
    rem = sorted((g for g in good if g["op"] == "remove_item"), key=lambda g: -g["n"])
    good = [g for g in good if g["op"] != "remove_item"] + rem
    return good, bad


def ask(text: str, state: dict) -> dict:
    from datetime import date

    from . import ai
    r = ai.client(timeout=60).messages.create(
        model=ai.model("kpassist"), max_tokens=4000,
        output_config={"effort": "low", "format": {"type": "json_schema", "schema": SCHEMA}},
        system=SYSTEM,
        messages=[{"role": "user", "content": f"Сегодня {date.today().isoformat()}.\nКП сейчас:\n{_state_text(state)[:12000]}\n\n"
                                              f"Менеджер пишет:\n{text}"}],
    )
    if r.stop_reason == "refusal":
        raise RuntimeError("ИИ отказался")
    out = json.loads(next((b.text for b in r.content if b.type == "text"), "{}"))
    out["_usd"], out["_model"] = mktbudget.cost(r.model, r.usage), r.model
    return out


@router.post("/p/{code}/{tok}/_kp/assist")
def api_assist(code: str, tok: str, body: AssistIn):
    """Правки КП словами. Ничего не пишет: возвращает правки, страница применяет их к полям."""
    p = places.person_by_token(code, tok)
    if code not in places.KP_PLACES:
        raise HTTPException(404)
    if not settings.anthropic_key:
        raise HTTPException(503, "Помощнику нужен ключ Claude на сервере. Правьте поля вручную.")
    with db.pool.connection() as conn:
        n = conn.execute("SELECT count(*) AS n FROM audit_log WHERE person_id=%s AND action='kp_assist' AND at > now() - interval '1 day'",
                         (p["id"],)).fetchone()["n"]
    if n >= _limit():
        raise HTTPException(429, "Помощник КП: дневной лимит правок исчерпан. Правьте поля вручную.")
    try:
        out = ask(body.text, body.state)
    except Exception as ex:  # noqa: BLE001 — ИИ не ответил: честно говорим, ручная правка остаётся
        raise HTTPException(502, f"Помощник не ответил ({str(ex)[:60]}). Попробуйте ещё раз или поправьте вручную.")
    ops, bad = check(out.get("ops") or [], body.text, body.state)
    with db.pool.connection() as conn:
        db.audit(conn, p["id"], "kp_assist", "places", code,
                 {"text": body.text[:500], "ops": [o["op"] for o in ops], "rejected": bad, "usd": round(out["_usd"], 5), "model": out["_model"]})
    return {"reply": str(out.get("reply") or "")[:500], "ops": ops, "rejected": bad}
