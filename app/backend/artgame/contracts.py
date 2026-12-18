"""Помощник по договору и утверждение HEAD (HEAD 04.12.2026).

HEAD: «внедрить агента который будет помогать в составлении договора… если это бартер итд. и что бы он подсвечивал
незаполненные пункты», «договора на утверждение мне падали на пульт что бы я ознакомился и утвердил или отправил
обратно», «что бы человек описал и сформировался договор».

Как работает:
1. МОП скачивает договор на странице «Документы» (генератор шаблона) — файл не ложится в сделку, а становится
   черновиком здесь (bxw.doc_saved → hold). Можно и загрузить свой .docx.
2. «Условия словами»: МОП пишет обычным текстом («500 000 бартером, остальное 50/50, срок 10 дней, гарантия 12 мес»).
   Claude (ai.model("contract"), Haiku) переводит это в условия; без ключа — простые правила. Ничего не додумывает:
   чего не сказали — не меняем.
3. build(): правит docx — срок (2.1, ТЗ), гарантия (6.1, ТЗ), цена и НДС (3.1, ТЗ 7), порядок оплаты (3.2): аванс/
   остаток, бартер — зачётом по ст. 370 ГК РК + Приложение № 2 (как в договоре 1223), прочие условия — пунктами 9.5+.
   Суммы — от итога сделки (согласованное КП → сумма сделки), НДС — ставка сделки из «Значений»; в коде цифр нет.
4. gaps(): всё незаполненное (____, «__», да / нет, {{…}}, подсказки в квадратных скобках) — жёлтым в файле и списком.
5. Проверка doccheck (итог, НДС, ИП, БИН) — к той же версии.
6. «На утверждение HEAD» → Пульт HEAD «Договоры на утверждение» → «Утвердить» (файл — в сделку, стадия, Диск, МОП в бот)
   или «Вернуть» с комментарием (МОП в бот и в ленту). Без «Утвердить» договор в сделку не ложится.
"""
import base64
import copy
import io
import json
import re

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from . import bx, db, doccheck, requisites
from .config import settings
from .deps import require_head
from .work import active

router = APIRouter(prefix="/api")
DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
HOLD = ("dogovor", "eskiz")

# ---------- сумма прописью ----------
_U = ["", "один", "два", "три", "четыре", "пять", "шесть", "семь", "восемь", "девять", "десять", "одиннадцать", "двенадцать",
      "тринадцать", "четырнадцать", "пятнадцать", "шестнадцать", "семнадцать", "восемнадцать", "девятнадцать"]
_T = ["", "", "двадцать", "тридцать", "сорок", "пятьдесят", "шестьдесят", "семьдесят", "восемьдесят", "девяносто"]
_H = ["", "сто", "двести", "триста", "четыреста", "пятьсот", "шестьсот", "семьсот", "восемьсот", "девятьсот"]
_SCALE = [(("", "", ""), False), (("тысяча", "тысячи", "тысяч"), True), (("миллион", "миллиона", "миллионов"), False),
          (("миллиард", "миллиарда", "миллиардов"), False)]


def _plural(n: int, forms: tuple) -> str:
    n %= 100
    if 11 <= n <= 19:
        return forms[2]
    return forms[0] if n % 10 == 1 else forms[1] if 2 <= n % 10 <= 4 else forms[2]


def words(n: float) -> str:
    """589250 → «пятьсот восемьдесят девять тысяч двести пятьдесят»."""
    n = int(round(n))
    if n == 0:
        return "ноль"
    out, i = [], 0
    while n:
        n, tri = divmod(n, 1000)
        if tri:
            forms, fem = _SCALE[i]
            w = [_H[tri // 100]]
            r = tri % 100
            if r < 20:
                w.append(_U[r])
            else:
                w += [_T[r // 10], _U[r % 10]]
            if fem:
                w = [{"один": "одна", "два": "две"}.get(x, x) for x in w]
            w.append(_plural(tri, forms) if i else "")
            out.insert(0, " ".join(x for x in w if x))
        i += 1
    return " ".join(out)


def money(n: float) -> str:
    """589250 → «589 250 (пятьсот восемьдесят девять тысяч двести пятьдесят)»; копейки — если есть."""
    whole = int(n)
    s = f"{whole:,}".replace(",", " ")
    tiyn = round((n - whole) * 100)
    return f"{s}{',' + f'{tiyn:02d}' if tiyn else ''} ({words(whole)})"


def num(n: float) -> str:
    s = f"{n:,.2f}".replace(",", " ").replace(".", ",")
    return s[:-3] if s.endswith(",00") else s


# ---------- условия словами ----------
SCHEMA = {
    "type": "object", "additionalProperties": False,
    "properties": {
        "total": {"type": "number", "description": "общая стоимость, если названа; иначе 0"},
        "advance_pct": {"type": "number", "description": "аванс в % денежной части (50/50 → 50, 100% предоплата → 100); не сказано — 0"},
        "barter_amount": {"type": "number", "description": "сколько тенге закрывается бартером (товары/услуги клиента); нет — 0"},
        "barter_what": {"type": "string", "description": "что клиент даёт по бартеру, как сказано; не сказано — пусто"},
        "barter_until": {"type": "string", "description": "до какой даты бартер должен быть предоставлен, как сказано; нет — пусто"},
        "barter_vat": {"type": "string", "enum": ["with", "without", ""], "description": "бартер с НДС / без НДС / не сказано"},
        "days": {"type": "number", "description": "срок работ в рабочих днях; нет — 0"},
        "warranty_months": {"type": "number", "description": "гарантия, месяцев; нет — 0"},
        "rate_m2": {"type": "number", "description": "цена 1 кв. м сверх площади / доп. работ, если названа; иначе 0"},
        "clauses": {"type": "array", "items": {"type": "string"},
                    "description": "прочие условия, которых нет в полях выше, — каждое отдельным пунктом договора деловым языком; "
                                   "только то, что сказано, без новых обязательств"},
        "unclear": {"type": "array", "items": {"type": "string"}, "description": "что из сказанного непонятно или противоречит — спросить МОП"},
    },
    "required": ["total", "advance_pct", "barter_amount", "barter_what", "barter_until", "barter_vat", "days",
                 "warranty_months", "rate_m2", "clauses", "unclear"],
}


def _ai(text: str) -> dict:
    from . import ai
    r = ai.client(timeout=60).messages.create(
        model=ai.model("contract"), max_tokens=2000,
        output_config={"effort": "low", "format": {"type": "json_schema", "schema": SCHEMA}},
        system=("Ты помогаешь менеджеру студии росписи ARTGAME (Казахстан) составить договор. Менеджер пишет условия "
                "сделки обычными словами. Разложи их по полям. Бери только то, что сказано; чего не сказали — 0 или пусто. "
                "Суммы — в тенге числом («500к», «пол-ляма» → 500000). «50/50» — аванс 50%. Не придумывай условий, сроков, "
                "штрафов и обязательств; прочие условия перепиши деловым языком в clauses, ничего не добавляя."),
        messages=[{"role": "user", "content": text}],
    )
    if r.stop_reason == "refusal":
        raise RuntimeError("ИИ отказался разбирать условия")
    return json.loads(next((b.text for b in r.content if b.type == "text"), "{}"))


def _n(s: str) -> float:
    s = s.lower().replace(" ", "").replace(" ", "")
    mult = 1000 if s.endswith(("к", "тыс", "тысяч")) else 1_000_000 if s.endswith(("млн", "лям")) else 1
    s = re.sub(r"[^\d.,]", "", s).replace(",", ".")
    return float(s or 0) * mult


def _rules(text: str) -> dict:
    """Без ключа Claude: бартер, аванс «50/50», срок, гарантия — по простым словам."""
    t = text.lower()
    out = {k: 0 for k in ("total", "advance_pct", "barter_amount", "days", "warranty_months", "rate_m2")}
    out.update(barter_what="", barter_until="", barter_vat="", clauses=[], unclear=[])
    amount = r"(\d[\d\s ]*(?:[.,]\d+)?\s*(?:к|тыс\w*|млн|лям\w*)?)"
    m = re.search(amount + r"\s*(?:тг|тенге|₸)?\s*(?:—|-)?\s*(?:бартер|взаимозач)", t) or re.search(r"бартер\w*\s*(?:на)?\s*" + amount, t)
    if m:
        out["barter_amount"] = _n(m.group(1))
    m = re.search(r"(\d{1,3})\s*/\s*(\d{1,3})", t)
    if m and int(m.group(1)) + int(m.group(2)) == 100:
        out["advance_pct"] = int(m.group(1))
    m = re.search(r"аванс\w*\s*(\d{1,3})\s*%", t) or re.search(r"(\d{1,3})\s*%\s*аванс", t)
    if m:
        out["advance_pct"] = int(m.group(1))
    if re.search(r"100\s*%\s*предоплат|полная предоплата", t):
        out["advance_pct"] = 100
    m = re.search(r"срок\w*\D{0,15}(\d{1,3})\s*(?:раб\w*\s*)?(?:дн|дней)", t)
    if m:
        out["days"] = int(m.group(1))
    m = re.search(r"гаранти\w*\D{0,10}(\d{1,2})\s*мес", t)
    if m:
        out["warranty_months"] = int(m.group(1))
    m = re.search(r"(?:итого|всего|стоимость|сумма)\D{0,15}" + amount, t)
    if m:
        out["total"] = _n(m.group(1))
    if re.search(r"без\s+ндс", t) and out["barter_amount"]:
        out["barter_vat"] = "without"
    return out


def parse_terms(text: str) -> tuple[dict, str]:
    text = (text or "").strip()
    if not text:
        return _rules(""), "rules"
    if settings.anthropic_key:
        try:
            return _ai(text), "ai"
        except Exception:  # noqa: BLE001 — ИИ не ответил: простые правила лучше, чем ничего
            pass
    return _rules(text), "rules"


# ---------- docx ----------
GAP_RE = re.compile(r"_{3,}|«_+»|\{\{[A-Z_]+\}\}|\[\[.*?\]\]|\bда\s*/\s*нет\b|\bс НДС\s*/\s*без НДС\b|"
                    r"Наименование Заказчика|должность, ФИО|ФИО подписанта|сумма цифрами и прописью|перечень товаров / услуг|\bдата\b(?=[ ,.;)])")


def _yellow(run) -> bool:
    from docx.enum.text import WD_COLOR_INDEX
    try:
        return run.font.highlight_color == WD_COLOR_INDEX.YELLOW
    except ValueError:
        return False


def _paras(d):
    for p in d.paragraphs:
        yield p
    for tb in d.tables:
        for row in tb.rows:
            for c in row.cells:
                yield from c.paragraphs


def _put(p, text: str) -> None:
    """Текст абзаца целиком; части в [[...]] — жёлтым (их надо заполнить). Формат — по первому фрагменту."""
    from docx.enum.text import WD_COLOR_INDEX
    from docx.text.run import Run
    runs = p.runs
    base = runs[0] if runs else p.add_run()
    for r in runs[1:]:
        r._r.getparent().remove(r._r)
    first = True
    for part in re.split(r"(\[\[.*?\]\])", text):
        if not part:
            continue
        hl = part.startswith("[[")
        t = part[2:-2] if hl else part
        if first:
            r, first = base, False
        else:
            n = copy.deepcopy(base._r)
            p._p.append(n)
            r = Run(n, p)
        r.text = t
        r.font.highlight_color = WD_COLOR_INDEX.YELLOW if hl else None
    if first:
        base.text = ""


def _after(p, text: str):
    from docx.text.paragraph import Paragraph
    n = copy.deepcopy(p._p)
    p._p.addnext(n)
    q = Paragraph(n, p._parent)
    _put(q, text)
    return q


def _find(d, start: str):
    for p in d.paragraphs:
        if p.text.strip().startswith(start):
            return p
    return None


def _mark(p) -> None:
    """Пустые места в абзаце — жёлтым, чтобы их было видно в Word."""
    t = p.text
    if SIGN_RE.match(t) or not GAP_RE.search(t) or all(_yellow(r) for r in p.runs if r.text.strip()):
        return
    _put(p, GAP_RE.sub(lambda m: f"[[{m.group(0)}]]", re.sub(r"\[\[(.*?)\]\]", r"\1", t)))


SIGN_RE = re.compile(r"^\s*(Заказчик|Исполнитель|Эскиз утвержден)\s*:")   # подписи — их заполняют при подписании


def _yellow_parts(p) -> list[str]:
    out, cur = [], ""
    for r in p.runs:
        if _yellow(r):
            cur += r.text
        elif cur:
            out, cur = out + [cur], ""
    return [x.strip() for x in out + [cur] if x.strip()]


def _in_order(d):
    """Абзацы в порядке документа: (абзац, в_таблице). Таблица реквизитов идёт там, где стоит, а не после приложений."""
    from docx.table import Table
    from docx.text.paragraph import Paragraph
    for el in d.element.body.iterchildren():
        if el.tag.endswith("}p"):
            yield Paragraph(el, d), False
        elif el.tag.endswith("}tbl"):
            seen = set()
            for row in Table(el, d).rows:
                for c in row.cells:
                    if id(c._tc) in seen:
                        continue
                    seen.add(id(c._tc))
                    for q in c.paragraphs:
                        yield q, True


BLANK_RE = re.compile(r"^[\s_/.,«»\-–—МП]*$")   # строка из одних подчёркиваний — место для подписи/печати


def _label(t: str, hit: str) -> str:
    """Что за поле: слова перед пропуском («e-mail», «БИН», «Банк»)."""
    before = t[:t.find(hit)] if hit in t else ""
    before = re.split(r"[;\n]|\s{2,}|(?<=\d)\s+(?=[А-ЯA-Za-z])", before.strip())[-1].strip(" :,—-")
    return before[-30:]


def gaps(data: bytes) -> list[dict]:
    """Незаполненные пункты: где (номер пункта, «Прил. N, п. M», «Реквизиты: поле») и что."""
    from docx import Document
    d = Document(io.BytesIO(data))
    out, sect, app = [], "", ""
    for p, in_table in _in_order(d):
        t = p.text.strip()
        if not t or SIGN_RE.match(t) or BLANK_RE.match(t):
            continue
        a = re.match(r"^Приложение № (\d+)$", t)
        if a:
            app = f"Прил. {a.group(1)}, "
            continue
        m = None if in_table else re.match(r"^(\d+(?:\.\d+)*\.?)\s", t)
        if m:
            sect = m.group(1).rstrip(".")
        hits = list(dict.fromkeys([h.group(0) for h in GAP_RE.finditer(t)] + _yellow_parts(p)))
        if not hits:
            continue
        if in_table:
            names = [n for n in dict.fromkeys(_label(t, h) for h in hits) if n]
            if not names:
                continue   # подпись/печать в таблице — заполняют при подписании
            out.append({"where": "Реквизиты", "text": t[:220], "what": ", ".join(names)})
            continue
        what = ", ".join(dict.fromkeys("пусто" if re.fullmatch(r"_+|«_+»", h) else h[:40] for h in hits))
        if not m and all(re.fullmatch(r"«_+»", h) for h in hits):
            where, what = app + "дата договора", "число"
        else:
            where = f"{app}п. {sect}" if m else app + (_label(t, hits[0]) or (t[:30] + "…" if len(t) > 30 else t))
        out.append({"where": where, "text": t[:220], "what": what})
    return out


def _vat_txt(amount: float, vat: float) -> str:
    if not vat:
        return "без НДС"
    return f"в том числе НДС {num(vat)}% — {num(round(amount * vat / (100 + vat), 2))} тенге"


def build(data: bytes, terms: dict, ctx: dict) -> tuple[bytes, list[str]]:
    """Новая версия договора с условиями. ctx: total, vat (ставка сделки), deal. Возвращает (docx, что сделано)."""
    from docx import Document
    d = Document(io.BytesIO(data))
    done = []
    vat = float(ctx.get("vat") or 0)
    total = float(terms.get("total") or 0) or float(ctx.get("total") or 0)
    barter = float(terms.get("barter_amount") or 0)
    adv = float(terms.get("advance_pct") or 0)
    if barter and total and barter >= total:
        barter = 0   # бартер на всю сумму или больше — не понимаем, спросим
        terms.setdefault("unclear", []).append("бартер не меньше всей суммы договора — уточните сумму")
    cash = total - barter if total else 0
    T = (lambda x: money(x)) if total else (lambda x: "[[сумма]]")   # noqa: E731

    # срок
    if terms.get("days"):
        n = int(terms["days"])
        for p in _paras(d):
            t = p.text
            if re.match(r"\s*(2\.1\.|8\. Срок выполнения)", t):
                new = re.sub(r"(\[\[)?(__|_{2,}|\d+)(\]\])?(\s*(\(\w+\)\s*)?рабочих дн)", f"{n}\\4", t, count=1)
                if new != t:
                    _put(p, new)
        done.append(f"срок {n} раб. дн.")
    # гарантия
    if terms.get("warranty_months"):
        n = int(terms["warranty_months"])
        for p in _paras(d):
            t = p.text
            if re.match(r"\s*(6\.1\.|9\. Гарантийный срок)", t):
                new = re.sub(r"(сроком\s+|срок:\s*)(\[\[)?(__|_{2,}|\d+)(\]\])?(\s*месяц)", f"\\g<1>{n}\\5", t, count=1)
                if new != t:
                    _put(p, new)
        done.append(f"гарантия {n} мес.")
    # ставка за доп. м²
    if terms.get("rate_m2"):
        p = _find(d, "3.4.")
        if p is not None:
            _put(p, re.sub(r"по ставке\s+(\[\[)?(_{3,}|[\d\s ]+)(\]\])?\s*тенге", f"по ставке {num(terms['rate_m2'])} тенге", p.text, count=1))
            done.append(f"доп. работы {num(terms['rate_m2'])} ₸/м²")
    # цена
    if total:
        p = _find(d, "3.1.")
        if p is not None:
            t = re.sub(r"^3\.1\.\s*Стоимость Работ составляет.*?тенге,?\s*(?:в том числе НДС[^.]*?\d+%(?:\s*—\s*[\d\s ,]+тенге)?|без НДС)?",
                       f"3.1. Стоимость Работ составляет {T(total)} тенге, {_vat_txt(total, vat)}", p.text, count=1)
            _put(p, t)
        for p in _paras(d):
            if p.text.strip().startswith("7. Стоимость Работ"):
                _put(p, re.sub(r"Стоимость Работ:.*?тенге,?\s*(?:в том числе НДС[^;.]*|без НДС)?",
                               f"Стоимость Работ: {T(total)} тенге, {_vat_txt(total, vat)}", p.text, count=1))
        done.append(f"цена {num(total)} ₸, " + (f"НДС {num(vat)}%" if vat else "без НДС"))
    # порядок оплаты
    p32 = _find(d, "3.2.")
    if p32 is not None and (barter or adv):
        # собираем заново поверх прошлой версии — прежние подпункты оплаты и строку «В том числе» убираем
        for p in list(_paras(d)):
            if re.match(r"\s*(а\) денежная часть|б\) неденежная часть|3\.2\.\d|В том числе: деньгами)", p.text):
                p._p.getparent().remove(p._p)
        a = adv or 50
        part = cash if barter else total
        a_sum, f_sum = round(part * a / 100, 2), round(part - part * a / 100, 2)
        if a >= 100:
            pay = (f"предоплата 100% — {T(part)} тенге" + (f", {_vat_txt(part, vat)}," if total else ",")
                   + " — в течение 3 (трёх) банковских дней с даты подписания Договора.")
        else:
            va = (lambda x: f", {_vat_txt(x, vat)}," if total else ",")   # noqa: E731
            of = " денежной части" if barter else ""
            pay = (f"аванс {num(a)}%{of} — {T(a_sum)} тенге{va(a_sum)} — в течение 3 (трёх) банковских дней с даты подписания Договора; "
                   f"окончательный расчёт {num(100 - a)}%{of} — {T(f_sum)} тенге{va(f_sum)} — в течение 3 (трёх) банковских дней с даты "
                   f"подписания Акта либо с даты, когда Работы считаются принятыми по п. 5.2.")
        if not barter:
            _put(p32, "3.2. Оплата: " + pay)
            done.append(f"оплата {num(a)}/{num(100 - a)}" if a < 100 else "предоплата 100%")
        else:
            bv = terms.get("barter_vat") or ""
            b_vat = _vat_txt(barter, vat) if bv != "without" else "без НДС"
            b_vat_app = b_vat if bv else "[[в том числе НДС / без НДС]]"
            what = terms.get("barter_what") or "[[перечень товаров / услуг]]"
            until = terms.get("barter_until") or "[[дата]]"
            _put(p32, "3.2. Стоимость Работ оплачивается двумя частями:")
            q = _after(p32, f"а) денежная часть — {T(cash)} тенге, {_vat_txt(cash, vat)}, — переводом на банковский счёт Исполнителя: "
                            + pay.rstrip(".") + ";")
            q = _after(q, f"б) неденежная часть — {money(barter)} тенге, {_vat_txt(barter, vat)}, — погашается зачётом встречного "
                          f"требования Заказчика к Исполнителю за товары (услуги), которые Заказчик передаёт (оказывает) Исполнителю по "
                          f"Приложению № 2 (далее — Встречное исполнение).")
            q = _after(q, f"3.2.1. Перечень, объём, цены и сроки Встречного исполнения указаны в Приложении № 2. Общая стоимость "
                          f"Встречного исполнения — {money(barter)} тенге, {b_vat_app}. Встречное исполнение оформляется актом "
                          f"оказанных услуг (накладной) Заказчика, а если Заказчик является плательщиком НДС — также электронным счётом-фактурой.")
            q = _after(q, f"3.2.2. Зачёт встречных однородных требований на сумму {money(barter)} тенге проводится в соответствии со "
                          f"статьёй 370 Гражданского кодекса Республики Казахстан подписанием Сторонами акта взаимозачёта после "
                          f"подписания Акта выполненных работ по настоящему Договору и документа Заказчика о Встречном исполнении. "
                          f"Акт взаимозачёта является неотъемлемой частью Договора.")
            q = _after(q, f"3.2.3. Если Встречное исполнение не предоставлено полностью или частично до {until}"
                          + ", Заказчик оплачивает непогашенную зачётом часть деньгами в течение 5 (пяти) банковских дней с даты "
                          "письменного требования Исполнителя.")
            _after(q, "3.2.4. Каждая Сторона самостоятельно исчисляет и уплачивает налоги по своей реализации. Зачёт не уменьшает "
                      "стоимость Работ: Исполнитель выписывает ЭСФ на полную стоимость Работ, включая часть, погашаемую зачётом.")
            p33 = _find(d, "3.3.")
            if p33 is not None and "по подпункту «а»" not in p33.text:
                _put(p33, p33.text.replace("после поступления аванса", "после поступления аванса по подпункту «а» п. 3.2"))
            p94 = _find(d, "9.4.")
            if p94 is not None and "Приложение № 2" not in p94.text:
                _put(p94, re.sub(r"Приложение № 1 \(Техническое задание\) является неотъемлемой частью",
                                 "Приложение № 1 (Техническое задание) и Приложение № 2 (Встречное исполнение) являются неотъемлемыми частями",
                                 p94.text))
            for p in list(_paras(d)):
                if p.text.strip().startswith("7. Стоимость Работ"):
                    _after(p, f"   В том числе: деньгами — {T(cash)} тенге, {_vat_txt(cash, vat)}; зачётом Встречного исполнения "
                              f"по Приложению № 2 — {num(barter)} тенге, {_vat_txt(barter, vat)}.")
                    break
            _appendix2(d, ctx, barter, what, b_vat_app, terms)
            done.append(f"бартер {num(barter)} ₸ зачётом + Приложение № 2; деньгами {num(cash)} ₸" if total else f"бартер {num(barter)} ₸")
    # прочие условия — пунктами 9.5+
    cl = [c.strip().rstrip(".") for c in terms.get("clauses") or [] if c and c.strip()]
    if cl:
        last = _find(d, "9.4.")
        if last is not None:
            n = 5
            while _find(d, f"9.{n}.") is not None:
                last, n = _find(d, f"9.{n}."), n + 1
            for c in cl:
                last = _after(last, f"9.{n}. {c}.")
                n += 1
            done.append(f"особые условия: {len(cl)} п.")
    # подсветка всего незаполненного
    for p in list(_paras(d)):
        _mark(p)
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue(), done


def _appendix2(d, ctx: dict, barter: float, what: str, b_vat: str, terms: dict) -> None:
    """Приложение № 2 «Встречное исполнение» в конец — по образцу Приложения № 1."""
    from docx.enum.text import WD_BREAK
    from docx.text.paragraph import Paragraph
    if _find(d, "Приложение № 2") is not None:
        return
    hdr, sub, tz, item = _find(d, "Приложение № 1"), _find(d, "к Договору"), _find(d, "ТЕХНИЧЕСКОЕ ЗАДАНИЕ"), _find(d, "1. Адрес объекта")
    base = item or d.paragraphs[-1]
    sigs = [p for p in d.paragraphs if re.match(r"\s*(Заказчик|Исполнитель):\s*_", p.text)][-2:]
    body = d.element.body
    sect = body[-1] if body[-1].tag.endswith("sectPr") else None

    def clone(p, text):
        n = copy.deepcopy((p or base)._p)
        if sect is not None:
            sect.addprevious(n)
        else:
            body.append(n)
        q = Paragraph(n, base._parent)
        _put(q, text)
        return q
    br = clone(base, "")
    (br.runs[0] if br.runs else br.add_run()).add_break(WD_BREAK.PAGE)
    clone(hdr, "Приложение № 2")
    clone(sub, re.sub(r"Приложение № 1", "Приложение № 2", sub.text) if sub is not None else f"к Договору № {ctx.get('deal', '')}")
    clone(tz, "ВСТРЕЧНОЕ ИСПОЛНЕНИЕ (БАРТЕР)")
    until = terms.get("barter_until") or ""
    for t in [f"1. Что Заказчик передаёт (оказывает) Исполнителю: {what}",
              "2. Объём и цена за единицу: [[________]]",
              f"3. Общая стоимость: {money(barter)} тенге, {b_vat}.",
              f"4. Срок предоставления: до {until}." if until else "4. Срок предоставления: с [[дата]] по [[дата]].",
              "5. Порядок получения: по заявке Исполнителя; получатели — Исполнитель или указанные им лица.",
              "6. Подтверждающий документ: акт оказанных услуг (накладная) Заказчика; ЭСФ — если Заказчик плательщик НДС.",
              f"7. Зачёт на {num(barter)} тенге оформляется актом взаимозачёта по п. 3.2.2 Договора."]:
        clone(item, t)
    clone(item, "")
    for s in sigs:
        clone(s, s.text)


# ---------- хранение ----------
def _row(r: dict, with_file: bool = False) -> dict:
    out = {k: r[k] for k in ("id", "deal_id", "kind", "name", "said", "terms", "gaps", "checks", "status", "comment")}
    out.update(created_at=r["created_at"].isoformat(), sent_at=r["sent_at"] and r["sent_at"].isoformat(),
               decided_at=r["decided_at"] and r["decided_at"].isoformat(),
               ok=None if not r["checks"] else all(x.get("ok") for x in r["checks"]),
               by=r.get("by_name") or "", decided_by_name=r.get("head_name") or "")
    if with_file:
        out["file"] = base64.b64encode(bytes(r["file"])).decode()
    return out


def _check(p: dict, deal_id: int, kind: str, name: str, data: bytes, page: dict | None = None) -> list[dict]:
    try:
        facts, _, _ = doccheck.read(data, DOCX if name.lower().endswith(".docx") else doccheck.mime_of(name))
        return doccheck.compare(doccheck.expected(p, deal_id, kind, page), facts) if facts else []
    except Exception as ex:  # noqa: BLE001 — проверка не прошла: договор всё равно сохраняем
        return [{"ok": False, "text": "проверка не прошла: " + str(ex)[:120]}]


def save(p: dict, deal_id: int, kind: str, name: str, data: bytes, said: str = "", terms: dict | None = None,
         fields: dict | None = None, checks: list | None = None) -> dict:
    g = gaps(data) if name.lower().endswith(".docx") else []
    checks = checks if checks is not None else _check(p, deal_id, kind, name, data, fields)
    terms = {**(terms or {}), "checks_v": CHECK_V}
    with db.pool.connection() as conn:
        r = conn.execute(
            """INSERT INTO contract_reviews (deal_id, kind, name, file, said, terms, gaps, checks, fields, created_by)
               VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING *""",
            (deal_id, kind, name[:200], data, said[:4000], json.dumps(terms or {}, ensure_ascii=False), json.dumps(g, ensure_ascii=False),
             json.dumps(checks, ensure_ascii=False), json.dumps(fields or {}, ensure_ascii=False), p["id"])).fetchone()
        db.audit(conn, p["id"], "contract_draft", "deal", deal_id, {"review": r["id"], "kind": kind, "gaps": len(g)})
    return _row(r)


def hold_from_page(p: dict, deal_id: int, kind: str, name: str, data: bytes, fields: dict) -> dict:
    """bxw.doc_saved: договор со страницы — черновиком сюда, в сделку только после «Утвердить» HEAD."""
    return save(p, deal_id, kind, name, data, fields=fields)


def _get(rid: int) -> dict:
    with db.pool.connection() as conn:
        r = conn.execute("SELECT * FROM contract_reviews WHERE id=%s", (rid,)).fetchone()
    if not r:
        raise HTTPException(404, "договор не найден")
    return r


def _ctx(p: dict, deal_id: int, kind: str, fields: dict | None) -> dict:
    exp = doccheck.expected(p, deal_id, kind, fields or {})
    return {"deal": deal_id, "total": exp.get("total") or 0, "vat": exp.get("vat") or 0, "total_why": exp.get("total_why")}


# ---------- API: МОП ----------
class BuildIn(BaseModel):
    said: str = Field("", max_length=4000)
    base: int | None = None                                  # версия, от которой строим (по умолчанию последняя)
    name: str | None = Field(None, max_length=200)           # свой файл .docx
    data: str | None = Field(None, max_length=15_000_000)    # data:URL


@router.get("/bx/deals/{deal_id}/contract")
def api_list(deal_id: int, p: dict = Depends(active)):
    bx._deal(p, deal_id)
    with db.pool.connection() as conn:
        rows = conn.execute("""SELECT c.*, pe.full_name AS by_name, h.full_name AS head_name FROM contract_reviews c
                               LEFT JOIN people pe ON pe.id=c.created_by LEFT JOIN people h ON h.id=c.decided_by
                               WHERE c.deal_id=%s ORDER BY c.id DESC LIMIT 10""", (deal_id,)).fetchall()
    return {"items": [_row(r) for r in rows], "ai": bool(settings.anthropic_key)}


@router.post("/bx/deals/{deal_id}/contract")
def api_build(deal_id: int, body: BuildIn, p: dict = Depends(active)):
    """Условия словами (и/или свой .docx) → новая версия: условия вписаны, пустое — жёлтым, сверка с сделкой."""
    d = bx._deal(p, deal_id)
    if body.data:
        data, _ = requisites.decode(body.data)
        name = body.name or f"ARTGAME_Dogovor_{deal_id}.docx"
        if not name.lower().endswith(".docx"):
            raise HTTPException(400, "Нужен файл Word (.docx) — его можно править. PDF проверьте кнопкой «Проверить перед отправкой».")
        kind, fields = ("eskiz" if "eskiz" in name.lower() or "эскиз" in name.lower() else "dogovor"), {}
        if body.said.strip():   # исходник — отдельной версией: следующие сборки идут от него
            save(p, deal_id, kind, name, data, checks=[])
    else:
        with db.pool.connection() as conn:
            # собираем от исходного файла (из генератора или загруженного), а не поверх прошлой сборки: условия словами
            # каждый раз целиком — так пункты не задваиваются
            base = conn.execute("""SELECT * FROM contract_reviews WHERE deal_id=%s AND (%s::bigint IS NULL AND said='' OR id=%s)
                                   ORDER BY id DESC LIMIT 1""", (deal_id, body.base, body.base)).fetchone()
        if not base:
            raise HTTPException(409, "Сначала скачайте договор в «Документах» (генератор) или загрузите свой .docx.")
        data, name, kind, fields = bytes(base["file"]), base["name"], base["kind"], base["fields"] or {}
        if not name.lower().endswith(".docx"):
            raise HTTPException(400, "Эта версия — не Word. Скачайте договор в формате .docx.")
    try:
        from docx import Document
        Document(io.BytesIO(data))
    except Exception:  # noqa: BLE001
        raise HTTPException(400, "Файл не открывается как документ Word (.docx).")
    terms, source = parse_terms(body.said)
    done = []
    if body.said.strip():
        data, done = build(data, terms, _ctx(p, deal_id, kind, fields))
    terms = {**terms, "source": source, "done": done}
    del d
    return save(p, deal_id, kind, name, data, said=body.said, terms=terms, fields=fields)


@router.get("/contracts/{rid}/file")
def api_file(rid: int, p: dict = Depends(active)):
    r = _get(rid)
    bx._deal(p, r["deal_id"])
    return {"name": r["name"], "mime": DOCX if r["name"].lower().endswith(".docx") else doccheck.mime_of(r["name"]),
            "data": base64.b64encode(bytes(r["file"])).decode()}


def _heads(conn) -> list[dict]:
    return conn.execute("SELECT id, tg_id FROM people WHERE status='active' AND role_code='head' AND tg_id IS NOT NULL").fetchall()


class SendIn(BaseModel):
    reason: str = Field("", max_length=1000)   # МОП отправляет с замечаниями бота — почему так можно


def problems(r: dict) -> list[str]:
    """Что бот не пропускает к HEAD: незаполненное и расхождения сверки."""
    out = [f"не заполнено — {g['where']}: {g['what']}" for g in (r["gaps"] or [])]
    return out + [x["text"] for x in (r["checks"] or []) if not x.get("ok")]


@router.post("/contracts/{rid}/send")
def api_send(rid: int, body: SendIn | None = None, p: dict = Depends(active)):
    """«На утверждение HEAD» (HEAD 06.12: «что бы мне все проверенное приходило»): бот сначала перепроверяет договор по
    текущей сделке. Есть замечания — МОП видит их и исправляет; отправить с замечаниями можно только с объяснением."""
    from . import notify
    body = body or SendIn()
    r = _get(rid)
    d = bx._deal(p, r["deal_id"])
    if r["status"] not in ("draft", "returned"):
        raise HTTPException(409, "уже у HEAD" if r["status"] == "sent" else "уже утверждён")
    with db.pool.connection() as conn:
        r = recheck(conn, r)
        if r["name"].lower().endswith(".docx"):
            r = {**r, "gaps": gaps(bytes(r["file"]))}
            conn.execute("UPDATE contract_reviews SET gaps=%s WHERE id=%s", (json.dumps(r["gaps"], ensure_ascii=False), rid))
    probs = problems(r)
    reason = body.reason.strip()
    if probs and len(reason) < 10:
        return {"ok": False, "status": r["status"], "problems": probs,
                "bot": "Бот проверил договор: исправьте и соберите заново. Если так и надо — напишите HEAD почему и отправьте."}
    terms = {**(r["terms"] or {}), "send_note": reason if probs else "", "checked": not probs}
    with db.pool.connection() as conn:
        conn.execute("UPDATE contract_reviews SET status='sent', sent_at=now(), terms=%s WHERE id=%s", (json.dumps(terms, ensure_ascii=False), rid))
        db.audit(conn, p["id"], "contract_send", "deal", r["deal_id"], {"review": rid, "problems": len(probs)})
        heads = _heads(conn)
    gl = len(r["gaps"] or [])
    bad = [x["text"] for x in (r["checks"] or []) if not x.get("ok")]
    txt = (f"📄 Договор на утверждение: {notify._title({'id': r['deal_id'], 'title': d.get('TITLE') or ''})}\nОт: {p['full_name']}"
           + (f"\nУсловия: {r['said'][:300]}" if r["said"] else "")
           + ("\n✅ Бот проверил: пустых пунктов нет, сверка со сделкой сошлась." if not probs else
              (f"\n⚠ Не заполнено: {gl}" if gl else "") + (f"\n⚠ Сверка: {'; '.join(bad[:3])}" if bad else "")
              + f"\nМОП отправил с замечаниями: «{reason[:300]}»")
           + "\nОткройте Пульт → «Договоры на утверждение».")
    for h in heads:
        try:
            notify.SEND(h["tg_id"], txt, [[{"text": "Открыть Пульт", "web_app": {"url": settings.public_origin.rstrip("/") + "/"}}]])
        except Exception:  # noqa: BLE001 — бот не дошёл: договор всё равно на Пульте
            pass
    return {"ok": True, "status": "sent"}


# ---------- API: HEAD ----------
CHECK_V = 4   # правила сверки поменялись (06.12, договор 1757) — ожидающие договоры перепроверяются один раз
HEAD_BOT = {"id": None, "role_code": "head", "full_name": "Claude (сверка договора)", "status": "active"}


def recheck(conn, r: dict) -> dict:
    """Сверка заново по текущим правилам и текущей сделке; сохраняем, чтобы не звать Claude на каждом открытии Пульта."""
    checks = _check(HEAD_BOT, r["deal_id"], r["kind"], r["name"], bytes(r["file"]), r["fields"] or {})
    terms = {**(r["terms"] or {}), "checks_v": CHECK_V}
    conn.execute("UPDATE contract_reviews SET checks=%s, terms=%s WHERE id=%s",
                 (json.dumps(checks, ensure_ascii=False), json.dumps(terms, ensure_ascii=False), r["id"]))
    return {**r, "checks": checks, "terms": terms}


def pending(conn) -> list[dict]:
    rows = conn.execute("""SELECT c.*, pe.full_name AS by_name, NULL AS head_name FROM contract_reviews c
                           LEFT JOIN people pe ON pe.id=c.created_by WHERE c.status='sent' ORDER BY c.sent_at""").fetchall()
    out = []
    for r in rows:
        fresh = (r["terms"] or {}).get("checks_v") != CHECK_V
        if fresh:
            r = recheck(conn, r)
        if r["name"].lower().endswith(".docx"):
            try:
                r = {**r, "gaps": gaps(bytes(r["file"]))}   # по текущим правилам — без старого мусора (06.12)
            except Exception:  # noqa: BLE001
                pass
        probs = problems(r)
        if fresh and probs and not (r["terms"] or {}).get("send_note"):
            # отправлен до проверки ботом (HEAD 07.12 «что бы мне все проверенное приходило»): бот возвращает МОП сам
            text = "Бот вернул на доработку: " + "; ".join(probs[:6])
            conn.execute("UPDATE contract_reviews SET status='returned', decided_at=now(), comment=%s, gaps=%s WHERE id=%s",
                         (text[:2000], json.dumps(r["gaps"] or [], ensure_ascii=False), r["id"]))
            db.audit(conn, None, "contract_bot_return", "deal", r["deal_id"], {"review": r["id"], "problems": probs[:6]})
            _tell_mop(r, f"↩️ Бот вернул договор по сделке № {r['deal_id']} — HEAD получает только проверенное:\n• "
                      + "\n• ".join(probs[:6]) + "\n\nИсправьте в «Документах» → «Помощник по договору» и отправьте снова.")
            continue
        out.append(_row(r))
    return out


class ReturnIn(BaseModel):
    comment: str = Field(min_length=3, max_length=2000)


def _tell_mop(r: dict, text: str) -> None:
    from . import notify
    with db.pool.connection() as conn:
        m = conn.execute("SELECT tg_id FROM people WHERE id=%s AND tg_id IS NOT NULL", (r["created_by"],)).fetchone()
    if m:
        try:
            notify.SEND(m["tg_id"], text, [[notify.deal_button(r["deal_id"], "Открыть сделку")]])
        except Exception:  # noqa: BLE001
            pass


@router.post("/head/contracts/{rid}/approve")
def api_approve(rid: int, p: dict = Depends(require_head)):
    """«Утвердить»: файл — в сделку (поле документа), стадия по договору, копия на Диск, МОП — в бот."""
    import tempfile
    from pathlib import Path
    from . import bxw
    r = _get(rid)
    if r["status"] != "sent":
        raise HTTPException(409, "договор не на утверждении")
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "f.bin"
        path.write_bytes(bytes(r["file"]))
        title = bxw.KIND_TITLE[r["kind"]]
        out = bxw.write(p, r["deal_id"], f"{title}: {r['name']} (утвердил HEAD)", {}, f"{title} «{r['name']}» утвердил HEAD — можно отправлять клиенту",
                        (path, r["name"], bxw.KIND_FIELD[r["kind"]]), stage_for=r["kind"])
        if out.get("bx") == "ok":
            bxw.to_drive(r["deal_id"], path, r["name"])
    if out.get("bx") not in ("ok", "off"):
        raise HTTPException(502, "Битрикс не принял: " + (out.get("error") or ""))
    with db.pool.connection() as conn:
        conn.execute("UPDATE contract_reviews SET status='approved', decided_by=%s, decided_at=now() WHERE id=%s", (p["id"], rid))
        db.audit(conn, p["id"], "contract_approve", "deal", r["deal_id"], {"review": rid, "bx": out.get("bx")})
    _tell_mop(r, f"✅ HEAD утвердил договор по сделке № {r['deal_id']} — можно отправлять клиенту. Файл в сделке.")
    return {"ok": True, "bx": out.get("bx"), "stage": out.get("stage")}


@router.post("/head/contracts/{rid}/return")
def api_return(rid: int, body: ReturnIn, p: dict = Depends(require_head)):
    """«Вернуть»: МОП получает комментарий в бот, в ленту сделки — отметка."""
    from . import bxw
    r = _get(rid)
    if r["status"] != "sent":
        raise HTTPException(409, "договор не на утверждении")
    with db.pool.connection() as conn:
        conn.execute("UPDATE contract_reviews SET status='returned', decided_by=%s, decided_at=now(), comment=%s WHERE id=%s",
                     (p["id"], body.comment.strip(), rid))
        db.audit(conn, p["id"], "contract_return", "deal", r["deal_id"], {"review": rid, "comment": body.comment[:300]})
    if bxw.enabled():
        try:
            bxw.write(p, r["deal_id"], "договор вернул HEAD", {}, f"договор «{r['name']}» HEAD вернул на доработку: {body.comment.strip()}")
        except Exception:  # noqa: BLE001 — лента не записалась: МОП всё равно узнает из бота
            pass
    _tell_mop(r, f"↩️ HEAD вернул договор по сделке № {r['deal_id']}:\n{body.comment.strip()}\n\nИсправьте в «Документах» → «Помощник по договору» и отправьте снова.")
    return {"ok": True}
