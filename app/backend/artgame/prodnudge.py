"""Производство не молчит (HEAD 01.12 «Да все добавляем»): где человек должен что-то сделать, приложение напоминает само.

1. Забыл закончить смену: открыта дольше shift.open.remind_h (из «Значений»; ключа нет — не напоминаем) — один раз в бот.
2. Куратор не оценил смены и расходы: вечером (с EVENING) одно сообщение «ждут оценки» — раньше они молча уходили к HEAD через 24 ч.
3. В смене закрыли этап «Сдача», а «Работы сданы» не отмечено — куратору(ам) ГИП кнопка на проект; куратора нет — МОП сделки и HEAD.
   06.12: не отметили — через prod.remind.repeat_h после смены со «Сдачей» повтор куратору, через prod.remind.head_h — HEAD
   (часы те же, что у лестницы продакшна; ключа нет — шага нет).
4. shift_money — сколько начислено за принятую смену (для «Мои смены»): тот же расчёт, что в ФОТ (finance.one_shift_pay + бонус).
5. Кто-то сам вышел на объект (не саппорт, HEAD 01.12) — куратору ГИП «N сам вышел, в команде X из лимита Y»;
   лимит людей превышен — и HEAD (06.12: раньше куратор узнавал только по отказу «Лимит людей», когда ставил саппорта).
"""
from datetime import datetime, timedelta, timezone

from . import constants as consts
from . import db
from .config import settings

K_OPEN = "shift.open.remind_h"
EVENING = 19   # час по Астане: к этому времени смены дня уже отправлены


def _go(text: str, go: str) -> list:
    return [[{"text": text, "web_app": {"url": settings.public_origin.rstrip("/") + f"/?go={go}"}}]]


def _once(conn, pid: int, key: str) -> bool:
    return conn.execute("INSERT INTO notices (person_id, key) VALUES (%s, %s) ON CONFLICT DO NOTHING RETURNING 1", (pid, key)).fetchone() is not None


def open_shifts(send, title, now: datetime | None = None) -> int:
    now = now or datetime.now(timezone.utc)
    n = 0
    with db.pool.connection() as conn:
        h = consts.latest(conn).get(K_OPEN)
        if not isinstance(h, (int, float)) or h <= 0:
            return 0
        for s in conn.execute("""SELECT s.id, s.started_at, s.person_id, pe.tg_id, o.id AS oid, o.title FROM shifts s
                                 JOIN people pe ON pe.id=s.person_id AND pe.status='active' AND pe.tg_id IS NOT NULL JOIN objects o ON o.id=s.object_id
                                 WHERE s.status='open' AND s.started_at < %s""", (now - timedelta(hours=float(h)),)).fetchall():
            if not _once(conn, s["person_id"], f"shift_open:{s['id']}"):
                continue
            hrs = int((now - s["started_at"]).total_seconds() // 3600)
            where = title({"id": s["oid"], "title": s["title"]}) if s["oid"] else "без объекта"
            try:
                send(s["tg_id"], f"⏱ Смена ({where}) идёт уже {hrs} ч. Закончил — открой «Смена», нажми «Закончил раньше?», поставь время конца "
                                 "и отправь на проверку. Ещё работаешь — ничего не делай.", _go("Открыть смену", "shift"))
            except Exception as ex:  # noqa: BLE001
                print(f"open_shift {s['id']}: telegram {ex}")
            conn.commit()
            n += 1
    return n


def video_late(send, now_local: datetime) -> int:
    """HEAD 12.12 («Забыл» у Куанышбека 09.12): вечером — тем, чья сегодняшняя смена ушла без видео «после» (нет причины
    или «дошлю сегодня»), один раз на смену: «Дошли видео». Настоящая причина («камера не работает») — не дёргаем."""
    if now_local.hour < EVENING:
        return 0
    from .shiftvideo import waiting
    day0 = now_local.replace(hour=0, minute=0, second=0, microsecond=0)
    n = 0
    with db.pool.connection() as conn:
        for s in conn.execute("""SELECT s.id, s.person_id, s.video_wait, pe.tg_id, o.id AS oid, o.title FROM shifts s
                                 JOIN people pe ON pe.id=s.person_id AND pe.status='active' AND pe.tg_id IS NOT NULL
                                 JOIN objects o ON o.id=s.object_id
                                 WHERE s.video_req AND s.kind='work' AND s.status NOT IN ('open', 'cancelled') AND s.ended_at >= %s
                                   AND NOT EXISTS (SELECT 1 FROM shift_videos v WHERE v.shift_id=s.id AND v.tag='after' AND v.file_id IS NOT NULL)
                                   AND NOT EXISTS (SELECT 1 FROM shift_videos v WHERE v.shift_id=s.id AND v.tag='after' AND v.reason IS NOT NULL
                                                   AND v.reason NOT LIKE 'дошлю сегодня%%' AND v.reason <> 'одно видео на смену')""",
                              (day0,)).fetchall():
            if waiting(s, []) > 0 and not conn.execute("SELECT 1 FROM shift_videos WHERE shift_id=%s AND tag='after'", (s["id"],)).fetchone():
                continue   # видео ещё в очереди телефона — само дойдёт
            if not _once(conn, s["person_id"], f"video_late:{s['id']}"):
                continue
            try:
                send(s["tg_id"], f"🎬 Сегодняшняя смена ({title_of(s)}) ушла без видео «после». Дошли его до конца дня: «Кабинет» → "
                                 "«Мои смены» → «Дослать видео «после»». Можно снять сейчас или выбрать из галереи.", _go("Дослать видео", "mine"))
            except Exception as ex:  # noqa: BLE001
                print(f"video_late {s['id']}: telegram {ex}")
            conn.commit()
            n += 1
    return n


def title_of(s: dict) -> str:
    from .notify import _title
    return _title({"id": s["oid"], "title": s["title"]})


def rate_wait(send, now_local: datetime) -> int:
    """Раз в день вечером каждому, у кого есть неоценённые смены или расходы младших (work.review_filter)."""
    if now_local.hour < EVENING:
        return 0
    from .work import CHECKS, review_filter
    n = 0
    with db.pool.connection() as conn:
        who = conn.execute("""SELECT pe.id, pe.tg_id, coalesce(pe.acting_role, pe.role_code) AS role_code FROM people pe
                              WHERE pe.status='active' AND pe.tg_id IS NOT NULL AND pe.role_code <> 'head' AND (coalesce(pe.acting_role, pe.role_code) = ANY(%s)
                                 OR pe.id IN (SELECT gip_person_id FROM objects WHERE status='active' UNION SELECT gip2_person_id FROM objects WHERE status='active'))""",
                           (sorted(CHECKS),)).fetchall()
        for p in who:
            cond, args = review_filter(p)
            c = {t: conn.execute(f"SELECT count(*) AS n FROM {t} x JOIN objects o ON o.id=x.object_id WHERE x.status='submitted' AND {cond}", args).fetchone()["n"]
                 for t in ("shifts", "expenses")}
            if not (c["shifts"] or c["expenses"]) or not _once(conn, p["id"], f"rate_wait:{now_local.date()}"):
                continue
            what = ", ".join(x for x in (c["shifts"] and f"смен {c['shifts']}", c["expenses"] and f"расходов {c['expenses']}") if x)
            try:
                send(p["tg_id"], f"⭐ Ждут твоей оценки: {what}. Не оценишь за сутки после отправки — запись уйдёт к HEAD без оценки.", _go("Оценить", "review"))
            except Exception as ex:  # noqa: BLE001
                print(f"rate_wait {p['id']}: telegram {ex}")
            conn.commit()
            n += 1
    return n


def handover(conn, oid: int, by: dict) -> list[tuple]:
    """Этап «Сдача» закрыт в смене, а сдача не отмечена: кому и что написать (отправлять после коммита). Один раз на объект."""
    o = conn.execute("SELECT id, title, done_on, gip_person_id, gip2_person_id, mop_bx_id FROM objects WHERE id=%s AND id > 0", (oid,)).fetchone()
    if not o or o["done_on"]:
        return []
    gips = [x for x in (o["gip_person_id"], o["gip2_person_id"]) if x]
    rows = conn.execute("SELECT id, tg_id FROM people WHERE id = ANY(%s) AND status='active' AND tg_id IS NOT NULL", (gips,)).fetchall()
    tail = "Объект сдан? Отметь «Работы сданы» и загрузи продакшн — всё в карточке проекта."
    if not rows:   # HEAD 01.12: куратора нет — МОП сделки и HEAD
        rows = conn.execute("""SELECT id, tg_id FROM people WHERE status='active' AND tg_id IS NOT NULL
                               AND (role_code='head' OR bitrix_user_id=%s)""", (o["mop_bx_id"],)).fetchall()
        tail = "Куратора ГИП на объекте нет. Объект сдан? Отметьте «Работы сданы» в карточке проекта."
    from .notify import _title
    text = f"🏁 {_title(o)}: {by['full_name']} закрыл этап «Сдача». {tail}"
    return [(r["tg_id"], text, _go("Открыть проект", f"project:{oid}")) for r in rows if r["id"] != by["id"] and _once(conn, r["id"], f"handover:{oid}")]


def handover_wait(send, now: datetime | None = None) -> int:
    """06.12: в смене закрыли «Сдачу», а «Работы сданы» так и нет — повтор куратору (prod.remind.repeat_h) и HEAD (prod.remind.head_h).
    Часы — от конца первой смены со «Сдачей». Без отметки сдачи лестница продакшна не стартует."""
    from .notify import _title
    from .prodladder import K_HEAD, K_REPEAT, _num
    now = now or datetime.now(timezone.utc)
    n = 0
    with db.pool.connection() as conn:
        v = consts.latest(conn)
        rep, head = _num(v, K_REPEAT), _num(v, K_HEAD)
        if not rep and not head:
            return 0
        rows = conn.execute("""SELECT o.id, o.title, o.gip_person_id, o.gip2_person_id, o.mop_bx_id, min(s.ended_at) AS at FROM objects o
                               JOIN shifts s ON s.object_id=o.id AND s.status IN ('submitted','approved') AND ',' || s.stage || ',' LIKE '%,handover,%'
                               WHERE o.id > 0 AND o.done_on IS NULL AND o.closed_at IS NULL AND o.status<>'archived'
                               GROUP BY o.id""").fetchall()
        for o in rows:
            age = (now - o["at"]).total_seconds() / 3600 if o["at"] else 0
            go = _go("Открыть проект", f"project:{o['id']}")
            t = _title(o)
            out = []
            if rep and age >= rep:
                gips = [x for x in (o["gip_person_id"], o["gip2_person_id"]) if x]
                who = conn.execute("SELECT id, tg_id FROM people WHERE id = ANY(%s) AND status='active' AND tg_id IS NOT NULL", (gips,)).fetchall()
                if not who:   # куратора нет — МОП сделки
                    who = conn.execute("SELECT id, tg_id FROM people WHERE status='active' AND tg_id IS NOT NULL AND bitrix_user_id=%s",
                                       (o["mop_bx_id"],)).fetchall()
                out += [(r, f"🏁 {t}: этап «Сдача» закрыт {int(age)} ч назад, а «Работы сданы» не отмечено. Объект сдан — отметь в карточке "
                            "проекта, и загрузи продакшн.", f"handover2:{o['id']}") for r in who]
            if head and age >= head:
                out += [(r, f"🏁 {t}: этап «Сдача» закрыт {int(age)} ч назад, «Работы сданы» никто не отметил — продакшн не запрошен.",
                         f"handover_head:{o['id']}")
                        for r in conn.execute("SELECT id, tg_id FROM people WHERE status='active' AND tg_id IS NOT NULL AND role_code='head'").fetchall()]
            for r, text, key in out:
                if not _once(conn, r["id"], key):
                    continue
                try:
                    send(r["tg_id"], text, go)
                except Exception as ex:  # noqa: BLE001
                    print(f"handover_wait {o['id']}: telegram {ex}")
                n += 1
            conn.commit()
    return n


def crew_self(send, now: datetime | None = None) -> int:
    """06.12: человек сам вышел на объект (work.crew_gate пишет crew_auto) — куратору ГИП; лимит людей превышен — и HEAD."""
    from . import crewlimit
    from .notify import _title
    now = now or datetime.now(timezone.utc)
    n = 0
    with db.pool.connection() as conn:
        rows = conn.execute("""SELECT a.id, a.entity_id::bigint AS oid, a.person_id, pe.full_name, o.title, o.gip_person_id, o.gip2_person_id
                               FROM audit_log a JOIN people pe ON pe.id=a.person_id JOIN objects o ON o.id=a.entity_id::bigint
                               WHERE a.action='crew_auto' AND a.entity='objects' AND a.at > %s ORDER BY a.id""",
                            (now - timedelta(days=2),)).fetchall()
        for a in rows:
            lim = crewlimit.state(conn, a["oid"])
            over = lim["limit"] is not None and lim["used"] > lim["limit"]
            t = _title({"id": a["oid"], "title": a["title"]})
            team = f"в команде {lim['used']}" + (f" из {lim['limit']} по лимиту" if lim["limit"] is not None else "")
            go = _go("Открыть проект", f"project:{a['oid']}")
            gips = [x for x in (a["gip_person_id"], a["gip2_person_id"]) if x and x != a["person_id"]]
            out = [(r, f"👤 {t}: {a['full_name']} сам вышел на объект и попал в команду, {team}."
                       + (" Лимит превышен — HEAD видит." if over else ""), f"crew_self:{a['id']}")
                   for r in conn.execute("SELECT id, tg_id FROM people WHERE id = ANY(%s) AND status='active' AND tg_id IS NOT NULL",
                                         (gips,)).fetchall()]
            if over:
                out += [(r, f"👥 {t}: людей больше лимита — {lim['used']} при лимите {lim['limit']}. Последним сам вышел {a['full_name']}.",
                         f"crew_over:{a['id']}")
                        for r in conn.execute("SELECT id, tg_id FROM people WHERE status='active' AND tg_id IS NOT NULL AND role_code='head'").fetchall()]
            for r, text, key in out:
                if not _once(conn, r["id"], key):
                    continue
                try:
                    send(r["tg_id"], text, go)
                except Exception as ex:  # noqa: BLE001
                    print(f"crew_self {a['oid']}: telegram {ex}")
                n += 1
            conn.commit()
    return n


def shift_money(conn, person_id: int, shifts: list[dict]) -> None:
    """В каждую принятую смену — pay: сколько начислено (как в ФОТ: ставка роли смены, часы, ночь, личная ставка, бонус)."""
    if not any(s["status"] == "approved" for s in shifts):
        return
    from .finance import _f, one_shift_pay, rate_role
    from .rolechange import own_hour
    v = consts.latest(conn)
    pe = conn.execute("SELECT role_code, print_exam_on, hour_rate, past_hour_rate, past_hour_until FROM people WHERE id=%s", (person_id,)).fetchone()
    for s in shifts:
        if s["status"] != "approved" or not s.get("ended_at"):
            continue
        pay, miss = one_shift_pay(v, rate_role(s.get("role_code") or pe["role_code"], pe["print_exam_on"], s["started_at"]), s.get("kind"),
                                  s["started_at"], s["ended_at"], own_hour(pe, s["started_at"]))
        if pay and not miss:
            s["pay"] = round(pay + _f(s.get("bonus")), 2)
