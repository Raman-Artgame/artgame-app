"""Переписка WhatsApp (Wazzup → открытые линии Битрикса) для МОП (HEAD 05.11.2026, «агент по переписке»).

Резюме переписки и заполнение полей из чата делает сам Битрикс («Анализ чатов» BitrixGPT/CoPilot в лидах и сделках,
включает HEAD) — приложение это не дублирует. Здесь — то, чего Битрикс не делает: если клиент написал последним и ему
не ответили дольше mop.today.chat_minutes (по умолчанию 30 мин) — «Сегодня» → «Горит», «клиент ждёт ответа».
Чтение диалога — imopenlines.session.history.get (вебхуку нужно право «Открытые линии»; без него — предупреждение).
"""
import re
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException

from . import bx

DAYS = 3            # открытые диалоги, где что-то было за последние трое суток
MAX_DIALOGS = 40    # сколько диалогов читаем за один раз (каждый — отдельный запрос, кеш 2 мин)
ENTITY = {"1": "lead", "2": "deal"}
OUT_MARK = "=== Исходящее сообщение"   # Wazzup так помечает то, что менеджер отправил с телефона
WZ_SYS = "=== SYSTEM WZ ==="              # Ваззап: наше сообщение не ушло (напр. закрыто 7-дневное окно директа)


def is_out(text) -> bool:
    """Сообщение от «клиента» в Битриксе, которое на деле наше: отправлено с телефона (в т.ч. ответ под комментарием
    с цитатой «>>…» — метка не в начале) или отказ Ваззапа о недоставке нашего сообщения (HEAD 08.12)."""
    t = str(text or "")
    return OUT_MARK in t or WZ_SYS in t


# Автоприветствие WhatsApp Business: телефон сам шлёт его каждому, кто пришёл с рекламы, за секунды до или после первого
# сообщения клиента. В Битрикс оно падает как «автор: Телефон» — будто ответил менеджер, и бот молчал (24.12, лиды 7259, 7263, 7187).
# Приветствие с вопросом или любым продолжением — живой человек.
AUTO = re.compile(r"автор:\s*Телефон\s*===\s*(?:(?:здравствуйте|добрый (?:день|вечер)|доброе утро)[\s!.,]*)?вас приветствует "
                  r"[^\n?!.]{0,60}artgame[\s!.]*(?:(?:\[url[^\]]*\])?https?://[^\s\[]+(?:\[/url\])?)?\s*$", re.I)


def is_auto(text) -> bool:
    return bool(AUTO.search(str(text or "")))


def _dt(s: str):
    try:
        t = datetime.fromisoformat(s)
    except (TypeError, ValueError):
        return None
    return t if t.tzinfo else t.replace(tzinfo=timezone.utc)


def _vals(x) -> list:
    """Битрикс отдаёт набор то словарём {id: …}, то списком (пустой — всегда [])."""
    return list(x.values()) if isinstance(x, dict) else list(x) if isinstance(x, list) else []


def last_client_wait(hist: dict) -> datetime | None:
    """Когда клиент написал последним и ему ещё не ответили — время его первого неотвеченного сообщения, иначе None."""
    if not isinstance(hist, dict):
        return None
    msgs = [m for m in _vals(hist.get("message")) if isinstance(m, dict)]
    msgs.sort(key=lambda m: (str(m.get("date") or ""), int(m.get("id") or 0) if str(m.get("id") or "0").isdigit() else 0), reverse=True)
    us = hist.get("users")
    users = {str(k): u for k, u in us.items()} if isinstance(us, dict) else \
        {str(u.get("id")): u for u in _vals(us) if isinstance(u, dict)}
    waiting = None
    for m in msgs:
        sid = str(m.get("senderid") or "0")
        if sid == "0":                       # системные: «начал работу с диалогом», «создан лид»
            continue
        if is_auto(m.get("text")):           # автоприветствие — не ответ менеджера
            continue
        u = users.get(sid) or {}
        client = (u.get("connector") or u.get("type") == "extranet") and not is_out(m.get("text"))
        if not client:
            break                            # последнее слово за менеджером
        waiting = _dt(m.get("date")) or waiting   # идём назад до первого неотвеченного
    return waiting


def first_client_text(hist) -> str:
    """Первое сообщение клиента в диалоге — в нём фраза из ссылки площадки («Пишу с OLX»)."""
    if not isinstance(hist, dict):
        return ""
    us = hist.get("users")
    users = {str(k): u for k, u in us.items()} if isinstance(us, dict) else \
        {str(u.get("id")): u for u in _vals(us) if isinstance(u, dict)}
    msgs = [m for m in _vals(hist.get("message")) if isinstance(m, dict)]
    msgs.sort(key=lambda m: (str(m.get("date") or ""), int(m.get("id") or 0) if str(m.get("id") or "0").isdigit() else 0))
    for m in msgs:
        u = users.get(str(m.get("senderid") or "0")) or {}
        text = str(m.get("text") or "")
        if (u.get("connector") or u.get("type") == "extranet") and not is_out(text):
            return text
    return ""


def _origin(lead_id: int, hist) -> None:
    """Площадка лида по первой фразе клиента (HEAD 14.11). Сбой здесь не должен ломать «Сегодня»."""
    try:
        text = first_client_text(hist)
        if text:
            from . import ads
            ads.auto_origin(lead_id, text)
    except Exception as e:  # noqa: BLE001
        print("lead origin:", e)


def waiting(fresh: bool = False, owners: set | None = None) -> tuple[list, str]:
    """Диалоги, где клиент ждёт ответа: [{entity, id, since}], и текст ошибки, если переписку прочитать нельзя.
    owners — {(«deal»|«lead», id)} своих сделок и лидов: чужие диалоги не читаем (у HEAD — None, все).
    Переписка читается одной пачкой (bx.read_many), а не запросом на каждый диалог — иначе «Сегодня» не успевал открыться."""
    since = (datetime.now(timezone.utc) - timedelta(days=DAYS)).isoformat(timespec="seconds")
    try:
        acts = bx.read_all("crm.activity.list", {"filter": {"PROVIDER_ID": "IMOPENLINES_SESSION", "COMPLETED": "N",
                                                            ">=LAST_UPDATED": since}, "order": {"LAST_UPDATED": "DESC"},
                                                 "select": ["ID", "OWNER_TYPE_ID", "OWNER_ID", "ASSOCIATED_ENTITY_ID", "LAST_UPDATED"]},
                           fresh=fresh)
    except HTTPException:
        return [], ""
    want, seen = {}, set()
    for a in acts:
        tid, oid, sid = str(a.get("OWNER_TYPE_ID")), str(a.get("OWNER_ID")), str(a.get("ASSOCIATED_ENTITY_ID") or "")
        if tid not in ENTITY or not sid.isdigit() or not oid.isdigit() or (tid, oid) in seen:
            continue
        if owners is not None and (ENTITY[tid], int(oid)) not in owners:
            continue
        seen.add((tid, oid))
        want[f"s{sid}"] = (ENTITY[tid], int(oid), int(sid))
        if len(want) >= MAX_DIALOGS:
            break
    res, err = bx.read_many("imopenlines.session.history.get", {k: {"SESSION_ID": v[2]} for k, v in want.items()}, fresh=fresh)
    if err:
        err = f"переписку WhatsApp прочитать нельзя ({err[:120]}) — вебхуку нужно право «Открытые линии»"
    out = []
    for k, (ent, oid, _) in want.items():
        j = res.get(k)
        hist = (j or {}).get("result") if isinstance(j, dict) else None
        if ent == "lead":
            _origin(oid, hist)
        w = last_client_wait(hist)
        if w:
            out.append({"entity": ent, "id": oid, "since": w})
    return out, err


def ago(t: datetime) -> str:
    m = int((datetime.now(timezone.utc) - t).total_seconds() // 60)
    return f"{m} мин" if m < 60 else f"{m // 60} ч" if m < 24 * 60 else f"{m // 1440} дн."   # до суток — часы, дальше дни (HEAD 14.11)


# ---------- последнее слово в диалогах (HEAD 01.12 «всё, что новое пишется, должно отображаться!!!») ----------

RECENT_H = 48         # диалоги открытых линий, где что-то было за двое суток — и закрытые сессии тоже
MAX_RECENT = 60
CHANNEL = re.compile(r"\((?:WAZZUP:\s*)?([^)]+)\)\s*$")


def recent(fresh: bool = False) -> tuple[list, str]:
    """По одному диалогу на лид/сделку, свежие сверху: [{entity, id, resp, channel, name, text, at, who, client_at, client_text,
    wait}]. text/at/who — последнее сообщение (клиента или наше), client_* — последнее сообщение клиента, wait — с какого
    времени клиент ждёт ответа (None — ответили). В «Лидах» это строка «что написал» на карточке и полоса «Новые сообщения»
    для переписок, которых в списке нет (клиент написал в отказной лид или в сделку)."""
    from . import salesbot   # salesbot сам импортирует chats
    since = (datetime.now(timezone.utc) - timedelta(hours=RECENT_H)).isoformat(timespec="seconds")
    try:
        acts = bx.read_all("crm.activity.list", {"filter": {"PROVIDER_ID": "IMOPENLINES_SESSION", ">=LAST_UPDATED": since},
                                                 "order": {"LAST_UPDATED": "DESC"},
                                                 "select": ["ID", "OWNER_TYPE_ID", "OWNER_ID", "ASSOCIATED_ENTITY_ID", "LAST_UPDATED",
                                                            "RESPONSIBLE_ID", "SUBJECT"]}, fresh=fresh)
    except HTTPException as e:
        return [], str(e.detail)[:120]
    want, seen = {}, set()
    for a in acts:
        tid, oid, sid = str(a.get("OWNER_TYPE_ID")), str(a.get("OWNER_ID")), str(a.get("ASSOCIATED_ENTITY_ID") or "")
        if tid not in ENTITY or not sid.isdigit() or not oid.isdigit() or (tid, oid) in seen:
            continue
        seen.add((tid, oid))
        ch = CHANNEL.search(str(a.get("SUBJECT") or ""))
        want[f"s{sid}"] = {"entity": ENTITY[tid], "id": int(oid), "resp": int(a.get("RESPONSIBLE_ID") or 0),
                           "channel": ch.group(1).strip() if ch else ""}
        if len(want) >= MAX_RECENT:
            break
    res, err = bx.read_many("imopenlines.session.history.get", {k: {"SESSION_ID": int(k[1:])} for k in want}, fresh=fresh)
    out = []
    for k, d in want.items():
        j = res.get(k)
        hist = (j or {}).get("result") if isinstance(j, dict) else None
        if not isinstance(hist, dict):
            continue
        p = salesbot.parse(hist)
        talk = [m for m in p["msgs"] if m["who"] != "system"]
        if not talk:
            continue
        last = talk[-1]
        cl = next((m for m in reversed(talk) if m["who"] == "client"), None)
        text = lambda m: m["text"] or ("📎 " + ", ".join(m["files"]) if m["files"] else "…")  # noqa: E731
        out.append({**d, "name": p["name"], "text": text(last)[:200], "at": last["at"], "who": last["who"],
                    "client_at": cl["at"] if cl else None, "client_text": text(cl)[:200] if cl else "",
                    "wait": last_client_wait(hist)})
    out.sort(key=lambda x: x["at"] or datetime.min.replace(tzinfo=timezone.utc), reverse=True)
    return out, err
