"""Ответы через открытую линию Битрикса (HEAD 01.01.2027): родной Instagram, диалог в очереди, отказ канала."""
import pytest

from artgame import bxw, openline
from artgame import salesbot as sb
from artgame.config import settings
from test_salesbot import env, go, hist, t  # noqa: F401

HOOK = "https://x.bitrix24.kz/rest/4719/key/"
QUEUED = "Chat does not belong to the CRM entity being checked"


def ig(msgs, conn="fbinstagramdirect"):
    h = hist(msgs, line="5")
    h["chat"]["2411"]["entityId"] = f"{conn}|5|970803802567341|1717"
    h["users"]["1717"]["name"] = "Гость"
    return h


def bitrix(monkeypatch, queued=False, broken=()):
    calls, st = [], {"q": queued}

    def call(m, p):
        calls.append((m, p.get("USER_ID")))
        if m in broken:
            raise RuntimeError("ACCESS_DENIED")
        if m.endswith("operator.answer"):
            st["q"] = False
        if m.endswith("message.add") and st["q"]:
            raise RuntimeError(QUEUED)
        return {"result": True}
    monkeypatch.setattr(settings, "bitrix_webhook", HOOK)
    monkeypatch.setattr(bxw, "CALL", call)
    return calls


ADD, ANSWER, MOVE = "imopenlines.crm.message.add", "imopenlines.operator.answer", "imopenlines.operator.transfer"


def test_send_taken_and_queued(client, monkeypatch):
    calls = bitrix(monkeypatch)
    openline.send("lead", 1, 2411, 4565, "привет")
    assert calls == [(ADD, 4565)]
    calls = bitrix(monkeypatch, queued=True)
    openline.send("lead", 1, 2411, 4565, "привет")
    assert calls == [(ADD, 4565), (ANSWER, None), (ADD, 4719), (MOVE, 4565)]
    # текст ушёл, передача не удалась — это не «не отправлено», иначе клиент получит его дважды
    bitrix(monkeypatch, queued=True, broken=(MOVE,))
    openline.send("lead", 1, 2411, 4565, "привет")
    # другая ошибка — диалог не трогаем
    calls = bitrix(monkeypatch, broken=(ADD,))
    with pytest.raises(RuntimeError):
        openline.send("lead", 1, 2411, 4565, "привет")
    assert calls == [(ADD, 4565)]


def test_bot_answers_native_instagram(env, monkeypatch):  # noqa: F811
    tgs, sent = env
    line = []
    monkeypatch.setattr(settings, "bitrix_webhook", HOOK)
    monkeypatch.setattr(settings, "wazzup_key", "")   # Ваззап для Instagram не нужен
    monkeypatch.setattr(sb, "SEND_LINE", lambda *a: line.append(a))
    q = ("client", "Здравствуйте! Сколько стоит роспись?", t(30, 21, 40))
    assert go(ig([q]), t(30, 21, 42)) == ["sent"]
    entity, eid, chat, uid, text = line[0]
    assert (entity, eid, chat, uid) == ("lead", 6773, 2411, 4565) and "В каком городе" in text and "Гость" not in text
    assert not sent
    # ответ виден в чате — второй раз не пишет; канал его не доставил — МОП узнаёт один раз
    ok = [q, ("mop", text, t(30, 21, 42))]
    assert go(ig(ok), t(30, 21, 50)) == [] and not tgs
    bad = ok + [("system", "Ошибка отправки сообщения", t(30, 21, 43))]
    assert go(ig(bad), t(30, 21, 52)) == ["lost"] and "не доставил" in tgs[-1][1]
    assert go(ig(bad), t(30, 21, 54)) == [] and len(line) == 1 and len(tgs) == 1


def test_native_job_link_and_comments(env, monkeypatch):  # noqa: F811
    _, sent = env
    line = []
    monkeypatch.setattr(settings, "bitrix_webhook", HOOK)
    monkeypatch.setattr(sb, "SEND_LINE", lambda *a: line.append(a[-1]))
    h = ig([("client", "Вы нанимаете сотрудников?", t(30, 21, 40))])
    assert go(h, t(30, 21, 42), eid=7401) == ["vacancy"] and "src=instagram&lead=7401" in line[0]
    assert go(ig([("client", "Сколько стоит?", t(30, 21, 40))], "fbinstagram"), t(30, 21, 42), sid=9) == []
    # комментарий к посту в родном Direct: в личку не пишем (HEAD 08.12); написал сам — отвечаем
    com = [("system", "Пользователь оставил комментарий к публикации. [URL=https://www.instagram.com/p/x/]Посмотреть публикацию[/URL]",
            t(30, 21, 30)), ("system", "Обращение направлено на всех участников очереди", t(30, 21, 30)), ("client", "Цена", t(30, 21, 31))]
    assert go(ig(com), t(30, 21, 34), sid=10) == [] and len(line) == 1
    assert go(ig(com + [("client", "Сколько стоит роспись?", t(30, 21, 40))]), t(30, 21, 42), sid=10) == ["sent"]
    assert len(line) == 2 and not sent
