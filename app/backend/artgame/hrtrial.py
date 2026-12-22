"""Пробный день кандидата (HEAD 28.11): «на тестовом дне он попадает под руководство Куратора ГИП — чтобы у него это
появилось и он заполнил подробный комментарий с обязательными пунктами, подходит человек или нет, с оценкой звёздами».

HEAD в карточке кандидата ставит «Пробная смена» (дата + сделка) → оценщик — куратор ГИП сделки (objects.gip_person_id),
HEAD может выбрать другого. Оценщику — сообщение в бот и карточка «Пробный день» в приложении (над всеми разделами).
Оценка: 1–5 звёзд, 7 пунктов (да / частично / нет), итог, комментарий от COMMENT_MIN знаков — без них не отправить.
HEAD видит оценку в карточке кандидата; не оценили к вечеру следующего дня — строка в Пульте.
"""
import html
from datetime import date, timedelta

from fastapi import APIRouter, Depends, HTTPException
from psycopg.types.json import Jsonb
from pydantic import BaseModel, Field

from . import db, hr_forms
from .config import settings
from .work import active

router = APIRouter(prefix="/api/hr/trials")

ITEMS = [
    ("time", "Пришёл вовремя, предупреждал о задержке"),
    ("neat", "Аккуратность: чистая работа, порядок на объекте"),
    ("speed", "Скорость: успевает норму смены"),
    ("task", "Понимает задачу и слушает указания"),
    ("safety", "Соблюдает ТБ"),
    ("team", "Отношение и работа в команде"),
    ("skill", "Навыки по направлению: рисунок, покраска, печать"),
]
MARKS = {"yes": "Да", "part": "Частично", "no": "Нет"}   # старые оценки (до 01.12) — да / частично / нет по ITEMS
# Колесо баланса (HEAD 01.12): 12 пунктов по 1–10 («по 10-балльной шкале») — из них рисуется карта человека в Досье
WHEEL_MAX = 10
WHEEL = [
    ("time", "Пунктуальность", "пришёл вовремя, предупреждал о задержке"),
    ("neat", "Чистоплотность", "порядок на объекте, убирает за собой"),
    ("care", "Аккуратность", "чистые края, без подтёков и брака"),
    ("quality", "Качество", "результат как на эскизе"),
    ("speed", "Скорость", "успевает норму смены"),
    ("task", "Понимание", "понимает задачу, слушает указания"),
    ("safety", "ТБ", "техника безопасности: бережёт себя и других"),
    ("team", "Командность", "помогает, не конфликтует"),
    ("init", "Инициатива", "сам видит, что сделать"),
    ("resp", "Ответственность", "инструмент, материалы, обещания"),
    ("comm", "Общение", "вежлив с командой и клиентом"),
    ("skill", "Навыки", "рисунок, покраска, печать — по направлению"),
]
WHEEL_KEYS = [k for k, _, _ in WHEEL]
WHEEL_TITLE = {k: t for k, t, _ in WHEEL}
VERDICT = {"take": "Брать", "maybe": "Под вопросом", "no": "Не брать"}
COMMENT_MIN = 150   # «полноценный подробный комментарий» — 3–4 предложения
EVALUATORS = ("lead_artist", "artist_pro", "print_master", "lead_designer", "head")   # кого HEAD может поставить вместо ГИП


def evaluator_for(conn, object_id: int | None) -> int | None:
    o = object_id and conn.execute("SELECT gip_person_id FROM objects WHERE id=%s", (object_id,)).fetchone()
    return o["gip_person_id"] if o else None


def notify(conn, cid: int) -> None:
    """Оценщику — в бот: кто, когда, где. Сбой Telegram — не мешает назначению."""
    c = conn.execute("""SELECT c.*, o.title AS obj, pe.tg_id FROM candidates c LEFT JOIN objects o ON o.id=c.trial_object
                        LEFT JOIN people pe ON pe.id=c.trial_by WHERE c.id=%s""", (cid,)).fetchone()
    if not (c and c["tg_id"] and settings.bot_token):
        return
    f = hr_forms.FORMS.get(c["dir"]) or {}
    day = c["trial_on"].strftime("%d.%m") if c["trial_on"] else "дата уточняется"
    text = (f"Пробный день кандидата: {c['full_name']} ({(f.get('title') or ['', ''])[0]}, тел. {c['phone']}), {day}"
            + (f" в {c['trial_time']}" if c["trial_time"] else "") + (f", объект «{c['obj']}»" if c["obj"] else "")
            + (f", место: {c['trial_place']}" if c["trial_place"] else "") + ". Ты руководишь им в этот день. После смены оцени в приложении: "
            "звёзды, 7 пунктов и подробный комментарий — подходит или нет. Карточка — вверху приложения.")
    try:
        from . import notify as nt
        nt.SEND(c["tg_id"], text)
    except Exception as e:  # noqa: BLE001
        print("trial notify:", e)


def _brief(c: dict) -> list[list[str]]:
    """Коротко из анкеты для оценщика: без дохода и ожиданий — только то, что нужно на объекте (телефон — отдельно, для встречи)."""
    a = c["answers"] or {}
    keep = [("city", "Город"), ("years", "Опыт"), ("style", "Стиль"), ("paints", "Краски"), ("tools", "Инструменты"),
            ("height", "Высота"), ("m2", "Объём за смену"), ("big", "Крупный объект")]
    out = []
    for k, t in keep:
        v = c.get(k) if k == "city" else a.get(k)
        if isinstance(v, list):
            v = ", ".join(v)
        if v:
            out.append([t, str(v)])
    return out


def _out(conn, c: dict, full: bool = False) -> dict:
    from .hr import _thumb_url
    f = hr_forms.FORMS.get(c["dir"]) or {}
    o = c["trial_object"] and conn.execute("SELECT title FROM objects WHERE id=%s", (c["trial_object"],)).fetchone()
    r = {"id": c["id"], "full_name": c["full_name"], "dir_title": (f.get("title") or ["", ""])[0], "trial_on": c["trial_on"] and c["trial_on"].isoformat(),
         "object": o["title"] if o else None, "object_id": c["trial_object"], "done": bool(c["trial_reviewed_at"]),
         "time": c["trial_time"], "place": c["trial_place"], "bring": c["trial_bring"],
         "state": c["trial_state"] or "ok",
         "phone": c["phone"]}   # HEAD 28.11 «дыры»: куратору нужно созвониться с кандидатом, чтобы встретить на объекте
    if full:
        ph = conn.execute("SELECT id FROM candidate_files WHERE cand_id=%s AND kind='photo' AND drive_id<>'' ORDER BY id LIMIT 6", (c["id"],)).fetchall()
        r |= {"brief": _brief(c), "photos": [_thumb_url(x["id"]) for x in ph], "items": ITEMS, "marks": MARKS, "wheel": WHEEL, "verdicts": VERDICT,
              "comment_min": COMMENT_MIN}
    return r


@router.get("")
def mine(p: dict = Depends(active)):
    """Мои пробные дни без оценки — карточка «Пробный день» вверху приложения. День уже наступил или завтра."""
    with db.pool.connection() as conn:
        rows = conn.execute("""SELECT * FROM candidates WHERE trial_by=%s AND stage='trial' AND trial_reviewed_at IS NULL
                               AND (trial_state='wait' OR (coalesce(trial_state, 'ok')='ok' AND trial_on <= %s))
                               ORDER BY trial_state='wait' DESC, trial_on""",
                            (p["id"], date.today() + timedelta(days=1))).fetchall()
        gst = conn.execute("""SELECT * FROM candidates WHERE trial_by=%s AND stage='guest' AND guest_asked_at IS NOT NULL
                              AND guest_reviewed_at IS NULL ORDER BY guest_asked_at""", (p["id"],)).fetchall()
        # гость без дня первого выхода — куратор договаривается и вписывает сам (HEAD 01.12)
        gday = conn.execute("""SELECT * FROM candidates WHERE trial_by=%s AND stage='guest' AND guest_first_on IS NULL AND guest_asked_at IS NULL
                               ORDER BY stage_at""", (p["id"],)).fetchall()
        return {"items": [{**_out(conn, c), "state": "guestday", "first_note": c["guest_first_note"]} for c in gday]
                + [_out(conn, c) for c in rows] + [{**_out(conn, c), "state": "guest",
                "shifts": guest_shifts(conn, c["person_id"], c["hired_at"]) if c["person_id"] else 0} for c in gst]}


def _mine(conn, cid: int, p: dict) -> dict:
    c = conn.execute("SELECT * FROM candidates WHERE id=%s", (cid,)).fetchone()
    if not c or (c["trial_by"] != p["id"] and p["role_code"] != "head"):
        raise HTTPException(404, "Нет такого пробного дня")
    return c


STAGE_T = {"talk": "Разговор", "interview": "Собеседование", "trial": "Пробный день", "guest": "Гостевая неделя"}


@router.get("/all")
def all_mine(p: dict = Depends(active)):
    """«Мои кандидаты» (HEAD 09.12): все, кого ведёт этот куратор, — с этапом; анкета — по кнопке."""
    with db.pool.connection() as conn:
        rows = conn.execute("""SELECT c.*, o.title AS object FROM candidates c LEFT JOIN objects o ON o.id=c.trial_object
                               WHERE c.trial_by=%s AND c.stage = ANY(%s) ORDER BY coalesce(c.trial_on, c.guest_first_on, c.stage_at::date)""",
                            (p["id"], list(STAGE_T))).fetchall()
    return {"items": [{"id": c["id"], "full_name": c["full_name"], "dir_title": ((hr_forms.FORMS.get(c["dir"]) or {}).get("title") or ["", ""])[0],
                       "stage": STAGE_T[c["stage"]], "trial_on": c["trial_on"] and c["trial_on"].isoformat(),
                       "guest_first_on": c["guest_first_on"] and c["guest_first_on"].isoformat(), "object": c["object"], "phone": c["phone"],
                       "done": bool(c["trial_reviewed_at"])} for c in rows]}


@router.get("/{cid}")
def card(cid: int, p: dict = Depends(active)):
    with db.pool.connection() as conn:
        return _out(conn, _mine(conn, cid, p), full=True)


# HEAD 09.12 (Анна: «мне не видно её портфолио»): кто отвечает за пробную/гостевую — куратор, ГИП проекта пробной, HEAD —
# видит анкету целиком: все фото работ, портфолио, резюме, ответы. Желаемый доход — только у HEAD.
HIDE_FOR_CURATOR = {"income"}


@router.get("/{cid}/cand")
def cand_card(cid: int, p: dict = Depends(active)):
    from .hr import _thumb_url
    with db.pool.connection() as conn:
        c = conn.execute("SELECT * FROM candidates WHERE id=%s", (cid,)).fetchone()
        ok = c and (p["role_code"] == "head" or c["trial_by"] == p["id"] or (c["trial_object"] and conn.execute(
            "SELECT 1 FROM objects WHERE id=%s AND %s IN (gip_person_id, gip2_person_id)", (c["trial_object"], p["id"])).fetchone()))
        if not ok or c["stage"] in ("rejected",):
            raise HTTPException(404, "Нет такого кандидата")
        fl = conn.execute("SELECT * FROM candidate_files WHERE cand_id=%s AND drive_id<>'' ORDER BY id", (cid,)).fetchall()
    f = hr_forms.FORMS.get(c["dir"]) or {}
    a = {k: v for k, v in (c["answers"] or {}).items() if k not in HIDE_FOR_CURATOR}
    qa = []
    for st in f.get("steps", []):
        rows = []
        for it in st.get("items", []):
            k = it.get("key")
            if not k or k in HIDE_FOR_CURATOR or it.get("t") == "resume" or k in ("full_name", "phone"):
                continue
            v, oth = a.get(k), a.get(k + "_other")
            v = ", ".join(v) if isinstance(v, list) else (v or "")
            v = " · ".join(x for x in [str(v), str(oth or "")] if x)
            if v:
                rows.append([it["q"][0], v])
        if rows:
            qa.append([st["title"][0], rows])
    link = a.get("portfolio") or ""
    return {"id": c["id"], "full_name": c["full_name"], "dir_title": (f.get("title") or ["", ""])[0], "city": c["city"], "phone": c["phone"],
            "portfolio": link if link.startswith("http") else (f"https://{link}" if "." in link else (f"https://instagram.com/{link.lstrip('@')}" if link else "")),
            "photos": [_thumb_url(x["id"]) for x in fl if x["kind"] == "photo"],
            "resume_text": a.get("resume_text") or "",
            "resume_files": [x["name"] for x in fl if x["kind"] == "resume"],
            "qa": qa}


class ReviewIn(BaseModel):
    stars: int = Field(ge=1, le=5)
    wheel: dict[str, int] = {}           # колесо баланса, 12 пунктов по 1–10 (HEAD 01.12)
    items: dict[str, str] = {}           # до 01.12 — да / частично / нет
    verdict: str
    comment: str = Field(max_length=4000)
    # HEAD 01.12 «обязательную строку — когда следующий выход, если он есть»
    next_kind: str = ""                  # date — договорились, wait — не договаривались / ждёт решения HEAD, none — не звать
    next_day: date | None = None
    next_note: str = Field(default="", max_length=200)


NEXT = {"date": "договорились", "wait": "не договаривались — ждёт решения HEAD", "none": "больше не звать"}


def next_text(n: dict | None) -> str | None:
    """«Следующий выход: 03.12, Школа BI» — одной строкой для Пульта, бота и карточки."""
    if not n:
        return None
    if n.get("kind") == "date" and n.get("day"):
        d = date.fromisoformat(n["day"])
        return f"{d:%d.%m}" + (f", {n['note']}" if n.get("note") else "")
    return NEXT.get(n.get("kind"), "") + (f": {n['note']}" if n.get("note") else "")


class ConfirmIn(BaseModel):
    day: date
    time: str = Field(pattern=r"^([01]?\d|2[0-3]):[0-5]\d$")
    place: str = Field(default="", max_length=200)
    bring: str = Field(default="", max_length=300)


@router.post("/{cid}/confirm")
def confirm(cid: int, b: ConfirmIn, p: dict = Depends(active)):
    """Куратор ГИП подтверждает день (тот, что выбрал кандидат, или свой) — бот сразу шлёт кандидату приглашение (HEAD 28.11)."""
    if p.get("_view_as"):
        raise HTTPException(403, "view only")
    if b.day < date.today():
        raise HTTPException(400, "День уже прошёл")
    with db.pool.connection() as conn, conn.transaction():
        c = _mine(conn, cid, p)
        if c["stage"] != "trial" or c["trial_reviewed_at"]:
            raise HTTPException(409, "Пробный день уже не ждёт подтверждения")
        moved = c["trial_on"] != b.day
        conn.execute("""UPDATE candidates SET trial_on=%s, trial_time=%s, trial_place=%s, trial_bring=%s, trial_state='ok',
                        trial_sent_at=NULL, trial_remind_at=NULL, updated_at=now() WHERE id=%s""",
                     (b.day, b.time, b.place.strip() or None, b.bring.strip() or None, cid))
        db.audit(conn, p["id"], "hr_trial_confirm", "candidates", cid, {"day": str(b.day), "moved": moved})
        c = conn.execute("SELECT * FROM candidates WHERE id=%s", (cid,)).fetchone()
        from . import hrbot
        hrbot.confirmed(conn, c)
        c = conn.execute("SELECT * FROM candidates WHERE id=%s", (cid,)).fetchone()
    _tell_head(p, f"Пробный день {c['full_name']}: {p['full_name']} подтвердил {c['trial_on']:%d.%m} в {b.time}"
                  + ("" if c["trial_sent_at"] else ". У кандидата нет Telegram — отправь приглашение в WhatsApp из карточки") + ".")
    return {"ok": True, "sent": bool(c["trial_sent_at"])}


class GuestDayIn(BaseModel):
    day: date
    note: str = Field(min_length=3, max_length=200)


@router.post("/{cid}/guest-day")
def guest_day(cid: int, b: GuestDayIn, p: dict = Depends(active)):
    """Куратор договорился с гостем о первом выходе: день и место — бот сразу шлёт человеку указания с условиями,
    человек попадает в команду объекта пробной (саппорт выходит только туда, куда поставили). HEAD — только решения."""
    if p.get("_view_as"):
        raise HTTPException(403, "view only")
    if b.day < date.today():
        raise HTTPException(400, "День уже прошёл")
    from . import hrbot
    with db.pool.connection() as conn, conn.transaction():
        c = _mine(conn, cid, p)
        if c["stage"] != "guest":
            raise HTTPException(409, "Человек уже не на гостевой неделе")
        c = conn.execute("""UPDATE candidates SET guest_first_on=%s, guest_first_note=%s, updated_at=now() WHERE id=%s RETURNING *""",
                         (b.day, " ".join(b.note.split()), cid)).fetchone()
        added = c["person_id"] and c["trial_object"] and conn.execute(
            "INSERT INTO object_crew (object_id, person_id, added_by) VALUES (%s,%s,%s) ON CONFLICT DO NOTHING RETURNING person_id",
            (c["trial_object"], c["person_id"], p["id"])).fetchone()
        sent = hrbot.send(c, hrbot.guest_text(conn, c), app=True)
        if sent:
            conn.execute("UPDATE candidates SET guest_info_at=now() WHERE id=%s", (cid,))
        db.audit(conn, p["id"], "hr_guest_day", "candidates", cid, {"day": str(b.day), "sent": sent})
        out = {"ok": True, "sent": sent, "text": hrbot.guest_text(conn, c)}
    if added:
        from . import bxsync   # HEAD 30.11: люди на объекте — и в «Художники» сделки
        bxsync.push(c["trial_object"], p, clear=("artists",))
    return out


class GuestIn(BaseModel):
    stars: int = Field(ge=1, le=5)
    verdict: str
    comment: str = Field(max_length=3000)


@router.post("/{cid}/guest")
def guest_review(cid: int, b: GuestIn, p: dict = Depends(active)):
    """Куратор ГИП после гостевой недели: звёзды, итог и комментарий — рекомендация; решает HEAD."""
    if p.get("_view_as"):
        raise HTTPException(403, "view only")
    if b.verdict not in VERDICT:
        raise HTTPException(400, "Итог: брать, под вопросом или не брать")
    text = " ".join(b.comment.split())
    if len(text) < GUEST_COMMENT_MIN:
        raise HTTPException(400, f"Комментарий подробнее: как работал неделю, брать ли (ещё {GUEST_COMMENT_MIN - len(text)} знаков)")
    with db.pool.connection() as conn, conn.transaction():
        c = _mine(conn, cid, p)
        if c["stage"] != "guest" or c["guest_reviewed_at"]:
            raise HTTPException(409, "Рекомендация уже есть")
        conn.execute("""UPDATE candidates SET guest_stars=%s, guest_verdict=%s, guest_comment=%s, guest_reviewed_at=now(),
                        guest_reviewed_by=%s, updated_at=now() WHERE id=%s""", (b.stars, b.verdict, text, p["id"], cid))
        db.audit(conn, p["id"], "hr_guest_review", "candidates", cid, {"stars": b.stars, "verdict": b.verdict})
    _tell_head(p, f"Гостевая неделя {c['full_name']}: {p['full_name']} — {'★' * b.stars}, «{VERDICT[b.verdict]}». Реши в Пульте.")
    return {"ok": True}


@router.post("/{cid}/noshow")
def noshow(cid: int, p: dict = Depends(active)):
    """Кандидат не пришёл (HEAD 28.11 «дыры»): без звёзд и пунктов, итог «не брать», HEAD узнаёт сразу."""
    if p.get("_view_as"):
        raise HTTPException(403, "view only")
    with db.pool.connection() as conn, conn.transaction():
        c = _mine(conn, cid, p)
        if c["trial_reviewed_at"]:
            raise HTTPException(409, "Пробный день уже оценён")
        conn.execute("""UPDATE candidates SET trial_verdict='no', trial_review=%s, trial_reviewed_at=now(), trial_reviewed_by=%s,
                        updated_at=now() WHERE id=%s""", (Jsonb({"noshow": True, "comment": "Не пришёл на пробный день"}), p["id"], cid))
        db.audit(conn, p["id"], "hr_trial_noshow", "candidates", cid, {})
    _tell_head(p, f"Пробный день {c['full_name']}: не пришёл (отметил {p['full_name']}). Реши в Пульте → «Пробный день оценён»: отказ или перенести.", cid)
    return {"ok": True}


def _tell_head(p: dict, text: str, cid: int | None = None) -> None:
    """HEAD в бот. С cid — кнопка сразу в карточку кандидата (HEAD 01.12 «где она? дальнейшие действия»)."""
    if settings.head_tg_id and settings.bot_token and p.get("role_code") != "head":
        try:
            from . import notify as nt
            rows = cid and [[{"text": "Решить по кандидату", "web_app": {"url": settings.public_origin.rstrip("/") + f"/?go=cand:{cid}"}}]]
            nt.SEND(settings.head_tg_id, text, rows) if rows else nt.SEND(settings.head_tg_id, text)
        except Exception as e:  # noqa: BLE001
            print("trial head notify:", e)


@router.post("/{cid}")
def review(cid: int, b: ReviewIn, p: dict = Depends(active)):
    if p.get("_view_as"):
        raise HTTPException(403, "view only")
    miss = [t for k, t, _ in WHEEL if b.wheel.get(k) not in range(1, WHEEL_MAX + 1)]
    if miss:
        raise HTTPException(400, "Оцени все пункты от 1 до 10: " + ", ".join(miss))
    if b.verdict not in VERDICT:
        raise HTTPException(400, "Итог: брать, под вопросом или не брать")
    text = " ".join(b.comment.split())
    if len(text) < COMMENT_MIN:
        raise HTTPException(400, f"Комментарий подробнее: что делал, что получилось, что нет, брать ли и почему (ещё {COMMENT_MIN - len(text)} знаков)")
    if b.next_kind not in NEXT:
        raise HTTPException(400, "Следующий выход: дата, «не договаривались» или «не звать»")
    if b.next_kind == "date" and (not b.next_day or b.next_day < date.today()):
        raise HTTPException(400, "Следующий выход: поставь дату — сегодня или позже")
    nxt = {"kind": b.next_kind, "day": b.next_kind == "date" and b.next_day.isoformat() or None, "note": " ".join(b.next_note.split()) or None}
    with db.pool.connection() as conn, conn.transaction():
        c = _mine(conn, cid, p)
        if c["trial_reviewed_at"]:
            raise HTTPException(409, "Пробный день уже оценён")
        conn.execute("""UPDATE candidates SET trial_stars=%s, trial_verdict=%s, trial_review=%s, trial_reviewed_at=now(),
                        trial_reviewed_by=%s, updated_at=now() WHERE id=%s""",
                     (b.stars, b.verdict, Jsonb({"wheel": {k: b.wheel[k] for k in WHEEL_KEYS}, "comment": text, "next": nxt}), p["id"], cid))
        conn.execute("""INSERT INTO wheel_marks (source, cand_id, person_id, object_id, by_id, marks) VALUES ('trial', %s, %s, %s, %s, %s)""",
                     (cid, c["person_id"], c["trial_object"], p["id"], Jsonb({k: b.wheel[k] for k in WHEEL_KEYS})))
        db.audit(conn, p["id"], "hr_trial_review", "candidates", cid, {"stars": b.stars, "verdict": b.verdict})
    _tell_head(p, f"Пробный день {c['full_name']}: {p['full_name']} — {'★' * b.stars}, «{VERDICT[b.verdict]}».\n«{html.escape(text[:300])}»\nСледующий выход: {html.escape(next_text(nxt))}\n"
                  "Реши в Пульте → «Пробный день оценён»: гостевая неделя, сразу в команду или отказ. Пробная оплачивается, только если примешь.", cid)
    return {"ok": True}


def hrbot_invite(conn, c: dict) -> dict:
    from .hrbot import invite
    return invite(conn, c)


def for_head(conn, c: dict) -> dict | None:
    """В карточку кандидата у HEAD: кто оценивает, оценка целиком, из кого выбрать оценщика."""
    if not (c["trial_on"] or c["trial_by"] or c["trial_reviewed_at"] or c["trial_state"]):
        return None
    who = lambda pid: pid and (conn.execute("SELECT full_name FROM people WHERE id=%s", (pid,)).fetchone() or {}).get("full_name")  # noqa: E731
    rv = c["trial_review"] or {}
    tg = c["trial_by"] and (conn.execute("SELECT tg_id FROM people WHERE id=%s", (c["trial_by"],)).fetchone() or {}).get("tg_id")
    return {"by": c["trial_by"], "by_name": who(c["trial_by"]), "by_bot": bool(tg), "noshow": bool(rv.get("noshow")), "gip": evaluator_for(conn, c["trial_object"]),
            "stars": c["trial_stars"], "verdict": c["trial_verdict"] and VERDICT[c["trial_verdict"]], "verdict_code": c["trial_verdict"],
            "comment": rv.get("comment"), "next": next_text(rv.get("next")), "next_kind": (rv.get("next") or {}).get("kind"), "items": [[t, MARKS.get((rv.get("items") or {}).get(k), "")] for k, t in ITEMS] if rv.get("items") else [],
            "wheel": [[WHEEL_TITLE[k], rv["wheel"][k]] for k in WHEEL_KEYS if k in rv["wheel"]] if rv.get("wheel") else [],
            "at": c["trial_reviewed_at"], "reviewer": who(c["trial_reviewed_by"]),
            "late": bool(not c["trial_reviewed_at"] and c["trial_on"] and c["trial_on"] < date.today()),
            "invite": hrbot_invite(conn, c), "cand_bot": bool(c["tg_id"])}


def for_candidate(conn, c: dict) -> dict:
    """Статус для самого кандидата по его ссылке: без оценок, звёзд и причин отказа."""
    s = c["stage"]
    if s == "trial":
        v = {k: x for k, x in hrbot_invite(conn, c).items() if k != "sent_at"}
        if v["state"] != "ok":   # день ещё не подтверждён — время/место/куратора не показываем, только выбор дня
            v = {"state": v["state"], "day": v["day"], "days": pick_days(c), "range": range_text(c), "other": c["trial_other"]}
        else:
            v |= {"days": pick_days(c), "coming": bool(c["trial_coming_at"])}   # «Не получается — перенести» на странице
        return {"step": "trial", **v}
    if s == "interview":
        return {"step": "meet", "day": c["meet_on"] and c["meet_on"].isoformat()}
    if s == "hired":
        return {"step": "hired", "phone": c["phone"]}
    # HEAD 08.12 «что видит человек»: гость раньше видел «анкета у нас» — теперь гостевая неделя и как войти; «Связались» — свой шаг
    if s == "guest":
        return {"step": "guest", "phone": c["phone"], "first_on": c.get("guest_first_on") and c["guest_first_on"].isoformat(),
                "first_note": c.get("guest_first_note")}
    if s == "talk":
        return {"step": "talk"}
    return {"step": "base" if s in ("reserve", "rejected") else "got"}


# ---------- гостевая неделя (HEAD 28.11): куратор рекомендует, HEAD решает, нет ответа 2 дня — продление ----------

GUEST_COMMENT_MIN = 60


def guest_shifts(conn, pid: int, since) -> int:
    # since пустой (старое «Отменить решение» стирало дату прихода) — все смены человека, а не 0 (HEAD 08.12, Гюзаль)
    return conn.execute("""SELECT count(*) AS n FROM shifts WHERE person_id=%s AND started_at >= coalesce(%s::timestamptz, '-infinity')
                           AND status IN ('submitted', 'approved')""", (pid, since)).fetchone()["n"]


def guest_for_head(conn, c: dict) -> dict | None:
    if c["stage"] != "guest":
        return None
    pe = c["person_id"] and conn.execute("SELECT guest_until, status FROM people WHERE id=%s", (c["person_id"],)).fetchone()
    who = lambda pid: pid and (conn.execute("SELECT full_name FROM people WHERE id=%s", (pid,)).fetchone() or {}).get("full_name")  # noqa: E731
    return {"in_app": bool(pe), "until": pe and pe["guest_until"] and pe["guest_until"].isoformat(),
            "shifts": guest_shifts(conn, c["person_id"], c["hired_at"]) if pe else 0, "asked": bool(c["guest_asked_at"]),
            "extended": c["guest_extended"], "curator": who(c["trial_by"]),
            "stars": c["guest_stars"], "verdict": c["guest_verdict"] and VERDICT[c["guest_verdict"]], "verdict_code": c["guest_verdict"],
            "comment": c["guest_comment"], "at": c["guest_reviewed_at"], "reviewer": who(c["guest_reviewed_by"])}


def extend_guest(conn, c: dict) -> None:
    conn.execute("UPDATE candidates SET guest_asked_at=NULL, guest_reviewed_at=NULL, guest_extended=guest_extended+1 WHERE id=%s", (c["id"],))
    if c["person_id"]:
        conn.execute("UPDATE people SET guest_until=greatest(coalesce(guest_until, current_date), current_date) + 7 WHERE id=%s",
                     (c["person_id"],))


def trial_done(conn) -> list[dict]:
    """Пульт HEAD (HEAD 01.12 «ответ куратора пришёл, а на Пульте нет»): пробная оценена — решение за HEAD."""
    rows = conn.execute("""SELECT c.id, c.full_name, c.dir, c.trial_on, c.trial_stars, c.trial_verdict, c.trial_review, c.trial_reviewed_at,
                                  p.full_name AS by_name
                           FROM candidates c LEFT JOIN people p ON p.id=c.trial_reviewed_by
                           WHERE c.stage='trial' AND c.trial_reviewed_at IS NOT NULL ORDER BY c.trial_reviewed_at""").fetchall()
    out = []
    for c in rows:
        rv = c["trial_review"] or {}
        out.append({"id": c["id"], "name": c["full_name"], "day": c["trial_on"] and c["trial_on"].isoformat(), "stars": c["trial_stars"],
                    "verdict": VERDICT.get(c["trial_verdict"]), "verdict_code": c["trial_verdict"], "noshow": bool(rv.get("noshow")),
                    "comment": rv.get("comment"), "next": next_text(rv.get("next")), "next_kind": (rv.get("next") or {}).get("kind"), "by": c["by_name"], "at": c["trial_reviewed_at"].isoformat()})
    return out


def guest_wait(conn) -> int:
    """Пульт: гостевая неделя закончилась — решение HEAD."""
    return conn.execute("SELECT count(*) AS n FROM candidates WHERE stage='guest' AND guest_asked_at IS NOT NULL").fetchone()["n"]


def pick_days(c: dict | None = None) -> list[str]:
    """Дни на выбор кандидату: из окна, что поставил HEAD/куратор (HEAD 28.11 «диапазон, а он ставит точную дату»);
    окна нет или оно прошло — с завтра на две недели."""
    t = date.today() + timedelta(days=1)
    a, b = (c or {}).get("trial_from"), (c or {}).get("trial_to")
    if a and b and b >= t:
        a = max(a, t)
        return [(a + timedelta(days=i)).isoformat() for i in range(min((b - a).days + 1, 31))]
    return [(t + timedelta(days=i)).isoformat() for i in range(14)]


def range_text(c: dict) -> str:
    a, b = c.get("trial_from"), c.get("trial_to")
    return f"с {a:%d.%m} по {b:%d.%m}" if a and b and a != b else (f"{a:%d.%m}" if a else "")


def choose_day(conn, c: dict, day: date, who_id: int | None = None) -> dict:
    """Кандидат выбрал день (страница или кнопка бота) → куратору «подтверди». Был подтверждён другой день — тот отменён."""
    if day.isoformat() not in pick_days(c):
        raise HTTPException(400, "Выбери день из списка")
    if c["stage"] != "trial" or c["trial_reviewed_at"]:
        raise HTTPException(409, "Пробный день сейчас не назначается")
    was = c["trial_on"] if c["trial_state"] == "ok" and c["trial_on"] != day else None
    conn.execute("""UPDATE candidates SET trial_on=%s, trial_state='wait', trial_sent_at=NULL, trial_remind_at=NULL, trial_nag_at=NULL,
                    trial_coming_at=NULL, trial_other=NULL, trial_moves=trial_moves + %s, updated_at=now() WHERE id=%s""",
                 (day, 1 if was else 0, c["id"]))
    db.audit(conn, who_id, "hr_trial_pick", "candidates", c["id"], {"day": str(day), "was": str(was) if was else None})
    c = conn.execute("SELECT * FROM candidates WHERE id=%s", (c["id"],)).fetchone()
    from . import hrbot
    hrbot.ask_gip(conn, c, was)
    return c


class MoveIn(BaseModel):
    date_from: date
    date_to: date
    trial_object: int | None = None


@router.post("/{cid}/move")
def move(cid: int, b: MoveIn, p: dict = Depends(active)):
    """«Перенести пробную» (HEAD 28.11, кейс Льва): HEAD или куратор ставит новое окно дат (и проект), кандидат сам выбирает день,
    куратор подтверждает. Прежний день отменяется — кандидату и куратору бот пишет сам."""
    if p.get("_view_as"):
        raise HTTPException(403, "view only")
    if b.date_to < b.date_from:
        raise HTTPException(400, "«По» раньше, чем «с»")
    if b.date_to <= date.today():
        raise HTTPException(400, "Окно уже прошло — поставь даты с завтра")
    if (b.date_to - b.date_from).days > 30:
        raise HTTPException(400, "Окно не больше месяца")
    with db.pool.connection() as conn, conn.transaction():
        c = _mine(conn, cid, p)
        if c["stage"] != "trial" or c["trial_reviewed_at"]:
            raise HTTPException(409, "Пробный день уже прошёл или оценён")
        upd = {"trial_from": b.date_from, "trial_to": b.date_to}
        if b.trial_object and b.trial_object != c["trial_object"]:
            if p["role_code"] != "head":
                raise HTTPException(403, "Проект меняет HEAD")
            if not conn.execute("SELECT 1 FROM objects WHERE id=%s", (b.trial_object,)).fetchone():
                raise HTTPException(400, "Нет такого проекта")
            upd |= {"trial_object": b.trial_object, "trial_place": None}
            by = evaluator_for(conn, b.trial_object)
            if by:
                upd["trial_by"] = by
        conn.execute(f"""UPDATE candidates SET {', '.join(k + '=%s' for k in upd)}, trial_on=NULL, trial_state='pick', trial_sent_at=NULL,
                         trial_remind_at=NULL, trial_nag_at=NULL, trial_coming_at=NULL, trial_other=NULL,
                         trial_moves=trial_moves + %s, updated_at=now() WHERE id=%s""", (*upd.values(), 1 if c["trial_on"] else 0, cid))
        db.audit(conn, p["id"], "hr_trial_move", "candidates", cid, {k: str(v) for k, v in upd.items()})
        new = conn.execute("SELECT * FROM candidates WHERE id=%s", (cid,)).fetchone()
        from . import hrbot
        hrbot.move(conn, c, new, "HEAD" if p["role_code"] == "head" else p["full_name"])
        new = conn.execute("SELECT * FROM candidates WHERE id=%s", (cid,)).fetchone()
    if p["role_code"] != "head":
        _tell_head(p, f"Пробный день {c['full_name']}: {p['full_name']} перенёс, окно {range_text(new)}.")
    return {"ok": True, "bot": bool(new["tg_id"])}


def evaluators(conn) -> list[list]:
    return [[r["id"], r["full_name"]] for r in conn.execute(
        # HEAD 08.12 «почему Анны нет»: оценивать может и тот, у кого галочка «Может быть куратором ГИП» или вторая роль Главного/Про (Анна — МОП);
        # HEAD 22.12 «почему Ангелины нет»: и.о. (acting_role) — с правами новой роли, как в gip.CAN_GIP_SQL
        """SELECT id, full_name FROM people WHERE status='active'
             AND (role_code = ANY(%(r)s) OR acting_role = ANY(%(r)s) OR can_gip OR extra_roles && %(r)s::text[]) ORDER BY full_name""", {"r": list(EVALUATORS)})]


def objects(conn) -> list[dict]:
    """Проекты в работе для пробного дня (HEAD 28.11: «список проектов в работе не выкатывается»): номер, название, город, ГИП."""
    return conn.execute("""SELECT o.id, o.title, o.city, pe.full_name AS gip FROM objects o LEFT JOIN people pe ON pe.id=o.gip_person_id
                           WHERE o.status='active' AND o.closed_at IS NULL ORDER BY o.id DESC""").fetchall()


def late_count(conn) -> int:
    """Пульт: пробный день прошёл (вчера и раньше), оценки нет."""
    return conn.execute("""SELECT count(*) AS n FROM candidates WHERE stage='trial' AND trial_on < %s AND trial_reviewed_at IS NULL""",
                        (date.today(),)).fetchone()["n"]
