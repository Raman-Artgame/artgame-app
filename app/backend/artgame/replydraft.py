"""«Ответ клиенту» из «Сегодня» (HEAD 30.11.2026: «при написании или открытии он открывал эту сделку и было уже сразу
сообщение»; «да» на кнопку «Отправить клиенту» — 30.11).

Кнопки «Ответить», «Позвонить», «Открыть» в «Сегодня» открывают карточку лида или сделки в приложении, сверху — блок
«Ответ клиенту»: последние сообщения клиента и готовый текст по скрипту «Алгоритма ОП 2026». Текст пишет тот же
бот продаж (salesbot.compose, второго генератора нет), но от имени МОП: «Это Ануар, ARTGAME», без «я ассистент».
Скидку, договор, оплату, звонок, >1000 м² бот не решает — черновика нет, только совет «что ответить».

Отправка — только по нажатию МОП: imopenlines.crm.message.add (сообщение в открытую линию от имени МОП; Ваззап
доставляет в WhatsApp/Instagram, переписка остаётся в Битриксе). ARTGAME_REPLY_SEND=0 — без кнопки, только «Скопировать».
"""
import time
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from . import bx, bxw, db, leads, replyctx, salesbot, voice
from .config import settings
from .work import active

router = APIRouter(prefix="/api")
TYPE = {"lead": "1", "deal": "2"}
_cache: dict = {}      # (сессия, последнее сообщение, МОП) → черновик: ИИ не зовём на каждое открытие карточки
CACHE_SEC = 30 * 60


def _first(name: str) -> str:
    return (name or "").strip().split(" ")[0] if name else ""


def session(entity: str, eid: int) -> int | None:
    """Последний диалог открытой линии у лида или сделки."""
    acts = bx.read_all("crm.activity.list", {"filter": {"OWNER_TYPE_ID": TYPE[entity], "OWNER_ID": eid,
                                                        "PROVIDER_ID": "IMOPENLINES_SESSION"}, "order": {"ID": "DESC"},
                                             "select": ["ID", "OWNER_ID", "ASSOCIATED_ENTITY_ID"]}, fresh=True)
    for a in acts:
        if a.get("OWNER_ID") and str(a["OWNER_ID"]) != str(eid):
            continue
        sid = str(a.get("ASSOCIATED_ENTITY_ID") or "")
        if sid.isdigit():
            return int(sid)
    return None


def _channel(hist: dict, p: dict) -> str:
    ent = str((hist.get("chat") or {}).get(str(hist.get("chatId")), {}).get("entityId") or "")
    line = ent.split("|")[1] if ent.count("|") >= 2 else ""
    if line in salesbot.LINES:
        return salesbot.LINES[line]
    if p.get("wz"):
        return "instagram" if p["wz"]["chatType"] == "instagram" else "whatsapp"
    return "whatsapp" if "whatsapp" in ent.lower() else "instagram" if "instagram" in ent.lower() else ""


def known(entity: str, ent: dict) -> dict:
    """Что уже есть в сделке (город, площадь, услуга) — бот не переспрашивает."""
    if entity != "deal":
        return {}
    out: dict = {}
    try:
        if ent.get(bx.CITY):
            out["city"] = bx.city_name(ent[bx.CITY])
        if float(ent.get(bx.AREA) or 0) > 0:
            out["area"] = float(ent[bx.AREA])
        name = bx.enum_map(bx.SERVICE).get(str(ent.get(bx.SERVICE) or ""), "").lower()
        svc = next((code for key, code in salesbot.SERVICES if key in name), "")
        if svc:
            out["service"] = svc
    except Exception as ex:  # noqa: BLE001 — справочник недоступен: просто спросим
        print("reply known:", ex)
    return {k: v for k, v in out.items() if v}


def draft(p_user: dict, entity: str, eid: int, fresh: bool = False) -> dict:
    ent = leads._lead(p_user, eid) if entity == "lead" else bx._deal(p_user, eid)   # чужие — 403
    mop = _first(p_user.get("full_name") or "")
    v = salesbot.vals()
    now = datetime.now(timezone.utc)
    sid = session(entity, eid)
    hist = None
    if sid:
        j = bx.read("imopenlines.session.history.get", {"SESSION_ID": sid}, fresh=True)
        hist = j.get("result") if isinstance(j, dict) else None
    if isinstance(hist, dict):
        p = salesbot.parse(hist)
        channel, chat_id = _channel(hist, p), int(hist.get("chatId") or 0) or None
        if chat_id:
            # Битрикс режет переписку на диалоги: без всей истории старый клиент выглядит новым (30.11 «топорно»)
            try:
                j = bx.read("im.dialog.messages.get", {"DIALOG_ID": f"chat{chat_id}", "LIMIT": 50}, fresh=True)
                if isinstance(j, dict) and isinstance(j.get("result"), dict):
                    p["msgs"] = replyctx.merge(replyctx.from_dialog(j["result"]), p["msgs"])
                    p["_full"] = True   # salesbot.with_history второй раз не тянет
            except Exception as ex:  # noqa: BLE001 — нет истории чата: работаем по последнему диалогу
                print("reply dialog:", str(ex)[:120])
        with db.pool.connection() as conn:
            mine = conn.execute("SELECT text FROM salesbot_msgs WHERE session_id=%s AND sent", (sid,)).fetchall()
            voice.fill(conn, p["msgs"], p.get("audio") or {})   # только готовое: расшифровывает бот, не API (память)
        salesbot.tag_bot(p["msgs"], [r["text"] for r in mine])
    else:
        p, channel, chat_id = {"msgs": [], "wz": None, "name": ""}, "", None
    if not p.get("name"):
        p["name"] = (ent.get("NAME") or "").strip() if entity == "lead" else ""
    if entity == "deal" and not chat_id:
        # сделка без переписки: вопросы первого контакта тут не к месту — МОП звонит или берёт реплику своего шага
        return {"text": "", "handover": False, "next": "", "source": "", "channel": "", "chat": False, "waiting_min": 0,
                "last": [], "can_send": False}
    last_id = p["msgs"][-1]["id"] if p["msgs"] else 0
    key = (sid, last_id, mop, entity, eid)
    hit = _cache.get(key)
    if hit and not fresh and time.time() - hit[0] < CACHE_SEC:
        c = hit[1]
    else:
        f = {**known(entity, ent), **salesbot.facts(p["msgs"])}
        c = smart(p, f, v, channel or "whatsapp", now, mop or "менеджер", entity, ent)
        _cache[key] = (time.time(), c)
        if len(_cache) > 500:
            for k in sorted(_cache, key=lambda k: _cache[k][0])[:250]:
                _cache.pop(k, None)
    wait = salesbot.waiting_since(p["msgs"])
    shown = [m for m in p["msgs"] if m["who"] != "system" and (m["text"] or m["files"])][-4:]
    who = {"client": "client", "out": "mop", "bot": "bot", "story": "client"}
    return {
        "intent": c.get("intent") or "",
        "label": c.get("label") or "",
        "lose": bool(c.get("lose")),
        "reason": c.get("reason") or "",
        "said": (c.get("said") or "")[:300],
        "text": c.get("reply") or "",
        "handover": bool(c.get("handover")),
        "next": c.get("next") or "",
        "source": c.get("source") or "",
        "channel": channel,
        "chat": bool(chat_id),
        "waiting_min": int((now - wait).total_seconds() // 60) if wait else 0,
        "last": [{"who": who[m["who"]], "text": m["text"] or ("" if m.get("audio") else " ".join(f"[{k}]" for k in m["files"])),
                  "at": m["at"].isoformat() if m["at"] else None, "audio": [voice_link(i) for i in m.get("audio") or []]}
                 for m in shown],
        "can_send": bool(settings.reply_send and chat_id and bxw.enabled()),
    }


def smart(p: dict, f: dict, v: dict, channel: str, now: datetime, mop: str, entity: str, ent: dict) -> dict:
    """Сначала — что сейчас происходит в переписке (replyctx), потом текст. Новый клиент — скрипт первого контакта."""
    if (p.get("name") or "").strip().lower() in ("гость", "guest"):   # Instagram без имени
        p = {**p, "name": ""}
    u = replyctx.understand(p["msgs"], now)
    s = ent.get("OPPORTUNITY") if entity == "deal" else 0
    ctx = {"entity": entity, "sum": s, "kp": entity == "deal" and float(s or 0) > 0,
           "stage": ent.get("STAGE_ID") if entity == "deal" else ""}
    r = replyctx.reply(u, ctx, p, f, v, channel, now, mop)
    if r is not None and r["intent"] == "job" and entity == "lead" and str(ent.get("ID") or "").isdigit() \
            and not any(m["who"] in ("out", "bot") and salesbot.JOB_SENT.search(m["text"]) for m in p["msgs"]):
        # личная ссылка именно этого лида: 30.12 МОП скопировал анкету из чужого диалога (7391 вместо 7401)
        low = " ".join(m["text"].lower() for m in p["msgs"] if m["who"] == "client")
        r = {**r, "reply": salesbot.job_text(salesbot.job_link(salesbot.job_kind(low), channel, int(ent["ID"]))),
             "next": "Это кандидат на работу, не клиент. Анкета — с личной ссылкой этого лида, из других диалогов не копируйте."}
    if r is not None and r["intent"] in ("question", "info") and settings.anthropic_key:
        try:   # вопрос не из списка — ИИ читает всю переписку и отвечает по сути
            j = salesbot.ai_reply(p, f, v, channel, now, mop)
            if (j.get("reply") or "").strip() and not j.get("handover"):
                return {**r, "reply": j["reply"].strip(), "next": j.get("next") or r["next"], "said": u.get("text") or "", "source": "ai"}
        except Exception as ex:  # noqa: BLE001
            print("reply ai:", str(ex)[:120])
    if r is None:
        c = salesbot.compose(p, f, v, channel, now, mop=mop)
        return {**c, "intent": u["intent"], "label": replyctx.LABEL.get("new") if not u["talked"] else u["label"]}
    return {**r, "said": u.get("text") or "", "source": "context"}


@router.get("/bx/reply/{entity}/{eid}")
def api_draft(entity: str, eid: int, fresh: int = 0, p: dict = Depends(active)):
    if entity not in TYPE:
        raise HTTPException(404, "Нет такого")
    return draft(p, entity, eid, bool(fresh))


class SendIn(BaseModel):
    text: str = Field(min_length=1, max_length=4000)


# Прослушать голосовое клиента прямо в приложении (Ануар 08.12: «не могу прослушать голосовые в инсте»).
# Ссылка подписана и живёт 12 часов, как у файлов проекта; файл берём из Битрикса тем же вебхуком (disk.file.get).
def voice_link(fid: int) -> str:
    import hashlib
    import hmac
    from .files import TTL, _key
    exp = int(time.time() + TTL)
    sig = hmac.new(_key(), f"bxvoice:{fid}:{exp}".encode(), hashlib.sha256).hexdigest()[:32]
    return f"/api/bx/voice/{fid}?exp={exp}&sig={sig}"


AUDIO_MIME = {"mp3": "audio/mpeg", "ogg": "audio/ogg", "oga": "audio/ogg", "opus": "audio/ogg", "m4a": "audio/mp4", "mp4": "audio/mp4",
              "aac": "audio/aac", "wav": "audio/wav", "webm": "audio/webm"}


@router.get("/bx/voice/{fid}")
def api_voice(fid: int, exp: int, sig: str):
    import hashlib
    import hmac

    from fastapi import Response
    from .files import _key
    good = hmac.new(_key(), f"bxvoice:{fid}:{exp}".encode(), hashlib.sha256).hexdigest()[:32]
    if exp < time.time() or not hmac.compare_digest(good, sig):
        raise HTTPException(403, "Ссылка устарела — откройте карточку ещё раз")
    try:
        data = voice.DOWNLOAD(fid)
    except Exception as ex:  # noqa: BLE001
        raise HTTPException(502, f"Битрикс не отдал голосовое: {str(ex)[:160]}")
    head = data[:12]
    mime = ("audio/mpeg" if head[:3] == b"ID3" or head[:2] in (b"\xff\xfb", b"\xff\xf3", b"\xff\xf2") else
            "audio/ogg" if head[:4] == b"OggS" else "audio/mp4" if head[4:8] == b"ftyp" else
            "audio/webm" if head[:4] == b"\x1a\x45\xdf\xa3" else "audio/wav" if head[:4] == b"RIFF" else "audio/mpeg")
    return Response(data, media_type=mime, headers={"Cache-Control": "private, max-age=3600", "X-Content-Type-Options": "nosniff"})


@router.post("/bx/reply/{entity}/{eid}/send")
def api_send(entity: str, eid: int, body: SendIn, p: dict = Depends(active)):
    """Только по нажатию МОП. Сообщение уходит в открытую линию Битрикса от имени МОП, Ваззап доставляет клиенту."""
    if entity not in TYPE:
        raise HTTPException(404, "Нет такого")
    if entity == "lead":
        leads._lead(p, eid)
    else:
        bx._deal(p, eid)
    if not settings.reply_send or not bxw.enabled():
        raise HTTPException(409, "Отправка из приложения выключена — скопируйте текст и отправьте в Битриксе")
    text = body.text.strip()
    if not text:
        raise HTTPException(422, "Пустое сообщение")
    sid = session(entity, eid)
    hist = None
    if sid:
        j = bx.read("imopenlines.session.history.get", {"SESSION_ID": sid}, fresh=True)
        hist = j.get("result") if isinstance(j, dict) else None
    chat_id = int((hist or {}).get("chatId") or 0) if isinstance(hist, dict) else 0
    if not chat_id:
        raise HTTPException(409, "У клиента нет переписки в WhatsApp или Instagram — позвоните или напишите с телефона")
    uid = bx.bx_id(p)
    if not uid:
        raise HTTPException(409, "HEAD ещё не связал вас с пользователем Битрикса (вкладка «Команда»)")
    err = None
    try:
        bxw.CALL("imopenlines.crm.message.add", {"CRM_ENTITY_TYPE": entity, "CRM_ENTITY": eid, "USER_ID": uid,
                                                 "CHAT_ID": chat_id, "MESSAGE": text})
    except Exception as ex:  # noqa: BLE001
        err = str(ex)[:300]
    with db.pool.connection() as conn:
        db.audit(conn, p["id"], "reply_send", entity, eid, {"chat": chat_id, "session": sid, "text": text[:1000],
                                                             "bx": "error" if err else "ok", "error": err})
    if err:
        raise HTTPException(502, f"Битрикс не принял сообщение: {err}. Скопируйте текст и отправьте в Битриксе")
    bx.read("imopenlines.session.history.get", {"SESSION_ID": sid}, fresh=True)   # «Сегодня» сразу увидит ответ
    taken = entity == "lead" and leads.take(eid, p["full_name"], "ответил клиенту", person_id=p["id"])
    return {"ok": True, "taken": bool(taken)}
