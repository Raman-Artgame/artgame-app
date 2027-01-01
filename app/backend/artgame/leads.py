"""Лиды Битрикса для МОП (HEAD 05.11.2026): список, карточка, обязательные поля, итог звонка, «В сделку», отказ.

Читает и пишет тем же вебхуком, что и сделки (bx.read / bxw.CALL). Видимость как у сделок: МОП — где он ответственный,
HEAD — все. Поля «Услуга» и «Площадь» лида создаёт Кодекс (BX-MOP-FIELDS-20261105): пока их нет в crm.lead.fields,
приложение их не спрашивает и не пишет. Ничего не удаляется; каждая запись — в audit_log (bx_write, entity=lead).
"""
import re
from datetime import date, datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from . import bx, bxw, calls, db
from .work import active

router = APIRouter(prefix="/api")

L_CITY, L_ENTRY = "UF_CRM_1753202309", "UF_CRM_ARTGAME_ENTRY_POINT"
L_SERVICE, L_AREA = "UF_CRM_ARTGAME_LEAD_SERVICE", "UF_CRM_ARTGAME_LEAD_AREA"
NEW = {"NEW", "UC_93GBZP"}          # «Новый лид»
CONVERTED = "CONVERTED"
LIST_SELECT = ["ID", "TITLE", "NAME", "LAST_NAME", "STATUS_ID", "SOURCE_ID", "DATE_CREATE", "DATE_MODIFY", "ASSIGNED_BY_ID",
               "OPPORTUNITY", "PHONE", "CONTACT_ID", "COMPANY_ID", "COMMENTS", L_CITY, L_SERVICE, L_AREA]


# ---------- справочники ----------

def statuses() -> dict:
    out = {}
    for s in bx._rows(bx.read("crm.status.list", {"filter": {"ENTITY_ID": "STATUS"}}, ttl=bx.TTL_DICT)):
        out[s["STATUS_ID"]] = {"name": s["NAME"], "sort": int(s.get("SORT") or 0),
                               "semantic": (s.get("EXTRA") or {}).get("SEMANTICS") or "process"}
    return out


# «Взято в работу» само (Ануар, «да» HEAD 08.12): МОП ответил клиенту — из приложения (итог звонка, «Отправить клиенту»)
# или в переписке Битрикса — лид из «Новый лид» уходит в «Взято в работу». Только вперёд и только из «Новый лид».
FRESH_LEAD = "UC_93GBZP"


def taken_status() -> str | None:
    """ID стадии «Взято в работу» по названию (в Битриксе — UC_CNPAQ4); нет такой стадии — ничего не двигаем."""
    return next((k for k, x in statuses().items() if x["name"].strip().lower() == "взято в работу"), None)


def take(lead_id: int, who: str, why: str, lead: dict | None = None, person_id: int | None = None) -> bool:
    """Лид в «Новый лид» → «Взято в работу» + строка в ленту и журнал. Остальные стадии не трогаем."""
    if not bxw.enabled():
        return False
    try:
        lead = lead or (bx.read("crm.lead.get", {"id": int(lead_id)}, fresh=True) or {}).get("result") or {}
        to = taken_status()
        if not to or str(lead.get("STATUS_ID") or "") != FRESH_LEAD:
            return False
        bxw.CALL("crm.lead.update", {"id": int(lead_id), "fields": {"STATUS_ID": to}, "params": {"REGISTER_SONET_EVENT": "Y"}})
        bxw.CALL("crm.timeline.comment.add", {"fields": {"ENTITY_ID": int(lead_id), "ENTITY_TYPE": "lead",
                                                         "COMMENT": f"{who} (приложение): лид взят в работу — {why}"}})
        bx._cache.clear()
        ok = True
    except Exception as ex:  # noqa: BLE001 — стадия не главное: итог звонка и ответ уже записаны
        print("lead take:", str(ex)[:200])
        ok = False
    with db.pool.connection() as conn:
        db.audit(conn, person_id, "bx_write", "lead", int(lead_id), {"what": "взято в работу", "why": why, "bx": "ok" if ok else "error"})
    return ok


def source_names() -> dict:
    """«Откуда клиент» лида: CALL → «Звонок», WhatsApp, Instagram… — в списке лидов рядом с городом (HEAD 25.11)."""
    try:
        return {s["STATUS_ID"]: s["NAME"] for s in bx._rows(bx.read("crm.status.list", {"filter": {"ENTITY_ID": "SOURCE"}}, ttl=bx.TTL_DICT))}
    except HTTPException:
        return {}


def vacancy(st: dict) -> dict:
    """Статусы «Вакансии…» (соискатели, не клиенты): хранить контакт / убрать. Определяем по названию — коды в Битриксе свои."""
    return {k: v for k, v in st.items() if v["name"].lower().startswith("ваканс")}


def fields() -> dict:
    j = bx.read("crm.lead.fields", {}, ttl=bx.TTL_DICT)
    return j.get("result", j) if isinstance(j, dict) else {}


def _items(code: str, src: dict | None = None) -> dict:
    return {str(i["ID"]): i["VALUE"] for i in ((src or fields()).get(code) or {}).get("items") or []}


def _city(raw: str) -> str:
    return raw.split(",", 1)[-1].strip() if raw else ""


def _phone(l: dict) -> str:
    v = l.get("PHONE") or []
    return v[0].get("VALUE", "") if isinstance(v, list) and v else ""


def _name(l: dict) -> str:
    n = " ".join(x.strip() for x in (l.get("NAME"), l.get("LAST_NAME")) if x and x.strip())
    for v in (n, l.get("TITLE") or ""):   # Ваззап ставит имя из профиля: «.», «-» — такой лид в списке не узнать (HEAD 01.12)
        v = re.sub(r"\s*-\s*(WZ|Instagram)\s*$", "", v.strip())
        if re.search(r"[^\W_]", v):
            return v
    return _blank_name(l)


def _blank_name(l: dict) -> str:
    return _phone(l) or f"Лид № {l.get('ID')}"


def missing(l: dict, have: dict, extra: "ConvertIn | None" = None) -> list[str]:
    """Что нужно заполнить до «В сделку» (HEAD 06.11 «пожестче», 07.11 «чтобы реально работало»): имя, телефон, город,
    услуга и объект — из объекта и города собирается название сделки. Площадь — перед КП (замок сделки), на лиде её
    часто ещё не знают. Полей «Услуга» у лида в Битриксе нет (BX-MOP-FIELDS) — МОП выбирает её при переводе (extra)."""
    out = []
    if not ((l.get("NAME") or "").strip() or (l.get("LAST_NAME") or "").strip() or (extra and (extra.name or "").strip())):
        out.append("имя клиента")
    if not _phone(l):
        out.append("телефон")
    if not (l.get(L_CITY) or (extra and extra.city)):
        out.append("город")
    if not (l.get(L_SERVICE) if L_SERVICE in have else (extra and extra.service)):
        out.append("услуга")
    if not (extra and (extra.object or "").strip()):
        out.append("объект")
    if not (l.get("SOURCE_ID") or (extra and extra.source)):   # HEAD 25.11: источник лида обязателен до «В сделку»
        out.append("источник")
    return out


def _row(l: dict, st: dict, have: dict, names: dict, src: dict | None = None) -> dict:
    s = st.get(l.get("STATUS_ID")) or {}
    return {"id": int(l["ID"]), "title": l.get("TITLE") or "", "name": _name(l), "phone": _phone(l),
            "status": l.get("STATUS_ID"), "status_name": s.get("name", l.get("STATUS_ID")), "new": l.get("STATUS_ID") in NEW,
            "created": l.get("DATE_CREATE"), "modified": l.get("DATE_MODIFY"), "sum": bx._num(l.get("OPPORTUNITY")),
            "city": _city(_items(L_CITY, have).get(str(l.get(L_CITY) or ""), "")),
            "service": _items(L_SERVICE, have).get(str(l.get(L_SERVICE) or ""), "") if L_SERVICE in have else "",
            "area": bx._num(l.get(L_AREA)), "missing": [m for m in missing(l, have) if m != "объект"],
            "manager": names.get(int(l.get("ASSIGNED_BY_ID") or 0), ""),
            "source": (src or {}).get(l.get("SOURCE_ID") or "", ""),
            "want": _want(l.get("COMMENTS"))}   # «что хочет клиент» одной строкой на карточке канбана (HEAD 28.11)


def _want(raw) -> str:
    t = re.sub(r"\[/?[A-Za-z]+[^\]]*\]|<[^>]+>", " ", raw or "")
    t = " ".join(t.split())
    return t if len(t) <= 90 else t[:88].rstrip() + "…"


# ---------- чтение ----------

def my_leads(p: dict, fresh: bool = False) -> dict:
    uid = bx.need_bx(p)
    flt = {"STATUS_SEMANTIC_ID": "P"}
    if uid is not None:
        flt["ASSIGNED_BY_ID"] = uid
    rows = bx.read_all("crm.lead.list", {"filter": flt, "select": LIST_SELECT, "order": {"DATE_CREATE": "DESC"}}, fresh=fresh)
    st, have = statuses(), fields()
    vac = vacancy(st)   # «Вакансии Астана» — рабочий статус Битрикса, но это не клиент: в очереди МОП не нужен
    names = {u["id"]: u["name"] for u in bx.users()} if uid is None else {}
    src = source_names()
    # колонки канбана (HEAD 28.11 «лиды … канбаном»): рабочие статусы по порядку, без «Сделки», отказов и вакансий
    stages = [{"id": k, "name": v["name"]} for k, v in sorted(st.items(), key=lambda kv: kv[1]["sort"])
              if v["semantic"] == "process" and k != CONVERTED and k not in vac]
    new_h = float(bx._vals().get("mop.today.new_hours") or 4)
    out = [_row(l, st, have, names, src) for l in rows if l.get("STATUS_ID") not in vac]
    pings, chat_err = _chats(out, uid, names, fresh, {int(l["ID"]) for l in rows if l.get("STATUS_ID") in vac})
    return {"leads": out, "all": uid is None, "stages": stages, "new_hours": new_h, "new_ids": sorted(NEW),
            "pings": pings, "chat_warn": chat_err}


def _iso(t) -> str | None:
    return t.isoformat() if t else None


def _chats(out: list, uid: int | None, names: dict, fresh: bool, skip: set = frozenset()) -> tuple[list, str]:
    """HEAD 01.12 «всё, что новое пишется, должно отображаться!!!»: на карточке лида — что клиент написал последним и когда
    (свежие переписки — наверх колонки); переписки, которых в списке лидов нет (клиент написал в отказной или
    сконвертированный лид, в сделку), — полосой «Новые сообщения» над канбаном. МОП видит только свои диалоги."""
    from . import chats
    try:
        dialogs, err = chats.recent(fresh)
    except Exception as e:  # noqa: BLE001 — переписка не должна ронять «Лиды»
        print("leads chats:", e)
        return [], ""
    by_id = {l["id"]: l for l in out}
    day = datetime.now(timezone.utc) - timedelta(hours=24)
    pings = []
    for d in dialogs:
        info = {"text": d["text"], "at": _iso(d["at"]), "who": d["who"], "client_at": _iso(d["client_at"]),
                "client_text": d["client_text"], "wait": _iso(d["wait"]), "channel": d["channel"]}
        l = by_id.get(d["id"]) if d["entity"] == "lead" else None
        if l is not None:
            l["chat"] = info
            if l["name"] in (l["phone"], f"Лид № {l['id']}") and d["name"] and re.search(r"[^\W_]", d["name"]):
                l["name"] = d["name"]
            continue
        if d["entity"] == "lead" and d["id"] in skip:   # соискатель («Вакансии…») — не клиент
            continue
        if not d["client_at"] or d["client_at"] < day or (uid is not None and d["resp"] != uid):
            continue
        pings.append({"entity": d["entity"], "id": d["id"], "name": d["name"] if re.search(r"[^\W_]", d["name"] or "") else "",
                      "manager": names.get(d["resp"], ""), **info})
    return pings[:20], (f"переписку прочитать нельзя ({err[:120]})" if err else "")


def _lead(p: dict, lead_id: int, fresh: bool = False) -> dict:
    uid = bx.need_bx(p)
    j = bx.read("crm.lead.get", {"id": lead_id}, fresh=fresh)
    l = j.get("result", j) if isinstance(j, dict) else None
    if not l or not l.get("ID"):
        raise HTTPException(404, "Лид не найден")
    if uid is not None and int(l.get("ASSIGNED_BY_ID") or 0) != uid:
        raise HTTPException(403, "Это лид другого менеджера")
    return l


def feed(entity: str, eid: int, names: dict, fresh: bool = False) -> list:
    """Лента: комментарии + дела (звонки, чаты WhatsApp/Instagram, письма) одной лентой, новые сверху."""
    out = []
    tid = {"deal": 2, "lead": 1}[entity]
    try:
        for c in bx._rows(bx.read("crm.timeline.comment.list", {"filter": {"ENTITY_ID": eid, "ENTITY_TYPE": entity}, "order": {"ID": "DESC"}}, fresh=fresh))[:30]:
            out.append({"at": c.get("CREATED"), "who": names.get(int(c.get("AUTHOR_ID") or 0), ""), "text": c.get("COMMENT") or "", "kind": "comment"})
    except Exception as ex:
        print(f"timeline {entity} {eid}: {ex}")
    try:
        for a in bx._rows(bx.read("crm.activity.list", {"filter": {"OWNER_ID": eid, "OWNER_TYPE_ID": tid}, "order": {"ID": "DESC"},
                                                         "select": ["ID", "SUBJECT", "TYPE_ID", "PROVIDER_ID", "COMPLETED", "DEADLINE", "CREATED",
                                                                    "RESPONSIBLE_ID", "DIRECTION", "SETTINGS", "START_TIME", "END_TIME"]},
                                                         fresh=fresh))[:30]:
            prov = str(a.get("PROVIDER_ID") or "")
            kind = "chat" if prov in ("IMOPENLINES_SESSION", "CRM_WHATSAPP") or str(a.get("TYPE_ID")) == "6" else \
                {"1": "meeting", "2": "call", "3": "task", "4": "email"}.get(str(a.get("TYPE_ID")), "activity")
            text = calls.label(a) if kind == "call" else a.get("SUBJECT") or ""   # длительность / «пропущен»
            out.append({"at": a.get("CREATED"), "who": names.get(int(a.get("RESPONSIBLE_ID") or 0), ""), "text": text,
                        "kind": kind, "dir": {"1": "in", "2": "out"}.get(str(a.get("DIRECTION")), ""),
                        "done": a.get("COMPLETED") == "Y", "deadline": a.get("DEADLINE")})
    except Exception as ex:
        print(f"activity {entity} {eid}: {ex}")
    out.sort(key=lambda x: x["at"] or "", reverse=True)
    return out[:40]


def _origin(lead_id: int) -> dict | None:
    """Откуда клиент (площадка): сама по ссылке или отметка МОП — «Маркетинг → Реклама» (HEAD 14.11)."""
    from . import ads
    with db.pool.connection() as conn:
        return ads.origin_of(conn, lead_id)


def lead_full(p: dict, lead_id: int, fresh: bool = False) -> dict:
    l = _lead(p, lead_id, fresh)
    with db.pool.connection() as conn:
        db.audit(conn, p["id"], "deal_open", "lead", lead_id, {"title": l.get("TITLE") or ""})
    st, have = statuses(), fields()
    names = {u["id"]: u["name"] for u in bx.users()}
    row = _row(l, st, have, names, source_names())
    row.update({"manager": names.get(int(l.get("ASSIGNED_BY_ID") or 0), ""), "comments": l.get("COMMENTS") or "",
                "city_id": str(l.get(L_CITY) or ""), "service_id": str(l.get(L_SERVICE) or ""), "source_id": l.get("SOURCE_ID") or "",
                "sources": [{"id": k, "name": v} for k, v in source_names().items() if "|" not in k],
                "client_name": " ".join(x.strip() for x in (l.get("NAME"), l.get("LAST_NAME")) if x and x.strip()),
                "feed": feed("lead", lead_id, names, fresh),
                "origin": _origin(lead_id),
                "has": {"service": L_SERVICE in have, "area": L_AREA in have},
                "services": [{"id": k, "name": v} for k, v in _items(L_SERVICE, have).items()],
                "fail": [{"id": k, "name": v["name"]} for k, v in sorted(st.items(), key=lambda x: x[1]["sort"])
                         if v["semantic"] == "failure" and k != CONVERTED and k not in vacancy(st)],
                "vacancy": [{"id": k, "name": v["name"], "keep": v["semantic"] != "failure"}
                            for k, v in sorted(vacancy(st).items(), key=lambda x: x[1]["sort"])]})
    return row


def cities() -> list:
    return sorted(({"id": k, "name": _city(v)} for k, v in _items(L_CITY).items()), key=lambda x: x["name"])


# ---------- запись ----------

def lwrite(p: dict, lead_id: int, what: str, flds: dict | None = None, comment: str | None = None) -> dict:
    _lead(p, lead_id, fresh=True)
    flds = {k: v for k, v in (flds or {}).items() if v not in (None, "")}
    log = {"what": what, "fields": flds}
    if not bxw.enabled():
        log["bx"] = "off"
    else:
        try:
            if flds:
                bxw.CALL("crm.lead.update", {"id": lead_id, "fields": flds, "params": {"REGISTER_SONET_EVENT": "Y"}})
            if comment:
                bxw.CALL("crm.timeline.comment.add", {"fields": {"ENTITY_ID": lead_id, "ENTITY_TYPE": "lead",
                                                                 "COMMENT": f"{p['full_name']} (приложение): {comment}"}})
            log["bx"] = "ok"
            bx._cache.clear()
        except Exception as ex:
            log["bx"], log["error"] = "error", str(ex)[:300]
    with db.pool.connection() as conn:
        db.audit(conn, p["id"], "bx_write", "lead", lead_id, log)
    if log["bx"] == "error":
        raise HTTPException(502, log["error"])
    return {"bx": log["bx"]}


class LeadIn(BaseModel):
    title: str | None = None      # название лида (TITLE)
    name: str | None = None       # имя клиента (NAME лида)
    city: str | None = None       # ID пункта списка городов лида
    service: str | None = None    # ID пункта «Услуга» лида
    area: float | None = None
    sum: float | None = None


@router.get("/bx/leads")
def api_leads(fresh: int = 0, p: dict = Depends(active)):
    return my_leads(p, bool(fresh))


@router.get("/bx/leads/cities")
def api_cities(p: dict = Depends(active)):
    bx.need_bx(p)
    return cities()


@router.get("/bx/leads/{lead_id}")
def api_lead(lead_id: int, fresh: int = 0, p: dict = Depends(active)):
    return lead_full(p, lead_id, bool(fresh))


@router.post("/bx/leads/{lead_id}")
def api_lead_save(lead_id: int, body: LeadIn, p: dict = Depends(active)):
    have = fields()
    f, parts = {}, []
    if body.title and body.title.strip():
        f["TITLE"] = body.title.strip()[:200]
        parts.append("название «" + body.title.strip()[:200] + "»")
    if body.name and body.name.strip():
        f["NAME"] = body.name.strip()
        parts.append("имя " + body.name.strip())
    if body.city:
        if body.city not in _items(L_CITY, have):
            raise HTTPException(400, "нет такого города")
        f[L_CITY] = body.city
        parts.append("город " + _city(_items(L_CITY, have)[body.city]))
    if body.service and L_SERVICE in have:
        f[L_SERVICE] = body.service
        parts.append("услуга " + _items(L_SERVICE, have).get(body.service, body.service))
    if body.area and L_AREA in have:
        f[L_AREA] = body.area
        parts.append(f"{body.area:g} м²")
    if body.sum:
        f["OPPORTUNITY"] = int(round(body.sum))
        parts.append(f"сумма {int(round(body.sum)):,} ₸".replace(",", " "))
    if not f:
        raise HTTPException(400, "нечего сохранять")
    return lwrite(p, lead_id, "поля лида", f, "заполнил: " + ", ".join(parts))


class StatusIn(BaseModel):
    status: str
    reason: str = ""
    reason_code: str | None = None   # одна из bxw.REASONS — при отказе обязательна


@router.post("/bx/leads/{lead_id}/status")
def api_lead_status(lead_id: int, body: StatusIn, p: dict = Depends(active)):
    st = statuses()
    if body.status not in st or body.status == CONVERTED:
        raise HTTPException(400, "нет такого статуса")
    if st[body.status]["semantic"] == "failure" and body.status not in vacancy(st):
        from .bxw import REASON
        if body.reason_code not in REASON:
            raise HTTPException(400, "выберите причину отказа из списка")
        body.reason = REASON[body.reason_code] + (f". {body.reason.strip()}" if body.reason.strip() else "")
    note = f"перевёл в «{st[body.status]['name']}»" + (f": {body.reason.strip()}" if body.reason.strip() else "")
    return lwrite(p, lead_id, f"статус → {st[body.status]['name']}", {"STATUS_ID": body.status}, note)


class ConvertIn(BaseModel):
    service: str | None = None    # ID пункта «Услуга» СДЕЛКИ — пока у лида нет своего поля
    area: float | None = None
    address: str | None = None
    object: str | None = None     # «Объект» сделки: «Школа №12», «Кофейня Daily» — вместе с городом даёт название
    name: str | None = None       # имя клиента, если у лида его нет — запишется и в лид
    city: str | None = None       # ID города ЛИДА, если у лида его нет — запишется и в лид
    sum: float | None = None
    source: str | None = None     # «Откуда клиент», если у лида его нет — запишется в лид


@router.post("/bx/leads/{lead_id}/convert")
def api_convert(lead_id: int, body: ConvertIn | None = None, p: dict = Depends(active)):
    """«В сделку» одной кнопкой (HEAD 07.11): то, чего не хватало лиду (имя, город), сначала пишем в лид; затем контакт
    (если у лида его нет) → сделка в «1.1 Продажи РК» на первой стадии с названием «№ · ОБЪЕКТ — ГОРОД» → привязка сделки
    к лиду (поле «Лид»), дела лида (звонки, WhatsApp) — и в сделку → лид «Качественный»."""
    body = body or ConvertIn()
    if body.service and body.service not in bx.enum_map(bx.SERVICE):
        raise HTTPException(400, "нет такой услуги")
    have = fields()
    if body.city and body.city not in _items(L_CITY, have):
        raise HTTPException(400, "нет такого города")
    if body.source and body.source not in source_names():
        raise HTTPException(400, "нет такого источника")
    l = _lead(p, lead_id, fresh=True)
    miss = missing(l, have, body)
    if miss:
        raise HTTPException(400, "сначала заполните: " + ", ".join(miss))
    if not bxw.enabled():
        raise HTTPException(409, "запись в Битрикс выключена")
    uid = int(l.get("ASSIGNED_BY_ID") or 0) or bx.bx_id(p)
    log = {"what": "лид → сделка", "warn": []}
    try:
        fix = {}
        if body.name and body.name.strip() and not (l.get("NAME") or "").strip():
            fix["NAME"] = body.name.strip()
        if body.city and str(l.get(L_CITY) or "") != body.city:
            fix[L_CITY] = body.city
        if body.source and not l.get("SOURCE_ID"):
            fix["SOURCE_ID"] = body.source
        if body.sum and not bx._num(l.get("OPPORTUNITY")):
            fix["OPPORTUNITY"] = int(round(body.sum))
        if fix:
            bxw.CALL("crm.lead.update", {"id": lead_id, "fields": fix})
            l = {**l, **fix}
        contact = int(l.get("CONTACT_ID") or 0)
        if not contact and not int(l.get("COMPANY_ID") or 0):
            j = bxw.CALL("crm.contact.add", {"fields": {"NAME": l.get("NAME") or _name(l), "LAST_NAME": l.get("LAST_NAME") or "",
                                                        "PHONE": [{"VALUE": _phone(l), "VALUE_TYPE": "WORK"}], "ASSIGNED_BY_ID": uid,
                                                        "SOURCE_ID": l.get("SOURCE_ID") or "", "LEAD_ID": lead_id}})
            contact = int(j.get("result") or 0)
        df = bx.deal_fields()
        city = _city(_items(L_CITY, have).get(str(l.get(L_CITY) or ""), ""))
        obj = body.object.strip()[:120]
        deal = {"TITLE": f"{obj.upper()} — {city.split(' (')[0].upper()}", "CATEGORY_ID": 0, "STAGE_ID": "NEW", "ASSIGNED_BY_ID": uid,
                "LEAD_ID": lead_id, "OPPORTUNITY": bx._num(l.get("OPPORTUNITY")) or None, "SOURCE_ID": l.get("SOURCE_ID") or None,
                "CONTACT_ID": contact or None, "COMPANY_ID": int(l.get("COMPANY_ID") or 0) or None, bx.OBJECT: obj}
        if city:
            deal[bx.CITY] = bx.city_find(city)
        svc = _items(L_SERVICE, have).get(str(l.get(L_SERVICE) or ""), "") if L_SERVICE in have else ""
        if svc:
            deal[bx.SERVICE] = next((k for k, v in bx.enum_map(bx.SERVICE).items() if v.lower() == svc.lower()), None)
        if body.service and not deal.get(bx.SERVICE):
            deal[bx.SERVICE] = body.service
        area = bx._num(l.get(L_AREA)) or body.area
        if area and bx.AREA in df:
            deal[bx.AREA] = area
        if body.address and body.address.strip():
            deal[bx.ADDR] = body.address.strip()
        if bx.OBJECT not in df:
            deal.pop(bx.OBJECT)
        deal = {k: v for k, v in deal.items() if v not in (None, "")}
        j = bxw.CALL("crm.deal.add", {"fields": deal, "params": {"REGISTER_SONET_EVENT": "Y"}})
        deal_id = int(j.get("result") or 0)
        if not deal_id:
            raise RuntimeError("Битрикс не вернул номер сделки")
        log["deal"] = deal_id
        # номер появляется только после создания — название по правилу дописываем вторым шагом
        bxw.CALL("crm.deal.update", {"id": deal_id, "fields": {"TITLE": bx.make_title(deal_id, obj, city)}})
        # crm.deal.add молча игнорирует LEAD_ID (поле только для чтения) — привязываем через crm.item
        try:
            bxw.CALL("crm.item.update", {"entityTypeId": 2, "id": deal_id, "fields": {"leadId": lead_id}})
        except Exception as ex:
            log["warn"].append(f"привязка к лиду: {str(ex)[:120]}")
        # звонки и переписка лида — и в сделку, чтобы история была на одном месте
        try:
            acts = bx._rows(bx.read("crm.activity.list", {"filter": {"OWNER_TYPE_ID": 1, "OWNER_ID": lead_id}, "select": ["ID"]}, fresh=True))
            for a in acts[:50]:
                bxw.CALL("crm.activity.binding.add", {"activityId": int(a["ID"]), "entityTypeId": 2, "entityId": deal_id})
        except Exception as ex:
            log["warn"].append(f"дела лида: {str(ex)[:120]}")
        bxw.CALL("crm.lead.update", {"id": lead_id, "fields": {"STATUS_ID": CONVERTED}})
        bxw.CALL("crm.timeline.comment.add", {"fields": {"ENTITY_ID": deal_id, "ENTITY_TYPE": "deal",
                                                         "COMMENT": f"{p['full_name']} (приложение): создал из лида № {lead_id}"}})
        log.update(bx="ok", contact=contact)
        bx._cache.clear()
    except Exception as ex:
        log.update(bx="error", error=str(ex)[:300])
    with db.pool.connection() as conn:
        db.audit(conn, p["id"], "bx_write", "lead", lead_id, log)
    if log["bx"] == "error":
        raise HTTPException(502, log["error"] + (f" (сделка № {log['deal']} уже создана)" if log.get("deal") else ""))
    folder_later(log["deal"], obj, city)
    return {"bx": "ok", "deal": log["deal"]}


def folder_later(deal_id: int, obj: str, city: str):
    """Папку сделки создаёт приложение, а не робот (HEAD 25.11 «давай делаем»): сразу после «В сделку», в фоне — МОП не ждёт
    Диск. Только при ARTGAME_DRIVE_BIND=1: тогда ID и ссылка папки сразу в сделке, и при «Отправке счёта» объект найдёт её
    там, а не сделает вторую. Без флага папку, как раньше, делает робот DRIVE01."""
    from .config import settings
    if not settings.drive_bind:
        return
    import threading

    def run():
        from . import drive
        try:
            fid = drive.Drive().project_folder({"id": deal_id, "title": obj, "city": city.split(" (")[0]})
            with db.pool.connection() as conn:
                drive.bind_deal(conn, deal_id, fid)
        except Exception as ex:  # noqa: BLE001 — Диск не ответил: папку сделает синхронизация объектов
            with db.pool.connection() as conn:
                db.audit(conn, None, "drive_folder_error", "deal", deal_id, {"error": f"{type(ex).__name__}: {str(ex)[:200]}"})
    threading.Thread(target=run, daemon=True).start()


# ---------- итог звонка: и для лида, и для сделки ----------

RESULTS = {"reached": "дозвонился", "no_answer": "не дозвонился", "callback": "просил перезвонить", "chat": "написал в WhatsApp",
           "wait": "ждём ответа клиента"}   # «Жду ответа» (HEAD 07.11): с датой — не горит до этого дня


class CallIn(BaseModel):
    result: str
    text: str = ""
    next: date | None = None   # когда перезвонить: задача в Битриксе + напоминание бота


@router.post("/bx/{entity}/{eid}/call")
def api_call(entity: str, eid: int, body: CallIn, p: dict = Depends(active)):
    if entity not in ("deals", "leads") or body.result not in RESULTS:
        raise HTTPException(400, "не тот звонок")
    if body.result == "wait" and not body.next:
        raise HTTPException(400, "укажите, до какого дня ждём ответа")
    if body.next and body.next < date.today():
        raise HTTPException(400, "дата перезвона уже прошла")
    note = RESULTS[body.result] + (f": {body.text.strip()}" if body.text.strip() else "") + \
        (f". Перезвонить {body.next:%d.%m.%Y}" if body.next else "")
    ent = entity[:-1]
    if ent == "deal":
        r = bxw.write(p, eid, "итог звонка", None, note)
        if r["bx"] == "error":
            raise HTTPException(502, r["error"])
    else:
        r = lwrite(p, eid, "итог звонка", None, note)
        if take(eid, p["full_name"], "итог звонка: " + RESULTS[body.result], person_id=p["id"]):
            r["taken"] = True
    if body.next:
        r.update(remind(p, ent, eid, body.next, note))
    return r


def remind(p: dict, entity: str, eid: int, due: date, note: str) -> dict:
    """Задача в Битриксе с дедлайном + напоминание бота в этот день (как «Отложено»)."""
    out = {"task": None}
    uid = bx.bx_id(p)
    if bxw.enabled() and uid:
        try:
            j = bxw.CALL("tasks.task.add", {"fields": {"TITLE": f"Перезвонить: {'сделка' if entity == 'deal' else 'лид'} № {eid}",
                                                       "RESPONSIBLE_ID": uid, "CREATED_BY": uid, "DEADLINE": f"{due.isoformat()}T10:00:00+05:00",
                                                       "DESCRIPTION": note, "UF_CRM_TASK": [f"{'D' if entity == 'deal' else 'L'}_{eid}"]}})
            out["task"] = int(((j.get("result") or {}).get("task") or {}).get("id") or 0) or None
        except Exception as ex:
            out["task_error"] = str(ex)[:200]
    with db.pool.connection() as conn:
        conn.execute("INSERT INTO bx_reminders (person_id, deal_id, due, note, entity) VALUES (%s, %s, %s, %s, %s)",
                     (p["id"], eid, due, note, entity))
    return out
