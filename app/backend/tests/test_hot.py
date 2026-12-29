"""«Горящие» (HEAD 03.12): клиент реально ждёт — карточка с кнопками, повтор до ответа человека, «Беру» — ответственный в Битриксе."""
import pytest

from artgame import hot
from artgame import salesbot as sb
from test_salesbot import V, WZ, hist, t


@pytest.fixture
def tg(client, monkeypatch):
    from artgame import bxw, db, tgbot
    from artgame.config import settings
    with db.pool.connection() as c:
        c.execute("INSERT INTO people (tg_id, full_name, role_code, status) VALUES (1000, 'HEAD', 'head', 'active') ON CONFLICT (tg_id) DO NOTHING")
        c.execute("INSERT INTO people (tg_id, full_name, role_code, status, bitrix_user_id) VALUES (6000, 'Ануар', 'mop', 'active', 4565)")
        c.execute("INSERT INTO people (tg_id, full_name, role_code, status, bitrix_user_id) VALUES (6001, 'Анна', 'mop', 'active', 15)")
    calls, bx = [], []
    seq = iter(range(100, 10000))

    def fake(method, **kw):
        calls.append((method, kw))
        return {"message_id": next(seq)} if method == "sendMessage" else True
    monkeypatch.setattr(tgbot, "CALL", fake)
    monkeypatch.setattr(settings, "bitrix_webhook", "https://artgame.bitrix24.kz/rest/1/y")
    monkeypatch.setattr(bxw, "CALL", lambda m, p: bx.append((m, p)) or {"result": True})
    from artgame import bx as bxr
    monkeypatch.setattr(bxr, "read", lambda m, p, **k: {"result": {"ID": p["id"], "ASSIGNED_BY_ID": OWNER.get(p["id"], "4565")}})
    return calls, bx


OWNER = {}


def run(h, now, sid=8313, eid=6809, bx_user=4565):
    from artgame import db
    with db.pool.connection() as c:
        return hot.run(c, [{"sid": sid, "entity": "lead", "eid": eid, "bx_user": bx_user}], {sid: h}, V, now)


def sends(calls, since=0):
    return [kw["chat_id"] for m, kw in calls[since:] if m == "sendMessage"]


def test_client_waits_until_human_answers(tg):
    """Светлана 01.12: клиентка ответила «Астана», дальше никто. Карточка висит и повторяется, пока человек не ответил."""
    calls, bx = tg
    base = [("system", WZ, t(30, 12)), ("client", "Сколько стоит картина 100×140?", t(30, 12))]
    h = hist(base)
    assert run(h, t(30, 12, 5)) == {"open": 0, "answered": 0, "owner": 0, "sent": 0}          # ещё 10 минут не прошло
    r = run(h, t(30, 12, 11))
    assert r["open"] == 1 and sends(calls) == [6000]                                # ответственному (Ануар)
    m, kw = [x for x in calls if x[0] == "sendMessage"][-1]
    assert "Клиент ждёт 11 мин" in kw["text"] and "картина 100×140" in kw["text"]
    btn = [b["callback_data"] for row in kw["reply_markup"]["inline_keyboard"] for b in row if "callback_data" in b]
    assert btn == ["hw_t_8313", "hw_s_8313"]
    assert run(h, t(30, 12, 15))["sent"] == 0
    n = len(calls)
    assert run(h, t(30, 12, 21))["sent"] == 1                                        # 10 мин — старую убрали, новая внизу
    assert [x[0] for x in calls[n:]] == ["deleteMessage", "sendMessage"]
    n = len(calls)
    assert run(h, t(30, 12, 31))["sent"] == 2 and sorted(sends(calls, n)) == [6000, 6001]   # 30 мин — всем МОП
    # Анна жмёт «Беру»: ответственная в Битриксе, у Ануара карточка «Взяла Анна»
    from artgame import db
    n = len(calls)
    with db.pool.connection() as c:
        anna = dict(c.execute("SELECT * FROM people WHERE tg_id=6001").fetchone())
        msg = hot.take(c, 8313, anna, t(30, 12, 32))
        assert "Взяли" in msg
        assert hot.take(c, 8313, dict(c.execute("SELECT * FROM people WHERE tg_id=6000").fetchone()), t(30, 12, 33)) == "Уже взял(а) Анна"
    assert bx == [("crm.lead.update", {"id": 6809, "fields": {"ASSIGNED_BY_ID": 15}})]
    edits = {kw["chat_id"]: kw for m, kw in calls[n:] if m == "editMessageText"}
    assert "Взял(а) Анна" in edits[6000]["text"] and "reply_markup" not in edits[6000]
    assert "Взял(а) Анна — ответьте" in edits[6001]["text"] and edits[6001]["reply_markup"]
    assert run(h, t(30, 12, 40))["sent"] == 0                                        # взяла — 15 минут не трогаем
    n = len(calls)
    assert run(h, t(30, 12, 48))["sent"] == 1 and sends(calls, n) == [6001]          # не ответила — снова только ей
    # ответила из Битрикса — карточка закрывается
    h2 = hist(base + [("mop", "=== Исходящее сообщение, автор: Битрикс24 (Тарапата  Анна) ===\nЗдравствуйте! 155 000 тг", t(30, 12, 50))])
    n = len(calls)
    assert run(h2, t(30, 12, 51))["answered"] == 1
    closed = [kw for m, kw in calls[n:] if m == "editMessageText"]
    assert closed and all("Ответил(а) Тарапата Анна через 50 мин" in kw["text"] for kw in closed)
    assert run(h2, t(30, 13, 30)) == {"open": 0, "answered": 0, "owner": 0, "sent": 0}


def test_bot_led_night_nobody_took(tg):
    """Лид 6783: ночью вёл бот, последним писал бот, человек не заходил — горит через 30 мин от начала дня."""
    from artgame import db
    calls, bx = tg
    with db.pool.connection() as c:
        c.execute("INSERT INTO salesbot_msgs (session_id, sent_at, text, sent) VALUES (8283, %s, 'Пришлите фото стены', true)", (t(30, 7, 27),))
    h = hist([("system", WZ, t(30, 6, 35)), ("client", "Помогите подобрать идеи", t(30, 6, 35)),
              ("mop", "Пришлите фото стены", t(30, 7, 27))])
    assert run(h, t(30, 10, 20), sid=8283, eid=6783, bx_user=15)["open"] == 0
    r = run(h, t(30, 10, 31), sid=8283, eid=6783, bx_user=15)
    assert r["open"] == 1 and sends(calls) == [6001]                                 # ответственная — Анна
    assert "Последним писал бот" in [kw for m, kw in calls if m == "sendMessage"][-1]["text"]
    assert run(h, t(30, 6, 40), sid=8283, eid=6783, bx_user=15)["sent"] == 0         # ночью карточки не шлём


def test_repeat_cap(tg):
    """HEAD 23.12: не больше трёх карточек каждому МОП, дальше тишина; HEAD по каждому клиенту не пишем (29.12)."""
    from datetime import timedelta
    from artgame import db
    calls, bx = tg
    with db.pool.connection() as c:   # роль head есть не только у HEAD — им не пишем
        c.execute("INSERT INTO people (tg_id, full_name, role_code, status) VALUES (1001, 'Второй', 'head', 'active')")
    base = [("system", WZ, t(30, 12)), ("client", "Здравствуйте", t(30, 12))]
    h = hist(base)
    for k in range(11, 200, 2):
        run(h, t(30, 12) + timedelta(minutes=k))
    got = sends(calls)
    assert (got.count(6000), got.count(6001), got.count(1000), got.count(1001)) == (3, 3, 0, 0)
    live = [kw["message_id"] for m, kw in calls if m == "deleteMessage"]
    assert len(live) == 4                                                            # последние карточки у МОП остались в чате
    # «Через 15 мин» нажал сам — напоминание приходит и сверх трёх
    n = len(calls)
    with db.pool.connection() as c:
        anuar = dict(c.execute("SELECT * FROM people WHERE tg_id=6000").fetchone())
        hot.snooze(c, 8313, anuar, t(30, 15, 30), V)
    for k in range(0, 100, 5):
        run(h, t(30, 15, 46) + timedelta(minutes=k))
    assert sends(calls, n).count(6000) == 1 and 1000 not in sends(calls, n)
    # ответили — новое ожидание считается заново
    h2 = hist(base + [("mop", "=== Исходящее сообщение, автор: Битрикс24 (Тарапата  Анна) ===\nЗдравствуйте!", t(30, 17, 30))])
    assert run(h2, t(30, 17, 31))["answered"] == 1
    n = len(calls)
    h3 = hist(base + [("mop", "=== Исходящее сообщение, автор: Битрикс24 (Тарапата  Анна) ===\nЗдравствуйте!", t(30, 17, 30)),
                      ("client", "А сколько стоит?", t(30, 17, 32))])
    assert run(h3, t(30, 17, 45))["sent"] >= 1 and 1000 not in sends(calls, n)


def test_repeat_cap_new_day(tg):
    """24.12: клиент ждёт со вчера — утром счёт заново: до трёх каждому МОП; ночью тишина."""
    from datetime import timedelta
    calls, bx = tg
    from artgame import db
    with db.pool.connection() as c:
        c.execute("DELETE FROM people WHERE tg_id=6001")
    h = hist([("system", WZ, t(30, 15)), ("client", "Здравствуйте", t(30, 15))])
    for k in range(0, 24 * 60, 5):
        run(h, t(30, 15) + timedelta(minutes=k))
    assert sends(calls) == [6000, 6000, 6000] * 2


def test_taker_silent(tg):
    """Взяла и молчит: три напоминания ей."""
    from datetime import timedelta
    from artgame import db
    calls, bx = tg
    h = hist([("system", WZ, t(30, 12)), ("client", "Здравствуйте", t(30, 12))])
    run(h, t(30, 12, 11))
    with db.pool.connection() as c:
        hot.take(c, 8313, dict(c.execute("SELECT * FROM people WHERE tg_id=6001").fetchone()), t(30, 12, 12))
    n = len(calls)
    for k in range(13, 200, 2):
        run(h, t(30, 12) + timedelta(minutes=k))
    assert sends(calls, n) == [6001, 6001, 6001]


def test_snooze_button(tg):
    from artgame import db
    calls, bx = tg
    h = hist([("system", WZ, t(30, 12)), ("client", "Здравствуйте", t(30, 12))])
    run(h, t(30, 12, 11))
    with db.pool.connection() as c:
        anuar = dict(c.execute("SELECT * FROM people WHERE tg_id=6000").fetchone())
        assert hot.snooze(c, 8313, anuar, t(30, 12, 12), V).startswith("Напомню в 12:27")
    assert run(h, t(30, 12, 25))["sent"] == 0
    assert run(h, t(30, 12, 28))["sent"] >= 1


def test_api_hot_list(tg, client):
    from conftest import make_init_data  # noqa: F401 — авторизация как в других тестах API
    h = hist([("system", WZ, t(30, 12)), ("client", "Здравствуйте", t(30, 12))])
    run(h, t(30, 12, 11))
    from artgame import db
    with db.pool.connection() as c:
        n = c.execute("SELECT count(*) AS n FROM hot_waits WHERE answered_at IS NULL").fetchone()["n"]
    assert n == 1


def test_lead_follows_queue_until_answered(tg):
    """Лид 6871 (03.12): робот поставил Анну, линия по очереди отдала диалог Ануару. Ответственный = получатель диалога."""
    calls, bx = tg
    OWNER[6871] = "15"
    base = [("system", WZ, t(30, 12)), ("client", "3*5 кв м сколько будет для начальной школы", t(30, 12)),
            ("client", "=== Исходящее сообщение, автор: Телефон ===\nЗдравствуйте! Вас приветствует творческое объединение ARTGAME", t(30, 12))]
    assert run(hist(base), t(30, 12, 1), sid=8383, eid=6871, bx_user=4565)["owner"] == 1
    assert bx == [("crm.lead.update", {"id": 6871, "fields": {"ASSIGNED_BY_ID": 4565}})]
    assert run(hist(base), t(30, 12, 3), sid=8383, eid=6871, bx_user=4565)["owner"] == 0 and len(bx) == 1   # не дёргаем
    # никто не принял — линия через 10 мин передала Анне: лид за ней
    OWNER[6871] = "4565"
    assert run(hist(base), t(30, 12, 11), sid=8383, eid=6871, bx_user=15)["owner"] == 1
    assert bx[-1] == ("crm.lead.update", {"id": 6871, "fields": {"ASSIGNED_BY_ID": 15}})
    # Анна ответила из карточки лида — дальше не трогаем, даже если диалог куда-то ушёл
    h = hist(base + [("client", "=== Исходящее сообщение, автор: Битрикс24 (Тарапата  Анна Сергеевна) ===\nВ каком вы городе?", t(30, 12, 12))])
    OWNER[6871] = "15"
    run(h, t(30, 12, 13), sid=8383, eid=6871, bx_user=15)
    assert run(h, t(30, 12, 25), sid=8383, eid=6871, bx_user=4565)["owner"] == 0 and len(bx) == 2


def test_owner_old_leads_and_deals_untouched(tg):
    calls, bx = tg
    h = hist([("client", "Здравствуйте", t(26, 12))])
    assert run(h, t(30, 12, 2), sid=8402, eid=6902)["owner"] == 0                       # лид старше 2 дней
    from artgame import db
    with db.pool.connection() as c:
        assert c.execute("SELECT how FROM hot_owner WHERE session_id=8402").fetchone()["how"] == "none"
        hot.run(c, [{"sid": 8403, "entity": "deal", "eid": 900, "bx_user": 15}], {8403: hist([("client", "Здравствуйте", t(30, 12))])}, V, t(30, 12, 2))
    assert bx == []


def test_comment_only_not_hot():
    """HEAD 08.12: комментарий под постом — бот ответил смайликом под ним, МОП это не «горит»."""
    from datetime import datetime, timezone
    from artgame import hot
    now = datetime(2026, 12, 8, 9, 0, tzinfo=timezone.utc)
    p = {"msgs": [{"who": "client", "comment": True, "text": "😍", "at": datetime(2026, 12, 8, 4, 0, tzinfo=timezone.utc)}]}
    assert hot.detect(p, {}, now) is None


def test_head_evening_one_list(tg, monkeypatch):
    """HEAD 29.12: клиенты без ответа — одним списком за час до конца дня МОП, раз в день и только самому HEAD."""
    from datetime import timedelta
    from artgame import db, notify, salesbot
    from artgame.config import settings
    monkeypatch.setattr(settings, "head_tg_id", 1000)
    monkeypatch.setattr(salesbot, "vals", lambda: V)
    out = []
    monkeypatch.setattr(notify, "SEND", lambda tg_id, text, rows=None: out.append((tg_id, text, rows)))
    assert hot.evening(t(30, 18, 5)) == 0                                            # никто не ждёт — молчим
    calls, bx = tg
    h = hist([("system", WZ, t(30, 12)), ("client", "Здравствуйте", t(30, 12))])
    run(h, t(30, 12, 11))
    assert hot.evening(t(30, 13)) == 0 and hot.evening(t(30, 19, 30)) == 0           # днём и после работы не пишем
    assert hot.evening(t(30, 18, 5)) == 1 and hot.evening(t(30, 18, 20)) == 0
    assert out[0][0] == 1000 and "Клиенты без ответа: 1" in out[0][1] and "никто не взял" in out[0][1]
    with db.pool.connection() as c:
        hot.take(c, 8313, dict(c.execute("SELECT * FROM people WHERE tg_id=6001").fetchone()), t(30, 18, 30))
    assert hot.evening(t(30, 18, 5) + timedelta(days=1)) == 1 and "взял(а) Анна" in out[-1][1]
