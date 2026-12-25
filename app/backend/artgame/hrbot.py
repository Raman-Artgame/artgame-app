"""Бот для кандидатов (HEAD 28.11: «через телеграм бота… что бы человек сразу получал информацию», «автоматически»).

Кандидат после анкеты жмёт «Получать ответы в Telegram» → t.me/<бот>?start=c_<токен> → бот запоминает его chat id
(candidates.tg_id). Дальше бот сам пишет ему на каждом шаге: собеседование, выбор дня пробной, подтверждённое
приглашение (когда, куда, кто встретит), напоминание накануне, решение. Кнопка в сообщении — его личная страница /?me=.
Написать человеку первым бот не может (правило Telegram), поэтому без привязки у HEAD остаётся WhatsApp.
Сбой Telegram не ломает шаг — только строка в журнале службы.
"""
import sys
from datetime import date, datetime, timedelta, timezone

from . import db
from .config import settings

BOT = "artgame_team_bot"
ALMATY = timezone(timedelta(hours=5))


def me_link(c: dict) -> str:
    return f"{settings.public_origin.rstrip('/')}/?me={c['token']}"


def first(c: dict) -> str:
    return (c["full_name"] or "").split(" ")[-1]   # в анкете «Фамилия Имя», как hello() в карточке HEAD


def day_text(d: date | None) -> str:
    if not d:
        return "дата уточняется"
    wd = ["пн", "вт", "ср", "чт", "пт", "сб", "вс"][d.weekday()]
    return f"{d:%d.%m} ({wd})"


def send(c: dict, text: str, app: bool = False, rows: list | None = None, link: str = "Подробнее") -> bool:
    """Кандидату в бот. app=True — кнопка «Открыть ARTGAME» (уже принят), иначе — его страница. rows — кнопки сверху."""
    if not (c.get("tg_id") and settings.bot_token):
        return False
    kb = {"text": "Открыть ARTGAME", "web_app": {"url": settings.public_origin.rstrip("/") + "/"}} if app else \
        {"text": link, "url": me_link(c)}
    try:
        from .tgbot import CALL
        CALL("sendMessage", chat_id=c["tg_id"], text=text, reply_markup={"inline_keyboard": [*(rows or []), [kb]]})
        return True
    except Exception as e:  # noqa: BLE001
        print("hrbot send:", c.get("id"), e, file=sys.stderr)
        return False


def to_staff(tg_id: int | None, text: str) -> None:
    if not (tg_id and settings.bot_token):
        return
    try:
        from . import notify as nt
        nt.SEND(tg_id, text)
    except Exception as e:  # noqa: BLE001
        print("hrbot staff:", e, file=sys.stderr)


def invite(conn, c: dict) -> dict:
    """Что кандидат должен знать о пробном дне. Одно и то же — в боте, на его странице и в WhatsApp от HEAD."""
    o = c["trial_object"] and conn.execute("SELECT title, city FROM objects WHERE id=%s", (c["trial_object"],)).fetchone()
    by = c["trial_by"] and conn.execute("SELECT full_name, phone FROM people WHERE id=%s", (c["trial_by"],)).fetchone()
    return {"day": c["trial_on"] and c["trial_on"].isoformat(), "time": c["trial_time"],
            "place": c["trial_place"] or (o and ", ".join(x for x in (o["title"], o["city"]) if x)) or None,
            "bring": c["trial_bring"], "who": by and by["full_name"], "who_phone": by and by["phone"],
            "state": c["trial_state"] or ("ok" if c["trial_on"] else "pick"),
            "sent_at": c["trial_sent_at"] and c["trial_sent_at"].isoformat(),
            "from": c.get("trial_from") and c["trial_from"].isoformat(), "to": c.get("trial_to") and c["trial_to"].isoformat(),
            "other": c.get("trial_other"), "coming": bool(c.get("trial_coming_at")), "moves": c.get("trial_moves") or 0,
            "wait_at": c.get("trial_wait_at") and c["trial_wait_at"].isoformat()}


def answer_kb(c: dict) -> list:
    """Под приглашением: кандидат отвечает кнопкой, а не пишет HEAD в личку (HEAD 28.11, кейс Льва)."""
    return [[{"text": "✓ Приду", "callback_data": f"tr_ok_{c['id']}"}, {"text": "Не смогу, перенести", "callback_data": f"tr_mv_{c['id']}"}]]


def day_kb(c: dict) -> list:
    """Дни из окна кнопками, по два в ряд (HEAD 28.11 «он ставит точную дату»). Остальное — «Другие даты» на его странице."""
    from .hrtrial import pick_days
    ds = [date.fromisoformat(d) for d in pick_days(c)][:10]
    btn = [{"text": day_text(d), "callback_data": f"tr_d_{c['id']}_{d:%Y%m%d}"} for d in ds]
    return [btn[i:i + 2] for i in range(0, len(btn), 2)]


def ask_day(c: dict, head: str) -> bool:
    from .hrtrial import range_text
    r = range_text(c)
    return send(c, head + (f"\nВыберите удобный день {r} — кнопкой ниже." if r else "\nВыберите удобный день кнопкой ниже.")
                + " Куратор подтвердит и пришлёт время и адрес. Ни один не подходит — «Другие даты».", rows=day_kb(c), link="Другие даты")


def send_invite(conn, c: dict, head: str = "") -> bool:
    return send(c, head + invite_text(conn, c), rows=answer_kb(c))


def invite_text(conn, c: dict) -> str:
    v = invite(conn, c)
    rows = [f"{first(c)}, ждём вас на пробный день в ARTGAME.",
            f"Когда: {day_text(c['trial_on'])}" + (f", в {v['time']}" if v["time"] else ""),
            v["place"] and f"Куда: {v['place']}",
            v["who"] and f"Встретит: {v['who']}" + (f", {v['who_phone']}" if v["who_phone"] else ""),
            v["bring"] and f"Взять с собой: {v['bring']}",
            "Пробный день оплачивается, если вас возьмут в команду или позовут на гостевую неделю. Не получается прийти — нажмите «Не смогу, перенести» ниже."]
    return "\n".join(x for x in rows if x)


# ---------- шаги ----------

def on_step(conn, c: dict, old: dict) -> None:
    """После шага HEAD в карточке: что сказать кандидату. Вызывается внутри транзакции шага."""
    s = c["stage"]
    sent = False
    if s == "interview" and (old["stage"] != s or old["meet_on"] != c["meet_on"]):
        sent = send(c, f"{first(c)}, приглашаем на собеседование в ARTGAME: {day_text(c['meet_on'])}. Время и место напишем отдельно.")
    elif s == "trial" and c["trial_state"] == "pick" and (old["stage"] != s or old["trial_state"] != "pick"):
        sent = ask_day(c, f"{first(c)}, приглашаем на пробный день в ARTGAME — день работы на объекте с куратором.")
    elif s == "trial" and c["trial_state"] == "ok" and not c["trial_sent_at"]:
        sent = send_invite(conn, c)
    elif s in ("reserve", "rejected") and old["stage"] != s and not c["self_refused"]:
        sent = send(c, f"{first(c)}, спасибо за анкету и потраченное время. Сейчас позвать в команду не можем, "
                       "но анкета осталась у нас: когда появится место, напишем.")
    elif s == "guest" and old["stage"] != s:
        guest_start(conn, c)
    elif s == "hired" and old["stage"] == "guest":
        sent = send(c, f"{first(c)}, поздравляем — вы в команде ARTGAME! Теперь открыт ваш герой, ранги и всё по роли.", app=True)
    elif s == "hired" and old["stage"] != s:
        sent = send(c, f"{first(c)}, вы в команде ARTGAME!\nНажмите «Открыть ARTGAME» ниже или кнопку «ARTGAME» внизу чата, "
                       f"введите имя и этот номер — {c['phone']}. Приложение покажет правила, ТБ и первые шаги.", app=True)
    if sent and s == "trial" and c["trial_state"] == "ok":
        conn.execute("UPDATE candidates SET trial_sent_at=now() WHERE id=%s", (c["id"],))


def _money(x: float) -> str:
    return f"{x:,.0f}".replace(",", " ") + " ₸"


def conditions(conn, c: dict) -> str:
    return "\n".join(["Условия:"] + ["• " + x for x in condition_lines(conn, c)])


def condition_lines(conn, c: dict) -> list[str]:
    """Условия гостевой недели (HEAD 01.12 «пусть там так же будут условия: оплата и так далее») — ставки только из «Значений»."""
    from .finance import RATE, vals
    v = vals(conn)
    role = c.get("hired_role") or "support"
    keys = RATE.get(role) or (None, None)
    pay = []
    if keys[0] and v.get(keys[0]):
        pay.append(f"смена {v.get('shift.hours', 10):g} ч — {_money(v[keys[0]])}")
    if keys[1] and v.get(keys[1]):
        pay.append(f"если смена короче — {_money(v[keys[1]])} в час")
    if v.get("pay.night.pct"):
        pay.append(f"ночью 22–06 +{v['pay.night.pct']:g}%")
    lines = ["Оплата: " + ", ".join(pay) + "."] if pay else []
    return lines + ["Выплаты — по понедельникам, за отмеченные и проверенные смены.",
                    "Пробный день тоже оплачиваем — с ближайшей выплатой.",
                    "Неделя — 7 дней или 3 смены. Потом куратор даёт отзыв, и мы решаем: в команду, ещё неделя или расстаёмся.",
                    "В команде откроются герой, ранги, учёба и рост ставки."]


def guest_text(conn, c: dict) -> str:
    """Указания на гостевую неделю (HEAD 01.12 «непонятно, что ей делать»): когда, куда, к кому, что взять, как начать."""
    by = c["trial_by"] and conn.execute("SELECT full_name, phone FROM people WHERE id=%s", (c["trial_by"],)).fetchone()
    when = day_text(c["guest_first_on"]) if c.get("guest_first_on") else "куратор свяжется с вами и договорится о дне и месте"
    where = f", {c['guest_first_note']}" if c.get("guest_first_note") else ""
    who = f"\nКуратор — {by['full_name']}" + (f", тел. {by['phone']}" if by and by["phone"] else "") + "." if by else ""
    bring = c.get("trial_bring") or "удобная одежда, которую не жалко испачкать, и закрытая обувь"
    # HEAD 01.12 «добавь»: после «Отменить решение» (принят → гость) — честно сказать, что «вы в команде» ушло по ошибке
    oops = c.get("id") and conn.execute(
        """SELECT 1 FROM audit_log WHERE entity='candidates' AND entity_id=%s AND action='hr_undo' AND data->>'to'='guest'
           AND at > coalesce(%s, '-infinity'::timestamptz) LIMIT 1""", (str(c["id"]), c.get("guest_info_at"))).fetchone()
    lead = "Предыдущее сообщение отправлено по ошибке — вы на гостевой неделе.\n\n" if oops else ""
    return (lead + f"{first(c)}, приглашаем на гостевую неделю в ARTGAME!\n\n"
            f"Первый выход: {when}{where}.{who}\nС собой: {bring}.\n\n"
            "Как начать:\n"
            f"1. Нажмите «Открыть ARTGAME» ниже и введите имя и этот номер — {c['phone']}.\n"
            "2. Прочитайте правила и ТБ — без них смена не откроется.\n"
            "3. На объекте нажмите «Начать смену», в конце дня — «Закончить».\n\n"
            + conditions(conn, c))


def guest_start(conn, c: dict) -> bool:
    """Гость: указания человеку в бот, куратору — кто и когда к нему выходит. Без Telegram — HEAD отправит в WhatsApp из карточки."""
    sent = send(c, guest_text(conn, c), app=True)
    if sent:
        conn.execute("UPDATE candidates SET guest_info_at=now() WHERE id=%s", (c["id"],))
    ask_guest_day(conn, c)
    return sent


def ask_guest_day(conn, c: dict) -> None:
    """Куратору: кто выходит; дня нет — договорись сам и впиши (HEAD 01.12 «мне нужны итоговые решения, а не предварительные»)."""
    if c.get("guest_first_on"):
        to_staff(gip_tg(conn, c["trial_by"]), f"Гостевая неделя: {c['full_name']} (тел. {c['phone']}) выходит к тебе {day_text(c['guest_first_on'])}"
                 + (f", {c['guest_first_note']}" if c.get("guest_first_note") else "") + ". Неделя — 7 дней или 3 смены, потом твоя рекомендация HEAD.")
    else:
        to_staff(gip_tg(conn, c["trial_by"]), f"Гостевая неделя: {c['full_name']} (тел. {c['phone']}). Договорись с ним о первом выходе и впиши день и место "
                 "в приложении — карточка вверху. Бот сразу отправит ему указания, он попадёт в команду объекта.")
    conn.execute("UPDATE candidates SET guest_day_asked_at=now() WHERE id=%s", (c["id"],))


def gip_tg(conn, pid: int | None) -> int | None:
    g = pid and conn.execute("SELECT tg_id FROM people WHERE id=%s", (pid,)).fetchone()
    return g and g["tg_id"]


def ask_gip(conn, c: dict, was: date | None = None) -> None:
    """Кандидат (или HEAD) предложил день — куратору подтвердить. was — прежний подтверждённый день, он отменён."""
    moved = f"{day_text(was)} отменён, " if was and was != c["trial_on"] else ""
    to_staff(gip_tg(conn, c["trial_by"]), f"Пробный день кандидата {c['full_name']} (тел. {c['phone']}): {moved}предложен {day_text(c['trial_on'])}. "
                                          "Подтверди день, время и место или поставь другой день — карточка вверху приложения.")


def move(conn, old: dict, c: dict, who: str) -> None:
    """Пробный день перенесён (HEAD в карточке или кандидат кнопкой). old — до переноса, c — после.
    Прежнему куратору — «день отменён»; новому — «подтверди» (если день есть); кандидату — что дальше."""
    was = old["trial_on"] if old["trial_state"] in ("ok", "wait") else None
    if old["trial_by"] and (old["trial_by"] != c["trial_by"] or not c["trial_on"]) and was:
        to_staff(gip_tg(conn, old["trial_by"]), f"Пробный день {c['full_name']} {day_text(was)} отменён ({who}). "
                                                + ("Новый день подтвердит другой куратор." if c["trial_on"] else "Кандидат выберет новый день — пришлю на подтверждение."))
    if c["trial_on"]:
        ask_gip(conn, c, was if old["trial_by"] == c["trial_by"] else None)
    if c["trial_state"] == "pick":
        ask_day(c, f"{first(c)}, " + (f"пробный день {day_text(was)} переносится." if was else "переносим пробный день."))


def other_days(conn, c: dict, text: str) -> None:
    """Ни один день окна не подошёл — куратору и HEAD: что написал кандидат."""
    from .hrtrial import range_text
    msg = (f"Пробный день {c['full_name']}: дни {range_text(c) or 'на выбор'} не подходят. Кандидат пишет: «{text}». "
           "Поставь новое окно — «Перенести пробную» в карточке.")
    to_staff(gip_tg(conn, c["trial_by"]), msg)
    to_staff(settings.head_tg_id, msg)
    send(c, f"{first(c)}, спасибо, передали куратору. Он предложит новые дни — придут сюда.")


def on_button(chat_id: int, data: str) -> tuple[str, str | None] | None:
    """Кнопки под приглашением. Возвращает (всплывашка, сообщение в чат) или None — не наша кнопка."""
    m = __import__("re").fullmatch(r"tr_(ok|mv|d)_(\d+)(?:_(\d{8}))?", data or "")
    if not m:
        return None
    with db.pool.connection() as conn, conn.transaction():
        c = conn.execute("SELECT * FROM candidates WHERE id=%s FOR UPDATE", (int(m[2]),)).fetchone()
        if not c or c["tg_id"] != chat_id:
            return ("Кнопка не ваша", None)
        if m[1] == "d":
            from fastapi import HTTPException
            from .hrtrial import choose_day
            day = datetime.strptime(m[3], "%Y%m%d").date()
            if c["trial_state"] == "wait" and c["trial_on"] == day:
                return ("Этот день уже выбран — ждём куратора", None)
            try:
                c = choose_day(conn, c, day)
            except HTTPException as e:
                return (str(e.detail), None)
            send(c, f"{first(c)}, вы выбрали {day_text(day)}. Куратор подтвердит и пришлёт время и адрес — сюда же.")
            return (f"Выбрано: {day_text(day)}", None)
        if c["stage"] != "trial" or c["trial_reviewed_at"] or c["trial_state"] != "ok" or not c["trial_on"]:
            return ("Это приглашение уже неактуально", None)
        if m[1] == "ok":
            if not c["trial_coming_at"]:
                conn.execute("UPDATE candidates SET trial_coming_at=now() WHERE id=%s", (c["id"],))
                to_staff(gip_tg(conn, c["trial_by"]), f"{c['full_name']} подтвердил: придёт на пробный день {day_text(c['trial_on'])}"
                                                      + (f", в {c['trial_time']}" if c["trial_time"] else "") + ".")
                db.audit(conn, None, "hr_trial_coming", "candidates", c["id"], {})
            return ("Отлично, ждём!", None)
        conn.execute("""UPDATE candidates SET trial_on=NULL, trial_state='pick', trial_sent_at=NULL, trial_remind_at=NULL, trial_nag_at=NULL,
                        trial_coming_at=NULL, trial_moves=trial_moves+1, updated_at=now() WHERE id=%s""", (c["id"],))
        db.audit(conn, None, "hr_trial_move", "candidates", c["id"], {"was": str(c["trial_on"]), "by": "candidate"})
        new = conn.execute("SELECT * FROM candidates WHERE id=%s", (c["id"],)).fetchone()
        to_staff(gip_tg(conn, c["trial_by"]), f"{c['full_name']} не сможет на пробный день {day_text(c['trial_on'])} — день отменён. "
                                              "Кандидат выберет другой, пришлю на подтверждение.")
        to_staff(settings.head_tg_id, f"{c['full_name']} не сможет на пробный день {day_text(c['trial_on'])} — выберет другой день сам, "
                                      "куратор подтвердит. Ничего делать не нужно.")
    ask_day(new, f"{first(c)}, хорошо, переносим.")
    return ("Выберите новый день", None)


def confirmed(conn, c: dict) -> None:
    if send_invite(conn, c):
        conn.execute("UPDATE candidates SET trial_sent_at=now() WHERE id=%s", (c["id"],))


# ---------- привязка ----------

def link(chat_id: int, payload: str, first_name: str = "") -> str | None:
    """/start c_<токен> → кандидат привязан. Возвращает ответ бота или None (не наш payload)."""
    if not payload.startswith("c_"):
        return None
    token = payload[2:]
    with db.pool.connection() as conn, conn.transaction():
        c = conn.execute("SELECT * FROM candidates WHERE token=%s FOR UPDATE", (token,)).fetchone() if 16 <= len(token) <= 64 else None
        if not c:
            return "Ссылка не сработала. Откройте анкету ещё раз и нажмите «Получать ответы в Telegram»."
        conn.execute("UPDATE candidates SET tg_id=%s, updated_at=now() WHERE id=%s", (chat_id, c["id"]))
        db.audit(conn, None, "hr_tg_link", "candidates", c["id"], {})
        c = conn.execute("SELECT * FROM candidates WHERE id=%s", (c["id"],)).fetchone()
        if c["stage"] == "trial" and not c["trial_reviewed_at"]:   # уже на пробной — сразу то, что ему сейчас нужно (HEAD 28.11)
            if c["trial_state"] == "pick":
                ask_day(c, f"{first(c)}, приглашаем на пробный день в ARTGAME — день работы на объекте с куратором.")
            elif c["trial_state"] == "ok" and c["trial_on"]:
                send_invite(conn, c)
        if c["stage"] in ("hired", "guest") and not c["person_id"]:   # приглашён сразу / принят — кнопка входа в приложение
            on_step(conn, c, {**c, "stage": "talk"})
    return (f"{first(c) or first_name}, готово! Ответ по анкете ARTGAME придёт сюда: собеседование, пробный день, решение.\n"
            "Писать сюда ничего не нужно.")


# ---------- напоминания (таймер sync_objects, каждые 10 минут) ----------

def tick(conn, now: datetime | None = None) -> dict:
    now = now or datetime.now(ALMATY)
    today = now.date()
    n = {"remind": 0, "nag": 0}
    if now.hour >= 18:   # накануне вечером — кандидату и куратору
        for c in conn.execute("""SELECT c.*, pe.tg_id AS gip_tg FROM candidates c LEFT JOIN people pe ON pe.id=c.trial_by
                                 WHERE c.stage='trial' AND c.trial_state='ok' AND c.trial_on=%s AND c.trial_remind_at IS NULL""",
                              (today + timedelta(days=1),)).fetchall():
            send_invite(conn, c, "Напоминаем: завтра пробный день.\n")
            to_staff(c["gip_tg"], f"Завтра пробный день: {c['full_name']}, тел. {c['phone']}"
                                  + (f", в {c['trial_time']}" if c["trial_time"] else "") + ". После смены — оценка в приложении.")
            conn.execute("UPDATE candidates SET trial_remind_at=now() WHERE id=%s", (c["id"],))
            n["remind"] += 1
    if now.hour >= 10:   # день прошёл, оценки нет — куратору один раз
        for c in conn.execute("""SELECT c.*, pe.tg_id AS gip_tg FROM candidates c LEFT JOIN people pe ON pe.id=c.trial_by
                                 WHERE c.stage='trial' AND c.trial_on < %s AND c.trial_reviewed_at IS NULL AND c.trial_nag_at IS NULL""",
                              (today,)).fetchall():
            to_staff(c["gip_tg"], f"Оцени пробный день {c['full_name']}: звёзды, 7 пунктов и комментарий. Или отметь «Не пришёл». "
                                  "Карточка вверху приложения.")
            conn.execute("UPDATE candidates SET trial_nag_at=now() WHERE id=%s", (c["id"],))
            n["nag"] += 1
    # куратор не подтвердил день 12 ч — HEAD (HEAD 28.11): позвонить куратору или поставить другое окно
    for c in conn.execute("""SELECT c.*, pe.full_name AS gip_name, pe.phone AS gip_phone FROM candidates c LEFT JOIN people pe ON pe.id=c.trial_by
                             WHERE c.stage='trial' AND c.trial_state='wait' AND c.trial_late_sent_at IS NULL
                               AND c.trial_wait_at < %s""", (now - timedelta(hours=12),)).fetchall():
        to_staff(settings.head_tg_id, f"Пробный день {c['full_name']}: куратор {c['gip_name'] or '—'} 12 ч не подтверждает {day_text(c['trial_on'])}"
                                      + (f" (тел. {c['gip_phone']})" if c["gip_phone"] else "") + ". Позвони ему или перенеси пробную в карточке.")
        to_staff(gip_tg(conn, c["trial_by"]), f"Напоминаю: подтверди пробный день {c['full_name']} — {day_text(c['trial_on'])}. Карточка вверху приложения.")
        conn.execute("UPDATE candidates SET trial_late_sent_at=now() WHERE id=%s", (c["id"],))
        n["gip_late"] = n.get("gip_late", 0) + 1
    # кандидат сутки не нажал «Старт» — бот ему писать не может, HEAD отправит ссылку ещё раз (HEAD 28.11)
    for c in conn.execute("""SELECT * FROM candidates WHERE stage IN ('interview','trial') AND tg_id IS NULL AND nostart_sent_at IS NULL
                             AND stage_at < %s""", (now - timedelta(hours=24),)).fetchall():
        to_staff(settings.head_tg_id, f"{c['full_name']} сутки не нажимает «Старт» в боте — бот не может ему писать. "
                                      "Отправь ссылку ещё раз: карточка кандидата → «Отправить в Telegram».")
        conn.execute("UPDATE candidates SET nostart_sent_at=now() WHERE id=%s", (c["id"],))
        n["nostart"] = n.get("nostart", 0) + 1
    from . import hrpipe   # HEAD 03.12: собеседование без итога; принят/гость не вошёл в приложение
    n.update(hrpipe.tick(conn, now))
    from . import tabel   # воскресенье вечером: «отметь выходные на неделю» (HEAD 01.12)
    if tabel.tick(conn, now):
        n["dayoff"] = 1
    from . import shootroom   # съёмка на объекте: куратор ГИП молчит — напоминание, за день — HEAD (HEAD 24.12)
    if shootroom.tick(conn, now):
        n["shoot_nudge"] = 1
    from . import plan   # «План»: вечером «Завтра ты на…», в пятницу — пустая неделя (HEAD 22.12)
    if plan.tick(conn):
        n["plan"] = 1
    from . import staffing   # «Нужны люди»: за сутки не набрали — HEAD
    if staffing.tick(conn, now):
        n["staff_late"] = 1
    # гость в приложении, пробная не начислена (HEAD 01.12 «на гостевой — выплачиваем»; так и для отката 01.12)
    from .hr import pay_trial
    for c in conn.execute("""SELECT c.id FROM candidates c LEFT JOIN fin_accruals a ON a.id=c.trial_acc
                             WHERE c.stage IN ('guest','hired') AND c.person_id IS NOT NULL AND c.trial_on IS NOT NULL
                               AND (c.trial_acc IS NULL OR a.status='cancelled')""").fetchall():
        if pay_trial(conn, c["id"]):
            n["trial_paid"] = n.get("trial_paid", 0) + 1
    # гость без дня первого выхода (так было до 01.12) — куратору один раз: договорись и впиши
    for c in conn.execute("""SELECT * FROM candidates WHERE stage='guest' AND guest_first_on IS NULL AND guest_day_asked_at IS NULL
                             AND trial_by IS NOT NULL""").fetchall():
        ask_guest_day(conn, c)
        n["guest_day"] = n.get("guest_day", 0) + 1
    # гостевая неделя: 7 дней или 3 смены — куратору «рекомендация», HEAD «решение»; нет решения 2 дня — продление
    from .hrtrial import extend_guest, guest_shifts
    for c in conn.execute("""SELECT c.*, pe.guest_until, g.tg_id AS gip_tg FROM candidates c JOIN people pe ON pe.id=c.person_id
                             LEFT JOIN people g ON g.id=c.trial_by
                             WHERE c.stage='guest' AND c.guest_asked_at IS NULL AND pe.status='active'""").fetchall():
        k = guest_shifts(conn, c["person_id"], c["hired_at"])
        if (c["guest_until"] and c["guest_until"] <= today) or k >= 3:
            to_staff(c["gip_tg"], f"Гостевая неделя {c['full_name']}: {k} смен. Дай рекомендацию — звёзды и комментарий, "
                                  "брать ли. Карточка вверху приложения.")
            from .onboard import pending
            pe = conn.execute("SELECT * FROM people WHERE id=%s", (c["person_id"],)).fetchone()
            why = " Знакомство в приложении не пройдено — смены у него были закрыты." if pending(conn, pe) else ""   # HEAD 08.12
            to_staff(settings.head_tg_id, f"Гостевая неделя {c['full_name']}: {k} смен.{why} Решение — в Пульте: принять, продлить или отказ.")
            conn.execute("UPDATE candidates SET guest_asked_at=now() WHERE id=%s", (c["id"],))
            n["guest"] = n.get("guest", 0) + 1
    for c in conn.execute("""SELECT * FROM candidates WHERE stage='guest' AND guest_asked_at < %s""",
                          (now - timedelta(days=2),)).fetchall():
        extend_guest(conn, c)
        to_staff(settings.head_tg_id, f"Гостевая неделя {c['full_name']}: решения не было 2 дня — продлил ещё на неделю.")
        n["extended"] = n.get("extended", 0) + 1
    return n
