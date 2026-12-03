"""Карточка лида/сделки заполняется сама из звонков и переписки («да» HEAD 03.12.2026, «Да, по схеме»).

HEAD 03.12: «заполнение карточки — обязательно, полноценно: ориентировочный бюджет, адрес и т. д., максимально
автоматизированно». 28 из 65 выигранных сделок шли только по телефону — без звонков карточка пустая.

Как работает (oneshot-служба artgame-autofill@, каждые 10 минут; из API не зовём — модель расшифровки ~500 МБ):
1. Новые звонки с записью (дело VOXIMPLANT_CALL с FILES) и изменившиеся диалоги WhatsApp/Instagram (IMOPENLINES_SESSION)
   за двое суток → какие лиды и сделки разобрать.
2. Запись звонка → текст на нашем сервере (voice.py треда «агент продаж», faster-whisper; кеш по ключу call:<id>).
3. Claude Haiku (ai.model("fill")) читает звонки и переписку вместе и достаёт поля.
4. Правило записи (утверждено HEAD): ПУСТЫЕ поля пишутся в Битрикс сами; заполненное МОП не трогаем —
   расхождение кладём в conflicts, МОП видит «Из разговора: … → Заменить» и решает сам (POST …/apply).
   В ленту — «Claude заполнил: … (звонок 03.12 14:20, WhatsApp)».
5. БИН, юрлицо, подписант, e-mail — в autofill.client; реквизиты дозаполняет requisites.enrich (тред «КП и договоры»),
   в компанию их пишет МОП кнопкой «Сохранить» в «Клиент и реквизиты».
Выключатель — ARTGAME_AUTOFILL_ON (без него только разбирает и хранит, в Битрикс не пишет).
"""
import json
import re
from datetime import datetime, timedelta, timezone

import httpx
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from . import bx, db
from .config import settings
from .work import active

router = APIRouter(prefix="/api")

DAYS = 2                 # новые звонки и диалоги за двое суток
HISTORY_DAYS = 45        # сколько истории лида/сделки читаем для разбора
MIN_CALL_SEC = 15        # короче — «не соединились», «перезвоню»
MAX_ENTITIES = 25        # лидов/сделок за прогон: Битрикс пускает ~2 запроса в секунду
MAX_TEXT = 60000         # символов на разбор (самое свежее; ~15 тыс. токенов, Haiku ≈ $0.002)
TZ = timezone(timedelta(hours=5))
ENT = {"1": "lead", "2": "deal"}
TYPE_ID = {"lead": 1, "deal": 2}

# Новые поля («да» HEAD 03.12), одинаковые коды в лиде и сделке — при конвертации лида переезжают сами.
# Создаёт Claude на сервере (handoff AUTOFILL-FIELDS-20261203); пока поля нет в Битриксе — значение только в приложении.
F_BUDGET, F_WISH_DATE, F_WISHES = "UF_CRM_ARTGAME_BUDGET", "UF_CRM_ARTGAME_WISH_DATE", "UF_CRM_ARTGAME_CLIENT_WISHES"
L_CITY, L_SERVICE, L_AREA = "UF_CRM_1753202309", "UF_CRM_ARTGAME_LEAD_SERVICE", "UF_CRM_ARTGAME_LEAD_AREA"
CAT, SUB = "UF_CRM_ARTGAME_PROJECT_CATEGORY", "UF_CRM_ARTGAME_PROJECT_SUBCATEGORY"

# ключ → (подпись для ленты, код в сделке, код в лиде)
FIELDS = {
    "city": ("город", bx.CITY, L_CITY),
    "service": ("услуга", bx.SERVICE, L_SERVICE),
    "address": ("адрес", bx.ADDR, "ADDRESS"),
    "area": ("площадь, м²", bx.AREA, L_AREA),
    "object": ("объект", bx.OBJECT, None),
    "category": ("категория", CAT, None),
    "subcategory": ("подкатегория", SUB, None),
    "budget": ("бюджет, ₸", F_BUDGET, F_BUDGET),
    "wish_date": ("желаемый срок", F_WISH_DATE, F_WISH_DATE),
    "wishes": ("что хочет клиент", F_WISHES, F_WISHES),
    "name": ("имя клиента", None, "NAME"),
    "company": ("компания", None, "COMPANY_TITLE"),
}

SCHEMA = {
    "type": "object",
    "properties": {
        "city": {"type": "string", "description": "город объекта — точное написание из списка городов, иначе пусто"},
        "service": {"type": "string", "description": "услуга — точное написание из списка услуг, иначе пусто"},
        "address": {"type": "string", "description": "адрес объекта (улица, дом, ЖК, мкр.), пусто если не назван"},
        "area": {"type": "number", "description": "площадь работ в м²; если названы размеры — перемножь (3×2,5 = 7.5); 0 если нет"},
        "object": {"type": "string", "description": "что за объект коротко: «Школа №12», «Кофейня Coffee Boom», «Детская в квартире»; пусто если неясно"},
        "category": {"type": "string", "description": "категория проекта — точное написание из списка категорий, иначе пусто"},
        "subcategory": {"type": "string", "description": "подкатегория — точное написание из списка подкатегорий, иначе пусто"},
        "budget": {"type": "number", "description": "бюджет клиента в тенге, который назвал КЛИЕНТ («до 500 тысяч» = 500000; «полтора миллиона» = 1500000). Не цена, которую назвал менеджер. 0 если не назван"},
        "wish_date": {"type": "string", "description": "к какому сроку клиент хочет готовую работу, как сказал клиент: «к 20.12», «до Наурыза», «в январе»; пусто если нет"},
        "wishes": {"type": "string", "description": "что хочет клиент 1–3 фразами: тема, стиль, высота стены, есть ли свой дизайн/эскиз, особые условия"},
        "name": {"type": "string", "description": "как зовут клиента (имя, можно с фамилией)"},
        "company": {"type": "string", "description": "организация клиента, если названа"},
        "email": {"type": "string", "description": "e-mail клиента"},
        "bin": {"type": "string", "description": "БИН или ИИН, ровно 12 цифр, если продиктован или написан"},
        "signer": {"type": "string", "description": "кто подписывает договор: должность и ФИО"},
    },
    "required": ["city", "service", "address", "area", "object", "category", "subcategory", "budget", "wish_date", "wishes",
                 "name", "company", "email", "bin", "signer"],
    "additionalProperties": False,
}

SYSTEM = ("Ты помогаешь отделу продаж студии росписи стен ARTGAME (Казахстан) заполнить карточку клиента. Ниже — "
          "расшифровки телефонных звонков (распознаны автоматически, бывают ошибки в словах, язык русский или казахский) "
          "и переписка в WhatsApp/Instagram. Достань только то, что прямо сказано; ничего не выдумывай; неизвестное — "
          "пусто или 0. Если клиент менял решение — бери последнее. Числа словами переводи в цифры. Бюджет — только сумма, "
          "которую назвал или на которую согласен клиент, не цена менеджера. Ответ — строго по схеме.")


# ---------- чтение Битрикса ----------

def _dt(s) -> datetime | None:
    try:
        return datetime.fromisoformat(str(s))
    except ValueError:
        return None


def call_sec(a: dict) -> int:
    t0, t1 = _dt(a.get("START_TIME")), _dt(a.get("END_TIME"))
    return int((t1 - t0).total_seconds()) if t0 and t1 else 0


def recorded(a: dict) -> bool:
    return bool(a.get("FILES")) and call_sec(a) >= MIN_CALL_SEC


def _since(days: int) -> str:
    return (datetime.now(timezone.utc) - timedelta(days=days)).isoformat(timespec="seconds")


def fresh_sources() -> list[dict]:
    """Новые звонки с записью и изменившиеся диалоги: [{key, entity, eid}]."""
    out = []
    calls = bx.read_all("crm.activity.list", {"filter": {"PROVIDER_ID": "VOXIMPLANT_CALL", ">=CREATED": _since(DAYS)},
                                              "order": {"ID": "DESC"},
                                              "select": ["ID", "OWNER_TYPE_ID", "OWNER_ID", "START_TIME", "END_TIME", "FILES"]},
                        fresh=True)
    for a in calls:
        if str(a.get("OWNER_TYPE_ID")) in ENT and recorded(a):
            out.append({"key": f"call:{a['ID']}", "entity": ENT[str(a["OWNER_TYPE_ID"])], "eid": int(a["OWNER_ID"])})
    chats = bx.read_all("crm.activity.list", {"filter": {"PROVIDER_ID": "IMOPENLINES_SESSION", ">=LAST_UPDATED": _since(DAYS)},
                                              "order": {"LAST_UPDATED": "DESC"},
                                              "select": ["ID", "OWNER_TYPE_ID", "OWNER_ID", "ASSOCIATED_ENTITY_ID", "LAST_UPDATED"]},
                        fresh=True)
    for a in chats:
        if str(a.get("OWNER_TYPE_ID")) in ENT and str(a.get("ASSOCIATED_ENTITY_ID") or "").isdigit():
            out.append({"key": f"chat:{a['ASSOCIATED_ENTITY_ID']}:{a.get('LAST_UPDATED')}",
                        "entity": ENT[str(a["OWNER_TYPE_ID"])], "eid": int(a["OWNER_ID"])})
    return out


def history(entity: str, eid: int) -> tuple[list, list]:
    """Звонки с записью и сессии чатов лида/сделки за HISTORY_DAYS, старые сверху."""
    acts = bx.read_all("crm.activity.list", {"filter": {"OWNER_TYPE_ID": TYPE_ID[entity], "OWNER_ID": eid,
                                                        "PROVIDER_ID": ["VOXIMPLANT_CALL", "IMOPENLINES_SESSION"],
                                                        ">=CREATED": _since(HISTORY_DAYS)}, "order": {"ID": "ASC"},
                                             "select": ["ID", "PROVIDER_ID", "DIRECTION", "START_TIME", "END_TIME", "FILES", "ORIGIN_ID",
                                                        "ASSOCIATED_ENTITY_ID", "CREATED"]}, fresh=True)
    calls = [a for a in acts if a.get("PROVIDER_ID") == "VOXIMPLANT_CALL" and recorded(a)]
    sessions = [a for a in acts if a.get("PROVIDER_ID") == "IMOPENLINES_SESSION" and str(a.get("ASSOCIATED_ENTITY_ID") or "").isdigit()]
    return calls, sessions[-5:]


def _record_url(a: dict) -> str:
    """Ссылка на запись: сначала Телефония (voximplant.statistic.get → CALL_RECORD_URL, право вебхука telephony),
    иначе Диск (disk.file.get → DOWNLOAD_URL). Ссылка crm_show_file.php с вебхуком не работает (auth пустой)."""
    from . import bxw
    errs = []
    call_id = str(a.get("ORIGIN_ID") or "")
    if call_id.startswith("VI_"):
        try:
            j = bxw.CALL("voximplant.statistic.get", {"FILTER": {"CALL_ID": call_id[3:]}})
            row = next(iter(j.get("result") or []), {})
            if row.get("CALL_RECORD_URL"):
                return row["CALL_RECORD_URL"]
            errs.append("телефония: нет записи")
        except Exception as ex:  # noqa: BLE001
            errs.append(f"телефония: {ex}")
    f = (a.get("FILES") or [{}])[0]
    try:
        url = (bxw.CALL("disk.file.get", {"id": int(f["id"])}).get("result") or {}).get("DOWNLOAD_URL")
        if url:
            return url
        errs.append("диск: нет DOWNLOAD_URL")
    except Exception as ex:  # noqa: BLE001
        errs.append(f"диск: {ex}")
    raise RuntimeError("; ".join(errs))


def _download(a: dict) -> bytes:
    r = httpx.get(_record_url(a), timeout=120, follow_redirects=True)
    r.raise_for_status()
    return r.content


DOWNLOAD = _download   # тесты подменяют


def call_text(conn, a: dict) -> str | None:
    """Текст звонка из кеша voice_texts или расшифровка сейчас. Нет движка — None (тогда разбираем только переписку)."""
    try:
        from . import voice
    except ImportError:
        return None
    key = f"call:{a['ID']}"
    # Ошибка старого способа (только Диск, «Access denied!» до 03.12 16:54) или ручная проверка (--one) —
    # не ждём 6 часов кеша неудач: сдвигаем время прошлой попытки, текст и ошибка остаются для истории.
    conn.execute("""UPDATE voice_texts SET updated_at = now() - interval '7 hours'
                    WHERE key=%s AND text='' AND (%s OR (error LIKE 'Access denied%%' AND error NOT LIKE '%%телефония%%'))""", (key, FORCE_RETRY))
    return voice.cached(conn, key, lambda: DOWNLOAD(a), ".mp3")


FORCE_RETRY = False      # --one: повторить скачивание звонка сразу
TRANSCRIBE = call_text   # тесты подменяют
RETRY_TRIES = 3          # звонок без текста перепроверяем (раз в 6 ч кеша неудач), пока попыток меньше


def _old_way(err: str) -> bool:
    """Ошибка скачивания только через Диск (до Телефонии 03.12) — её снимает новый способ."""
    return err.startswith("Access denied") and "телефония" not in err


def _retry_calls(conn, keys: list[str]) -> set:
    """Звонки, которые уже разбирали, но расшифровка не вышла: снова в работу (новый способ скачивания, сбой сети).
    Ошибка старого способа (без «телефония») — всегда, остальные — пока попыток меньше RETRY_TRIES."""
    calls = [k for k in keys if k.startswith("call:")]
    if not calls:
        return set()
    rows = {r["key"]: r for r in conn.execute(
        "SELECT key, text, coalesce(tries,1) AS tries, coalesce(error,'') AS error, updated_at < now() - interval '2 hours' AS due "
        "FROM voice_texts WHERE key = ANY(%s)", (calls,)).fetchall()}
    out = set()
    for k in calls:
        r = rows.get(k)
        if r is not None and not r["text"] and (_old_way(r["error"]) or (r["due"] and r["tries"] < RETRY_TRIES)):
            out.add(k)
    return out


def when(iso) -> str:
    t = _dt(iso)
    return t.astimezone(TZ).strftime("%d.%m %H:%M") if t else ""


def gather(conn, entity: str, eid: int) -> tuple[str, list]:
    """Весь разговор с клиентом одним текстом по времени + список источников для ленты."""
    from . import salesbot
    calls, sessions = history(entity, eid)
    parts, sources = [], []
    for a in calls:
        t = TRANSCRIBE(conn, a)
        if t and t.strip():
            kind = "входящий" if str(a.get("DIRECTION")) == "1" else "исходящий"
            parts.append((a.get("START_TIME") or "", f"[Звонок {when(a.get('START_TIME'))}, {kind}, {call_sec(a) // 60}:{call_sec(a) % 60:02d}]\n{t.strip()}"))
            sources.append(f"звонок {when(a.get('START_TIME'))}")
    if sessions:
        res, err = bx.read_many("imopenlines.session.history.get",
                                {f"s{s['ASSOCIATED_ENTITY_ID']}": {"SESSION_ID": int(s["ASSOCIATED_ENTITY_ID"])} for s in sessions}, fresh=True)
        if err:
            print("autofill history:", err[:200])
        for s in sessions:
            j = res.get(f"s{s['ASSOCIATED_ENTITY_ID']}")
            hist = (j or {}).get("result") if isinstance(j, dict) else None
            if not isinstance(hist, dict):
                continue
            p = salesbot.parse(hist)
            if p.get("audio"):   # голосовые клиента → текст (кеш voice_texts общий с ботом продаж; мы в oneshot-службе)
                try:
                    from . import voice
                    voice.fill(conn, p["msgs"], p["audio"], live=True)
                except Exception as ex:  # noqa: BLE001 — без голосовых разбираем остальное
                    print("autofill voice:", str(ex)[:200])
            tr = salesbot.transcript(p, limit=80)
            if tr.strip():
                parts.append((s.get("CREATED") or "", f"[Переписка с {when(s.get('CREATED'))}]\n{tr}"))
                if "переписка" not in sources:
                    sources.append("переписка")
    parts.sort(key=lambda x: str(x[0]))
    text = "\n\n".join(p for _, p in parts)
    if len(text) > MAX_TEXT:   # самое свежее важнее: обрезаем начало и честно помечаем
        text = "[…начало разговора не поместилось…]\n" + text[-MAX_TEXT:]
    return text, sources


# ---------- списки Битрикса ----------

def _items(fields: dict, code: str) -> dict:
    return {str(i["ID"]): str(i["VALUE"]) for i in ((fields.get(code) or {}).get("items") or [])}


def _short(v: str) -> str:
    return v.split(",", 1)[-1].strip()


def dicts(entity: str) -> dict:
    """{ключ: {id: название}} — города, услуги, категории; и множество кодов полей, которые есть в Битриксе."""
    if entity == "deal":
        f = bx.deal_fields()
    else:
        j = bx.read("crm.lead.fields", {}, ttl=bx.TTL_DICT)
        f = j.get("result", j) if isinstance(j, dict) else {}
    out = {"have": set(f)}
    for key in ("city", "service", "category", "subcategory"):
        code = FIELDS[key][1 if entity == "deal" else 2]
        if code:
            out[key] = {k: _short(v) if key == "city" else v for k, v in _items(f, code).items()}
    return out


def pick(options: dict, name: str) -> str | None:
    n = (name or "").strip().lower()
    if not n:
        return None
    for k, v in options.items():
        if v.lower() == n:
            return k
    for k, v in options.items():   # «Астана» → «Астана (Нур-Султан)»
        if v.lower().split(" (")[0] == n.split(" (")[0]:
            return k
    return None


# ---------- Claude ----------

def extract(text: str, d: dict) -> dict:
    from . import ai
    lists = "\n".join(f"{t}: {', '.join(sorted(set(d.get(k, {}).values())))}" for k, t in
                      (("city", "Города"), ("service", "Услуги"), ("category", "Категории"), ("subcategory", "Подкатегории"))
                      if d.get(k))
    r = ai.client(timeout=120).messages.create(
        model=ai.model("fill"), max_tokens=4000,
        output_config={"effort": "low", "format": {"type": "json_schema", "schema": SCHEMA}},
        system=[{"type": "text", "text": SYSTEM + "\n\nСписки (выбирай точное написание):\n" + lists,
                 "cache_control": {"type": "ephemeral"}}],
        messages=[{"role": "user", "content": text}],
    )
    if r.stop_reason == "refusal":
        raise RuntimeError("ИИ отказался разбирать текст")
    return json.loads(next((b.text for b in r.content if b.type == "text"), "{}"))


EXTRACT = extract   # тесты подменяют


# ---------- что писать ----------

def _empty(v) -> bool:
    if isinstance(v, list):
        return not any(str(x).strip() for x in v)
    s = str(v if v is not None else "").split("|")[0].strip()
    return s in ("", "0", "0.0", "None")


def _shown(v) -> str:
    return str(v if v is not None else "").split("|")[0].strip()


def normalize(raw: dict, d: dict) -> dict:
    """Ответ Claude → {ключ: (значение для Битрикса, как показать)}. Пустое и не из списка — мимо."""
    out = {}
    for key in ("city", "service", "category", "subcategory"):
        if key in d:
            k = pick(d[key], raw.get(key))
            if k:
                out[key] = (k, d[key][k])
    for key in ("address", "object", "wish_date", "wishes", "name", "company"):
        v = re.sub(r"\s+", " ", str(raw.get(key) or "")).strip()
        if v:
            out[key] = (v[:500] if key == "wishes" else v[:200], v[:500] if key == "wishes" else v[:200])
    try:
        area = round(float(raw.get("area") or 0), 1)
    except (TypeError, ValueError):
        area = 0
    if 0 < area < 100000:
        out["area"] = (area, f"{area:g} м²")
    try:
        budget = int(float(raw.get("budget") or 0))
    except (TypeError, ValueError):
        budget = 0
    if budget >= 1000:
        out["budget"] = (budget, f"{budget:,}".replace(",", " ") + " ₸")
    return out


NO_CONFLICT = {"object", "name", "wishes"}   # объект — из него название сделки; имя и пожелания — МОП пишет как удобно


def _close(a: str, b: str) -> bool:
    """«Абая 5» и «ул. Абая, 5» — одно и то же: одно содержит другое без знаков и служебных слов."""
    n = lambda x: re.sub(r"\b(ул|улица|пр|проспект|мкр|д|дом|г|город)\b|[^\w]", "", x.lower())  # noqa: E731
    x, y = n(a), n(b)
    return bool(x and y) and (x in y or y in x)


def plan(entity: str, cur: dict, found: dict, have: set) -> tuple[dict, dict, dict]:
    """(поля в Битрикс, что записали {ключ: показ}, расхождения {ключ: {now, new, value}}).
    Пустое — пишем; заполненное МОП — не трогаем (HEAD 03.12), другое значение — в расхождения."""
    fields, written, conflicts = {}, {}, {}
    for key, (val, shown) in found.items():
        code = FIELDS[key][1 if entity == "deal" else 2]
        if not code or code not in have:
            continue
        now = cur.get(code)
        if _empty(now):
            fields[code] = val
            written[key] = shown
        elif key in NO_CONFLICT or _close(_shown(now), str(val)):
            continue   # своими словами то же самое — МОП не дёргаем
        elif _shown(now).lower() != str(val).lower():
            same_num = False
            try:
                same_num = abs(float(_shown(now)) - float(val)) < 0.01
            except (TypeError, ValueError):
                pass
            if not same_num:
                conflicts[key] = {"new": shown, "value": val, "now": _shown(now)}
    return fields, written, conflicts


def _bx_write(entity: str, eid: int, fields: dict, comment: str) -> str:
    from . import bxw
    if not bxw.enabled():
        return "off"
    method = "crm.deal.update" if entity == "deal" else "crm.lead.update"
    if fields:
        bxw.CALL(method, {"id": eid, "fields": fields, "params": {"REGISTER_SONET_EVENT": "Y"}})
    if comment:
        bxw.CALL("crm.timeline.comment.add", {"fields": {"ENTITY_ID": eid, "ENTITY_TYPE": entity, "COMMENT": comment}})
    bx._cache.clear()
    return "ok"


def _read(entity: str, eid: int) -> dict:
    j = bx.read("crm.deal.get" if entity == "deal" else "crm.lead.get", {"id": eid}, fresh=True)
    return j.get("result", j) if isinstance(j, dict) else {}


def _client(raw: dict) -> dict:
    c = {k: re.sub(r"\s+", " ", str(raw.get(k) or "")).strip() for k in ("name", "company", "email", "bin", "signer")}
    c["bin"] = re.sub(r"\D", "", c["bin"])
    if len(c["bin"]) != 12:
        c["bin"] = ""
    c = {k: v for k, v in c.items() if v}
    return c


def process(conn, entity: str, eid: int, write: bool) -> dict:
    """Разобрать один лид/сделку. Возвращает, что сделали."""
    from psycopg.types.json import Jsonb
    cur = _read(entity, eid)
    if not cur.get("ID"):
        return {"skip": "нет в Битриксе"}
    if entity == "deal" and str(cur.get("STAGE_ID") or "") in ("WON", "LOSE") or \
            entity == "lead" and str(cur.get("STATUS_ID") or "") in ("CONVERTED", "JUNK"):
        return {"skip": "закрыт"}
    text, sources = gather(conn, entity, eid)
    if len(text.strip()) < 30:
        return {"skip": "нет текста"}
    d = dicts(entity)
    raw = EXTRACT(text, d)
    found = normalize(raw, d)
    fields, written, conflicts = plan(entity, cur, found, d["have"])
    if entity == "deal" and bx.CITY in fields and (cur.get(bx.OBJECT) or fields.get(bx.OBJECT)):
        # название по правилу «№ · ОБЪЕКТ — ГОРОД» (HEAD 06.11)
        fields["TITLE"] = bx.make_title(eid, fields.get(bx.OBJECT) or cur.get(bx.OBJECT), d["city"].get(str(fields[bx.CITY]), ""))
    elif entity == "deal" and bx.OBJECT in fields:
        fields["TITLE"] = bx.make_title(eid, fields[bx.OBJECT], d.get("city", {}).get(str(cur.get(bx.CITY) or ""), ""))
    status = "dry"
    if write and fields:
        shown = ", ".join(f"{FIELDS[k][0]} — {v}" for k, v in written.items())
        try:
            status = _bx_write(entity, eid, fields, f"Claude заполнил из разговоров ({', '.join(sources)}): {shown}")
        except Exception as ex:  # noqa: BLE001
            status = "error: " + str(ex)[:200]
    client = _client(raw)
    if write and entity == "deal" and client.get("bin"):
        # HEAD 03.12 «Само, если БИН верный»: реквизиты в клиента сделки пишет модуль треда «КП и договоры»
        try:
            from . import requisites
            client["saved"] = requisites.auto_save(eid, client)
        except ImportError:
            pass
        except Exception as ex:  # noqa: BLE001
            print("autofill auto_save:", ex)
    with conn.transaction():
        old = conn.execute("SELECT conflicts FROM autofill WHERE entity=%s AND eid=%s", (entity, eid)).fetchone()
        keep = {k: v for k, v in ((old or {}).get("conflicts") or {}).items() if v.get("dismissed")}
        for k, v in conflicts.items():   # «Оставить» МОП помним: то же значение больше не предлагаем
            if keep.get(k, {}).get("new") == v["new"]:
                v["dismissed"] = True
        conn.execute(
            "INSERT INTO autofill (entity, eid, found, written, conflicts, client, sources, updated_at) "
            "VALUES (%s,%s,%s,%s,%s,%s,%s, now()) ON CONFLICT (entity, eid) DO UPDATE SET found=EXCLUDED.found, "
            "written=autofill.written || EXCLUDED.written, conflicts=EXCLUDED.conflicts, client=EXCLUDED.client, "
            "sources=EXCLUDED.sources, updated_at=now()",
            (entity, eid, Jsonb({k: v[1] for k, v in found.items()}), Jsonb(written if status == "ok" else {}),
             Jsonb(conflicts), Jsonb(client), Jsonb(sources)))
        db.audit(conn, None, "bx_write" if status == "ok" else "autofill", entity, eid,
                 {"what": "autofill", "bx": status, "fields": {k: v for k, v in fields.items()}, "conflicts": list(conflicts)})
    return {"status": status, "written": written, "conflicts": list(conflicts), "sources": sources}


NEW_FIELDS = [   # «да» HEAD 03.12 «Создаём 3 новых поля»; только эти три, только если их нет; ничего не удаляем
    ("ARTGAME_BUDGET", "double", "Ориентировочный бюджет, ₸", {"PRECISION": 0}),
    ("ARTGAME_WISH_DATE", "string", "Желаемый срок", {}),
    ("ARTGAME_CLIENT_WISHES", "string", "Что хочет клиент", {"ROWS": 4}),
]


def ensure_fields() -> list[str]:
    """Один раз создать 3 новых поля в лидах и сделках ключом приложения. Возвращает, что создали."""
    from . import bxw
    if not bxw.enabled():
        return []
    made = []
    for entity, have in (("deal", set(bx.deal_fields())), ("lead", set(dicts("lead")["have"]))):
        for name, kind, label, extra in NEW_FIELDS:
            if "UF_CRM_" + name in have:
                continue
            bxw.CALL(f"crm.{entity}.userfield.add", {"fields": {
                "FIELD_NAME": name, "USER_TYPE_ID": kind, "XML_ID": name, "MANDATORY": "N", "SHOW_IN_LIST": "Y",
                "EDIT_IN_LIST": "Y", "MULTIPLE": "N", "SETTINGS": extra,
                "EDIT_FORM_LABEL": label, "LIST_COLUMN_LABEL": label, "LIST_FILTER_LABEL": label}})
            made.append(f"{entity}:{name}")
    if made:
        bx._cache.clear()
        with db.pool.connection() as conn:
            db.audit(conn, None, "bx_write", "settings", None, {"what": "autofill_fields", "made": made})
    return made


def run() -> dict:
    out = {"entities": 0, "done": {}}
    if settings.autofill_on:
        try:
            out["fields_made"] = ensure_fields()
        except Exception as ex:  # noqa: BLE001 — поля не создались: разбор идёт, новые поля пропускаются
            print("autofill fields:", ex)
    srcs = fresh_sources()
    with db.pool.connection() as conn:
        seen = {r["key"] for r in conn.execute("SELECT key FROM autofill_seen WHERE key = ANY(%s)", ([s["key"] for s in srcs],)).fetchall()}
        seen -= _retry_calls(conn, sorted(seen))
        todo: dict = {}
        for s in srcs:
            if s["key"] not in seen:
                todo.setdefault((s["entity"], s["eid"]), []).append(s["key"])
        for (entity, eid), keys in list(todo.items())[:MAX_ENTITIES]:
            out["entities"] += 1
            try:
                r = process(conn, entity, eid, settings.autofill_on)
            except Exception as ex:  # noqa: BLE001 — один сломанный не мешает остальным; повторим в следующий прогон
                print(f"autofill {entity} {eid}: {ex}")
                continue
            out["done"][f"{entity}:{eid}"] = r
            with conn.cursor() as cur:
                cur.executemany("INSERT INTO autofill_seen (key, entity, eid) VALUES (%s,%s,%s) ON CONFLICT DO NOTHING",
                                [(k, entity, eid) for k in keys])
            conn.commit()
    return out


# ---------- карточка МОП ----------

def _own(p: dict, entity: str, eid: int) -> dict:
    if entity == "deal":
        return bx._deal(p, eid, fresh=True)
    from . import leads
    return leads._lead(p, eid, fresh=True)


@router.get("/autofill/{entity}/{eid}")
def api_get(entity: str, eid: int, p: dict = Depends(active)):
    """Что Claude взял из разговоров: записано само, расхождения (кнопки «Заменить» / «Оставить»), данные для реквизитов."""
    if entity not in TYPE_ID:
        raise HTTPException(404)
    _own(p, entity, eid)
    with db.pool.connection() as conn:
        r = conn.execute("SELECT found, written, conflicts, client, sources, updated_at FROM autofill WHERE entity=%s AND eid=%s",
                         (entity, eid)).fetchone()
    if not r:
        return {"found": {}, "written": {}, "conflicts": [], "client": {}, "sources": [], "at": None}
    conf = [{"key": k, "label": FIELDS[k][0], "now": v["now"], "new": v["new"]}
            for k, v in (r["conflicts"] or {}).items() if not v.get("dismissed") and k in FIELDS]
    return {"found": r["found"], "written": r["written"], "conflicts": conf, "client": r["client"], "sources": r["sources"],
            "at": r["updated_at"].isoformat()}


class ApplyIn(BaseModel):
    key: str
    take: bool = True     # True — «Заменить», False — «Оставить как есть»


@router.post("/autofill/{entity}/{eid}/apply")
def api_apply(entity: str, eid: int, body: ApplyIn, p: dict = Depends(active)):
    """МОП решает расхождение сам (HEAD 03.12: заполненное МОП не перезаписываем без него)."""
    from psycopg.types.json import Jsonb
    if entity not in TYPE_ID or body.key not in FIELDS:
        raise HTTPException(404)
    _own(p, entity, eid)
    with db.pool.connection() as conn:
        r = conn.execute("SELECT conflicts FROM autofill WHERE entity=%s AND eid=%s", (entity, eid)).fetchone()
    c = ((r or {}).get("conflicts") or {}).get(body.key)
    if not c or c.get("dismissed"):
        raise HTTPException(409, "Предложение уже решено или устарело")
    code = FIELDS[body.key][1 if entity == "deal" else 2]
    res = {"bx": "skip"}
    if body.take:
        comment = f"заменил по разговору: {FIELDS[body.key][0]} «{c['now']}» → «{c['new']}»"
        if entity == "deal":
            from . import bxw
            res = bxw.write(p, eid, "autofill", {code: c["value"]}, comment)
            if res["bx"] == "error":
                raise HTTPException(502, res["error"])
        else:
            from . import leads
            res = leads.lwrite(p, eid, "autofill", {code: c["value"]}, comment)
    with db.pool.connection() as conn:
        if body.take:
            conn.execute("UPDATE autofill SET conflicts = conflicts - %s, written = written || %s WHERE entity=%s AND eid=%s",
                         (body.key, Jsonb({body.key: c["new"]}), entity, eid))
        else:
            conn.execute("UPDATE autofill SET conflicts = jsonb_set(conflicts, %s, %s) WHERE entity=%s AND eid=%s",
                         ([body.key, "dismissed"], Jsonb(True), entity, eid))
        db.audit(conn, p["id"], "autofill_apply", entity, eid, {"key": body.key, "take": body.take, "new": c["new"]})
    return {"ok": True, "bx": res.get("bx")}


def one(entity: str, eid: int) -> dict:
    """Разобрать один лид/сделку сейчас (проверка HEAD 03.12 «разобрать какой-нибудь звонок»): текст + что записали."""
    global FORCE_RETRY
    FORCE_RETRY = True
    with db.pool.connection() as conn:
        text, sources = gather(conn, entity, eid)
        calls, _ = history(entity, eid)
        keys = [f"call:{a['ID']}" for a in calls]
        cache = conn.execute("SELECT key, length(text) AS chars, error, tries, updated_at FROM voice_texts WHERE key = ANY(%s)",
                             (keys,)).fetchall() if keys else []
        r = process(conn, entity, eid, settings.autofill_on)
        conn.commit()
    try:
        from . import voice
        ready, errors = voice.READY(), list(voice.ERRORS)
    except ImportError:
        ready, errors = False, ["voice.py нет"]
    return {"sources": sources, "calls": [{"id": a["ID"], "sec": call_sec(a), "origin": a.get("ORIGIN_ID")} for a in calls],
            "whisper": ready, "voice_cache": [dict(c) for c in cache], "voice_errors": errors,
            "text_start": text[:3000], "result": r}


def main():
    import sys
    db.open_pool()
    if len(sys.argv) == 4 and sys.argv[1] == "--one":   # python -m artgame.autofill --one deal 1751
        print(json.dumps(one(sys.argv[2], int(sys.argv[3])), ensure_ascii=False, default=str, indent=1))
        return
    print(json.dumps(run(), ensure_ascii=False, default=str))


if __name__ == "__main__":
    main()
