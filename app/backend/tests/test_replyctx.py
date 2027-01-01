"""«Что ответить» по смыслу переписки (HEAD 30.11 «топорно… чтобы не предлагало и не писало хрень»).
Фразы клиентов — из настоящих переписок Битрикса (имена изменены), прогон до/после — в журнале ARCHITECTURE.md."""
from datetime import datetime, timedelta, timezone

import pytest

from artgame import replyctx, salesbot

NOW = datetime(2026, 11, 30, 10, 0, tzinfo=timezone.utc)   # 15:00 Алматы
V = dict(salesbot.DEF)


def chat(*lines, hours_ago=2):
    """lines: ("c"|"o", текст[, [файлы]]) — по порядку; последнее сообщение — hours_ago часов назад."""
    out, t = [], NOW - timedelta(hours=hours_ago + len(lines))
    for i, x in enumerate(lines):
        t += timedelta(hours=1)
        out.append({"id": i + 1, "at": t if i < len(lines) - 1 else NOW - timedelta(hours=hours_ago),
                    "who": "client" if x[0] == "c" else "out", "text": x[1], "files": x[2] if len(x) > 2 else []})
    return out


def run(msgs, entity="deal", sum_=0, stage="UC_VZFPUP", name="Алекс"):
    u = replyctx.understand(msgs, NOW)
    p = {"msgs": msgs, "name": name}
    r = replyctx.reply(u, {"entity": entity, "sum": sum_, "kp": sum_ > 0, "stage": stage}, p, salesbot.facts(msgs), V, "whatsapp", NOW, "Ануар")
    return u, r


OLD = [("c", "Здравствуйте, вы занимаетесь муралами? 600 м2, Алматы, сколько будет стоить?"),
       ("o", "Добрый день! По стоимости выходит 7.2 млн с НДС. Подскажите, в каком городе объект?"),
       ("c", "Добрый день, ещё пока думаем, стены ещё не готовы"),
       ("o", "Добрый день! Есть новости для нас?")]


def test_cancelled_project_offers_lose_not_script():
    """Скрин HEAD: «заказчик отменил проект» → было «Это Ануар, ARTGAME. К какому сроку нужно?»."""
    u, r = run(chat(*OLD, ("c", "Здравствуйте, заказчик отменил проект")))
    assert u["intent"] == "lost" and u["reason"] == "postponed" and r["lose"]
    assert "жаль" in r["reply"] and "К какому сроку" not in r["reply"] and "Это Ануар" not in r["reply"]


def test_refusal_without_reason_asks_why():
    u, r = run(chat(*OLD, ("c", "Пока мы не будем делать рисунок, спасибо")))
    assert u["intent"] == "lost" and not u["reason"] and r["lose"] and "что повлияло" in r["reply"]


@pytest.mark.parametrize("text,when", [
    ("Добрый день !\nКонец этой недели", "в конце недели"),
    ("роспись да планируем но скорее уже когда потеплеет, я вам обязательно напишу", "весной"),
    ("Здравствуйте \nПока тишина", "через несколько дней"),
    ("Касаемо стоимости переговорю с коллегами, вам ОС дам", "через несколько дней"),
])
def test_pause_promises_follow_up(text, when):
    u, r = run(chat(*OLD, ("c", text)))
    assert u["intent"] == "postpone" and when in r["reply"] and "Жду ответа" in r["next"]


def test_not_yet_and_expensive():
    u, r = run(chat(*OLD, ("o", "Удалось ли снять размеры и фото стен?"), ("c", "Здравствуйте. Нет. Не удалось попасть на объект")))
    assert u["intent"] == "notyet" and "Как будет возможность" in r["reply"]
    u, r = run(chat(*OLD, ("c", ">>За м2 можем только за 15 000\n>>\n\nНет. Дорого")))
    assert u["intent"] == "expensive" and u["reason"] == "price" and "дешевле" in r["reply"] and r["lose"]


def test_price_timing_works_in_deal():
    u, r = run(chat(*OLD, ("c", "А сколько будет стоить в итоге?")), sum_=5920000)
    assert u["intent"] == "price" and "5 920 000 ₸" in r["reply"]
    u, r = run(chat(*OLD, ("c", "Подскажите, за какое время сделаете?")))
    assert u["intent"] == "timing" and "к какой дате" in r["reply"]
    u, r = run(chat(*OLD, ("c", "Можно примеры ваших работ?")))
    assert u["intent"] == "works" and "каталог" in r["reply"]


def test_mop_decides_and_media():
    u, r = run(chat(*OLD, ("c", "Сделаете скидку если оплатим сразу?")))
    assert u["intent"] == "handover" and not r["reply"] and "решаете вы" in r["next"]
    u, r = run(chat(*OLD, ("c", "", ["audio"])))
    assert u["intent"] == "voice" and not r["reply"] and "голосовое" in r["next"]
    u, r = run(chat(*OLD, ("c", "", ["image", "image"])))
    assert u["intent"] == "files" and "получил" in r["reply"]
    u, r = run(chat(*OLD, ("c", "Пропущенный звонок от клиента.")))
    assert u["intent"] == "missed" and "перезвон" in r["reply"]
    u, r = run(chat(*OLD, ("c", "Спасибо!")))
    assert u["intent"] == "thanks" and not r["reply"]


def test_silence_depends_on_stage_and_nudges():
    msgs = chat(*OLD, hours_ago=30)
    u, r = run(msgs)                                         # уже спрашивали «есть новости?» — звонить, потом закрыть
    assert u["intent"] == "silent" and r["lose"] and r["reason"] == "silent" and "Позвоните" in r["next"]
    u, r = run(chat(*OLD[:2], ("o", "Отправил КП, посмотрите, пожалуйста"), hours_ago=30), sum_=100)
    assert "Удалось посмотреть расчёт" in r["reply"]
    u, r = run(chat(*OLD[:2], hours_ago=3))
    assert not r["reply"] and "Подождите" in r["next"]
    u, r = run(chat(*OLD, hours_ago=50), stage="UC_AV00QK")   # проект в работе — про расчёт не напоминаем
    assert not r["reply"] and "в работе" in r["next"]
    u, r = run(chat(*OLD, hours_ago=50), stage="APOLOGY")
    assert r["intent"] == "closed" and not r["reply"]


def test_new_client_and_job():
    u, r = run(chat(("c", "Здравствуйте. Сориентируйте по цене роспись на окнах")), entity="lead", name="")
    assert u.get("new") and "роспись стоит от" in r["reply"] and "в каком городе" in r["reply"]
    u, r = run(chat(("c", "Здравствуйте, хотим роспись в кафе")), entity="lead")
    assert r is None                                         # новый клиент — скрипт первого контакта
    u, r = run(chat(("c", "Здравствуйте 👋🏻 К вам в команду можно попасть?"), ("o", "Заполните анкету по ссылке"),
                    ("c", "Заполнила, отправила")), entity="lead")
    assert u["intent"] == "job" and not r["reply"]


def test_greeting_only_once_a_day():
    msgs = chat(*OLD, ("c", "Конец этой недели"))
    for m in msgs[:-1]:
        m["at"] -= timedelta(days=3)
    msgs[-2]["at"] = NOW - timedelta(minutes=30)             # наше «есть новости?» — сегодня
    _, r = run(msgs)
    assert not r["reply"].startswith("Добрый")
    msgs[-2]["at"] = NOW - timedelta(days=2)
    _, r = run(msgs)
    assert r["reply"].startswith("Добрый день, Алекс!")


def test_whole_chat_from_dialog():
    """im.dialog.messages.get: вся переписка, исходящие с телефона МОП и служебные Ваззапа."""
    res = {"messages": [
        {"id": 3, "author_id": 5, "date": "2026-11-30T13:33:10+03:00", "text": "Здравствуйте, заказчик отменил проект", "params": {}},
        {"id": 2, "author_id": 5, "date": "2026-11-19T10:47:43+03:00", "text": "=== Исходящее сообщение, автор: Битрикс24 (Минкеев Ануар) ===\nЕсть новости?", "params": {}},
        {"id": 4, "author_id": 5, "date": "2026-11-30T13:34:10+03:00", "text": "=== SYSTEM WZ === Сообщение изменено", "params": {}},
        {"id": 1, "author_id": 0, "date": "2026-11-13T17:33:22+03:00", "text": "Начат новый диалог", "params": {}},
        {"id": 5, "author_id": 5, "date": "2026-11-30T13:35:10+03:00", "text": "", "params": {"FILE_ID": [9]}}],
        "users": [{"id": 5, "connector": True, "type": "extranet"}], "files": [{"id": 9, "type": "audio"}]}
    m = replyctx.from_dialog(res)
    assert [x["who"] for x in m] == ["system", "out", "client", "system", "client"] and m[1]["text"] == "Есть новости?"
    assert m[4]["files"] == ["audio"]
    merged = replyctx.merge(m, [{"id": 3, "at": m[2]["at"], "who": "client", "text": "dup", "files": []}])
    assert len(merged) == 5
