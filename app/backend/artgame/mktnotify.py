"""Уведомления маркетингу в бот (HEAD 03.12.2026: «всё утверждаем»; память: всё, что ждёт HEAD, — кнопками).

Сразу:
  • публикация ушла HEAD → HEAD карточка с кнопкой «✅ Утверждаю» (вернуть с причиной — в приложении, кнопка «Открыть»);
  • первая проверка → руководителю отдела (Кристине);
  • HEAD утвердил или вернул → автору, с причиной;
  • вышло (руками или само по Instagram) → автору;
  • по кодовому слову пришла заявка → автору публикации и руководителю отдела.
Утром (notify, 9:00 Астаны), один раз в день:
  • автору (кроме HEAD) — что сегодня выходит из утверждённого;
  • SMM и руководителю — сданные объекты для конвейера «объект → контент»;
  • МОП — «Попросим отзыв?» по сделкам, закрытым 2 дня назад (mktreview);
  • HEAD — когда бюджет ИИ маркетинга потрачен на 80 % (раз в месяц).
"""
from datetime import datetime, timezone

import re

from . import db, notify
from .config import settings

TZ = notify.TZ


def _app_row() -> list:
    return [{"text": "Открыть приложение", "web_app": {"url": settings.public_origin.rstrip("/") + "/"}}]


def _send(tg, text, rows=None) -> bool:
    if not tg:
        return False
    try:
        notify.SEND(tg, text, rows)
        return True
    except Exception as ex:  # noqa: BLE001 — уведомление не должно ломать действие
        print("mktnotify:", str(ex)[:120])
        return False


def _once(conn, person_id: int, key: str) -> bool:
    """True — ещё не слали (и теперь отмечено)."""
    r = conn.execute("INSERT INTO notices (person_id, key) VALUES (%s,%s) ON CONFLICT DO NOTHING RETURNING person_id", (person_id, key)).fetchone()
    return bool(r)


def _people(conn, sql: str, args=()) -> list:
    return conn.execute("SELECT id, full_name, tg_id FROM people WHERE status='active' AND tg_id IS NOT NULL AND " + sql, args).fetchall()


def _when(d) -> str:
    return d.strftime("%d.%m") if d else "без даты"


def on_move(post_id: int, to: str, by: dict, note: str | None = None) -> int:
    """Публикация сменила шаг (marketing._move)."""
    sent = 0
    with db.pool.connection() as conn:
        r = conn.execute("""SELECT m.*, a.tg_id AS author_tg, a.full_name AS author, a.role_code AS author_role FROM mkt_posts m JOIN people a ON a.id=m.author_id
                            WHERE m.id=%s""", (post_id,)).fetchone()
        if not r:
            return 0
        t = f"«{r['title']}» ({_when(r['plan_date'])})"
        if to == "pending":
            rows = [[{"text": "✅ Утверждаю", "callback_data": f"mp_ok_{post_id}"}], _app_row()]
            for h in _people(conn, "role_code='head'"):
                sent += _send(h["tg_id"], f"📣 На утверждение: {t}, автор {r['author']}.\n{(r['caption'] or '')[:300]}\n"
                                          "Вернуть с причиной — в приложении, «Маркетинг» → «На утверждение».", rows)
        elif to == "check":
            for x in _people(conn, "role_code='marketer' AND mkt_job='lead'"):
                sent += _send(x["tg_id"], f"🔎 На проверку: {t}, автор {r['author']}. «Маркетинг» → «Проверка».", [_app_row()])
        elif to == "rejected":
            why = note or r["review_note"] or "без причины"
            if r.get("agent") and re.search(r"фот|картин|кадр|снимк", why, re.I) and r.get("file_ids"):
                # HEAD 07.12: «фотки стрем», «фото и текст не сходятся» — эти кадры агенту больше не брать
                conn.execute("""UPDATE files SET ai_tags = coalesce(ai_tags, '{}'::jsonb) || jsonb_build_object('beauty', 0, 'beauty_why', %s::text)
                                WHERE id = ANY(%s)""", ("HEAD вернул пост: " + why[:120], list(r["file_ids"])))
            # HEAD 07.12 «зачем мне столько сообщений»: о своём же возврате не пишем; автору — одним сообщением пачкой (flush_returns)
            if r["author_id"] != by.get("id") and r["author_tg"] and r["author_tg"] != by.get("tg_id") and r["author_role"] != "head":
                conn.execute("INSERT INTO mkt_ret_queue (tg_id, line) VALUES (%s, %s)", (r["author_tg"], f"• {t} — {by.get('full_name') or 'HEAD'}: {why}"))
        elif to == "approved" and r["author_id"] != by.get("id") and r["author_role"] != "head" and r["author_tg"] != by.get("tg_id"):
            sent += _send(r["author_tg"], f"✅ Утверждено: {t} — утвердил(а) {by.get('full_name') or 'HEAD'}. Выкладывай в срок.")
        elif to == "published" and r["author_id"] != by.get("id") and r["author_role"] != "head" and r["author_tg"] != by.get("tg_id"):
            sent += _send(r["author_tg"], f"🚀 Вышло: {t}" + (f"\n{r['url']}" if r["url"] else ""))
    return sent


def flush_returns(min_age_min: int = 3) -> int:
    """Возвраты пачкой: HEAD разбирает подряд — автору одно сообщение, когда HEAD закончил (3 мин тишины)."""
    sent = 0
    with db.pool.connection() as conn:
        tgs = [x["tg_id"] for x in conn.execute("""SELECT tg_id FROM mkt_ret_queue GROUP BY tg_id
                                                  HAVING max(at) < now() - make_interval(mins => %s)""", (min_age_min,))]
        for tg in tgs:
            lines = [x["line"] for x in conn.execute("DELETE FROM mkt_ret_queue WHERE tg_id=%s RETURNING line, at", (tg,)).fetchall()]
            if lines:
                head = f"↩ Вернули {len(lines)} публикаци{'ю' if len(lines) == 1 else 'и' if len(lines) < 5 else 'й'}:\n"
                sent += _send(tg, head + "\n".join(lines[:15]) + (f"\n…и ещё {len(lines) - 15}" if len(lines) > 15 else ""), [_app_row()])
    return sent


def on_lead(post_id: int, code: str, channel: str) -> int:
    sent = 0
    with db.pool.connection() as conn:
        r = conn.execute("SELECT m.title, m.author_id FROM mkt_posts m WHERE m.id=%s", (post_id,)).fetchone()
        if not r:
            return 0
        n = conn.execute("SELECT count(*) AS n FROM mkt_lead_src WHERE post_id=%s", (post_id,)).fetchone()["n"]
        who = _people(conn, "(id=%s OR (role_code='marketer' AND mkt_job='lead'))", (r["author_id"],))
    for x in who:
        sent += _send(x["tg_id"], f"🔑 По слову «{code}» пришла заявка ({channel or 'чат'}): «{r['title']}». Всего по ней: {n}.")
    return sent


def on_button(chat_id: int, data: str):
    """«✅ Утверждаю» из бота — то же, что кнопка в приложении."""
    if not (data or "").startswith("mp_ok_") or not data[6:].isdigit():
        return None
    from fastapi import HTTPException

    from .marketing import ReviewIn, post_review
    with db.pool.connection() as conn:
        me = conn.execute("SELECT * FROM people WHERE tg_id=%s AND status='active'", (chat_id,)).fetchone()
    if not me or me["role_code"] != "head":
        return ("Утверждает только HEAD", None)
    try:
        post_review(int(data[6:]), ReviewIn(approve=True), me)
    except HTTPException as e:
        return ("Уже не на утверждении" if e.status_code == 409 else str(e.detail)[:150], None)
    return ("Утверждено ✅", None)


def daily(now: datetime | None = None) -> int:
    """Утренние напоминания маркетингу (из notify.main, раз в день после 9:00)."""
    now = (now or datetime.now(timezone.utc)).astimezone(TZ)
    if not notify.DIGEST_HOUR <= now.hour < notify.HOURS[1]:
        return 0
    today, sent = now.date(), 0
    from . import mktbudget
    with db.pool.connection() as conn:
        # 1. автору — что сегодня выходит. HEAD не пишем (29.12): он числится автором постов агентов (Threads, TikTok), они выходят сами;
        #    невышедшее видно в «Маркетинге» → календарь («Просрочено»)
        due = conn.execute("""SELECT m.author_id, string_agg('«' || m.title || '»', ', ' ORDER BY m.id) AS t, count(*) AS n
                              FROM mkt_posts m JOIN people a ON a.id=m.author_id
                              WHERE m.status='approved' AND m.plan_date=%s AND a.role_code IS DISTINCT FROM 'head' GROUP BY 1""", (today,)).fetchall()
        for d in due:
            for x in _people(conn, "id=%s", (d["author_id"],)):
                if _once(conn, x["id"], f"mkt_due:{today}"):
                    sent += _send(x["tg_id"], f"📅 Сегодня выходит: {d['t']}. Instagram отметится «Вышло» сам ночью; другие площадки — нажми «Вышло» со ссылкой.")
        # 2. конвейер: сданные объекты
        objs = conn.execute("""SELECT id, title, city FROM objects WHERE done_on >= %s::date - 2 AND done_on <= %s
                               AND publish_ok IS DISTINCT FROM false ORDER BY id""", (today, today)).fetchall()
        if objs:
            for x in _people(conn, "role_code='marketer' AND mkt_job IN ('lead','smm')"):
                new = [o for o in objs if _once(conn, x["id"], f"mkt_conv:{o['id']}")]
                if new:
                    sent += _send(x["tg_id"], "🏁 Сдали объект — из одной съёмки 5–8 публикаций: " + "; ".join(f"№{o['id']} {o['title']}, {o['city'] or ''}" for o in new)
                                  + ". «Контент-план» → «С объектов: что выложить».")
        # 3. отзывы: МОП — «Попросим отзыв?» по сделкам, закрытым 2 дня назад
        from . import mktreview
        sent += mktreview.daily(today)
        # 3. HEAD — бюджет ИИ на 80 %
        b = mktbudget.state(conn)
        if b["budget"] and b["spent"] >= b["budget"] * 0.8:
            for h in _people(conn, "role_code='head'"):
                if _once(conn, h["id"], f"mkt_budget80:{today:%Y-%m}"):
                    sent += _send(h["tg_id"], f"🤖 ИИ маркетинга: потрачено {b['spent']} из {b['budget']:g} $ за месяц. Кончится — кнопки ИИ ждут 1-го числа. "
                                              "Поднять лимит — ключ ai.budget.marketing в «Значениях».")
    return sent


def on_idea(idea_id: int, to: str, by: dict, note: str | None = None) -> int:
    """Сценарий (HEAD 22.12: ТЗ агентства — в приложении): ушёл HEAD → HEAD; HEAD решил → автору."""
    sent = 0
    try:
        with db.pool.connection() as conn:
            r = conn.execute("""SELECT i.*, a.tg_id AS author_tg, a.full_name AS author, o.title AS object_title FROM mkt_ideas i
                                JOIN people a ON a.id=i.author_id LEFT JOIN objects o ON o.id=i.object_id WHERE i.id=%s""", (idea_id,)).fetchone()
            if not r:
                return 0
            t = f"«{r['title']}»" + (f" ({r['object_title']})" if r["object_title"] else "")
            if to == "pending":
                for h in _people(conn, "role_code='head'"):
                    sent += _send(h["tg_id"], f"🎬 Сценарий на утверждение: {t}, автор {r['author']}."
                                              + (f"\nТЗ: {r['doc_url']}" if r["doc_url"] else "")
                                              + "\n«Маркетинг» → «На утверждение»: «Утверждаю» или «Вернуть» с правкой.", [_app_row()])
            elif r["author_id"] != by.get("id") and r["author_tg"]:
                txt = (f"✅ HEAD утвердил сценарий {t}. Дальше: «Идеи» → «В съёмку» → дата — ГИП объекта подтвердит." if to == "approved"
                       else f"↩️ HEAD вернул сценарий {t}: {note or 'без причины'}. Поправь в «Идеях» и отправь снова.")
                sent += _send(r["author_tg"], txt, [_app_row()])
    except Exception as ex:  # noqa: BLE001 — уведомление не ломает утверждение
        print("mktnotify idea:", str(ex)[:120])
    return sent


def on_pack(shoot_id: int, idea_ids: list[int], by: dict) -> int:
    """Съёмка с ТЗ и сценариями (HEAD 22.12): HEAD — одно сообщение на всю пачку."""
    sent = 0
    try:
        with db.pool.connection() as conn:
            s = conn.execute("""SELECT s.title, s.shoot_date, s.at_time, s.doc_url, o.title AS object_title FROM mkt_shoots s
                                LEFT JOIN objects o ON o.id=s.object_id WHERE s.id=%s""", (shoot_id,)).fetchone()
            titles = [r["title"] for r in conn.execute("SELECT title FROM mkt_ideas WHERE id = ANY(%s) ORDER BY id", (idea_ids,))]
            if not s or not titles:
                return 0
            txt = (f"🎬 {by.get('full_name') or 'Маркетинг'}: съёмка «{s['object_title'] or s['title']}» {s['shoot_date']:%d.%m}"
                   f"{' ' + s['at_time'] if s['at_time'] else ''}. На утверждение: " + "; ".join(f"«{t}»" for t in titles)
                   + (f"\nТЗ: {s['doc_url']}" if s["doc_url"] else "")
                   + "\nДату подтверждает Куратор ГИП. Тебе — «Маркетинг» → «На утверждение».")
            for h in _people(conn, "role_code='head'"):
                sent += _send(h["tg_id"], txt, [_app_row()])
    except Exception as ex:  # noqa: BLE001
        print("mktnotify pack:", str(ex)[:120])
    return sent
