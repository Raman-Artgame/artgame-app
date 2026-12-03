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
    return calls, bx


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
    assert run(h, t(30, 12, 5)) == {"open": 0, "answered": 0, "sent": 0}          # ещё 10 минут не прошло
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
    assert run(h2, t(30, 13, 30)) == {"open": 0, "answered": 0, "sent": 0}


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
