"""Уведомления МОП в Telegram (HEAD 05.11.2026): новая заявка без ответа, КП без ответа, задача Битрикса на сегодня,
пора вернуться к отложенной сделке. Запускается таймером каждые 15 минут, пишет только с 8 до 21 по Алматы,
каждое событие — один раз (таблица notices). С 06.11: в 9:00 одна утренняя сводка со всем на день, остальное время —
сразу только «горит» (новая заявка, лид ждёт, пора вернуться); КП и задачи ждут сводки. Бот: ARTGAME_BOT_TOKEN, только в env сервера."""
from datetime import datetime, timezone, timedelta
from zoneinfo import ZoneInfo

import httpx

from . import bx, db
from .config import settings

TZ = ZoneInfo("Asia/Almaty")
HOURS = (8, 21)


def send(tg_id: int, text: str, rows: list | None = None) -> None:
    url = f"https://api.telegram.org/bot{settings.bot_token}/sendMessage"
    rows = rows or [[{"text": "Открыть приложение", "web_app": {"url": settings.public_origin + "/"}}]]
    r = httpx.post(url, json={"chat_id": tg_id, "text": text, "parse_mode": "HTML", "reply_markup": {"inline_keyboard": rows}}, timeout=30)
    r.raise_for_status()


def deal_button(deal_id: int, text: str | None = None) -> dict:
    """Кнопка бота, которая открывает карточку сделки в приложении (?go=deal:N)."""
    return {"text": text or f"№ {deal_id}", "web_app": {"url": settings.public_origin.rstrip("/") + f"/?go=deal:{deal_id}"}}


SEND = send  # тесты подменяют


def _title(d: dict) -> str:
    import re
    t = re.sub(rf"^№?\s*{d['id']}\s*·?\s*", "", d["title"] or "")
    return f"№ {d['id']} {t}".strip()


_last: dict = {}


def t_queue(p: dict) -> dict:
    return _last.get(p["id"], {}).get("queue", {"hot": [], "today": []})


def events(p: dict, today: str) -> list[tuple[str, str]]:
    """(ключ, текст) для одного МОП по данным «Сегодня»."""
    t = bx.today(p)
    _last[p["id"]] = t
    ev = []
    for d in t["back"]:
        ev.append((f"back:{d['id']}:{d['due']}", f"⏰ Пора вернуться к сделке {_title(d)}" + (f"\n{d['note']}" if d.get("note") else "")))
    for d in t["new"]:
        ev.append((f"new:{d['id']}", f"🆕 Новая заявка без ответа: {_title(d)}"))
    for d in t["kp"]:
        ev.append((f"kp:{d['id']}:{today}", f"📄 КП без ответа {t['limits']['kp_days']:g}+ дня: {_title(d)}"))
    for x in t.get("queue", {}).get("hot", []):
        if x["entity"] == "lead":
            ev.append((f"lead:{x['id']}:{today}", f"📞 Лид {x['name'] or x['title']}: {x['why']}"))
    for x in t["tasks"]:
        if (x.get("deadline") or "")[:10] == today:
            ev.append((f"task:{x['id']}:{today}", f"✅ Задача на сегодня: {x['title']}" + (f" (сделка № {x['deal']})" if x.get("deal") else "")))
    return ev


DIGEST_HOUR = 9   # утренняя сводка (HEAD 06.11): всё на день одним сообщением; до неё и после — сразу только «горит»
HOT = ("back", "new", "lead")


def run(now: datetime | None = None) -> int:
    now = (now or datetime.now(timezone.utc)).astimezone(TZ)
    if not HOURS[0] <= now.hour < HOURS[1]:
        return 0
    today = now.date().isoformat()
    sent = 0
    with db.pool.connection() as conn:
        people = conn.execute("SELECT id, tg_id, full_name, role_code, status FROM people WHERE status='active' "
                              "AND bitrix_user_id IS NOT NULL AND role_code IN ('mop', 'mop_vip')").fetchall()
    for p in people:
        p = dict(p)
        try:
            ev = events(p, today)
        except Exception as ex:
            print(f"{p['full_name']}: {ex}")
            continue
        with db.pool.connection() as conn:
            done = {r["key"] for r in conn.execute("SELECT key FROM notices WHERE person_id=%s AND sent_at > now() - interval '3 days'",
                                                   (p["id"],)).fetchall()}
            digest = now.hour >= DIGEST_HOUR and f"digest:{today}" not in done
            fresh = [(k, txt) for k, txt in ev if k not in done and (digest or k.split(":")[0] in HOT)]
            if not fresh:
                continue
            head = ""
            if digest:
                q = t_queue(p)
                head = f"☀️ На сегодня: {len(q['hot'])} горит, {len(q['today'])} сделать.\n\n"
                fresh_keys = [(f"digest:{today}", "")] + fresh
            else:
                fresh_keys = fresh
            try:
                SEND(p["tg_id"], head + "\n\n".join(txt for _, txt in fresh))
            except Exception as ex:
                print(f"{p['full_name']}: telegram {ex}")
                continue
            for k, _ in fresh_keys:
                conn.execute("INSERT INTO notices (person_id, key) VALUES (%s, %s) ON CONFLICT DO NOTHING", (p["id"], k))
            conn.execute("UPDATE bx_reminders SET sent_at=now() WHERE person_id=%s AND due <= current_date AND sent_at IS NULL", (p["id"],))
            db.audit(conn, p["id"], "notify", data={"keys": [k for k, _ in fresh]})
            sent += len(fresh)
    return sent


OBJECT_BUTTONS = 8   # кнопок-сделок в одном сообщении; остальные — списком в тексте


def mop_objects(now: datetime | None = None, force: bool = False) -> dict:
    """Пустой «Объект» (HEAD 28.11 «кнопку оповещения… пришло менеджерам для заполнения»): каждому МОП — его сделки
    без «Объекта» одним сообщением с кнопками на карточки. Само — раз в день с 9:00, пока не впишут; force — кнопка HEAD
    в Пульте (сразу, в любое время), утром того же дня повтора не будет. МОП без приложения или Telegram — в missed."""
    from . import folderguard
    now = (now or datetime.now(timezone.utc)).astimezone(TZ)
    if not force and not DIGEST_HOUR <= now.hour < HOURS[1]:
        return {"sent": 0, "people": [], "missed": []}
    key = f"objects:{now.date().isoformat()}"
    out = {"sent": 0, "people": [], "missed": []}
    with db.pool.connection() as conn:
        bad = [x for x in folderguard.problems(conn) if x["no_object"] and not x["no_folder"]]
        if not bad:
            return out
        mops = {r["deal_id"]: r["mop_bx_id"] for r in conn.execute(
            "SELECT deal_id, mop_bx_id FROM deal_folders WHERE deal_id = ANY(%s)", ([x["id"] for x in bad],)).fetchall()}
        by: dict = {}
        for x in bad:
            by.setdefault(mops.get(x["id"]), []).append(x)
        for bx_id, ds in sorted(by.items(), key=lambda kv: (kv[0] is None, kv[0] or 0)):
            pe = conn.execute("""SELECT id, tg_id, full_name FROM people WHERE status='active' AND tg_id IS NOT NULL AND bitrix_user_id=%s
                                 ORDER BY role_code IN ('mop', 'mop_vip') DESC, id LIMIT 1""", (bx_id,)).fetchone() if bx_id else None
            if not pe:
                out["missed"].append({"bx_id": bx_id, "deals": [d["id"] for d in ds]})
                continue
            if not force and conn.execute("SELECT 1 FROM notices WHERE person_id=%s AND key=%s", (pe["id"], key)).fetchone():
                continue
            lines = [f"📝 <b>Впиши «Объект» в сделках: {len(ds)}</b>",
                     "Это название места: кафе, школа, забор, картина… Без него папка и отчёты подписаны не тем.", ""]
            lines += [f"• {_title(d)}" for d in ds]
            lines += ["", "Открой сделку кнопкой ниже → «Объект» → сохранить. Напоминание приходит каждое утро, пока поле пустое."]
            btn = [deal_button(d["id"]) for d in ds[:OBJECT_BUTTONS]]
            rows = [btn[i:i + 4] for i in range(0, len(btn), 4)]
            try:
                SEND(pe["tg_id"], "\n".join(lines), rows)
            except Exception as ex:  # noqa: BLE001
                print(f"objects {pe['id']}: telegram {ex}")
                out["missed"].append({"bx_id": bx_id, "name": pe["full_name"], "deals": [d["id"] for d in ds]})
                continue
            conn.execute("INSERT INTO notices (person_id, key) VALUES (%s, %s) ON CONFLICT DO NOTHING", (pe["id"], key))
            db.audit(conn, pe["id"], "notify", data={"keys": [key], "deals": [d["id"] for d in ds], "force": force})
            out["sent"] += 1
            out["people"].append({"name": pe["full_name"], "n": len(ds)})
    return out


def _fmt(x: float | None) -> str:
    return f"{x:,.0f} ₸".replace(",", " ") if x else "сумма при оплате"


def head_recurring(now: datetime | None = None) -> int:
    """Постоянные оплаты HEAD (12.11): с 9:00 одно сообщение в день, пока есть что оплатить сегодня или просроченное."""
    from .recurring import due_now
    now = (now or datetime.now(timezone.utc)).astimezone(TZ)
    if not DIGEST_HOUR <= now.hour < HOURS[1]:
        return 0
    today = now.date()
    key = f"recurring:{today.isoformat()}"
    sent = 0
    with db.pool.connection() as conn:
        bills = due_now(conn, today)   # заодно записывает автосписания
        auto = conn.execute("""SELECT l.amount, r.title FROM fin_ledger l JOIN fin_recurring r ON split_part(l.source_ref, ':', 2) = r.id::text
                               WHERE l.source='app' AND l.status='active' AND l.note LIKE 'Автосписание:%%'
                                 AND (l.op_date = %s OR (l.created_at AT TIME ZONE 'Asia/Almaty')::date = %s) ORDER BY l.id""", (today, today)).fetchall()
        if not bills and not auto:
            return 0
        heads = conn.execute("SELECT id, tg_id FROM people WHERE status='active' AND role_code='head' AND tg_id IS NOT NULL").fetchall()
        for h in heads:
            if conn.execute("SELECT 1 FROM notices WHERE person_id=%s AND key=%s", (h["id"], key)).fetchone():
                continue
            now_b = [b for b in bills if b["status"] == "today"]
            late = [b for b in bills if b["status"] == "overdue"]
            lines = ["💳 <b>Постоянные оплаты</b>"]
            if now_b:
                lines += ["Сегодня:"] + [f"• {b['title']} — {_fmt(b['amount'])}" for b in now_b]
            if late:
                lines += ["Просрочено:"] + [f"• {b['title']} — {_fmt(b['amount'])}, с {b['due'][8:10]}.{b['due'][5:7]}" for b in late]
            if bills:
                lines.append("Оплатите и нажмите «Оплачено» с чеком: Финансы → Деньги.")
            if auto:
                lines += ["Списано автоматически:"] + [f"• {a['title']} — {_fmt(float(a['amount']))}" for a in auto]
                lines.append("Не та сумма — отмените строку в «Деньгах» и внесите верную.")
            try:
                SEND(h["tg_id"], "\n".join(lines))
            except Exception as ex:
                print(f"head {h['id']}: telegram {ex}")
                continue
            conn.execute("INSERT INTO notices (person_id, key) VALUES (%s, %s) ON CONFLICT DO NOTHING", (h["id"], key))
            db.audit(conn, h["id"], "notify", data={"keys": [key], "bills": [b["id"] for b in bills]})
            sent += 1
    return sent


def head_approvals(now: datetime | None = None) -> int:
    """Траты отдела продаж на одобрение (HEAD 20.11): не по одной, а одной строкой утром — сколько ждёт и на какую сумму."""
    now = (now or datetime.now(timezone.utc)).astimezone(TZ)
    if not DIGEST_HOUR <= now.hour < HOURS[1]:
        return 0
    key = f"approvals:{now.date().isoformat()}"
    sent = 0
    with db.pool.connection() as conn:
        r = conn.execute("""SELECT count(*) AS n, coalesce(sum(amount),0) AS s, count(DISTINCT person_id) AS who FROM expenses
                            WHERE zone_code='sales' AND status='submitted'""").fetchone()
        if not r["n"]:
            return 0
        for h in conn.execute("SELECT id, tg_id FROM people WHERE status='active' AND role_code='head' AND tg_id IS NOT NULL").fetchall():
            if conn.execute("SELECT 1 FROM notices WHERE person_id=%s AND key=%s", (h["id"], key)).fetchone():
                continue
            who = f" от {r['who']} сотрудников" if r["who"] > 1 else ""
            try:
                SEND(h["tg_id"], f"💳 Траты отдела продаж ждут одобрения: {r['n']} на {_fmt(float(r['s']))}"
                                 f"{who}. Вкладка «Проверка».")
            except Exception as ex:  # noqa: BLE001
                print(f"head {h['id']}: telegram {ex}")
                continue
            conn.execute("INSERT INTO notices (person_id, key) VALUES (%s, %s) ON CONFLICT DO NOTHING", (h["id"], key))
            db.audit(conn, h["id"], "notify", data={"keys": [key], "n": r["n"]})
            sent += 1
    return sent


def design_wait_remind(now: datetime | None = None) -> int:
    """«Ждём клиента» в дизайне (HEAD 22.11): через 7 дней ожидания МОП сделки получает одно напоминание.
    МОП не нашёлся в приложении или без Telegram — напоминание HEAD."""
    from .design import WAIT_REMIND_DAYS
    now = (now or datetime.now(timezone.utc)).astimezone(TZ)
    if not HOURS[0] <= now.hour < HOURS[1]:
        return 0
    sent = 0
    with db.pool.connection() as conn:
        rows = conn.execute("""SELECT * FROM design_wait WHERE ended_at IS NULL AND reminded_at IS NULL
                               AND (started_at AT TIME ZONE 'Asia/Almaty')::date <= %s""",
                            (now.date() - timedelta(days=WAIT_REMIND_DAYS),)).fetchall()
        heads = conn.execute("SELECT id, tg_id FROM people WHERE status='active' AND role_code='head' AND tg_id IS NOT NULL ORDER BY id").fetchall()
        for w in rows:
            mop = conn.execute("SELECT id, tg_id FROM people WHERE status='active' AND tg_id IS NOT NULL AND bitrix_user_id=%s",
                               (w["mop_bx"],)).fetchone() if w["mop_bx"] else None
            to = [mop] if mop else heads[:1]
            days = (now.date() - w["started_at"].astimezone(TZ).date()).days
            text = (f"⏸ Дизайн ждёт клиента {days} дн: {_title({'id': w['deal_id'], 'title': w['title']})}.\n"
                    f"Причина: {w['reason']}.\nНапомни клиенту в Битриксе; ответил — дизайнер жмёт «Клиент ответил».")
            ok = False
            for r in to:
                try:
                    SEND(r["tg_id"], text)
                    ok = True
                except Exception as ex:  # noqa: BLE001
                    print(f"design wait {w['id']}: telegram {ex}")
            if ok:
                conn.execute("UPDATE design_wait SET reminded_at=now() WHERE id=%s", (w["id"],))
                db.audit(conn, to[0]["id"], "notify", "design_wait", w["id"], {"keys": [f"design_wait:{w['id']}"]})
                conn.commit()
                sent += 1
    return sent


def prod_remind(now: datetime | None = None) -> int:
    """HEAD 30.11 «какие рычаги давления для кураторов ГИП… Давай попробуем такую механику»: лестница куратору ГИП
    за продакшн — prodladder.run (сразу → повтор → HEAD → заморозка его смен на объекте). Ночью не пишем."""
    from . import prodladder
    now = (now or datetime.now(timezone.utc)).astimezone(TZ)
    if not HOURS[0] <= now.hour < HOURS[1]:
        return 0
    return prodladder.run(SEND, _title, now)


DESIGN_WAIT_EVERY = 3   # дней: как часто напоминать МОП про задание «ждём клиента»


def prod_nudges(now: datetime | None = None) -> int:
    """HEAD 01.12: забытая открытая смена — человеку; неоценённые смены и расходы — куратору вечером (prodnudge). Ночью не пишем."""
    from . import prodnudge
    now = (now or datetime.now(timezone.utc)).astimezone(TZ)
    if not HOURS[0] <= now.hour < HOURS[1]:
        return 0
    return (prodnudge.open_shifts(SEND, _title, now) + prodnudge.rate_wait(SEND, now)
            + prodnudge.handover_wait(SEND, now) + prodnudge.crew_self(SEND, now)   # 06.12
            + prodnudge.video_late(SEND, now))   # HEAD 12.12: «Забыл» видео — дошли до конца дня


def payday_remind(now: datetime | None = None) -> int:
    """HEAD 04.12 «с 1–5 числа полноценный отдел выплаты зарплат за предыдущий месяц» (payday). Ночью не пишем."""
    from . import payday
    from .prodnudge import _go
    now = (now or datetime.now(timezone.utc)).astimezone(TZ)
    if not HOURS[0] <= now.hour < HOURS[1]:
        return 0
    return payday.remind(SEND, _go, now)


def design_kpd_remind(now: datetime | None = None) -> int:
    """HEAD 05.12: сводка «КПД дизайна» за прошлый месяц — 1-го числа днём (designday)."""
    from . import designday
    from .prodnudge import _go
    now = (now or datetime.now(timezone.utc)).astimezone(TZ)
    if not HOURS[0] <= now.hour < HOURS[1]:
        return 0
    return designday.remind(SEND, _go, now)


def _dtask(t: dict) -> str:
    return f"{_title({'id': t['deal_id'], 'title': t['deal_title']})} · {t['title']}"


def crew_empty(now: datetime | None = None) -> int:
    """Команда не набрана (HEAD 30.11): объект в работе, людей на нём нет — куратору ГИП раз в день, пока не поставит."""
    from . import crewlimit
    now = (now or datetime.now(timezone.utc)).astimezone(TZ)
    if not HOURS[0] <= now.hour < HOURS[1]:
        return 0
    sent = 0
    with db.pool.connection() as conn:
        for o in crewlimit.no_crew(conn):
            key = f"crew_empty:{o['id']}:{now.date()}"
            plan = "".join([f" По норме {o['crew']} чел." if o["crew"] else "", f" Смен {o['shifts']:g}." if o["shifts"] else ""])
            for g in conn.execute("SELECT id, tg_id FROM people WHERE id = ANY(%s) AND status='active' AND tg_id IS NOT NULL", (o["gips"],)).fetchall():
                if conn.execute("SELECT 1 FROM notices WHERE person_id=%s AND key=%s", (g["id"], key)).fetchone():
                    continue
                try:
                    SEND(g["tg_id"], f"👥 {_title(o)}: команда не набрана.{plan} Поставь людей: «Проекты» → карточка проекта → «Команда». "
                                     "Саппорт начнёт смену только там, куда его поставили.")
                except Exception as ex:  # noqa: BLE001
                    print(f"crew_empty {o['id']}: telegram {ex}")
                    continue
                conn.execute("INSERT INTO notices (person_id, key) VALUES (%s, %s) ON CONFLICT DO NOTHING", (g["id"], key))
                sent += 1
    return sent


def design_deadlines(now: datetime | None = None) -> int:
    """Сроки заданий дизайнеров (HEAD 28.11 «чтобы соблюдались и ребятам были постоянные напоминания»).
    С 9:00 дизайнеру одно сообщение в день: просрочено / срок сегодня / срок завтра — пока задание не сдвинется.
    Задание без дизайнера — Главному дизайнеру. «Ждём клиента» — МОП (кто ставил задание) раз в 3 дня: дожать клиента."""
    from .designtasks import LATE_STAGES
    now = (now or datetime.now(timezone.utc)).astimezone(TZ)
    if not DIGEST_HOUR <= now.hour < HOURS[1]:
        return 0
    today = now.date()
    sent = 0
    with db.pool.connection() as conn:
        rows = conn.execute("""SELECT t.id, t.deal_id, t.deal_title, t.title, t.deadline, t.designer_id FROM design_tasks t
                               WHERE t.status='active' AND t.stage = ANY(%s) AND t.deadline <= %s ORDER BY t.deadline, t.id""",
                            (list(LATE_STAGES), today + timedelta(days=1))).fetchall()
        leads = conn.execute("SELECT id FROM people WHERE status='active' AND role_code='lead_designer' AND tg_id IS NOT NULL ORDER BY id").fetchall()
        by: dict = {}
        for t in rows:
            for pid in ([t["designer_id"]] if t["designer_id"] else [x["id"] for x in leads]):
                by.setdefault(pid, []).append(t)
        key = f"design_deadline:{today.isoformat()}"
        for pid, ts in by.items():
            pe = conn.execute("SELECT id, tg_id FROM people WHERE id=%s AND status='active' AND tg_id IS NOT NULL", (pid,)).fetchone()
            if not pe or conn.execute("SELECT 1 FROM notices WHERE person_id=%s AND key=%s", (pid, key)).fetchone():
                continue
            late = [t for t in ts if t["deadline"] < today]
            now_t = [t for t in ts if t["deadline"] == today]
            tom = [t for t in ts if t["deadline"] > today]
            lines = ["🎨 <b>Сроки по дизайну</b>"]
            if late:
                lines += ["Просрочено:"] + [f"• {_dtask(t)} — {(today - t['deadline']).days} дн." for t in late]
            if now_t:
                lines += ["Срок сегодня:"] + [f"• {_dtask(t)}" for t in now_t]
            if tom:
                lines += ["Срок завтра:"] + [f"• {_dtask(t)}" for t in tom]
            lines.append("Сдайте эскиз в задании. Не успеваете или ждёте клиента — смените стадию или срок, чтобы МОП это видел.")
            try:
                SEND(pe["tg_id"], "\n".join(lines))
            except Exception as ex:  # noqa: BLE001
                print(f"design deadline {pid}: telegram {ex}")
                continue
            conn.execute("INSERT INTO notices (person_id, key) VALUES (%s, %s) ON CONFLICT DO NOTHING", (pid, key))
            db.audit(conn, pid, "notify", data={"keys": [key], "tasks": [t["id"] for t in ts]})
            conn.commit()
            sent += 1
        # «Ждём клиента»: МОП раз в 3 дня, одним сообщением
        waits = conn.execute("""SELECT t.id, t.deal_id, t.deal_title, t.title, t.created_by,
                                       %s - (t.updated_at AT TIME ZONE 'Asia/Almaty')::date AS days
                                FROM design_tasks t WHERE t.status='active' AND t.stage='wait'
                                  AND %s - (t.updated_at AT TIME ZONE 'Asia/Almaty')::date >= %s ORDER BY t.updated_at""",
                             (today, today, DESIGN_WAIT_EVERY)).fetchall()
        by_mop: dict = {}
        for t in waits:
            k = f"design_task_wait:{t['id']}:{t['days'] // DESIGN_WAIT_EVERY}"
            if not conn.execute("SELECT 1 FROM notices WHERE person_id=%s AND key=%s", (t["created_by"], k)).fetchone():
                by_mop.setdefault(t["created_by"], []).append((k, t))
        for pid, items in by_mop.items():
            pe = conn.execute("SELECT id, tg_id FROM people WHERE id=%s AND status='active' AND tg_id IS NOT NULL", (pid,)).fetchone()
            if not pe:
                continue
            text = ("⏸ Дизайн ждёт клиента:\n" + "\n".join(f"• {_dtask(t)} — {t['days']} дн." for _, t in items[:15])
                    + (f"\n…и ещё {len(items) - 15}" if len(items) > 15 else "")
                    + "\nНапомните клиенту. Ответил — напишите дизайнеру в задании, он вернёт его в работу.")
            try:
                SEND(pe["tg_id"], text)
            except Exception as ex:  # noqa: BLE001
                print(f"design task wait {pid}: telegram {ex}")
                continue
            for k, _ in items:
                conn.execute("INSERT INTO notices (person_id, key) VALUES (%s, %s) ON CONFLICT DO NOTHING", (pid, k))
            db.audit(conn, pid, "notify", data={"keys": [k for k, _ in items]})
            conn.commit()
            sent += 1
    return sent


def app_bx_user() -> int | None:
    """Пользователь Битрикса, от которого пишет приложение: его номер — в адресе вебхука (/rest/<id>/<ключ>/)."""
    import re
    m = re.search(r"/rest/(\d+)/", settings.bitrix_webhook or "")
    return int(m.group(1)) if m else None


STAGE_HEAD_HOUR = 20   # HEAD — одна сводка за день вечером


def stage_outside(now: datetime | None = None) -> int:
    """Стадии двигаются только из приложения (HEAD 25.11 «давай делаем»): сделку перевели в Битриксе руками или роботом —
    событие в журнале, МОП сделки — одно сообщение со всеми своими сделками за проход, HEAD — одна сводка за день в 20:00.
    Первый проход только запоминает, что уже было (25.11 рассылка ушла по старым сменам, по одной — HEAD попросил так не делать).
    Сделку не трогаем: вернуть стадию решает человек."""
    app_user = app_bx_user()
    now = (now or datetime.now(timezone.utc)).astimezone(TZ)
    if not app_user:
        return 0
    rows = bx.read_all("crm.deal.list", {"filter": {"CATEGORY_ID": [0], ">=MOVED_TIME": (now - timedelta(days=2)).isoformat()},
                                         "select": ["ID", "TITLE", "STAGE_ID", "MOVED_TIME", "MOVED_BY_ID", "ASSIGNED_BY_ID"]}, fresh=True)
    rows = [d for d in rows if int(d.get("MOVED_BY_ID") or 0) not in (0, app_user) and not bx.is_test(d)]
    sent = 0
    with db.pool.connection() as conn:
        seen = {(r["entity_id"], r["at"]) for r in conn.execute(
            "SELECT entity_id, data->>'at' AS at FROM audit_log WHERE action='stage_outside' AND at > now() - interval '4 days'").fetchall()}
        started = conn.execute("SELECT 1 FROM audit_log WHERE action='stage_outside_start'").fetchone()
        new = [d for d in rows if (str(d["ID"]), str(d.get("MOVED_TIME"))) not in seen]
        names = {u["id"]: u["name"] for u in bx.users()} if new or started else {}
        st = bx.stages() if new or started else {}
        for d in new:
            db.audit(conn, None, "stage_outside", "deal", int(d["ID"]),
                     {"stage": d.get("STAGE_ID"), "by": int(d["MOVED_BY_ID"]), "mop": int(d.get("ASSIGNED_BY_ID") or 0),
                      "title": d.get("TITLE") or "", "at": str(d.get("MOVED_TIME")), "quiet": not started})
        if not started:
            db.audit(conn, None, "stage_outside_start", data={"known": len(new)})
            conn.commit()
            return 0
        conn.commit()

        def line(x: dict) -> str:
            stage = (st.get(x["stage"]) or {}).get("name") or x["stage"]
            return f"• {_title({'id': x['id'], 'title': x['title']})}: {names.get(x['by'], 'пользователь ' + str(x['by']))} → «{stage}»"

        tail = "\nСтадии двигаем в приложении — там проверка карточки и документов. Ошибочный переход верните в карточке сделки."
        if HOURS[0] <= now.hour < HOURS[1]:
            by_mop: dict = {}
            for d in new:
                by_mop.setdefault(int(d.get("ASSIGNED_BY_ID") or 0), []).append(
                    {"id": d["ID"], "title": d.get("TITLE"), "stage": d.get("STAGE_ID"), "by": int(d["MOVED_BY_ID"])})
            for bxid, items in by_mop.items():
                mop = conn.execute("SELECT id, tg_id FROM people WHERE status='active' AND tg_id IS NOT NULL AND bitrix_user_id=%s "
                                   "AND role_code IN ('mop', 'mop_vip')", (bxid,)).fetchone()
                if not mop:
                    continue
                try:
                    SEND(mop["tg_id"], "↪️ Стадию сменили в Битриксе, мимо приложения:\n" + "\n".join(line(x) for x in items[:10])
                         + (f"\n…и ещё {len(items) - 10}" if len(items) > 10 else "") + tail)
                    sent += 1
                except Exception as ex:  # noqa: BLE001
                    print(f"stage outside mop {bxid}: telegram {ex}")
        if now.hour >= STAGE_HEAD_HOUR:
            key = f"stage_outside_day:{now.date().isoformat()}"
            day = [dict(r["data"], id=r["entity_id"]) for r in conn.execute(
                """SELECT entity_id, data FROM audit_log WHERE action='stage_outside' AND data ? 'mop' AND NOT coalesce((data->>'quiet')::bool, false)
                   AND (at AT TIME ZONE 'Asia/Almaty')::date = %s ORDER BY id""", (now.date(),)).fetchall()]
            for h in conn.execute("SELECT id, tg_id FROM people WHERE status='active' AND role_code='head' AND tg_id IS NOT NULL").fetchall():
                if not day or conn.execute("SELECT 1 FROM notices WHERE person_id=%s AND key=%s", (h["id"], key)).fetchone():
                    continue
                try:
                    SEND(h["tg_id"], f"↪️ За день {len(day)} смен стадий в Битриксе мимо приложения:\n"
                         + "\n".join(line(x) for x in day[:15]) + (f"\n…и ещё {len(day) - 15}" if len(day) > 15 else ""))
                except Exception as ex:  # noqa: BLE001
                    print(f"stage outside head: telegram {ex}")
                    continue
                conn.execute("INSERT INTO notices (person_id, key) VALUES (%s, %s) ON CONFLICT DO NOTHING", (h["id"], key))
                sent += 1
    return sent

def main():
    if not settings.bot_token:
        print("ARTGAME_BOT_TOKEN не задан — пропуск")
        return
    db.open_pool()
    print(f"sent={run()}")
    try:
        print(f"recurring={head_recurring()}")
    except Exception as ex:  # noqa: BLE001 — не мешаем уведомлениям МОП
        print(f"recurring: {ex}")
    try:
        print(f"approvals={head_approvals()}")
    except Exception as ex:  # noqa: BLE001
        print(f"approvals: {ex}")
    try:
        print(f"design_wait={design_wait_remind()}")
    except Exception as ex:  # noqa: BLE001
        print(f"design_wait: {ex}")
    try:
        print(f"objects={mop_objects()['sent']}")
    except Exception as ex:  # noqa: BLE001
        print(f"objects: {ex}")
    try:   # HEAD 03.12: проверка фото-отчётов смен (повторы + Claude) — ⚠ куратору и HEAD в «Ждут оценки»
        from . import photocheck
        print(f"photo_check={photocheck.run()}")
    except Exception as ex:  # noqa: BLE001
        print(f"photo_check: {ex}")
    try:   # HEAD 05.12: проверка чеков расходов (сумма, дата, не чек, повтор, лимит такси) — ⚠ в «Проверке» и «К выплате»
        from . import receiptcheck
        print(f"receipt_check={receiptcheck.run()}")
    except Exception as ex:  # noqa: BLE001
        print(f"receipt_check: {ex}")
    try:   # HEAD 27.12: бот проверяет «Правки» — чек и фото обращения; остальное считается при открытии «Проверки»
        from . import appealcheck
        print(f"appeal_check={appealcheck.run()}")
    except Exception as ex:  # noqa: BLE001
        print(f"appeal_check: {ex}")
    try:   # маркетинг (HEAD 03.12): что сегодня выходит, сданные объекты для конвейера, бюджет ИИ 80 %
        from . import mktnotify
        print(f"mkt_daily={mktnotify.daily()} mkt_returns={mktnotify.flush_returns()}")
    except Exception as ex:  # noqa: BLE001
        print(f"mkt_daily: {ex}")
    try:   # «Площадки» (HEAD 03.12): «горит» по срокам объявлений и «Час площадок» в выбранное HEAD время
        from . import mktplaces
        print(f"places_hot={mktplaces.hot()} places_hour={mktplaces.hour_tick()}")
    except Exception as ex:  # noqa: BLE001
        print(f"places: {ex}")
    try:
        print(f"crew_empty={crew_empty()}")
    except Exception as ex:  # noqa: BLE001
        print(f"crew_empty: {ex}")
    try:
        print(f"design_deadlines={design_deadlines()}")
    except Exception as ex:  # noqa: BLE001
        print(f"design_deadlines: {ex}")
    try:
        print(f"prod_nudges={prod_nudges()}")
    except Exception as ex:  # noqa: BLE001
        print(f"prod_nudges: {ex}")
    try:   # HEAD 04.12: зарплата за прошлый месяц — 1-го, накануне срока и после срока
        print(f"payday={payday_remind()}")
    except Exception as ex:  # noqa: BLE001
        print(f"payday: {ex}")
    try:   # HEAD 24.12: одобренный аванс — плательщику (Дмитрий Яковлев) в бот, один раз
        from . import advances
        print(f"advance_payers={advances.notify_payers()}")
    except Exception as ex:  # noqa: BLE001
        print(f"advance_payers: {ex}")
    try:   # HEAD 22.12: сроки «Задач от HEAD» — за день и после срока
        from . import xtasks
        print(f"xtasks={xtasks.remind()}")
    except Exception as ex:  # noqa: BLE001
        print(f"xtasks: {ex}")
    try:   # HEAD 05.12: «КПД дизайна» за прошлый месяц — HEAD 1-го числа
        print(f"design_kpd={design_kpd_remind()}")
    except Exception as ex:  # noqa: BLE001
        print(f"design_kpd: {ex}")
    try:
        print(f"prod={prod_remind()}")
    except Exception as ex:  # noqa: BLE001
        print(f"prod: {ex}")
    try:   # HEAD 30.11 «Дозаписывай все»: один раз, дальше пишется сразу при каждом изменении
        from . import bxsync
        print(f"bx_backfill={bxsync.backfill_once(SEND)}")
    except Exception as ex:  # noqa: BLE001
        print(f"bx_backfill: {ex}")
    try:   # HEAD 15.12: праздник — время сбора и «адрес в приложении» всем приглашённым, когда открылся адрес
        from . import party
        print(f"party={party.bot_tick(SEND)}")
    except Exception as ex:  # noqa: BLE001
        print(f"party: {ex}")
    try:
        print(f"stage_outside={stage_outside()}")
    except Exception as ex:  # noqa: BLE001
        print(f"stage_outside: {ex}")


if __name__ == "__main__":
    main()
