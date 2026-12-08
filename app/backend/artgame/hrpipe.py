"""HR «Воронка» (HEAD 03.12 «чтобы я всё видел, кто где и как из кандидатов… дыры и всё починить»).

Каждый живой кандидат одной строкой: что сейчас происходит, кто его ведёт (HEAD или куратор ГИП), сколько дней
на этапе и застрял ли. История карточки — из журнала (audit_log). Сигналы HEAD, которых не было:
собеседование прошло без итога; принят или гость сутки не входит в приложение. «Позвали — анкету не заполнили»:
бот продаж отправил ссылку-анкету соискателю (salesbot_dialogs.facts.job), а анкеты с этим лидом нет.
Битрикс здесь только читается — ссылкой на лид.
"""
from datetime import date, datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from . import db
from .config import settings
from .deps import require_head

router = APIRouter(prefix="/api/hr")

ALMATY = timezone(timedelta(hours=5))
WAIT_DAYS = 2          # «ответим за 2 дня» — как hr.WAIT_DAYS
NOAPP_HOURS = 24       # принят / гость не вошёл в приложение — сигнал HEAD
PICK_HOURS = 24        # кандидат не в боте и не выбирает день
CONFIRM_HOURS = 12     # куратор не подтверждает день (как hrbot.tick)
INVITED_DAYS = 30      # «позвали — не заполнили» показываем месяц
LIVE = ("new", "talk", "interview", "trial", "guest")

PIPE_SQL = """SELECT c.*, g.full_name AS by_name, pe.guest_until, pe.status AS person_status,
                     (SELECT count(*) FROM shifts s WHERE s.person_id=c.person_id AND s.started_at >= coalesce(c.hired_at, '-infinity')
                        AND s.status IN ('submitted','approved')) AS guest_shifts,
                     (SELECT count(*) FROM cand_agreements a WHERE a.cand_id=c.id AND a.done_at IS NULL AND a.due_on < current_date) AS agree_late
              FROM candidates c LEFT JOIN people g ON g.id=c.trial_by LEFT JOIN people pe ON pe.id=c.person_id"""


def _d(x) -> str:
    return x.strftime("%d.%m") if x else ""


def state(c: dict, now: datetime | None = None) -> dict:
    """Строка воронки: {now: что происходит, who: кто ведёт (HEAD или куратор ГИП), wait: чей ход (head|curator|cand|""),
    hot: застрял, days: дней на этапе}."""
    s = _state(c, now)
    w = s.pop("who")
    st = c["stage"]
    if st in ("trial", "guest"):
        owner = c.get("by_name") or "куратор не назначен"
    else:
        owner = "HEAD" if st in ("new", "talk", "interview") or (st == "hired" and not c["person_id"]) else ""
    wait = "head" if w == "HEAD" or w == "куратор не назначен" else "cand" if w == "кандидат" else "curator" if w else ""
    return {**s, "who": owner, "wait": wait}


def _state(c: dict, now: datetime | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    today = now.astimezone(ALMATY).date()
    since = now - c["stage_at"]
    days = since.days
    cur = c.get("by_name")
    head = "HEAD"
    st = c["stage"]
    if st == "new":
        if not c["submitted_at"]:
            return {"now": "Заполняет анкету — ещё не нажал «Готово»", "who": "кандидат", "hot": False, "days": days}
        return {"now": "Новая анкета — свяжись", "who": head, "hot": days >= WAIT_DAYS, "days": days}
    if st == "talk":
        return {"now": "Связались — назначь собеседование или пробную", "who": head, "hot": days >= WAIT_DAYS, "days": days}
    if st == "interview":
        m = c["meet_on"]
        if not m:
            return {"now": "Собеседование без даты — поставь день", "who": head, "hot": days >= WAIT_DAYS, "days": days}
        if m < today:
            return {"now": f"Собеседование было {_d(m)} — итог?", "who": head, "hot": True, "days": days}
        return {"now": f"Собеседование {'сегодня' if m == today else _d(m)}", "who": head, "hot": False, "days": days}
    if st == "trial":
        who = cur or "куратор не назначен"
        rv = c.get("trial_review") or {}
        if c["trial_reviewed_at"]:
            if rv.get("noshow"):
                return {"now": "Не пришёл на пробную — отказ или перенос", "who": head, "hot": True, "days": days}
            verdict = {"take": "брать", "maybe": "под вопросом", "no": "не брать"}.get(c["trial_verdict"], "")
            return {"now": f"Пробная оценена: {verdict} — реши", "who": head, "hot": True, "days": days}
        if c["trial_on"] and c["trial_on"] < today:
            return {"now": f"Пробная {_d(c['trial_on'])} прошла — ждём оценку", "who": who, "hot": True, "days": days}
        if not c["trial_by"]:
            return {"now": "Пробная без куратора — выбери, кто оценит", "who": who, "hot": True, "days": days}
        if c.get("trial_other"):
            return {"now": "Ни один день не подошёл — поставь новое окно", "who": head, "hot": True, "days": days}
        ts = c.get("trial_state")
        if ts == "wait":
            late = c.get("trial_wait_at") and now - c["trial_wait_at"] > timedelta(hours=CONFIRM_HOURS)
            return {"now": f"Выбрал {_d(c['trial_on'])} — куратор подтверждает", "who": who, "hot": bool(late), "days": days}
        if ts == "ok" and c["trial_on"]:
            t = f" в {c['trial_time']}" if c["trial_time"] else ""
            return {"now": f"Пробная {'сегодня' if c['trial_on'] == today else _d(c['trial_on'])}{t}"
                           + (" · ответил «Приду»" if c.get("trial_coming_at") else ""), "who": who, "hot": False, "days": days}
        if not c["tg_id"]:
            return {"now": "Не в боте — отправь ссылку, там он выберет день", "who": head,
                    "hot": since > timedelta(hours=PICK_HOURS), "days": days}
        return {"now": "Выбирает день пробной в боте", "who": "кандидат", "hot": days >= WAIT_DAYS, "days": days}
    if st == "guest":
        who = cur or "куратор не назначен"
        if not c["person_id"]:
            return {"now": "Гость ещё не вошёл в приложение", "who": head,
                    "hot": bool(c["hired_at"] and now - c["hired_at"] > timedelta(hours=NOAPP_HOURS)), "days": days}
        # HEAD 08.12 (Гюзаль: «всю неделю работала, а смен 0»): пока знакомство не пройдено, смену открыть нельзя — видно сразу
        ob = " — знакомство не пройдено, смены были закрыты" if c.get("ob_left") and not c.get("guest_shifts") else ""
        if c.get("guest_asked_at"):
            return {"now": f"Гостевая неделя закончилась ({c.get('guest_shifts') or 0} смен){ob} — реши", "who": head, "hot": True, "days": days}
        if ob:
            return {"now": "Не прошёл знакомство (правила, ТБ, соглашение) — смены закрыты", "who": head, "hot": True, "days": days}
        if not c["trial_by"]:
            return {"now": "У гостя нет куратора — выбери", "who": who, "hot": True, "days": days}
        if not c.get("guest_first_on"):
            return {"now": "Куратор договаривается о первом выходе", "who": who, "hot": days >= WAIT_DAYS, "days": days}
        return {"now": f"Гостевая до {_d(c.get('guest_until'))} · смен {c.get('guest_shifts') or 0}", "who": who, "hot": False, "days": days}
    if st == "hired":
        if not c["person_id"]:
            return {"now": "Принят — ещё не вошёл в приложение", "who": head,
                    "hot": bool(c["hired_at"] and now - c["hired_at"] > timedelta(hours=NOAPP_HOURS)), "days": days}
        return {"now": "В команде", "who": "", "hot": False, "days": days}
    why = f": {c['reason']}" if c.get("reason") else ""
    return {"now": ("В резерве" if st == "reserve" else "Отказ") + why, "who": "", "hot": False, "days": days}


def rows(conn) -> list[dict]:
    return with_onboard(conn, conn.execute(PIPE_SQL + " ORDER BY c.stage_at DESC LIMIT 500").fetchall())


def with_onboard(conn, rs: list[dict]) -> list[dict]:
    """Гостю, который вошёл в приложение, — сколько шагов знакомства не пройдено (ob_left). Без них смены закрыты (work.check_zone)."""
    from .onboard import pending
    for r in rs:
        r["ob_left"] = 0
        if r["stage"] == "guest" and r["person_id"]:
            pe = conn.execute("SELECT * FROM people WHERE id=%s", (r["person_id"],)).fetchone()
            r["ob_left"] = len(pending(conn, pe)) if pe else 0
    return rs


def invited(conn) -> list[dict]:
    """Бот продаж отправил анкету соискателю, анкеты с этим лидом нет (HEAD 03.12: дыра — такие нигде не видны в HR)."""
    from .bxw import portal
    base = portal()
    out = []
    for r in conn.execute("""SELECT d.entity, d.entity_id, d.channel, d.facts, d.summary, d.updated_at FROM salesbot_dialogs d
                             WHERE d.facts ? 'job' AND d.updated_at > now() - make_interval(days => %s)
                               AND NOT EXISTS (SELECT 1 FROM candidates c WHERE d.entity='lead' AND c.lead_id=d.entity_id)
                             ORDER BY d.updated_at DESC LIMIT 50""", (INVITED_DAYS,)).fetchall():
        f = r["facts"] or {}
        at = f.get("job_at") or r["updated_at"].isoformat()
        out.append({"lead": r["entity_id"] if r["entity"] == "lead" else None, "entity": r["entity"], "id": r["entity_id"],
                    "name": f.get("job_name") or f.get("name") or "Без имени", "city": f.get("city") or "", "channel": r["channel"],
                    "dir": f.get("job"), "at": at,
                    "url": (base + f"/crm/{r['entity']}/details/{r['entity_id']}/") if base else ""})
    return out


# ---------- история карточки ----------

STEP = {"new": "Новый", "talk": "Связались", "interview": "Собеседование", "trial": "Пробная", "guest": "Гостевая неделя",
        "hired": "Принят", "reserve": "Резерв", "rejected": "Отказ"}
VERDICT = {"take": "брать", "maybe": "под вопросом", "no": "не брать"}


def _line(a: str, d: dict) -> str | None:
    d = d or {}
    if a == "hr_apply":
        return "Заполнил анкету" + (f" (ссылка: {d['src']})" if d.get("src") else "")
    if a == "hr_apply_again":
        return "Заполнил анкету ещё раз"
    if a == "hr_invite":
        return "Приглашён сразу, без анкеты" + (" — гостевая неделя" if d.get("guest") in (True, "True") else "")
    if a == "hr_tg_link":
        return "Подключил Telegram-бота"
    if a == "hr_step":
        bits = []
        if d.get("stage"):
            bits.append(f"Этап: {STEP.get(d['stage'], d['stage'])}")
        if d.get("meet_on") and d["meet_on"] != "None":
            bits.append(f"собеседование {d['meet_on'][8:10]}.{d['meet_on'][5:7]}")
        if d.get("trial_from") and d["trial_from"] != "None":
            bits.append(f"окно пробной {d['trial_from'][8:10]}.{d['trial_from'][5:7]}–{d.get('trial_to', '')[8:10]}.{d.get('trial_to', '')[5:7]}")
        if d.get("trial_on") and d["trial_on"] != "None":
            bits.append(f"пробная {d['trial_on'][8:10]}.{d['trial_on'][5:7]}")
        if d.get("trial_by"):
            bits.append("сменили куратора")
        if d.get("trial_object"):
            bits.append("выбран проект")
        if d.get("stars"):
            bits.append(f"звёзды {d['stars']}" if d["stars"] != "None" else "звёзды сняты")
        if d.get("reason") and d["reason"] != "None":
            bits.append(f"почему: {d['reason']}")
        return ", ".join(bits) or None
    if a == "hr_trial_pick":
        return f"Выбрал день пробной {d.get('day', '')[8:10]}.{d.get('day', '')[5:7]}"
    if a == "hr_trial_other":
        return f"Ни один день не подошёл: «{d.get('text', '')}»"
    if a == "hr_trial_confirm":
        return f"Куратор подтвердил пробную {d.get('day', '')[8:10]}.{d.get('day', '')[5:7]}" + (" (перенёс день)" if d.get("moved") else "")
    if a == "hr_trial_invite":
        return "Приглашение на пробную отправлено в WhatsApp"
    if a == "hr_trial_coming":
        return "Ответил «Приду»"
    if a == "hr_trial_move":
        return "Пробную перенесли" + (" — сам кандидат" if d.get("by") == "candidate" else "")
    if a == "hr_trial_noshow":
        return "Не пришёл на пробную"
    if a == "hr_trial_review":
        return f"Оценка пробной: {'★' * int(d.get('stars') or 0)} {VERDICT.get(d.get('verdict'), '')}".strip()
    if a == "hr_guest_day":
        return f"Куратор назначил первый выход {d.get('day', '')[8:10]}.{d.get('day', '')[5:7]}"
    if a == "hr_guest_review":
        return f"Рекомендация после гостевой: {'★' * int(d.get('stars') or 0)} {VERDICT.get(d.get('verdict'), '')}".strip()
    if a == "hr_guest_extend":
        return "Гостевую неделю продлили"
    if a == "hr_undo":
        return f"Решение отменено: снова {STEP.get(d.get('to'), d.get('to', ''))}"
    if a == "hr_hired_login":
        return "Вошёл в приложение"
    if a == "hr_trial_paid":
        return "Пробная начислена в ФОТ"
    if a == "hr_agree":
        return f"Договорились: {d.get('text', '')}" + (f" — до {d['due_on'][8:10]}.{d['due_on'][5:7]}" if d.get("due_on") else "")
    if a == "hr_agree_done":
        return f"Выполнено: {d.get('text', '')}"
    if a == "hr_wheel":
        return f"Оценка после {'собеседования' if d.get('source') == 'interview' else 'разговора'}: среднее {d.get('avg', '')}"
    return None


def history(conn, cid: int) -> list[dict]:
    rs = conn.execute("""SELECT a.at, a.action, a.data, pe.full_name FROM audit_log a LEFT JOIN people pe ON pe.id=a.person_id
                         WHERE (a.entity='candidates' AND a.entity_id=%s)
                            OR (a.action IN ('hr_hired_login', 'hr_trial_paid') AND a.data->>'candidate'=%s)
                         ORDER BY a.at, a.id""", (str(cid), str(cid))).fetchall()
    out = []
    for r in rs:
        t = _line(r["action"], r["data"])
        if t:
            auto = r["action"] in ("hr_apply", "hr_apply_again", "hr_tg_link", "hr_trial_coming", "hr_hired_login", "hr_trial_paid") \
                or (r["action"] in ("hr_trial_pick", "hr_trial_move", "hr_trial_other") and not r["full_name"])
            out.append({"at": r["at"].isoformat(), "text": t, "who": None if auto else (r["full_name"] or "система")})
    return out


@router.get("/candidates/{cid}/history")
def card_history(cid: int, p: dict = Depends(require_head)):
    with db.pool.connection() as conn:
        if not conn.execute("SELECT 1 FROM candidates WHERE id=%s", (cid,)).fetchone():
            raise HTTPException(404, "Нет такого кандидата")
        return {"items": history(conn, cid)}


# ---------- Пульт и сигналы ----------

def pulse(conn) -> dict:
    """Счётчики для Пульта: собеседование прошло без итога; принят/гость не вошёл в приложение больше суток."""
    today = datetime.now(ALMATY).date()
    r = conn.execute("""SELECT count(*) FILTER (WHERE stage='interview' AND meet_on < %s) AS interview_late,
                               count(*) FILTER (WHERE stage IN ('hired','guest') AND person_id IS NULL
                                                AND hired_at < now() - make_interval(hours => %s)) AS noapp
                        FROM candidates""", (today, NOAPP_HOURS)).fetchone()
    late = conn.execute("""SELECT count(*) AS n FROM cand_agreements a JOIN candidates c ON c.id=a.cand_id
                           WHERE a.done_at IS NULL AND a.due_on < %s AND c.stage = ANY(%s)""", (today, list(LIVE) + ["hired"])).fetchone()["n"]
    return {"interview_late": r["interview_late"], "noapp": r["noapp"], "agree_late": late}


def tick(conn, now: datetime | None = None) -> dict:
    """Из hrbot.tick: HEAD в Telegram один раз на случай."""
    from .hrbot import to_staff
    now = now or datetime.now(ALMATY)
    today = now.date()
    n = {}
    if now.hour >= 10:
        for c in conn.execute("""SELECT * FROM candidates WHERE stage='interview' AND meet_on < %s AND meet_nag_at IS NULL""",
                              (today,)).fetchall():
            to_staff(settings.head_tg_id, f"Собеседование с {c['full_name']} было {_d(c['meet_on'])} — итог? "
                                          "Команда → Кандидаты: пробная, резерв или отказ.")
            conn.execute("UPDATE candidates SET meet_nag_at=now() WHERE id=%s", (c["id"],))
            n["interview_late"] = n.get("interview_late", 0) + 1
    for c in conn.execute("""SELECT * FROM candidates WHERE stage IN ('hired','guest') AND person_id IS NULL AND noapp_sent_at IS NULL
                             AND hired_at < %s""", (now - timedelta(hours=NOAPP_HOURS),)).fetchall():
        to_staff(settings.head_tg_id, f"{c['full_name']} ({'гость' if c['stage'] == 'guest' else 'принят'}) сутки не входит в приложение, "
                                      f"тел. {c['phone']}. Отправь вход ещё раз: карточка кандидата → Telegram или WhatsApp.")
        conn.execute("UPDATE candidates SET noapp_sent_at=now() WHERE id=%s", (c["id"],))
        n["noapp"] = n.get("noapp", 0) + 1
    # HEAD 08.12: гость вошёл, а знакомство не прошёл сутки — смены закрыты. Один раз: человеку в бот, HEAD и куратору — кто и почему
    from .onboard import pending
    for c in conn.execute("""SELECT c.id, c.full_name, c.person_id, g.tg_id AS gip_tg FROM candidates c
                             JOIN people pe ON pe.id=c.person_id LEFT JOIN people g ON g.id=c.trial_by
                             WHERE c.stage='guest' AND pe.status='active' AND pe.onboard_from < %s
                               AND NOT EXISTS (SELECT 1 FROM audit_log a WHERE a.action='hr_ob_nag' AND a.entity='candidates'
                                               AND a.entity_id=c.id::text)""", (now - timedelta(hours=NOAPP_HOURS),)).fetchall():
        pe = conn.execute("SELECT * FROM people WHERE id=%s", (c["person_id"],)).fetchone()
        if not pending(conn, pe):
            continue
        to_staff(pe["tg_id"], "📜 Чтобы отмечать смены в ARTGAME, пройди знакомство: правила роли, ТБ и соглашение. "
                              "Открой приложение — это пара минут. Без этого смены не записываются и не оплачиваются.")
        msg = (f"Гость {c['full_name']} сутки не проходит знакомство в приложении — смены у него закрыты и не записываются. "
               "Бот ему напомнил. Проследи, чтобы прошёл до следующего выхода.")
        to_staff(settings.head_tg_id, msg)
        if c["gip_tg"]:
            to_staff(c["gip_tg"], msg)
        db.audit(conn, None, "hr_ob_nag", "candidates", c["id"], {"left": pending(conn, pe)})
        n["ob_nag"] = n.get("ob_nag", 0) + 1
    # «Договорились» (HEAD 08.12): срок прошёл, не отмечено — HEAD один раз в Telegram
    if now.hour >= 10:
        for a in conn.execute("""SELECT a.id, a.text, a.due_on, a.who, c.full_name FROM cand_agreements a JOIN candidates c ON c.id=a.cand_id
                                 WHERE a.done_at IS NULL AND a.due_on < %s AND c.stage = ANY(%s)
                                   AND NOT EXISTS (SELECT 1 FROM audit_log l WHERE l.action='hr_agree_nag' AND l.entity='cand_agreements'
                                                   AND l.entity_id=a.id::text)""", (today, list(LIVE) + ["hired"])).fetchall():
            to_staff(settings.head_tg_id, f"Договорённость с {a['full_name']} просрочена ({_d(a['due_on'])}): «{a['text']}». "
                                          f"Делает: {WHO.get(a['who'], a['who'])}. Команда → Кандидаты → карточка → «Договорились».")
            db.audit(conn, None, "hr_agree_nag", "cand_agreements", a["id"], {})
            n["agree_late"] = n.get("agree_late", 0) + 1
    return n


# ---------- «Договорились» и оценка после собеседования (HEAD 08.12) ----------
WHO = {"we": "мы (HEAD)", "cand": "кандидат", "curator": "куратор"}


class AgreeIn(BaseModel):
    text: str = Field(min_length=3, max_length=300)
    due_on: date | None = None
    who: str = Field(default="we", pattern="^(we|cand|curator)$")


def agreements(conn, cid: int) -> list[dict]:
    rs = conn.execute("""SELECT a.*, b.full_name AS by_name, d.full_name AS done_name FROM cand_agreements a
                         LEFT JOIN people b ON b.id=a.by_id LEFT JOIN people d ON d.id=a.done_by
                         WHERE a.cand_id=%s ORDER BY a.done_at IS NOT NULL, a.due_on NULLS LAST, a.id""", (cid,)).fetchall()
    today = datetime.now(ALMATY).date()
    return [{"id": r["id"], "text": r["text"], "due_on": r["due_on"] and r["due_on"].isoformat(), "who": r["who"], "who_t": WHO[r["who"]],
             "by": r["by_name"], "at": r["at"].isoformat(), "done_at": r["done_at"] and r["done_at"].isoformat(), "done_by": r["done_name"],
             "late": bool(not r["done_at"] and r["due_on"] and r["due_on"] < today)} for r in rs]


@router.get("/candidates/{cid}/agree")
def agree_list(cid: int, p: dict = Depends(require_head)):
    with db.pool.connection() as conn:
        return {"items": agreements(conn, cid)}


@router.post("/candidates/{cid}/agree")
def agree_add(cid: int, b: AgreeIn, p: dict = Depends(require_head)):
    with db.pool.connection() as conn, conn.transaction():
        if not conn.execute("SELECT 1 FROM candidates WHERE id=%s", (cid,)).fetchone():
            raise HTTPException(404, "Нет такого кандидата")
        text = " ".join(b.text.split())
        conn.execute("INSERT INTO cand_agreements (cand_id, text, due_on, who, by_id) VALUES (%s,%s,%s,%s,%s)", (cid, text, b.due_on, b.who, p["id"]))
        db.audit(conn, p["id"], "hr_agree", "candidates", cid, {"text": text, "due_on": b.due_on and b.due_on.isoformat(), "who": b.who})
        return {"items": agreements(conn, cid)}


@router.post("/agree/{aid}/done")
def agree_done(aid: int, undo: bool = False, p: dict = Depends(require_head)):
    with db.pool.connection() as conn, conn.transaction():
        r = conn.execute("UPDATE cand_agreements SET done_at=CASE WHEN %s THEN NULL ELSE now() END, done_by=CASE WHEN %s THEN NULL ELSE %s END "
                         "WHERE id=%s RETURNING cand_id, text", (undo, undo, p["id"], aid)).fetchone()
        if not r:
            raise HTTPException(404, "Нет такой договорённости")
        if not undo:
            db.audit(conn, p["id"], "hr_agree_done", "candidates", r["cand_id"], {"text": r["text"]})
        return {"items": agreements(conn, r["cand_id"])}


class CandWheelIn(BaseModel):
    marks: dict[str, int]
    note: str = Field(default="", max_length=2000)


@router.post("/candidates/{cid}/wheel")
def cand_wheel(cid: int, b: CandWheelIn, p: dict = Depends(require_head)):
    """Оценка после собеседования: те же 12 пунктов колеса ползунками 1–10 и подробный отзыв (раньше — только после пробной)."""
    from psycopg.types.json import Jsonb
    from .hrtrial import WHEEL, WHEEL_KEYS, WHEEL_MAX
    from .team import layers
    miss = [t for k, t, _ in WHEEL if b.marks.get(k) not in range(1, WHEEL_MAX + 1)]
    if miss:
        raise HTTPException(400, "Оцени все пункты: " + ", ".join(miss))
    note = " ".join(b.note.split())
    if len(note) < 30:
        raise HTTPException(400, "Отзыв хотя бы в пару предложений: что понравилось, что смущает")
    with db.pool.connection() as conn, conn.transaction():
        c = conn.execute("SELECT id, person_id FROM candidates WHERE id=%s", (cid,)).fetchone()
        if not c:
            raise HTTPException(404, "Нет такого кандидата")
        marks = {k: b.marks[k] for k in WHEEL_KEYS}
        conn.execute("INSERT INTO wheel_marks (source, cand_id, person_id, by_id, marks, note) VALUES ('interview',%s,%s,%s,%s,%s)",
                     (cid, c["person_id"], p["id"], Jsonb(marks), note))
        db.audit(conn, p["id"], "hr_wheel", "candidates", cid, {"source": "interview", "avg": round(sum(marks.values()) / len(marks), 1)})
        return {"ok": True, "wheel": layers(conn, [c["person_id"]] if c["person_id"] else [], [cid])}


@router.get("/candidates/{cid}/wheel")
def cand_wheel_get(cid: int, p: dict = Depends(require_head)):
    from .hrtrial import WHEEL, WHEEL_MAX
    from .team import layers
    with db.pool.connection() as conn:
        c = conn.execute("SELECT person_id FROM candidates WHERE id=%s", (cid,)).fetchone()
        if not c:
            raise HTTPException(404, "Нет такого кандидата")
        notes = conn.execute("""SELECT w.source, w.note, w.at, b.full_name AS by, w.marks FROM wheel_marks w LEFT JOIN people b ON b.id=w.by_id
                                WHERE w.cand_id=%s ORDER BY w.at DESC""", (cid,)).fetchall()
        return {"wheel": layers(conn, [c["person_id"]] if c["person_id"] else [], [cid]), "items": [[k, t, h] for k, t, h in WHEEL], "max": WHEEL_MAX,
                "notes": [{"source": r["source"], "note": r["note"] or (r["marks"] or {}).get("comment"), "at": r["at"].isoformat(), "by": r["by"]} for r in notes]}


def lead_param(v) -> int | None:
    try:
        x = int(v)
    except (TypeError, ValueError):
        return None
    return x if 0 < x < 10**12 else None

