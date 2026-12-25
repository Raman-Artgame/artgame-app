"""Отзывы клиентов ботом после сдачи (HEAD 03.12.2026: «всё утверждаем»).

HEAD закрыл сделку (closing) → через DAYS дня МОП сделки получает в бот готовую просьбу об отзыве с кнопками
«📩 Отправить клиенту» и «Не надо». Отправка — от имени МОП в открытую линию Битрикса (как «Ответ клиенту», HEAD 30.11),
клиенту — в тот же WhatsApp или Instagram. Сами клиенту без кнопки МОП не пишем.
Клиент ответил (текст, фото, видео) → бот продаж кладёт ответ сюда, маркетинг (руководитель и SMM) получает его в бот,
а в конвейере объекта пункт «Отзыв клиента» показывает текст. Разрешение на показ объекта маркетинг отмечает в карточке.
"""
from datetime import date, timedelta

from . import db, notify

DAYS = 2
TEXT = ("Здравствуйте{name}! Это ARTGAME. Спасибо, что доверили нам «{title}». Нам важно ваше мнение: напишите пару слов "
        "о работе художников, а если не против — пришлите фото или короткое видео в пространстве. "
        "И подскажите, можно ли показать объект в нашем Instagram? Ответьте прямо здесь.")


def on_close(conn, deal_id: int, title: str, mop_id: int | None, today: date | None = None) -> None:
    conn.execute("""INSERT INTO mkt_review_ask (deal_id, title, mop_id, ask_on) VALUES (%s,%s,%s,%s) ON CONFLICT (deal_id) DO NOTHING""",
                 (deal_id, title or "", mop_id, (today or date.today()) + timedelta(days=DAYS)))


REVIEW_MAPS = ("2gis", "google_maps")   # куда просим отзыв (HEAD 07.12): ссылки — из «Площадок», карточки «Карты»


def map_links(conn, deal_id: int) -> list[tuple[str, str]]:
    """Ссылки на наши карточки 2ГИС и Google для отзыва: из «Площадки → Карты» (активные), сначала город сделки.
    Нет карточки в «Площадках» — ссылки нет (не выдумываем)."""
    city = (conn.execute("SELECT city FROM objects WHERE id=%s", (deal_id,)).fetchone() or {}).get("city") or ""
    rows = conn.execute("""SELECT l.platform, p.title, l.url, l.city FROM mkt_listings l JOIN mkt_platforms p ON p.key=l.platform
                           WHERE l.platform = ANY(%s) AND l.status='active' AND l.url LIKE 'http%%'
                           ORDER BY lower(coalesce(l.city,'')) = lower(%s) DESC, l.city IS NULL DESC, l.id""",
                        (list(REVIEW_MAPS), city)).fetchall()
    out, seen = [], set()
    for r in rows:
        if r["platform"] not in seen:
            seen.add(r["platform"]); out.append((r["title"], r["url"]))
    return out


def text_for(conn, deal_id: int, title: str) -> str:
    t = TEXT.format(name="", title=title or f"№ {deal_id}")
    links = map_links(conn, deal_id)
    if links:
        t += "\n\nА если не сложно — оставьте пару слов на картах, это очень помогает нам:\n" + "\n".join(f"{n}: {u}" for n, u in links)
    return t


def daily(today: date | None = None) -> int:
    """Утром: МОП — карточки «Попросим отзыв?» по сделкам, закрытым DAYS дня назад."""
    today, sent = today or date.today(), 0
    with db.pool.connection() as conn, conn.transaction():
        rows = conn.execute("""SELECT r.*, pe.tg_id FROM mkt_review_ask r LEFT JOIN people pe ON pe.id=r.mop_id AND pe.status='active'
                               WHERE r.status='wait' AND r.ask_on <= %s FOR UPDATE OF r""", (today,)).fetchall()
        for r in rows:
            if not r["tg_id"]:
                conn.execute("UPDATE mkt_review_ask SET status='fail', note='у МОП нет Telegram' WHERE deal_id=%s", (r["deal_id"],))
                continue
            text = text_for(conn, r["deal_id"], r["title"])
            try:
                notify.SEND(r["tg_id"], f"⭐ Сделка № {r['deal_id']} «{r['title']}» закрыта. Попросим отзыв у клиента?\n\nТекст:\n{text}",
                            [[{"text": "📩 Отправить клиенту", "callback_data": f"rv_s_{r['deal_id']}"},
                              {"text": "Не надо", "callback_data": f"rv_n_{r['deal_id']}"}]])
            except Exception as ex:  # noqa: BLE001
                print("mktreview:", str(ex)[:120])
                continue
            conn.execute("UPDATE mkt_review_ask SET status='asked', text=%s WHERE deal_id=%s", (text, r["deal_id"]))
            sent += 1
    return sent


SEND = None   # тесты подменяют: fn(person, deal_id, text)


def _send(person: dict, deal_id: int, text: str) -> None:
    from .replydraft import SendIn, api_send
    api_send("deal", deal_id, SendIn(text=text), person)


def on_button(chat_id: int, data: str):
    if not (data or "").startswith(("rv_s_", "rv_n_")) or not data[5:].isdigit():
        return None
    deal_id, send = int(data[5:]), data.startswith("rv_s_")
    with db.pool.connection() as conn:
        me = conn.execute("SELECT * FROM people WHERE tg_id=%s AND status='active'", (chat_id,)).fetchone()
        r = conn.execute("SELECT * FROM mkt_review_ask WHERE deal_id=%s", (deal_id,)).fetchone()
    if not me or not r or (r["mop_id"] != me["id"] and me["role_code"] != "head"):
        return ("Это не ваша сделка", None)
    if r["status"] != "asked":
        return ("Уже сделано", None)
    if not send:
        with db.pool.connection() as conn:
            conn.execute("UPDATE mkt_review_ask SET status='skip', note=%s WHERE deal_id=%s", (f"не надо: {me['full_name']}", deal_id))
        return ("Хорошо, не просим", None)
    try:
        (SEND or _send)(me, deal_id, r["text"])
    except Exception as ex:  # noqa: BLE001 — нет переписки, отправка выключена, Битрикс не принял
        msg = getattr(ex, "detail", None) or str(ex)
        return (f"Не отправилось: {str(msg)[:120]}. Скопируйте текст и отправьте сами", None)
    with db.pool.connection() as conn:
        conn.execute("UPDATE mkt_review_ask SET status='sent', sent_at=now() WHERE deal_id=%s", (deal_id,))
        db.audit(conn, me["id"], "mkt_review_ask", "deal", deal_id, {})
    return ("Отправлено ✅ Ответ клиента придёт маркетингу", None)


def on_dialog(conn, d: dict, msgs: list) -> bool:
    """Бот продаж: клиент ответил после просьбы — сохраняем отзыв, маркетингу в бот."""
    if d.get("entity") != "deal":
        return False
    r = conn.execute("SELECT * FROM mkt_review_ask WHERE deal_id=%s AND status='sent'", (d["eid"],)).fetchone()
    if not r or not r["sent_at"]:
        return False
    after = [m for m in msgs if m["who"] == "client" and m.get("at") and m["at"] > r["sent_at"]]
    if not after:
        return False
    text = "\n".join(m["text"] for m in after if m.get("text"))[:3000]
    files = sum(len(m.get("files") or []) for m in after)
    conn.execute("UPDATE mkt_review_ask SET status='got', answer=%s, files=%s, answer_at=now() WHERE deal_id=%s", (text, files, d["eid"]))
    who = conn.execute("""SELECT tg_id FROM people WHERE status='active' AND tg_id IS NOT NULL
                          AND role_code='marketer' AND mkt_job IN ('lead','smm')""").fetchall()
    for w in who:
        try:
            notify.SEND(w["tg_id"], f"⭐ Отзыв клиента по № {d['eid']} «{r['title']}»:\n{text or '(без текста)'}"
                                    + (f"\n📎 файлов: {files} — в переписке сделки" if files else "")
                                    + "\nРазрешение на показ проверь в ответе и отметь в карточке объекта.")
        except Exception:  # noqa: BLE001
            pass
    return True


def for_objects(conn, ids: list[int]) -> dict:
    if not ids:
        return {}
    return {r["deal_id"]: r for r in conn.execute(
        "SELECT deal_id, status, answer, files, answer_at FROM mkt_review_ask WHERE deal_id = ANY(%s)", (ids,))}


