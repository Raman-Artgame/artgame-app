"""«Горящие»: клиент реально ждёт ответа (HEAD 03.12 «горящие вещи, где реально ждут люди, — прям интерактивные, и чтобы не пропадали»).

Повод — лиды 6783, 6809, 6817 (01.12): диалоги WhatsApp двое суток никто не взял, уведомления потерялись в потоке.

Одна карточка на ждущего клиента, в рабочее время МОП:
- В Telegram: «🔥 Клиент ждёт N мин» + кнопки «✋ Беру», «💬 Открыть диалог», «⏰ Через 15 мин».
- Никто не взял — каждые hot.repeat_min (10) старая карточка удаляется, приходит новая (всегда внизу чата);
  через mop.reply_min (30) — всем МОП.
- Не больше hot.max_repeat (3) карточек человеку на одного ждущего клиента (HEAD 23.12: за 14 дней ушло 8099 карточек на
  95 диалогов — на шум перестали смотреть). После «Беру» и каждое утро счёт заново (24.12). Последняя карточка остаётся в чате.
- Клиент так и ждёт — HEAD видит его в одном списке за день, за час до конца работы МОП (evening, HEAD 29.12: «очень много
  постоянных сообщений по каждому поводу»; с 23.12 по 29.12 было сообщение на каждого клиента).
- «Беру» — МОП становится ответственным за лид/сделку в Битриксе (HEAD 03.12 «Да, делай»), у остальных карточка
  меняется на «Взял …», напоминания им прекращаются. Взял, но не ответил — через hot.snooze_min (15) снова ему.
- «Через 15 мин» — карточка вернётся через hot.snooze_min.
- Карточка закрывается, только когда человек ответил клиенту в Битриксе: «✅ Ответил … через N мин».
- В приложении — красная полоса «Клиент ждёт» вверху «Сегодня» и Пульта (GET /api/hot).
Сами карточки HEAD не получает (HEAD 02.12 «только мопам») — только этот список.

Ответственный за лид = кому линия по очереди отдала диалог (HEAD 04.12 «по очереди просто, без кнопок»). Пока человек
не ответил клиенту, лид идёт за диалогом; ответили — не трогаем (hot_owner). Только свежие лиды (OWNER_DAYS).
Повод — лид 6871: робот поставил Анну, линия отдала диалог Ануару.

Горит, если (в рабочее время):
- client: последним писал клиент и ждёт дольше bot.mop_nudge_min (10) — раньше МОП уже получил «Новый диалог»;
- bot: последним писал бот (ночью или вместо МОП днём), человек в диалог не заходил — через mop.reply_min от начала дня
  или от ответа бота.
Сроки — из «Значений» (ключи ниже), по умолчанию DEF.
"""
import html
import re
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException

from . import db
from .deps import roles_of
from .work import active

router = APIRouter()

DEF = {"bot.mop_nudge_min": 10, "mop.reply_min": 30, "hot.repeat_min": 10, "hot.snooze_min": 15, "hot.max_repeat": 3}
MOP_ROLES = ("mop", "mop_vip")
ASSIGN = True          # «Беру» ставит ответственного в Битриксе (HEAD 03.12, вариант «Да, делай»)
OWNER = True           # ответственный за лид = получатель диалога по очереди (HEAD 04.12)
EVENING_MAX = 10       # клиентов в вечернем списке HEAD
OWNER_DAYS = 2         # старые лиды не трогаем
AUTHOR = re.compile(r"автор:\s*Битрикс24\s*\(([^)]+)\)", re.I)


def _v(v: dict, k: str) -> float:
    return float(v.get(k) or DEF[k])


def _tz():
    from .salesbot import TZ
    return TZ


def _hm(t: datetime) -> str:
    return t.astimezone(_tz()).strftime("%H:%M")


def _ago(mins: float) -> str:
    m = int(mins)
    return f"{m} мин" if m < 60 else f"{m // 60} ч {m % 60:02d} мин" if m < 24 * 60 else f"{m // 1440} дн."


# ---------- что горит в диалоге ----------

def _day0(v: dict, now: datetime) -> datetime:
    from .salesbot import _hour
    return now.astimezone(_tz()).replace(hour=int(_hour(v.get("mop.work_from") or 10)), minute=0, second=0, microsecond=0)


def detect(p: dict, v: dict, now: datetime) -> dict | None:
    """p — salesbot.parse() с помеченными сообщениями бота. → {since, reason, text} или None."""
    from .salesbot import closing, waiting_since
    talk = [m for m in p["msgs"] if m["who"] in ("client", "out", "bot")]
    if not talk:
        return None
    cl = [m for m in talk if m["who"] == "client"]
    if cl and all(m.get("comment") for m in cl):
        return None   # только комментарии под постами: бот ответил под комментарием, в директ не пишем (HEAD 08.12)
    day0 = _day0(v, now)
    last_client = next((m["text"] for m in reversed(talk) if m["who"] == "client" and m["text"]), "")
    if closing(p["msgs"]) and any(m["who"] == "out" for m in talk):
        return None   # человек ответил, клиент попрощался («спасибо», 🤝) — не ждёт (24.12, лид 7187)
    wait = waiting_since(p["msgs"])
    if wait:
        start = max(wait, day0)
        if (now - start).total_seconds() / 60 >= _v(v, "bot.mop_nudge_min"):
            return {"since": wait, "start": start, "reason": "client", "text": last_client}
        return None
    if talk[-1]["who"] == "bot":
        bots = [m for m in talk if m["who"] == "bot"]
        first_bot = bots[0]["at"]
        if any(m["who"] == "out" for m in talk if m["at"] and first_bot and m["at"] > first_bot):
            return None   # человек уже был в диалоге после бота
        start = max(day0, talk[-1]["at"] or day0)
        if (now - start).total_seconds() / 60 >= _v(v, "mop.reply_min"):
            return {"since": first_bot or start, "start": start, "reason": "bot", "text": last_client}
    return None


def answered(hist: dict, p: dict, since: datetime) -> tuple[datetime, str] | None:
    """Человек (не бот) написал клиенту после since → (когда, кто)."""
    raw = {}
    from .chats import _vals
    for m in _vals(hist.get("message")):
        if isinstance(m, dict) and str(m.get("id") or "").isdigit():
            raw[int(m["id"])] = m
    users = hist.get("users") if isinstance(hist.get("users"), dict) else {}
    for m in p["msgs"]:
        if m["who"] != "out" or not m["at"] or m["at"] <= since:
            continue
        r = raw.get(m["id"]) or {}
        hit = AUTHOR.search(str(r.get("text") or ""))
        u = users.get(str(r.get("senderid"))) or {}
        who = re.sub(r"\s+", " ", hit.group(1)).strip() if hit else (u.get("name") if not u.get("connector") else "") or "с телефона"
        return m["at"], who
    return None


def _human_answered(hist: dict, p: dict) -> bool:
    """Живой сотрудник уже писал клиенту (бот и автоответ «Телефон» — не в счёт)."""
    from .chats import _vals
    raw = {int(m["id"]): m for m in _vals(hist.get("message")) if isinstance(m, dict) and str(m.get("id") or "").isdigit()}
    users = hist.get("users") if isinstance(hist.get("users"), dict) else {}
    for m in p["msgs"]:
        if m["who"] != "out":
            continue
        r = raw.get(m["id"]) or {}
        u = users.get(str(r.get("senderid"))) or {}
        if AUTHOR.search(str(r.get("text") or "")) or (u and not u.get("connector") and not u.get("bot")):
            return True
    return False


def own(conn, d: dict, hist: dict, p: dict, now: datetime) -> str:
    """Ответственный за лид = кому линия по очереди отдала диалог (HEAD 04.12 «по очереди, просто, без кнопок»).
    Пока никто не ответил клиенту, лид идёт за диалогом; ответили — больше не трогаем. → 'owner' если поменяли."""
    if not OWNER or d["entity"] != "lead" or not d.get("bx_user"):
        return ""
    row = conn.execute("SELECT * FROM hot_owner WHERE session_id=%s", (d["sid"],)).fetchone()
    if row and row["how"] in ("answer", "take", "none"):
        return ""
    if not row:
        start = next((m["at"] for m in p["msgs"] if m["at"]), None)
        if not start or now - start > timedelta(days=OWNER_DAYS):
            _set_owner(conn, d, None, "none", None)    # старые лиды не трогаем
            return ""
    changed = ""
    if not row or row["bx_user"] != d["bx_user"]:
        from . import bxw
        if not bxw.enabled():
            return ""
        was = _lead_owner(d["eid"])
        if was is None:
            return ""   # Битрикс не ответил — на следующем проходе
        if was != d["bx_user"]:
            bxw.CALL("crm.lead.update", {"id": d["eid"], "fields": {"ASSIGNED_BY_ID": d["bx_user"]}})
            changed = "owner"
        conn.execute("""INSERT INTO hot_owner (session_id, entity, entity_id, bx_user, how, was_bx_user) VALUES (%s,%s,%s,%s,'queue',%s)
                        ON CONFLICT (session_id) DO UPDATE SET bx_user=EXCLUDED.bx_user, at=now()""",
                     (d["sid"], d["entity"], d["eid"], d["bx_user"], was))
    if _human_answered(hist, p):
        conn.execute("UPDATE hot_owner SET how='answer' WHERE session_id=%s", (d["sid"],))
    return changed


def _lead_owner(lead_id: int) -> int | None:
    from . import bx
    j = bx.read("crm.lead.get", {"id": lead_id}, fresh=True)
    r = (j or {}).get("result") if isinstance(j, dict) else None
    return int(r.get("ASSIGNED_BY_ID") or 0) if isinstance(r, dict) else None


def _set_owner(conn, d: dict, person: dict | None, how: str, was: int | None) -> None:
    conn.execute("""INSERT INTO hot_owner (session_id, entity, entity_id, person_id, bx_user, how, was_bx_user)
                    VALUES (%s,%s,%s,%s,%s,%s,%s) ON CONFLICT (session_id) DO NOTHING""",
                 (d["sid"], d["entity"], d["eid"], (person or {}).get("id"), (person or {}).get("bitrix_user_id"), how, was))


# ---------- Telegram ----------

def _call(method: str, **kw):
    from . import tgbot
    return tgbot.CALL(method, **kw)


def _kb(w: dict, taken: bool = False) -> dict:
    sid = w["session_id"]
    rows = []
    if not taken:
        rows.append([{"text": "✋ Беру", "callback_data": f"hw_t_{sid}"}])
    second = [{"text": "💬 Открыть диалог", "url": w["url"]}] if w.get("url") else []
    second.append({"text": "⏰ Через 15 мин", "callback_data": f"hw_s_{sid}"})
    rows.append(second)
    return {"inline_keyboard": rows}


def card_text(w: dict, now: datetime, taker: str = "") -> str:
    mins = (now - w["since"]).total_seconds() / 60
    ch = {"whatsapp": "WhatsApp", "instagram": "Instagram"}.get(w.get("channel") or "", w.get("channel") or "")
    head = f"🔥 <b>Клиент ждёт {_ago(mins)}</b>" + (f" · {ch}" if ch else "")
    lines = [head, html.escape(w.get("name") or "Клиент") + f" · {'лид' if w['entity'] == 'lead' else 'сделка'} № {w['entity_id']}"]
    if w.get("last_text"):
        lines.append(f"«{html.escape(w['last_text'][:200])}»")
    if w.get("reason") == "bot":
        lines.append("Последним писал бот, человек в диалог не заходил.")
    if taker:
        lines.append(f"✋ Взял(а) {html.escape(taker)} — ответьте клиенту.")
    return "\n".join(lines)


def _drop(conn, sid: int, person_id: int | None = None) -> None:
    """Убрать живые карточки (у одного человека или у всех) — новая придёт вниз чата."""
    q = "SELECT id, tg_id, message_id FROM hot_cards WHERE session_id=%s AND active" + (" AND person_id=%s" if person_id else "")
    for c in conn.execute(q, (sid, person_id) if person_id else (sid,)).fetchall():
        if c["message_id"]:
            try:
                _call("deleteMessage", chat_id=c["tg_id"], message_id=c["message_id"])
            except Exception as ex:  # noqa: BLE001 — старше 48 ч Telegram не удаляет: просто оставим
                print("hot delete:", str(ex)[:120])
        conn.execute("UPDATE hot_cards SET active=false WHERE id=%s", (c["id"],))


def _close(conn, sid: int, text: str, keep: dict | None = None, head: bool = True) -> None:
    """Живые карточки → текст без кнопок (кроме keep: {person_id: (text, kb)}). head=False — сообщение HEAD не трогать."""
    for c in conn.execute("SELECT h.id, h.person_id, h.tg_id, h.message_id FROM hot_cards h JOIN people p ON p.id = h.person_id "
                          "WHERE h.session_id=%s AND h.active AND (%s OR p.role_code IS DISTINCT FROM 'head')", (sid, head)).fetchall():
        t, kb = (keep or {}).get(c["person_id"], (text, None))
        if c["message_id"]:
            try:
                kw = {"chat_id": c["tg_id"], "message_id": c["message_id"], "text": t, "parse_mode": "HTML"}
                if kb:
                    kw["reply_markup"] = kb
                _call("editMessageText", **kw)
            except Exception as ex:  # noqa: BLE001
                print("hot edit:", str(ex)[:120])
        if not kb:
            conn.execute("UPDATE hot_cards SET active=false WHERE id=%s", (c["id"],))


def _send(conn, w: dict, person: dict, now: datetime, taker: str = "") -> bool:
    _drop(conn, w["session_id"], person["id"])
    try:
        r = _call("sendMessage", chat_id=person["tg_id"], text=card_text(w, now, taker), parse_mode="HTML",
                  reply_markup=_kb(w, taken=bool(taker)))
    except Exception as ex:  # noqa: BLE001
        print("hot send:", str(ex)[:160])
        return False
    conn.execute("INSERT INTO hot_cards (session_id, person_id, tg_id, message_id, sent_at) VALUES (%s,%s,%s,%s,%s)",
                 (w["session_id"], person["id"], person["tg_id"], (r or {}).get("message_id"), now))
    return True


# ---------- проход таймера ----------

def _mops(conn) -> list[dict]:
    return [dict(r) for r in conn.execute(
        "SELECT id, tg_id, full_name, bitrix_user_id, role_code FROM people WHERE status='active' AND role_code = ANY(%s) "
        "AND tg_id IS NOT NULL ORDER BY id", (list(MOP_ROLES),)).fetchall()]


def track(conn, d: dict, hist: dict, p: dict, channel: str, v: dict, now: datetime) -> str:
    """Один диалог: открыть / обновить / закрыть «горит». → что сделали ('' — ничего)."""
    from .salesbot import dialog_url, work_time
    sid = d["sid"]
    w = conn.execute("SELECT * FROM hot_waits WHERE session_id=%s", (sid,)).fetchone()
    if w and not w["answered_at"]:
        a = answered(hist, p, w["since"])
        if a:
            at, who = a
            mins = (at - w["since"]).total_seconds() / 60
            conn.execute("UPDATE hot_waits SET answered_at=%s, answered_by=%s, updated_at=now() WHERE session_id=%s", (at, who, sid))
            _close(conn, sid, f"✅ Ответил(а) {html.escape(who)} через {_ago(mins)} · {html.escape(w['name'] or 'клиент')}")
            return "answered"
    if not work_time(v, now):
        return ""
    hot = detect(p, v, now)
    if not hot:
        return ""
    if w and not w["answered_at"]:
        conn.execute("UPDATE hot_waits SET last_text=%s, updated_at=now() WHERE session_id=%s", (hot["text"] or w["last_text"], sid))
        return ""   # уже горит — карточки ведёт tick
    if w and w["answered_at"] and w["answered_at"] >= hot["since"]:
        return ""   # на это ожидание уже ответили
    conn.execute("""INSERT INTO hot_waits (session_id, entity, entity_id, name, channel, last_text, url, reason, bx_user, since, opened_at)
                    VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                    ON CONFLICT (session_id) DO UPDATE SET entity=EXCLUDED.entity, entity_id=EXCLUDED.entity_id, name=EXCLUDED.name,
                      channel=EXCLUDED.channel, last_text=EXCLUDED.last_text, url=EXCLUDED.url, reason=EXCLUDED.reason,
                      bx_user=EXCLUDED.bx_user, since=EXCLUDED.since, opened_at=EXCLUDED.opened_at, taken_by=NULL, taken_at=NULL, snooze_until=NULL,
                      answered_at=NULL, answered_by=NULL, updated_at=now()""",
                 (sid, d["entity"], d["eid"], p.get("name") or "", channel, hot["text"] or "", dialog_url(hist), hot["reason"],
                  d.get("bx_user") or None, hot["since"], now))
    return "open"


def tick(conn, v: dict, now: datetime) -> list[str]:
    """Разослать / повторить карточки по всем открытым «горит»."""
    from .salesbot import work_time
    if not work_time(v, now):
        return []
    mops = _mops(conn)
    if not mops:
        return []
    by_id = {m["id"]: m for m in mops}
    by_bx = {m["bitrix_user_id"]: m for m in mops if m.get("bitrix_user_id")}
    done = []
    rows = conn.execute("SELECT * FROM hot_waits WHERE answered_at IS NULL ORDER BY since").fetchall()
    for w in rows:
        w = dict(w)
        if w["snooze_until"] and now < w["snooze_until"]:
            continue
        lit = (now - max(w["opened_at"], _day0(v, now))).total_seconds() / 60   # сколько горит в рабочее время
        taker = by_id.get(w["taken_by"]) if w["taken_by"] else None
        if taker:
            targets, every = [taker], _v(v, "hot.snooze_min")
        elif lit >= _v(v, "mop.reply_min") - _v(v, "bot.mop_nudge_min"):   # 10 + 20 = 30 мин ожидания — всем МОП
            targets, every = mops, _v(v, "hot.repeat_min")
        else:
            targets, every = [by_bx.get(w["bx_user"]) or mops[0]], _v(v, "hot.repeat_min")
        start = max(x for x in (w["opened_at"], _day0(v, now), w["taken_at"] if taker else None) if x)
        for t in targets:
            c = conn.execute("SELECT max(sent_at) AS t, count(*) FILTER (WHERE sent_at >= %s) AS n FROM hot_cards "
                             "WHERE session_id=%s AND person_id=%s", (start, w["session_id"], t["id"])).fetchone()
            last, spent = c["t"], c["n"] >= _v(v, "hot.max_repeat")
            if w["snooze_until"] and (last is None or last < w["snooze_until"]):
                due = True                       # «через 15 мин» истекло — сразу
            elif taker:
                ref = max(x for x in (last, w["taken_at"]) if x)
                due = (now - ref).total_seconds() / 60 >= every
            else:
                due = last is None or (now - last).total_seconds() / 60 >= every
            snoozed = w["snooze_until"] and (last is None or last < w["snooze_until"])   # сам попросил напомнить — не в счёт
            if spent and not snoozed:
                continue
            if due and _send(conn, w, t, now, taker=taker["full_name"] if taker else ""):
                done.append(f"{w['session_id']}:{t['id']}")
    return done


def evening(now: datetime) -> int:
    """Кому МОП так и не ответили — HEAD одним сообщением в день, за час до конца работы МОП: ещё можно успеть ответить сегодня.
    Никто не ждёт — молчим. Только самому HEAD (ARTGAME_HEAD_TG_ID): роль head есть и у других."""
    from . import notify
    from .config import settings
    from .salesbot import _hour, vals, work_time
    v = vals()
    with db.pool.connection() as conn:
        now = now.astimezone(_tz())
        if not settings.head_tg_id or not work_time(v, now) or now.hour + now.minute / 60 < _hour(v["mop.work_to"]) - 1:
            return 0
        h = conn.execute("SELECT id FROM people WHERE tg_id=%s AND status='active' AND role_code='head'", (settings.head_tg_id,)).fetchone()
        rows = conn.execute("""SELECT w.*, pe.full_name AS taker FROM hot_waits w LEFT JOIN people pe ON pe.id=w.taken_by
                               WHERE w.answered_at IS NULL AND w.opened_at <= %s ORDER BY w.since""",
                            (now - timedelta(minutes=_v(v, "mop.reply_min")),)).fetchall()
        key = f"hot_day:{now.date()}"
        if not h or not rows or conn.execute("SELECT 1 FROM notices WHERE person_id=%s AND key=%s", (h["id"], key)).fetchone():
            return 0
        lines = [f"🔥 <b>Клиенты без ответа: {len(rows)}</b>", "Менеджерам бот напоминал весь день."]
        for w in rows[:EVENING_MAX]:
            lines.append(f"• {html.escape(w['name'] or 'Клиент')} · {'лид' if w['entity'] == 'lead' else 'сделка'} № {w['entity_id']} — "
                         f"{_ago((now - w['since']).total_seconds() / 60)}, " + (f"взял(а) {html.escape(w['taker'])}" if w["taker"] else "никто не взял"))
        if len(rows) > EVENING_MAX:
            lines.append(f"…и ещё {len(rows) - EVENING_MAX}")
        kb = [[{"text": f"💬 {(w['name'] or 'Клиент')[:30]}", "url": w["url"]}] for w in rows[:EVENING_MAX] if w["url"]]
        notify.SEND(settings.head_tg_id, "\n".join(lines), kb or None)
        conn.execute("INSERT INTO notices (person_id, key) VALUES (%s, %s) ON CONFLICT DO NOTHING", (h["id"], key))
    return 1


def run(conn, dialogs: list[dict], hists: dict, v: dict, now: datetime) -> dict:
    """Вызывается из salesbot.run на каждом проходе (и при выключенном боте)."""
    from . import salesbot as sb
    seen, out = set(), {"open": 0, "answered": 0, "owner": 0}
    for d in dialogs:
        hist = hists.get(d["sid"])
        if not isinstance(hist, dict):
            continue
        seen.add(d["sid"])
        if d.get("junk"):
            continue   # «Некачественный лид» — свои/партнёры/спам, не горит (HEAD 18.12)
        try:
            ent_id = str((hist.get("chat") or {}).get(str(hist.get("chatId")), {}).get("entityId") or "")
            line = ent_id.split("|")[1] if ent_id.count("|") >= 2 else ""
            if line and line not in sb.LINES:
                continue
            p = sb.parse(hist)
            channel = sb.LINES.get(line, "") or ((p["wz"] or {}).get("chatType") or "")
            mine = conn.execute("SELECT text FROM salesbot_msgs WHERE session_id=%s AND sent", (d["sid"],)).fetchall()
            sb.tag_bot(p["msgs"], [r["text"] for r in mine])
            st = conn.execute("SELECT facts FROM salesbot_dialogs WHERE session_id=%s", (d["sid"],)).fetchone()
            if st and (st["facts"] or {}).get("job"):
                continue   # соискатель — не клиент
            r = track(conn, d, hist, p, channel, v, now)
            if r:
                out[r] += 1
            if own(conn, d, hist, p, now):
                out["owner"] += 1
        except Exception as ex:  # noqa: BLE001
            print(f"hot {d['sid']}: {ex}")
    # диалог закрыт в Битриксе (нет среди открытых) — карточка больше не горит
    listed = {d["sid"] for d in dialogs}
    if listed:
        for w in conn.execute("SELECT session_id, name FROM hot_waits WHERE answered_at IS NULL").fetchall():
            if w["session_id"] not in listed:
                conn.execute("UPDATE hot_waits SET answered_at=%s, answered_by='диалог закрыт', updated_at=now() WHERE session_id=%s",
                             (now, w["session_id"]))
                _close(conn, w["session_id"], f"☑️ Диалог закрыт в Битриксе · {html.escape(w['name'] or 'клиент')}")
    out["sent"] = len(tick(conn, v, now))
    return out


# ---------- кнопки ----------

def _bx_assign(w: dict, person: dict) -> None:
    if not ASSIGN or not person.get("bitrix_user_id") or w.get("bx_user") == person["bitrix_user_id"]:
        return
    from . import bxw
    if not bxw.enabled():
        return
    method = "crm.lead.update" if w["entity"] == "lead" else "crm.deal.update"
    try:
        bxw.CALL(method, {"id": w["entity_id"], "fields": {"ASSIGNED_BY_ID": person["bitrix_user_id"]}})
    except Exception as ex:  # noqa: BLE001 — карточка важнее: взял — значит взял
        print("hot assign:", str(ex)[:160])


def take(conn, sid: int, person: dict, now: datetime) -> str:
    w = conn.execute("SELECT * FROM hot_waits WHERE session_id=%s", (sid,)).fetchone()
    if not w or w["answered_at"]:
        return "Клиенту уже ответили"
    if w["taken_by"] and w["taken_by"] != person["id"]:
        who = conn.execute("SELECT full_name FROM people WHERE id=%s", (w["taken_by"],)).fetchone()
        return f"Уже взял(а) {(who or {}).get('full_name') or 'коллега'}"
    conn.execute("UPDATE hot_waits SET taken_by=%s, taken_at=%s, snooze_until=NULL, updated_at=now() WHERE session_id=%s",
                 (person["id"], now, sid))
    w = dict(w)
    _bx_assign(w, person)
    if w["entity"] == "lead":
        _set_owner(conn, {"sid": sid, "entity": w["entity"], "eid": w["entity_id"]}, person, "take", w.get("bx_user"))
    name = person.get("full_name") or ""
    mine = (card_text(w, now, name), _kb(w, taken=True))
    _close(conn, sid, f"✋ Взял(а) {html.escape(name)} в {_hm(now)} · {html.escape(w['name'] or 'клиент')}", keep={person["id"]: mine})
    return "Взяли. Ответьте клиенту — карточка закроется сама"


def snooze(conn, sid: int, person: dict, now: datetime, v: dict | None = None) -> str:
    w = conn.execute("SELECT * FROM hot_waits WHERE session_id=%s", (sid,)).fetchone()
    if not w or w["answered_at"]:
        return "Клиенту уже ответили"
    until = now + timedelta(minutes=_v(v or {}, "hot.snooze_min"))
    conn.execute("UPDATE hot_waits SET snooze_until=%s, updated_at=now() WHERE session_id=%s", (until, sid))
    _close(conn, sid, f"⏰ {html.escape(w['name'] or 'Клиент')}: напомню в {_hm(until)}", head=False)
    return f"Напомню в {_hm(until)}"


def on_button(tg_id: int, data: str):
    """tgbot: кнопки hw_t_<sid> (Беру), hw_s_<sid> (через 15 мин). → (текст для всплывашки,) или None — не наша."""
    m = re.fullmatch(r"hw_([ts])_(\d+)", data or "")
    if not m:
        return None
    now = datetime.now(timezone.utc)
    with db.pool.connection() as conn:
        person = conn.execute("SELECT id, tg_id, full_name, bitrix_user_id, role_code FROM people WHERE tg_id=%s AND status='active'",
                              (tg_id,)).fetchone()
        if not person:
            return ("Нет доступа",)
        person = dict(person)
        sid = int(m.group(2))
        if m.group(1) == "t":
            return (take(conn, sid, person, now),)
        return (snooze(conn, sid, person, now, _values()),)


def _values() -> dict:
    try:
        from .salesbot import vals
        return vals()
    except Exception:  # noqa: BLE001
        return dict(DEF)


# ---------- приложение: полоса «Клиент ждёт» ----------

def _is_mop(p: dict) -> bool:
    return bool(set(roles_of(p)) & set(MOP_ROLES))


def _can(p: dict) -> bool:
    return _is_mop(p) or "head" in roles_of(p)


@router.get("/api/hot")
def api_hot(p: dict = Depends(active)):
    if not _can(p):
        return {"items": []}
    now = datetime.now(timezone.utc)
    with db.pool.connection() as conn:
        rows = conn.execute("""SELECT w.*, pe.full_name AS taker FROM hot_waits w LEFT JOIN people pe ON pe.id = w.taken_by
                               WHERE w.answered_at IS NULL ORDER BY w.since""").fetchall()
    items = [{"sid": r["session_id"], "entity": r["entity"], "id": r["entity_id"], "name": r["name"], "channel": r["channel"],
              "text": r["last_text"], "url": r["url"], "reason": r["reason"], "since": r["since"].isoformat(),
              "mins": int((now - r["since"]).total_seconds() // 60), "taker": r["taker"] or "",
              "mine": r["taken_by"] == p["id"],
              "snooze": r["snooze_until"].isoformat() if r["snooze_until"] and r["snooze_until"] > now else ""} for r in rows]
    return {"items": items}


@router.post("/api/hot/{sid}/take")
def api_take(sid: int, p: dict = Depends(active)):
    if not _is_mop(p):
        raise HTTPException(403, "Брать клиента может МОП")
    with db.pool.connection() as conn:
        return {"ok": True, "msg": take(conn, sid, dict(p), datetime.now(timezone.utc))}


@router.post("/api/hot/{sid}/snooze")
def api_snooze(sid: int, p: dict = Depends(active)):
    if not _can(p):
        raise HTTPException(403, "Нет доступа")
    with db.pool.connection() as conn:
        return {"ok": True, "msg": snooze(conn, sid, dict(p), datetime.now(timezone.utc), _values())}
