"""Реквизиты клиента — максимально сами (HEAD 03.12.2026: «нужно чтобы реквизиты автоматически заполнялись в карточки
компаний, максимально автоматизированно»).

- БИН/ИИН проверяется по контрольной цифре (алгоритм РК) — опечатку видно сразу, без сети.
- По БИН — открытый реестр Бюро национальной статистики (stat.gov.kz): название, руководитель, юр. адрес, ОКЭД.
  Сеть не ответила — честно «реестр не ответил», МОП заполняет сам.
- Из файла, фото или текста (карточка предприятия, анкета, скан счёта, переписка) Claude достаёт все реквизиты.
  Модель — ai.model("requisites"), по умолчанию Haiku: дёшево, реквизиты — простой разбор.

Здесь ничего не пишется в Битрикс. В компанию сделки реквизиты пишет mopcrm (POST /bx/deals/{id}/client) — тот же
путь, что с 25.11, после «Сохранить» МОП. Этот модуль зовёт и робот звонков/переписки (enrich).
"""
import base64
import io
import json
import re
import time
import zipfile

import httpx
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from . import db
from .config import settings
from .work import active

router = APIRouter(prefix="/api")

# открытый реестр юрлиц и ИП (Бюро нацстатистики): новый адрес и старый, отвечает тот, что жив
REGISTRY = ("https://stat.gov.kz/api/juridical/counter/api/", "https://old.stat.gov.kz/api/juridical/counter/api/")
_cache: dict[str, tuple[float, dict]] = {}
CACHE_S = 24 * 3600
MAX_FILE = 10 * 1024 * 1024


def digits(s) -> str:
    return re.sub(r"\D", "", str(s or ""))


def bin_ok(s) -> bool:
    """Контрольная цифра БИН/ИИН (одна формула для обоих): веса 1..11, при остатке 10 — веса 3..11,1,2; снова 10 — номер неверный."""
    d = digits(s)
    if len(d) != 12:
        return False
    n = [int(c) for c in d]
    k = sum(n[i] * (i + 1) for i in range(11)) % 11
    if k == 10:
        k = sum(n[i] * ((i + 2) % 11 + 1) for i in range(11)) % 11
        if k == 10:
            return False
    return k == n[11]


def kind_of_bin(s) -> str:
    """5-я цифра БИН юрлица — 4/5/6 (тип), у ИИН — век рождения 1–6. Пятая 4–6 → юрлицо, иначе — человек (ИП/физлицо)."""
    d = digits(s)
    return "ТОО" if len(d) == 12 and d[4] in "456" else "ИП"


def _registry(b: str) -> dict | None:
    for url in REGISTRY:
        try:
            r = httpx.get(url, params={"bin": b, "lang": "ru"}, timeout=6, headers={"User-Agent": "artgame-app"})
            if r.status_code != 200:
                continue
            j = r.json()
        except Exception:  # noqa: BLE001 — следующий адрес или «не ответил»
            continue
        obj = j.get("obj") if isinstance(j, dict) else None
        if j.get("success") and isinstance(obj, dict) and obj.get("name"):
            return obj
        if isinstance(j, dict) and j.get("success") is False:
            return {}   # реестр ответил: такого номера нет
    return None


def lookup(b) -> dict:
    """{bin, bin_ok, check: ok|bad|notfound|offline, company, signer, address, oked, kind, ip}. Никогда не падает."""
    b = digits(b)
    out = {"bin": b, "bin_ok": bin_ok(b), "check": "bad", "company": "", "signer": "", "address": "", "oked": "",
           "kind": kind_of_bin(b) if len(b) == 12 else "", "source": ""}
    if not out["bin_ok"]:
        return out
    hit = _cache.get(b)
    if hit and time.time() - hit[0] < CACHE_S:
        return {**out, **hit[1]}
    obj = _registry(b)
    if obj is None:
        return {**out, "check": "offline"}
    if not obj:
        res = {"check": "notfound"}
    else:
        ip = bool(obj.get("ip")) or str(obj.get("name") or "").upper().startswith("ИП")
        res = {"check": "ok", "company": _clean(obj.get("name")), "signer": _clean(obj.get("fio")),
               "address": _clean(obj.get("katoAddress")), "oked": " ".join(x for x in (_clean(obj.get("okedCode")), _clean(obj.get("okedName"))) if x),
               "kind": "ИП" if ip else "ТОО", "source": "stat.gov.kz"}
    _cache[b] = (time.time(), res)
    return {**out, **res}


def _clean(v) -> str:
    return re.sub(r"\s+", " ", str(v or "")).strip()


def enrich(client: dict) -> dict:
    """Дозаполнить найденное (из переписки, звонка, файла) реестром по БИН. Пустое заполняется, введённое человеком
    не перетирается; расхождения — в warnings. Для робота звонков: requisites.enrich(deal_autofill.client)."""
    c = dict(client or {})
    b = digits(c.get("bin"))
    if not b:
        return {**c, "bin_check": "none", "warnings": []}
    r = lookup(b)
    warn = []
    if not r["bin_ok"]:
        warn.append(f"БИН/ИИН {b}: не сходится контрольная цифра — опечатка")
    if r["check"] == "notfound":
        warn.append(f"{b} нет в реестре юрлиц и ИП")
    if r["check"] == "ok":
        if c.get("company") and not _same_name(c["company"], r["company"]):
            warn.append(f"по БИН в реестре «{r['company']}», а в документе «{c['company']}»")
        for k in ("company", "signer", "address"):
            if not str(c.get(k) or "").strip() and r[k]:
                c[k] = r[k]
        if not c.get("type"):
            c["type"] = r["kind"]
    c.update(bin=b, bin_ok=r["bin_ok"], bin_check=r["check"], oked=r.get("oked", ""), warnings=warn)
    return c


def _same_name(a: str, b: str) -> bool:
    def core(s):
        s = re.sub(r"(?i)\b(тоо|ип|ао|товарищество с ограниченной ответственностью|индивидуальный предприниматель)\b", " ", s or "")
        return re.sub(r"[^0-9a-zа-яёәғқңөұүһі]", "", s.lower())
    x, y = core(a), core(b)
    return bool(x and y) and (x in y or y in x)


# ---------- разбор файла / фото / текста ----------

SCHEMA = {
    "type": "object",
    "properties": {
        "type": {"type": "string", "enum": ["ТОО", "ИП", "Физлицо", ""], "description": "кто клиент; пусто, если не ясно"},
        "company": {"type": "string", "description": "юрлицо как в документе: ТОО «…» / ИП …; пусто у физлица"},
        "bin": {"type": "string", "description": "БИН (ТОО) или ИИН (ИП, физлицо), 12 цифр; пусто, если нет"},
        "signer": {"type": "string", "description": "ФИО руководителя / подписанта"},
        "signer_pos": {"type": "string", "description": "должность подписанта (Директор, Генеральный директор…)"},
        "basis": {"type": "string", "description": "на основании чего действует: Устава, доверенности №…, талона"},
        "address": {"type": "string", "description": "юридический адрес полностью"},
        "bank": {"type": "string", "description": "название банка"},
        "bik": {"type": "string", "description": "БИК банка, 8 знаков латиницей"},
        "iik": {"type": "string", "description": "ИИК / IBAN, KZ и 18 знаков"},
        "kbe": {"type": "string", "description": "КБе, 2 цифры"},
        "name": {"type": "string", "description": "контактное лицо или ФИО физлица"},
        "phone": {"type": "string"},
        "email": {"type": "string"},
    },
    "required": ["type", "company", "bin", "signer", "signer_pos", "basis", "address", "bank", "bik", "iik", "kbe", "name", "phone", "email"],
    "additionalProperties": False,
}


def office_text(data: bytes) -> str:
    """Текст из .docx / .xlsx без лишних библиотек: XML внутри zip."""
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        return ""
    parts = []
    for n in z.namelist():
        if n == "word/document.xml" or n == "xl/sharedStrings.xml" or (n.startswith("xl/worksheets/sheet") and n.endswith(".xml")):
            x = z.read(n).decode("utf-8", "ignore")
            x = re.sub(r"</w:p>|</row>|</si>", "\n", x)
            x = re.sub(r"<w:tab/>|</c>", "\t", x)
            x = re.sub(r"<[^>]+>", "", x)
            parts.append(re.sub(r"[ \t]+\n", "\n", x))
    import html
    return html.unescape("\n".join(parts))


def blocks(files: list[tuple[bytes, str]], text: str = "") -> list[dict]:
    """Содержимое для Claude: фото — image, PDF — document, docx/xlsx — текстом."""
    out = []
    for data, mime in files:
        b64 = base64.b64encode(data).decode()
        if mime in ("image/jpeg", "image/png", "image/webp", "image/gif"):
            out.append({"type": "image", "source": {"type": "base64", "media_type": mime, "data": b64}})
        elif mime == "application/pdf":
            out.append({"type": "document", "source": {"type": "base64", "media_type": "application/pdf", "data": b64}})
        else:
            t = office_text(data)
            if t.strip():
                out.append({"type": "text", "text": "Файл:\n" + t[:40000]})
    if text.strip():
        out.append({"type": "text", "text": "Текст:\n" + text[:20000]})
    return out


def _ai(content: list[dict]) -> dict:
    from . import ai
    r = ai.client(timeout=90).messages.create(
        model=ai.model("requisites"), max_tokens=4000,
        output_config={"effort": "low", "format": {"type": "json_schema", "schema": SCHEMA}},
        system=("Ты помогаешь менеджеру студии ARTGAME (Казахстан) внести реквизиты клиента для договора. Перед тобой карточка "
                "предприятия, анкета, счёт, скан или переписка. Перепиши реквизиты КЛИЕНТА точно как в документе, цифры — "
                "без пробелов. Реквизиты исполнителя (ИП Яковлев, ИП Артамонов, ARTGAME) не бери. Ничего не выдумывай: "
                "чего нет — пусто."),
        messages=[{"role": "user", "content": content + [{"type": "text", "text": "Достань реквизиты клиента."}]}],
    )
    if r.stop_reason == "refusal":
        raise RuntimeError("ИИ отказался разбирать")
    return json.loads(next((b.text for b in r.content if b.type == "text"), "{}"))


def _rules(text: str) -> dict:
    """Без ключа Claude — то, что надёжно ловится шаблонами."""
    out = {k: "" for k in SCHEMA["properties"]}
    m = re.search(r"(?:БИН|ИИН|BIN|IIN)\D{0,5}(\d{12})", text, re.I) or re.search(r"\b(\d{12})\b", text)
    if m:
        out["bin"] = m.group(1)
    m = re.search(r"\bKZ[0-9A-Z]{18}\b", re.sub(r"(?<=[0-9A-Z]) (?=[0-9A-Z])", "", text.upper()))
    if m:
        out["iik"] = m.group(0)
    m = re.search(r"(?:БИК|BIC|SWIFT)\W{0,5}([A-Z0-9]{8})\b", text, re.I)
    if m:
        out["bik"] = m.group(1).upper()
    m = re.search(r"(ТОО\s*[«\"][^»\"]+[»\"]|ИП\s+[А-ЯЁ][\w-]+(?:\s+[А-ЯЁ][\w.-]*){0,2})", text)
    if m:
        out["company"] = m.group(1)
        out["type"] = "ИП" if m.group(1).startswith("ИП") else "ТОО"
    m = re.search(r"(?:\+7|8)[\s(-]*\d{3}[\s)-]*\d{3}[\s-]*\d{2}[\s-]*\d{2}", text)
    if m:
        out["phone"] = m.group(0)
    m = re.search(r"[\w.+-]+@[\w-]+\.[\w.]+", text)
    if m:
        out["email"] = m.group(0)
    m = re.search(r"(?:Юридический адрес|Юр\.? ?адрес|Адрес)\s*[:\-]?\s*([^\n]{8,200})", text, re.I)
    if m:
        out["address"] = m.group(1).strip()
    return out


def parse(files: list[tuple[bytes, str]], text: str = "") -> dict:
    """Реквизиты из файлов/фото/текста + проверка по реестру. {client, source, note}. Ничего не пишет."""
    source, note = "rules", ""
    if settings.anthropic_key:
        try:
            raw, source = _ai(blocks(files, text)), "ai"
        except Exception as ex:  # noqa: BLE001 — ИИ не ответил: правила по тексту, и честно говорим
            raw, note = _rules(text + "\n" + "\n".join(office_text(d) for d, _ in files)), f"ИИ не ответил ({str(ex)[:80]}), разобрал шаблонами"
    else:
        raw = _rules(text + "\n" + "\n".join(office_text(d) for d, _ in files))
        if any(m.startswith("image/") or m == "application/pdf" for _, m in files):
            note = "Фото и PDF читает Claude — ключа на сервере нет, разобран только текст"
    c = {k: _clean(raw.get(k)) for k in SCHEMA["properties"]}
    c["bin"], c["bik"] = digits(c["bin"]), c["bik"].upper().replace(" ", "")
    c["iik"] = re.sub(r"\s", "", c["iik"].upper())
    if c["type"] not in ("ТОО", "ИП", "Физлицо"):
        c["type"] = ""
    c = enrich(c)
    if c["iik"] and not re.fullmatch(r"KZ[0-9A-Z]{18}", c["iik"]):
        c["warnings"].append(f"ИИК «{c['iik']}» не похож на казахстанский (KZ и 18 знаков)")
    if c["bik"] and not re.fullmatch(r"[A-Z0-9]{8}", c["bik"]):
        c["warnings"].append(f"БИК «{c['bik']}» — должно быть 8 знаков")
    return {"client": c, "source": source, "note": note}


# ---------- сами в компанию (HEAD 03.12, выбор на карточке: «Само, если БИН верный») ----------

ROBOT = {"id": None, "role_code": "head", "full_name": "Claude (реквизиты по БИН из реестра)"}


def auto_save(deal_id: int, found: dict, p: dict | None = None) -> dict:
    """Записать найденные реквизиты в клиента сделки без МОП — только если БИН подтвердил реестр.

    Пишет, когда: контрольная цифра сходится, реестр ответил «есть», название в документе не спорит с реестром, и у
    компании сделки нет ДРУГОГО БИН (чужие реквизиты не перетираем — тогда МОП решает сам). Уже введённое в Битриксе
    не затирается: пустое дополняется найденным и реестром. Пишет тот же mopcrm-путь (сверка чтением, лента сделки,
    audit_log). Возвращает {saved, done|why}. Зовут: «Заполнить само» в приложении и робот звонков/переписки."""
    from fastapi import HTTPException as _H
    from . import bx, bxw, mopcrm
    c = enrich(found) if "bin_check" not in found else dict(found)
    if not bxw.enabled():
        return {"saved": False, "why": "запись в Битрикс выключена"}
    if c.get("bin_check") != "ok":
        return {"saved": False, "why": {"bad": "БИН/ИИН с опечаткой", "notfound": "БИН/ИИН нет в реестре",
                                        "offline": "реестр не ответил", "none": "БИН/ИИН не найден"}.get(c.get("bin_check"), "БИН не проверен")}
    if c.get("warnings"):
        return {"saved": False, "why": c["warnings"][0]}
    who = {**p, "full_name": f"{p['full_name']} — сам по БИН из реестра"} if p else ROBOT
    try:
        cur = mopcrm.client_of(who, deal_id)
    except _H as ex:
        return {"saved": False, "why": str(ex.detail)}
    if digits(cur.get("bin")) and digits(cur["bin"]) != c["bin"]:
        return {"saved": False, "why": f"у клиента сделки уже другой БИН/ИИН {cur['bin']} — проверьте вручную"}
    kind = c.get("type") if c.get("type") in ("ТОО", "ИП") else kind_of_bin(c["bin"])
    body = {k: (cur.get(k) or c.get(k) or "") for k in ("company", "signer", "signer_pos", "bank", "bik", "iik", "address", "email")}
    body.update(type=kind, bin=c["bin"], name="", phone="")   # контакт (имя, телефон) робот не трогает
    if cur.get("type") == kind and cur.get("company"):
        body["company"] = cur["company"]
    try:
        r = mopcrm.api_client_save(deal_id, mopcrm.ClientIn(**body), who)
    except _H as ex:
        return {"saved": False, "why": str(ex.detail)}
    bx._cache.clear()
    return {"saved": True, "done": r["done"]}


# ---------- API ----------

class ParseIn(BaseModel):
    text: str = Field(default="", max_length=40000)
    files: list[str] = Field(default=[], max_length=5)   # data:URL — фото, PDF, docx, xlsx


def decode(url: str) -> tuple[bytes, str]:
    m = re.match(r"data:([\w/.+-]+);base64,(.*)$", url, re.S)
    if not m:
        raise HTTPException(400, "файл не прочитался")
    data = base64.b64decode(m.group(2))
    if len(data) > MAX_FILE:
        raise HTTPException(400, "файл больше 10 МБ — пришлите фото или PDF поменьше")
    return data, m.group(1)


@router.post("/bx/deals/{deal_id}/client/parse")
def api_parse(deal_id: int, body: ParseIn, p: dict = Depends(active)):
    """«Заполнить из файла/фото/текста» в «Клиент и реквизиты». Возвращает поля формы; записывает МОП кнопкой «Сохранить»."""
    from . import bx
    bx._deal(p, deal_id)   # своя сделка (HEAD — любая)
    files = [decode(f) for f in body.files]
    if not files and len(body.text.strip()) < 8:
        raise HTTPException(400, "прикрепите карточку предприятия, фото или вставьте текст")
    out = parse(files, body.text)
    out["auto"] = auto_save(deal_id, out["client"], p)   # HEAD 03.12: БИН подтвердился в реестре — пишем сразу
    with db.pool.connection() as conn:
        db.audit(conn, p["id"], "requisites_parse", "deal", deal_id,
                 {"source": out["source"], "files": len(files), "bin_check": out["client"].get("bin_check"),
                  "found": [k for k, v in out["client"].items() if v and k in SCHEMA["properties"]]})
    return out


@router.get("/requisites/bin/{b}")
def api_bin(b: str, p: dict = Depends(active)):
    """Проверка БИН/ИИН и подтяжка из реестра — форма зовёт, когда введено 12 цифр."""
    return lookup(b)
