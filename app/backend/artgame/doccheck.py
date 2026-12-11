"""Проверка КП, договора и счёта перед отправкой клиенту (HEAD 03.12.2026: «Claude проверяет КП и договор»).

Что сверяем (всё — с данными сделки и «Значениями», в коде цифр нет):
- Исполнитель: тот, через кого идёт сделка (MYCOMPANY_ID). По умолчанию ИП Яковлев. ИП Артамонов — только пока его
  счёт действует (fin_accounts.valid_until, HEAD 11.11: до 31.12.2026).
- НДС: у ИП Яковлев — ставка vat из «Значений», сумма НДС = итог × vat / (100 + vat) «в том числе»; у ИП Артамонов и
  «без документов» НДС в документе быть не должно.
- Сумма: КП и договор — согласованное КП (kp_agreed), иначе расчёт/сумма сделки; счёт — сумма счёта со страницы.
  Сумма прописью = сумме цифрами.
- Клиент: БИН/ИИН в документе — как в реквизитах компании в Битриксе, и контрольная цифра сходится.
- Договор: № договора = № сделки (решение 03.11).

Документ читает Claude (ai.model("doccheck"), по умолчанию Haiku): PDF, фото, docx, xlsx. Без ключа — простые правила
по тексту docx/xlsx; PDF без ключа не проверяется, так и пишем. Результат — в doc_checks и на экран МОП. В Битрикс не пишет.
"""
import json
import re
from datetime import date
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from . import bx, db, requisites
from .config import settings
from .work import active

router = APIRouter(prefix="/api")

KINDS = {"kp": "КП", "dogovor": "Договор", "eskiz": "Договор на эскиз", "invoice": "Счёт", "avr": "АВР"}
YAKOVLEV, ARTAMONOV, NO_DOCS = "1103", "2069", "2071"
EXEC = {YAKOVLEV: "Яковлев", ARTAMONOV: "Артамонов"}   # фамилия исполнителя — так она стоит в документах
TOL = 1.0   # ₸: округление до тенге

SCHEMA = {
    "type": "object",
    "properties": {
        "doc_type": {"type": "string", "enum": ["kp", "dogovor", "eskiz", "invoice", "avr", "other"]},
        "doc_no": {"type": "string", "description": "номер документа/договора, как написан"},
        "executor": {"type": "string", "description": "исполнитель / поставщик полностью (ИП …)"},
        "executor_bin": {"type": "string", "description": "ИИН/БИН исполнителя, 12 цифр"},
        "client": {"type": "string", "description": "заказчик / покупатель, как в документе"},
        "client_bin": {"type": "string", "description": "БИН/ИИН заказчика, 12 цифр; пусто, если нет"},
        "total": {"type": "number", "description": "итоговая сумма к оплате цифрами, ₸; 0, если нет"},
        "total_words_value": {"type": "number", "description": "итог, записанный прописью, переведённый в число; 0, если прописи нет"},
        "vat_rate": {"type": "number", "description": "ставка НДС в %, если указана; 0, если нет"},
        "vat_amount": {"type": "number", "description": "сумма НДС цифрами, ₸; 0, если нет"},
        "says_no_vat": {"type": "boolean", "description": "в документе прямо написано «без НДС» / «НДС не облагается»"},
        "advance_pct": {"type": "number", "description": "аванс/предоплата в %, если есть; 0, если нет"},
        "notes": {"type": "string", "description": "только явные ошибки: итоговые суммы в разных местах разные, строки не дают итог, чужое имя клиента; пусто, если нет"},
    },
    "required": ["doc_type", "doc_no", "executor", "executor_bin", "client", "client_bin", "total", "total_words_value",
                 "vat_rate", "vat_amount", "says_no_vat", "advance_pct", "notes"],
    "additionalProperties": False,
}


# ---------- что должно быть ----------

def _artamonov_until() -> date | None:
    with db.pool.connection() as conn:
        r = conn.execute("SELECT valid_until FROM fin_accounts WHERE code='artamonov'").fetchone()
    return r["valid_until"] if r else None


def expected(p: dict, deal_id: int, kind: str, page: dict | None = None) -> dict:
    """Что должно стоять в документе этой сделки. page — суммы со страницы документов (total, invSum)."""
    from . import deal_money
    from .kpagree import get as kp_agreed
    page = page or {}
    d = bx._deal(p, deal_id, fresh=True)
    myco = str(d.get("MYCOMPANY_ID") or "") or YAKOVLEV
    vat = deal_money.vat_of({**d, "MYCOMPANY_ID": myco})
    total, why = None, ""
    if kind in ("kp", "dogovor"):
        a = kp_agreed(deal_id)
        if a:
            total, why = float(a["total"]), "согласованное КП"
        elif float(page.get("total") or 0):
            total, why = float(page["total"]), "расчёт на странице"
        elif float(d.get("OPPORTUNITY") or 0):
            total, why = float(d["OPPORTUNITY"]), "сумма сделки"
    elif kind == "invoice" and float(page.get("invSum") or 0):
        total, why = float(page["invSum"]), "сумма счёта на странице"
    req = None
    if int(d.get("COMPANY_ID") or 0):
        try:
            req = bx.requisites(d.get("COMPANY_ID"))
        except Exception:  # noqa: BLE001 — реквизиты не прочитались: клиента не сверяем
            req = None
    try:
        area = float(str(d.get(bx.AREA) or 0).replace(",", ".") or 0)
    except ValueError:
        area = 0.0
    return {"deal": deal_id, "kind": kind, "myco": myco, "vat": vat, "total": total, "total_why": why, "area": area,
            "client_bin": requisites.digits((req or {}).get("cbin")), "client_name": (req or {}).get("cname") or "",
            "artamonov_until": _artamonov_until() if myco == ARTAMONOV else None}


# ---------- что в документе ----------

def _ai(content: list[dict]) -> dict:
    from . import ai
    r = ai.client(timeout=90).messages.create(
        model=ai.model("doccheck"), max_tokens=4000,
        output_config={"effort": "low", "format": {"type": "json_schema", "schema": SCHEMA}},
        system=("Ты проверяешь документ студии ARTGAME (Казахстан) перед отправкой клиенту: коммерческое предложение, договор, "
                "счёт на оплату или акт. Перепиши из документа ровно то, что там написано: стороны, номера, итог, НДС, "
                "сумму прописью (переведи в число). Ничего не исправляй и не додумывай; чего нет — 0 или пусто. "
                "В notes — только явные ошибки, в которых ты уверен: суммы строк не дают итог, в разных пунктах разные ИТОГОВЫЕ "
                "суммы, чужое имя клиента. Цена за 1 кв. м, ставка или сумма аванса — не итог, не путай их. Пустые места "
                "(____) в notes не пиши — их показывает отдельная проверка. Нет явных ошибок — notes пусто."),
        messages=[{"role": "user", "content": content + [{"type": "text", "text": "Разбери документ."}]}],
    )
    if r.stop_reason == "refusal":
        raise RuntimeError("ИИ отказался читать документ")
    return json.loads(next((b.text for b in r.content if b.type == "text"), "{}"))


def _num(s: str) -> float:
    return float(re.sub(r"[\s ]", "", s).replace(",", "."))


def _rules(text: str) -> dict:
    """Без ключа: исполнитель, БИНы, итог и НДС — по словам рядом с числами."""
    f = {k: "" for k in SCHEMA["properties"]}
    f.update(total=0, total_words_value=0, vat_rate=0, vat_amount=0, advance_pct=0, says_no_vat=bool(re.search(r"без\s+НДС|НДС\s+не\s+облага", text, re.I)))
    m = re.search(r"ИП\s+(Яковлев|Артамонов)\w*", text)
    f["executor"] = m.group(0) if m else ""
    n = r"(\d{1,3}(?:[\s ]\d{3})+(?:[.,]\d{1,2})?|\d+(?:[.,]\d{1,2})?)"
    m = re.search(r"(?:Итого к оплате|Всего к оплате|Итого|Всего|Стоимость[^\n]{0,40}составляет)\D{0,30}" + n, text, re.I)
    if m:
        f["total"] = _num(m.group(1))
    m = re.search(r"(?:в том числе|в т\.\s?ч\.)\s*НДС\s*(?:\(?\d{1,2}\s*%\)?)?[^\dА-Яа-яA-Za-z\n]{0,20}" + n, text, re.I) or re.search(r"НДС\s*\(?\d{1,2}\s*%\)?\D{0,10}" + n, text, re.I)
    if m:
        f["vat_amount"] = _num(m.group(1))
    m = re.search(r"НДС\D{0,10}(\d{1,2})\s*%", text, re.I)
    if m:
        f["vat_rate"] = float(m.group(1))
    for ln in text.splitlines():   # БИН клиента — в строке заказчика/покупателя
        m = re.search(r"(?:Заказчик|Покупатель|Клиент|Получатель услуг)[^\n]*?(?:БИН|ИИН)\D{0,5}(\d{12})", ln, re.I)
        if m:
            f["client_bin"] = m.group(1)
            break
    m = re.search(r"№\s*([\w/-]+)", text)
    f["doc_no"] = m.group(1) if m else ""
    low = text.lower()
    f["doc_type"] = ("invoice" if "счет на оплату" in low or "счёт на оплату" in low else "avr" if "акт выполненных" in low
                     else "eskiz" if "эскиз" in low and "договор" in low else "dogovor" if "договор" in low[:300] else "kp")
    return f


def read(data: bytes, mime: str) -> tuple[dict | None, str, str]:
    """(факты, source, note). Факты None — документ не прочитан."""
    if settings.anthropic_key:
        try:
            f = _ai(requisites.blocks([(data, mime)]))
            text = requisites.office_text(data) if "officedocument" in mime else ""
            if text:
                f["_costs"] = _costs(text)   # итоги «Стоимость Работ» из самого текста — сверить заметку Claude (06.12)
            return f, "ai", ""
        except Exception as ex:  # noqa: BLE001
            note = f"ИИ не ответил ({str(ex)[:80]})"
    else:
        note = ""
    text = requisites.office_text(data)
    if text.strip():
        return _rules(text), "rules", (note + ", " if note else "") + "проверено по правилам, без Claude"
    return None, "none", (note + ". " if note else "") + "PDF и фото проверяет Claude — ключа на сервере нет"


def _costs(text: str) -> list[float]:
    """Все суммы после «Стоимость Работ …» (п. 3.1, ТЗ п. 7) — без цены за 1 кв. м."""
    out = []
    for m in re.finditer(r"Стоимост\w*\s+Работ[^.;\n]{0,40}?(\d{1,3}(?:[\s\u00a0]\d{3})+|\d{4,})(?:[.,]\d{1,2})?\s*(?:\(|тенге|тг|₸)", text, re.I):
        if not re.search(r"кв\.?\s*м|м²|за\s*1", text[m.start():m.end() + 25], re.I):
            out.append(_num(m.group(1)))
    return out


def _rate_only(notes: str, total: float, costs: list, area: float) -> bool:
    """Заметка Claude про суммы не подтверждается: все числа в ней — итог, площадь или цена за м², которая × площадь = итог;
    либо в тексте договора все «Стоимость Работ» равны итогу."""
    if not re.search(r"итог|стоимост|сумм|расход", notes, re.I):
        return False
    if costs and all(abs(c - total) <= TOL for c in costs):
        return True
    nums = {_num(x) for x in re.findall(r"\d{1,3}(?:[\s\u00a0]\d{3})+|\d{4,}", notes)}
    other = [n for n in nums if abs(n - total) > TOL and not (area and abs(n * area - total) <= max(TOL, total * 0.001))]
    return bool(nums) and not other


# ---------- сверка ----------

def _fmt(x: float) -> str:
    return f"{x:,.0f}".replace(",", " ") + " ₸"


def compare(exp: dict, f: dict, today: date | None = None) -> list[dict]:
    """Список пунктов {ok, text}. ok=False — исправить до отправки клиенту."""
    today = today or date.today()
    out = []

    def add(ok, text):
        out.append({"ok": bool(ok), "text": text})

    ex = str(f.get("executor") or "")
    want = EXEC.get(exp["myco"])
    if exp["myco"] == NO_DOCS:
        named = next((v for v in EXEC.values() if v in ex), "")
        add(False, (f"В документе исполнитель ИП {named}, а в сделке стоит «Без ИП, без документов». Поменяйте в сделке "
                    f"«через что проходит сделка» на ИП {named}, иначе НДС и налог посчитаются неверно.") if named else
            "Сделка «Без ИП, без документов» — документы ей не нужны. Если нужен, поменяйте в сделке «через что проходит сделка».")
    elif want:
        other = [v for k, v in EXEC.items() if k != exp["myco"] and v in ex]
        if other:
            add(False, f"Исполнитель в документе — ИП {other[0]}, а сделка идёт через ИП {want}")
        elif ex and want not in ex:
            add(False, f"Исполнитель в документе «{ex}», а должен быть ИП {want}")
        elif ex:
            add(True, f"Исполнитель: ИП {want}")
        else:
            add(False, f"Не нашёл исполнителя в документе — должен быть ИП {want}")
    if exp["myco"] == ARTAMONOV:
        until = exp.get("artamonov_until")
        if until and today > until:
            add(False, f"ИП Артамонов — только до {until:%d.%m.%Y}. Сейчас документы — через ИП Яковлев (НДС).")
        elif until:
            add(True, f"ИП Артамонов действует до {until:%d.%m.%Y}")

    total = float(f.get("total") or 0)
    vat = float(exp.get("vat") or 0)
    if exp.get("total") is not None and exp["kind"] in ("kp", "dogovor", "invoice"):
        if not total:
            add(False, f"Не нашёл итоговую сумму — должна быть {_fmt(exp['total'])} ({exp['total_why']})")
        elif abs(total - exp["total"]) > TOL:
            add(False, f"Итог {_fmt(total)}, а должен быть {_fmt(exp['total'])} ({exp['total_why']})")
        else:
            add(True, f"Итог {_fmt(total)} — как {exp['total_why']}")
    words = float(f.get("total_words_value") or 0)
    if total and words and abs(words - total) > TOL:
        add(False, f"Сумма прописью ({_fmt(words)}) не равна сумме цифрами ({_fmt(total)})")
    elif total and words:
        add(True, "Сумма прописью совпадает")

    va, vr = float(f.get("vat_amount") or 0), float(f.get("vat_rate") or 0)
    if exp["myco"] == NO_DOCS:
        pass
    elif vat:
        need = round(total * vat / (100 + vat), 2) if total else 0
        if f.get("says_no_vat") and not va:
            add(False, f"В документе «без НДС», а у ИП Яковлев НДС {vat:g}% входит в цену")
        elif vr and abs(vr - vat) > 0.01:
            add(False, f"Ставка НДС в документе {vr:g}%, по «Значениям» — {vat:g}%")
        elif total and not va:
            add(False, f"Нет строки «в т.ч. НДС {vat:g}%» — должно быть {_fmt(need)}")
        elif total and abs(va - need) > max(TOL, need * 0.001):
            add(False, f"НДС {_fmt(va)}, а от итога {_fmt(total)} должно быть {_fmt(need)} (в т.ч. {vat:g}%)")
        elif total:
            add(True, f"НДС {vat:g}% в т.ч. — {_fmt(va)}")
    elif va or vr:
        add(False, f"У ИП {EXEC.get(exp['myco'], '')} НДС нет, а в документе указан НДС" + (f" {_fmt(va)}" if va else ""))
    else:
        add(True, "Без НДС — верно для этой сделки")

    cb, wb = requisites.digits(f.get("client_bin")), exp.get("client_bin") or ""
    if cb and not requisites.bin_ok(cb):
        add(False, f"БИН/ИИН клиента {cb} — не сходится контрольная цифра, опечатка")
    if cb and wb and cb != wb:
        add(False, f"БИН/ИИН клиента в документе {cb}, в карточке компании — {wb}")
    elif cb and wb:
        add(True, f"БИН/ИИН клиента {cb} — как в карточке компании")
    elif wb and exp["kind"] in ("dogovor", "eskiz", "invoice", "avr") and not cb:
        add(False, f"В документе нет БИН/ИИН клиента — в карточке компании {wb}")

    if exp["kind"] == "dogovor":
        no = requisites.digits(f.get("doc_no"))
        if no and no != str(exp["deal"]):
            add(False, f"№ договора {f.get('doc_no')}, а должен быть № сделки {exp['deal']}")
        elif no:
            add(True, f"№ договора = № сделки {exp['deal']}")
    notes = str(f.get("notes") or "").strip()
    costs = f.get("_costs") or []
    if notes and total and _rate_only(notes, total, costs, float(exp.get("area") or 0)):
        notes = ""   # заметка Claude о «разных итогах» — это цена за м² × площадь = итог (1757, HEAD 06–07.12)
    if notes:
        add(False, "Claude заметил: " + notes[:300])
    return out


def run(p: dict, deal_id: int, kind: str | None, name: str, data: bytes, mime: str, page: dict | None = None) -> dict:
    from .bxw import kind_of
    facts, source, note = read(data, mime)
    kind = kind or kind_of(name)
    if facts and not kind:
        kind = facts.get("doc_type") if facts.get("doc_type") in KINDS else None
    kind = kind or "kp"
    if facts is None:
        items, ok = [], None
    else:
        items = compare(expected(p, deal_id, kind, page), facts)
        ok = all(x["ok"] for x in items)
    bad = [x["text"] for x in items if not x["ok"]]
    with db.pool.connection() as conn:
        row = conn.execute(
            "INSERT INTO doc_checks (deal_id, kind, name, ok, items, facts, source, note, person_id) "
            "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id, created_at",
            (deal_id, kind, name[:200], ok, json.dumps(items, ensure_ascii=False), json.dumps(facts or {}, ensure_ascii=False),
             source, note[:300], p["id"])).fetchone()
        db.audit(conn, p["id"], "doc_check", "deal", deal_id, {"kind": kind, "ok": ok, "bad": bad[:5], "source": source})
    return {"id": row["id"], "kind": kind, "title": KINDS.get(kind, kind), "ok": ok, "items": items, "bad": bad,
            "source": source, "note": note, "at": row["created_at"].isoformat()}


def mime_of(name: str, given: str = "") -> str:
    ext = Path(name).suffix.lower()
    return {".pdf": "application/pdf", ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp",
            ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"}.get(ext, given or "application/octet-stream")


def from_page(p: dict, deal_id: int, name: str, fid: str, page: dict) -> dict:
    """Документ только что скачан на странице МОП (КП, договор, счёт) — проверяем тот же файл."""
    from .bxw import kind_of
    from .places import DL_DIR
    kind = kind_of(name)
    if not deal_id or kind not in KINDS:
        return {"ok": None, "skip": True}
    path = DL_DIR / f"{fid}.bin" if fid and fid.isalnum() else None
    if not path or not path.exists():
        return {"ok": None, "skip": True}
    bx._deal(p, deal_id)
    return run(p, deal_id, kind, name, path.read_bytes(), mime_of(name), page)


# ---------- API ----------

class CheckIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    data: str = Field(min_length=30, max_length=15_000_000)   # data:URL
    kind: str | None = None


@router.post("/bx/deals/{deal_id}/doccheck")
def api_check(deal_id: int, body: CheckIn, p: dict = Depends(active)):
    """«Проверить перед отправкой»: любой файл КП/договора/счёта (свой или из генератора). Ничего не пишет в Битрикс."""
    bx._deal(p, deal_id)
    if body.kind and body.kind not in KINDS:
        raise HTTPException(400, "какой документ: КП, договор, счёт или АВР")
    data, mime = requisites.decode(body.data)
    return run(p, deal_id, body.kind, body.name, data, mime_of(body.name, mime))


@router.get("/bx/deals/{deal_id}/doccheck")
def api_last(deal_id: int, p: dict = Depends(active)):
    """Последняя проверка каждого вида документа по сделке — для карточки."""
    bx._deal(p, deal_id)
    with db.pool.connection() as conn:
        rows = conn.execute("SELECT DISTINCT ON (kind) id, kind, name, ok, items, source, note, created_at FROM doc_checks "
                            "WHERE deal_id=%s ORDER BY kind, id DESC", (deal_id,)).fetchall()
    return {"checks": [{**r, "title": KINDS.get(r["kind"], r["kind"]), "at": r["created_at"].isoformat(),
                        "bad": [x["text"] for x in r["items"] if not x["ok"]]} for r in rows]}
