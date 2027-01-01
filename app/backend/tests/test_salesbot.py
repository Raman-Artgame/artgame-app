"""Бот продаж (HEAD 30.11): ночью отвечает клиенту по скрипту, днём подсказывает МОП, вакансии — сам и в колонку «Вакансии»."""
from datetime import datetime

import pytest

from artgame import salesbot as sb

TZ = sb.TZ
V = {**sb.DEF, "mural.easy.a": 17000, "mural.hard.a": 27000, "min_order": 120000}
WZ = "[URL]https://app.wazzup24.com/1726-7112/chat/whatsapp/77001112233/1e44e80f-3d38-4212-95b9-68b76524b525[/URL]"


def t(d, h, m=0):
    return datetime(2026, 11, d, h, m, tzinfo=TZ)


def hist(msgs, line="3"):
    """msgs: [(кто, текст, время, файлы)] — client | mop | system."""
    m = {}
    for i, (who, text, at, *rest) in enumerate(msgs, 1):
        m[str(i)] = {"id": str(i), "senderid": {"client": "1717", "mop": "4565", "system": "0"}[who], "date": at.isoformat(),
                     "text": text, "params": {"fileId": rest[0]} if rest else []}
    return {"chatId": 2411, "message": m,
            "users": {"1717": {"id": "1717", "name": "Аскар", "connector": True, "type": "extranet"},
                      "4565": {"id": "4565", "name": "Ануар", "connector": False, "type": "employee"}},
            "files": {"9": {"id": 9, "type": "image"}},
            "chat": {"2411": {"entityId": f"wz_whatsapp_x|{line}|84ce|1717"}}}


def test_work_time_and_next_open():
    assert sb.work_time(V, t(30, 13))                 # понедельник 13:00
    assert not sb.work_time(V, t(30, 21))
    assert not sb.work_time(V, t(29, 13))             # воскресенье
    assert sb.next_open(V, t(30, 21)) == "завтра в 10:00"
    assert sb.next_open(V, t(30, 7)) == "сегодня в 10:00"
    assert sb.next_open(V, t(28, 20)) == "в понедельник в 10:00"   # суббота вечер → пн


def test_parse_facts_and_price():
    h = hist([("system", "Переданы данные: " + WZ, t(30, 21)),
              ("client", "Здравствуйте, роспись в детской 3 на 2,5 м, Астана, к 20.12", t(30, 21, 1)),
              ("client", "", t(30, 21, 2), [9])])
    p = sb.parse(h)
    assert p["wz"] == {"chatType": "whatsapp", "chatId": "77001112233", "channelId": "1e44e80f-3d38-4212-95b9-68b76524b525"}
    f = sb.facts(p["msgs"])
    assert f["city"] == "Астана" and f["service"] == "mural" and f["area"] == 7.5 and f["photos"] == 1 and f["deadline"]
    ph = sb.price_phrase(f, V)
    assert "от 17 до 27 тысяч за м²" in ph and "120 000 ₸" in ph and "На 7.5 м²" in ph
    assert "от 20 до 30 тысяч" in sb.price_phrase(f, {**V, "mural.easy.a": 20000, "mural.hard.a": 30000})   # цены — из «Значений»


def test_rules_reply_follows_script():
    now = t(30, 22)
    p = sb.parse(hist([("client", "Здравствуйте, сколько стоит роспись?", t(30, 21, 50))]))
    txt, hand = sb.step_reply(p, sb.facts(p["msgs"]), V, "whatsapp", now, True)
    assert txt.startswith("Здравствуйте! Это ARTGAME") and "В каком городе" in txt and not hand
    p = sb.parse(hist([("client", "Хочу скидку и договор", t(30, 21, 50))]))
    txt, hand = sb.step_reply(p, sb.facts(p["msgs"]), V, "whatsapp", now, False)
    assert hand and "завтра в 10:00" in txt
    p = sb.parse(hist([("client", "Роспись фасада 1500 м2 в Шымкенте", t(30, 21, 50))]))
    txt, hand = sb.step_reply(p, sb.facts(p["msgs"]), V, "whatsapp", now, False)
    assert hand and "руководитель" in txt


@pytest.fixture
def env(client, monkeypatch):
    from artgame import db, notify
    from artgame.config import settings
    with db.pool.connection() as c:
        c.execute("INSERT INTO people (tg_id, full_name, role_code, status) VALUES (1000, 'HEAD', 'head', 'active') ON CONFLICT (tg_id) DO NOTHING")
        c.execute("INSERT INTO people (tg_id, full_name, role_code, status, bitrix_user_id) VALUES (6000, 'Ануар', 'mop', 'active', 4565)")
    tgs, sent = [], []
    monkeypatch.setattr(notify, "SEND", lambda tg, text, rows=None: tgs.append((tg, text)))
    monkeypatch.setattr(sb, "SEND_CLIENT", lambda wz, text: sent.append((wz["chatId"], text)))
    monkeypatch.setattr(settings, "wazzup_key", "k")
    monkeypatch.setattr(settings, "anthropic_key", "")
    monkeypatch.setattr(sb, "HISTORY", lambda chat_id: [])
    return tgs, sent


def go(h, now, sid=8265, eid=6773, v=None):
    from artgame import db
    with db.pool.connection() as c:
        by_bx, heads = sb._people(c)
        return sb.handle({"sid": sid, "entity": "lead", "eid": eid, "bx_user": 4565}, h, v or V, now, c, by_bx, heads)


def test_night_bot_answers_once(env):
    tgs, sent = env
    h = hist([("system", WZ, t(30, 21)), ("client", "Здравствуйте! Сколько стоит роспись?", t(30, 21, 40))])
    assert go(h, t(30, 21, 40, )) == []                      # клиент ещё печатает
    assert go(h, t(30, 21, 42)) == ["sent"]
    assert sent[-1][0] == "77001112233" and "В каком городе" in sent[-1][1]
    assert go(h, t(30, 21, 44)) == []                        # второй раз на то же сообщение не отвечает
    old = hist([("system", WZ, t(30, 18)), ("client", "Добрый вечер", t(30, 19, 30))])
    assert go(old, t(30, 21, 44), sid=1) == []               # старое неотвеченное — не бот, а МОП утром
    assert not tgs


def test_night_waits_while_mop_still_talking(env):
    h = hist([("system", WZ, t(30, 18)), ("client", "Роспись в кафе", t(30, 18, 50)), ("mop", "Здравствуйте! Какой город?", t(30, 19, 5)),
              ("client", "Астана", t(30, 19, 10))])
    assert go(h, t(30, 19, 12)) == []                        # МОП писал 7 минут назад — не перебиваем
    assert go(h, t(30, 19, 40)) == []                        # с клиентом говорил человек — бот не пишет совсем (HEAD 03.12)


def test_day_hints_to_mop(env):
    tgs, sent = env
    h = hist([("system", WZ, t(30, 12)), ("client", "Здравствуйте, печать на стене 20 м2 Астана", t(30, 12))])
    assert go(h, t(30, 12, 2)) == ["hint:n"]                 # новый диалог — сразу расклад и черновик
    assert tgs[-1][0] == 6000 and "Новый диалог" in tgs[-1][1] and "Ответ по скрипту" in tgs[-1][1]
    assert go(h, t(30, 12, 4)) == []
    off = {**V, "bot.day_reply_min": 0, "bot.lead_head_min": 0}                      # лестница подсказок без дневного ответа бота
    assert go(h, t(30, 12, 31), v=off) == []                 # 30 мин и 2 ч — «горит» с кнопками из hot.py (HEAD 03.12)
    assert go(h, t(30, 14, 1), v=off) == []
    assert {x[0] for x in tgs} == {6000} and not sent        # клиенту днём бот не пишет


def test_vacancy_any_time_to_column(env, monkeypatch):
    from artgame import bxw, leads
    from artgame.config import settings
    tgs, sent = env
    calls = []
    monkeypatch.setattr(settings, "bitrix_webhook", "https://x/rest/1/y")
    monkeypatch.setattr(bxw, "CALL", lambda m, p: calls.append((m, p)) or {"result": True})
    monkeypatch.setattr(leads, "statuses", lambda: {"UC_YHM21B": {"name": "Вакансии Астана", "semantic": "process", "sort": 40},
                                                   "UC_F2Y3S1": {"name": "Вакансии", "semantic": "failure", "sort": 170},
                                                   "NEW": {"name": "Ждем фото|размеры", "semantic": "process", "sort": 30}})
    h = hist([("system", WZ, t(30, 12)), ("client", "Здравствуйте, ищу работу художником в Астане", t(30, 12))])
    assert go(h, t(30, 12, 2)) == ["vacancy"]                # днём тоже сам
    assert "?job=art&src=wa" in sent[-1][1]
    upd = next(p for m, p in calls if m == "crm.lead.update")
    assert upd["fields"] == {"STATUS_ID": "UC_YHM21B", "TITLE": "Вакансия — Аскар — Астана — Художник"}
    assert go(h, t(30, 12, 10)) == [] and not tgs            # второй раз не шлёт, МОП не дёргает


def test_triage_hot_and_doubt():
    """HEAD 01.12: «3 корпуса школы, на много миллионов» — бот не спрашивает площадь, а срочно зовёт МОП и HEAD."""
    p = sb.parse(hist([("client", "На много миллионов могу сказать, 3 корпуса школы", t(30, 22, 8))]))
    assert sb.triage(p, sb.facts(p["msgs"]))[0] == "hot"
    p = sb.parse(hist([("client", "Роспись детской 15 м2", t(30, 22, 8)), ("client", "Какие материалы используете?", t(30, 22, 9))]))
    assert sb.triage(p, sb.facts(p["msgs"])) == ("doubt", "вопрос вне скрипта")
    h = hist([("client", "Хочу роспись", t(30, 22)), ("mop", "Какая примерно площадь? Можно на глаз: ширина × высота.", t(30, 22, 1)),
              ("client", "Большая стена в зале", t(30, 22, 3))])
    p = sb.parse(h)
    sb.tag_bot(p["msgs"], ["Какая примерно площадь? Можно на глаз: ширина × высота."])
    assert sb.triage(p, sb.facts(p["msgs"])) == ("doubt", "бот не понял ответ клиента")
    p = sb.parse(hist([("mop", "В каком городе объект?", t(30, 22)), ("client", "Кентау", t(30, 22, 1))]))
    assert sb.facts(p["msgs"])["city"] == "Кентау"
    p = sb.parse(hist([("client", "Роспись в детской, Астана", t(30, 22))]))
    assert sb.triage(p, sb.facts(p["msgs"])) == ("", "")


def test_hot_night_hands_over_and_alerts(env, monkeypatch):
    from artgame import bxw
    from artgame.config import settings
    tgs, sent = env
    monkeypatch.setattr(settings, "bitrix_webhook", "https://artgame.bitrix24.kz/rest/1/y")
    monkeypatch.setattr(bxw, "CALL", lambda m, p: {"result": True})
    h = hist([("system", WZ, t(30, 21)), ("client", "Здравствуйте, нужна роспись, 3 корпуса школы, Шымкент", t(30, 22, 8))])
    assert go(h, t(30, 22, 10)) == ["hot:sent"]
    assert "передаю руководителю" in sent[-1][1] and "завтра в 10:00" in sent[-1][1]
    assert {x[0] for x in tgs} == {6000} and "Крупный клиент" in tgs[-1][1]   # только МОП (HEAD 02.12)
    h2 = hist([("system", WZ, t(30, 21)), ("client", "Здравствуйте, нужна роспись, 3 корпуса школы, Шымкент", t(30, 22, 8)),
               ("client", "Ау?", t(30, 22, 20))])
    assert go(h2, t(30, 22, 22)) == [] and len(sent) == 1      # после передачи бот молчит


def test_hot_day_alert_immediately(env):
    tgs, sent = env
    h = hist([("system", WZ, t(30, 12)), ("client", "Добрый день, роспись в ТЦ, 300 м2", t(30, 12))])
    assert go(h, t(30, 12, 2)) == ["hot"]
    assert {x[0] for x in tgs} == {6000} and not sent


def test_head_responsible_goes_to_mop(env):
    """Ответственный в Битриксе — HEAD (17): подсказка уходит дежурному МОП, не HEAD (HEAD 02.12 «только мопам»)."""
    from artgame import db
    tgs, sent = env
    with db.pool.connection() as c:
        c.execute("UPDATE people SET bitrix_user_id=17 WHERE tg_id=1000")
        by_bx, heads = sb._people(c)
        h = hist([("system", WZ, t(30, 12)), ("client", "Здравствуйте, роспись в детской, Астана", t(30, 12))])
        assert sb.handle({"sid": 77, "entity": "lead", "eid": 1, "bx_user": 17}, h, V, t(30, 12, 2), c, by_bx, heads) == ["hint:n"]
    assert {x[0] for x in tgs} == {6000}



def test_day_bot_replies_when_mop_silent(env):
    """02.12, Instagram 17:28: днём никто не ответил. HEAD 03.12: новый клиент ждёт 5 мин → бот отвечает сам."""
    from artgame import db
    tgs, sent = env
    v = V
    h = hist([("system", WZ, t(30, 17)), ("client", "Здравствуйте, настенная печать интересует, г Астана", t(30, 17, 28))])
    d = {"sid": 8349, "entity": "lead", "eid": 6841, "bx_user": 4565}
    with db.pool.connection() as c:
        by_bx, heads = sb._people(c)
        assert sb.handle(d, h, v, t(30, 17, 30), c, by_bx, heads) == ["hint:n"]   # сначала — МОП
        assert sb.handle(d, h, v, t(30, 17, 32), c, by_bx, heads) == [] and not sent
        assert sb.handle(d, h, v, t(30, 17, 33), c, by_bx, heads) == ["day:sent"]  # 5 мин тишины — бот сам
        assert len(sent) == 1 and "бот ответил сам" in tgs[-1][1]
        assert sb.handle(d, h, v, t(30, 18, 0), c, by_bx, heads) == [] and len(sent) == 1   # и без «горит» вдогонку
        h2 = hist([("system", WZ, t(30, 12)), ("client", "Роспись в кафе", t(30, 12)), ("mop", "Какой город?", t(30, 12, 5)),
                   ("client", "Астана", t(30, 12, 6))])
        assert "day:sent" not in sb.handle({**d, "sid": 2}, h2, v, t(30, 12, 12), c, by_bx, heads)   # МОП писал 7 мин назад
        assert sb.handle({**d, "sid": 3}, h, {**V, "bot.day_reply_min": 0}, t(30, 17, 59), c, by_bx, heads) != ["day:sent"]  # 0 = выкл.


def test_off_by_default(client, monkeypatch):
    """HEAD 03.12: бот выключен — клиентам и МОП бот не пишет; «горит» (hot.py) работает и при выключенном боте."""
    from artgame import bx, hot
    from artgame.config import settings
    assert settings.salesbot_on is False
    monkeypatch.setattr(sb, "_dialogs", lambda: [])
    monkeypatch.setattr(bx, "read_many", lambda *a, **k: ({}, ""))
    monkeypatch.setattr(sb, "handle", lambda *a, **k: (_ for _ in ()).throw(AssertionError("бот выключен")))
    monkeypatch.setattr(hot, "run", lambda conn, ds, hists, v, now: {"hot": "ok"})
    from artgame import db
    if db.pool is None:
        import pytest
        pytest.skip("нужна база")
    r = sb.run()
    assert r["off"] is True and r["hot"] == {"hot": "ok"}


def test_hints_reuse_one_ai_answer(env, monkeypatch):
    """HEAD 03.12 «не сильно затратно»: подсказки 10/30/120 мин берут готовый ответ, пока клиент не написал новое."""
    from artgame.config import settings
    monkeypatch.setattr(settings, "anthropic_key", "k")
    calls = []

    def fake_ai(p, f, v, channel, now, mop=""):
        calls.append(now)
        return {"reply": f"Ответ {len(calls)}", "handover": False, "reason": "", "job": False, "summary": "", "next": "",
                "facts": {"city": "", "service": "", "room": "", "area": 0, "deadline": "", "budget": "", "height": False, "design": ""}}
    monkeypatch.setattr(sb, "ai_reply", fake_ai)
    tgs, sent = env
    off = {**V, "bot.day_reply_min": 0}
    h = hist([("system", WZ, t(30, 12)), ("client", "Здравствуйте, печать на стене 20 м2 Астана", t(30, 12))])
    assert go(h, t(30, 12, 2), v=off) == ["hint:n"]
    assert len(calls) == 1 and "Ответ 1" in tgs[-1][1]
    assert go(h, t(30, 12, 31), v=off) == [] and len(calls) == 1   # «горит» — в hot.py, Claude заново не спрашиваем
    h2 = hist([("system", WZ, t(30, 12)), ("client", "Здравствуйте, печать на стене 20 м2 Астана", t(30, 12)),
               ("mop", "Сейчас посчитаю", t(30, 12, 40)), ("client", "Ау?", t(30, 13))])
    go(h2, t(30, 13, 11), v=off)
    assert len(calls) == 2                                   # клиент написал новое — новый ответ


def test_ai_reply_models_and_cache(monkeypatch):
    """Клиенту отвечает модель из ai.model.reply (по умолчанию Sonnet); правила и опыт — первым блоком, в кеше."""
    from artgame import ai
    seen = {}

    class Msgs:
        def create(self, **kw):
            seen.update(kw)

            class R:
                stop_reason = "end_turn"
                content = [type("B", (), {"type": "text", "text": '{"reply": "ok"}'})()]
            return R()
    monkeypatch.setattr(ai, "client", lambda timeout=60: type("C", (), {"messages": Msgs()})())
    monkeypatch.setattr(ai, "model", lambda kind: ai.MODELS[kind])
    p = sb.parse(hist([("client", "Роспись в кафе, Астана", t(30, 21, 50))]))
    assert sb.ai_reply(p, sb.facts(p["msgs"]), V, "whatsapp", t(30, 22))["reply"] == "ok"
    assert seen["model"] == "claude-sonnet-5-5"
    stable, now_part = seen["system"]
    assert stable["cache_control"] == {"type": "ephemeral"} and "шпаргалка для бота продаж" in stable["text"]
    assert "завтра в 10:00" in now_part["text"]   # меняющееся — после кеша
    assert "{when}" not in stable["text"] and "{price}" not in stable["text"]


def test_ai_model_from_values(client):
    from artgame import ai, db
    from psycopg.types.json import Jsonb
    assert ai.model("reply") == "claude-sonnet-5-5" and ai.model("fill") == "claude-haiku-5-5"
    with db.pool.connection() as c:
        c.execute("INSERT INTO constants_versions (checksum, values) VALUES (%s, %s)", ("t", Jsonb({
            "ai.model.fill": {"value": "claude-sonnet-5-5", "status": "Утверждено"},
            "ai.model.reply": {"value": "мусор", "status": "Утверждено"}}),))
    assert ai.model("fill") == "claude-sonnet-5-5" and ai.model("reply") == "claude-sonnet-5-5"


def test_ai_reply_reads_scripts(client, monkeypatch, tmp_path):
    """HEAD 03.12 «реально чётко и по делу»: бот читает свод скриптов МОП с принятыми правками."""
    import json
    from artgame import ai, places
    from artgame.config import settings
    key = "11" * 32
    monkeypatch.setattr(settings, "content_key", key)
    monkeypatch.setattr(places, "ROOT", tmp_path)
    (tmp_path / "mop").mkdir()
    data = {"scr": {"p1": [["Цена", [{"c": "С6", "s": "Ориентир цены", "ru": "Ориентир назову сразу"}]]], "p2": []}, "algo": {"steps": []}}
    (tmp_path / "mop" / "scripts.json.enc").write_bytes(places.encrypt(json.dumps(data).encode(), "mop/scripts.json", key))
    from artgame import db
    with db.pool.connection() as c:
        c.execute("INSERT INTO people (tg_id, full_name, role_code, status) VALUES (1000, 'HEAD', 'head', 'active') ON CONFLICT (tg_id) DO NOTHING")
        hid = c.execute("SELECT id FROM people WHERE tg_id=1000").fetchone()["id"]
        c.execute("INSERT INTO script_overrides (code, ru, updated_by) VALUES ('С6', 'Принятая правка HEAD', %s)", (hid,))
    seen = {}

    class Msgs:
        def create(self, **kw):
            seen.update(kw)
            return type("R", (), {"stop_reason": "end_turn", "content": [type("B", (), {"type": "text", "text": "{}"})()]})()
    monkeypatch.setattr(ai, "client", lambda timeout=60: type("C", (), {"messages": Msgs()})())
    p = sb.parse(hist([("client", "Сколько стоит?", t(30, 21, 50))]))
    sb.ai_reply(p, sb.facts(p["msgs"]), V, "whatsapp", t(30, 22))
    stable = seen["system"][0]["text"]
    assert "[С6] Ориентир цены: Принятая правка HEAD" in stable and "СКРИПТЫ ОТДЕЛА ПРОДАЖ" in stable
    # HEAD 04.12 «запускаем всё»: раздел 6 разбора 139 сделок, нерабочее время, ссылка на работы из «Значений»
    assert "ДЛЯ АГЕНТА-ОТВЕТЧИКА" in stable and "не больше двух вопросов" in stable and "наличные" in stable
    now = seen["system"][1]["text"]
    assert "ВРЕМЯ: нерабочее" in now and "РАБОТЫ" in now
    sb.ai_reply(p, sb.facts(p["msgs"]), {**V, "contact.site": "artgame.kz", "contact.instagram": "@artgame.kz"}, "instagram", t(30, 12))
    now = seen["system"][1]["text"]
    assert "ВРЕМЯ: рабочее" in now and "Instagram @artgame.kz и artgame.kz" in now


def test_ai_sees_earlier_dialogs(env, monkeypatch):
    """Клиент писал неделю назад (другой диалог Битрикса) — ИИ видит и ту переписку, вопросы не повторяет."""
    from artgame.config import settings
    monkeypatch.setattr(settings, "anthropic_key", "k")
    old = [{"id": 99, "at": t(23, 12), "who": "client", "text": "Роспись в кафе, Шымкент", "files": []}]
    monkeypatch.setattr(sb, "HISTORY", lambda chat_id: old)
    seen = []
    monkeypatch.setattr(sb, "ai_reply", lambda p, *a, **k: seen.append(p) or {"reply": "ок", "handover": False, "facts": {}})
    p = sb.parse(hist([("client", "Здравствуйте, снова я", t(30, 21, 50))]))
    sb.compose(p, sb.facts(p["msgs"]), V, "whatsapp", t(30, 22))
    assert [m["text"] for m in seen[0]["msgs"]] == ["Роспись в кафе, Шымкент", "Здравствуйте, снова я"]


def test_night_dialog_nobody_took(env):
    """03.12, лид 6783: ночью вёл бот, последним писал бот, днём диалог никто не взял → «горит» МОП, через 2 ч — всем МОП."""
    from artgame import db
    tgs, sent = env
    with db.pool.connection() as c:
        c.execute("INSERT INTO people (tg_id, full_name, role_code, status, bitrix_user_id) VALUES (6001, 'Анна', 'mop', 'active', 15)")
    base = [("system", WZ, t(30, 6, 35)), ("client", "Помогите подобрать идеи для росписи", t(30, 6, 35))]
    assert go(hist(base), t(30, 6, 37)) == ["sent"]
    h = hist(base + [("mop", sent[-1][1], t(30, 6, 37))])     # ответ бота вернулся в Битрикс исходящим от Ваззапа
    assert go(h, t(30, 10, 5)) == ["morning"]
    assert go(h, t(30, 10, 31)) == [] and go(h, t(30, 12, 1)) == []   # «горит» по ночному диалогу — в hot.py (test_hot)
    assert sb.HOT.search("образовательный центр")


def test_day_bot_silent_when_staff_talks(env, monkeypatch):
    """HEAD 03.12: дизайнер прислал эскиз, клиент ответил голосовым, через 11 минут бот влез «не могу прослушать»."""
    tgs, sent = env
    h = hist([("system", WZ, t(30, 13)), ("mop", "Вот эскиз", t(30, 14, 7)), ("client", "", t(30, 14, 13), [9])])
    go(h, t(30, 14, 30))
    assert sent == []
    h = hist([("system", WZ, t(30, 13)), ("client", "Роспись в кафе", t(30, 14, 13))])
    monkeypatch.setattr(sb, "HISTORY", lambda chat_id: [{"id": 1, "at": t(28, 12), "who": "out", "text": "Добрый день", "files": []}])
    go(h, t(30, 14, 30))
    assert sent == []                                        # человек писал в чате 2 дня назад — тоже молчим


def test_hold_and_lead_to_head(env):
    """Вариант 3 (HEAD 03.12): клиент сотрудника ждёт час — один раз «ответим до …»; лид без человека 2 ч — сигнал HEAD."""
    tgs, sent = env
    on = {**V, "bot.hold_min": 60, "bot.lead_head_min": 120, "bot.day_reply_min": 0}
    h = hist([("system", WZ, t(30, 11)), ("mop", "Вот эскиз", t(30, 12)), ("client", "Орла сделайте темнее", t(30, 12, 5))])
    assert go(h, t(30, 12, 40), v=on) == [] or sent == []
    assert sent == []                                                        # 35 мин — ещё ждём человека
    assert "hold:sent" in go(h, t(30, 13, 10), v=on)
    assert sent[-1][1] == "Спасибо, сообщение получили. Менеджер ответит сегодня до 19:00."
    go(h, t(30, 13, 30), v=on)
    assert len(sent) == 1                                                    # один раз на сообщение клиента
    off = {**on, "bot.hold_min": 0, "bot.lead_head_min": 0}
    h2 = hist([("system", WZ, t(30, 11)), ("mop", "Вот эскиз", t(30, 12)), ("client", "Ещё вопрос", t(30, 12, 5))])
    go(h2, t(30, 13, 10), sid=9002, v=off)
    assert len(sent) == 1                                                    # 0 в «Значениях» — выключено
    h = hist([("system", WZ, t(30, 11)), ("client", "Роспись в офис, Астана", t(30, 11, 5))])
    r = go(h, t(30, 13, 10), sid=9001, v=on)
    assert "lead:head" in r and any(tg == 1000 and "без ответа человека" in text for tg, text in tgs)


def test_no_autoreply_after_refusal(env):
    """Ануар 04.12: клиент «решили не делать пока» — бот не пишет «Менеджер ответит в 10:00» ни днём, ни ночью; МОП — одна заметка."""
    tgs, sent = env
    on = {**V, "bot.hold_min": 60, "bot.lead_head_min": 120, "bot.day_reply_min": 5}
    h = hist([("system", WZ, t(30, 11)), ("mop", "Добрый, как вы? Что решили по тонированию стены?", t(30, 12)),
              ("client", "Добрый, решили не делать пока", t(30, 12, 5))])
    assert go(h, t(30, 13, 10), v=on) == ["refuse"] and sent == []          # днём: «закройте с причиной» МОП, клиенту — ничего
    assert "отказом" in tgs[-1][1]
    assert go(h, t(30, 18, 30), v=on) == [] and sent == []                  # и к концу дня страховка не срабатывает
    assert go(h, t(30, 21, 0), sid=9010, v=on) == [] and sent == []         # ночью тоже молчит
    for text in ("Спасибо, хорошо", "ок 👍", "Нашли другого исполнителя", "Пока передумали"):
        hh = hist([("system", WZ, t(30, 11)), ("mop", "Вот эскиз", t(30, 12)), ("client", text, t(30, 12, 5))])
        go(hh, t(30, 13, 10), sid=9100 + len(text), v=on)
    assert sent == []
    # обычный вопрос клиента — страховка работает как раньше
    hh = hist([("system", WZ, t(30, 11)), ("mop", "Вот эскиз", t(30, 12)), ("client", "Пока не знаю, а можно темнее?", t(30, 12, 5))])
    assert "hold:sent" in go(hh, t(30, 13, 10), sid=9200, v=on)


def test_refuse_regex():
    yes = ["решили не делать пока", "Передумали", "не актуально уже", "Неактуально", "мы отказываемся", "нашли другого", "уже сделали", "в другой раз"]
    no = ["не знаю какая площадь", "пока не решили", "а можно не красный?", "не надо эскиз, у нас свой", "сколько стоит?"]
    assert all(sb.REFUSE.search(x) for x in yes) and not any(sb.REFUSE.search(x) for x in no)
    assert sb.CLOSING.match("Спасибо большое!") and sb.CLOSING.match("ок") and not sb.CLOSING.match("ок, а сколько стоит?")


def test_hold_after_night_handover(env):
    """07.12, лид 6927: ночью бот передал МОП (stopped), днём МОП спросил, клиент прислал фото — бот всё равно через час
    один раз пишет «ответим до …»."""
    from artgame import db
    tgs, sent = env
    on = {**V, "bot.hold_min": 60, "bot.lead_head_min": 0, "bot.day_reply_min": 0}
    with db.pool.connection() as c:
        c.execute("INSERT INTO salesbot_dialogs (session_id, entity, entity_id, bx_user, channel, facts, summary, next_step, stopped) "
                  "VALUES (9100, 'lead', 6927, 4565, 'whatsapp', '{}', 'передан', '', true)")
    h = hist([("system", WZ, t(30, 9)), ("mop", "Из какого города? Какой размер?", t(30, 11, 58)),
              ("client", "такую примерно 1.60 × 90", t(30, 12, 11))])
    assert "hold:sent" in go(h, t(30, 13, 15), sid=9100, v=on)
    assert sent[-1][1].startswith("Спасибо, сообщение получили")


def test_instagram_comment_reply_under_comment_not_direct(env, monkeypatch):
    """HEAD 08.12: на комментарии — смайликом под комментарием, в директ не пишем; полный ответ — только если клиент написал в директ."""
    tgs, sent = env
    pub = []
    monkeypatch.setattr(sb, "SEND_COMMENT", lambda wz, text, ref: pub.append((ref, text)))
    ig = WZ.replace("whatsapp/77001112233", "instagram/artlover")
    h = hist([("system", ig, t(30, 21)), ("client", "Комментарий к [URL=https://instagram.com/p/x]посту[/URL]:\n🔥🔥", t(30, 21, 40))], line="5")
    h["message"]["2"]["params"] = {"connectorMid": ["c0ffee-1"]}
    assert go(h, t(30, 21, 42)) == ["comment:sent"]
    assert pub == [("c0ffee-1", "🔥🙌")] and not sent        # публично под комментарием, директ пустой
    assert go(h, t(30, 21, 50)) == [] and len(pub) == 1      # на тот же комментарий — один раз
    assert "директ" in sb.comment_reply("Комментарий к посту:\nСколько стоит такое?")
    assert "директ" in sb.comment_reply("Комментарий к посту:\nКакой город адрес")       # лид 6997, 09.12 — вопрос без «?»
    assert "директ" in sb.comment_reply("Комментарий к посту:\n@artgame.kz вы где адрес")
    h["message"]["3"] = {"id": "3", "senderid": "1717", "date": t(30, 21, 55).isoformat(), "text": "Здравствуйте, сколько стоит роспись?", "params": []}
    assert go(h, t(30, 21, 58)) == ["sent"] and len(sent) == 1   # написал в директ — обычный ответ бота


def test_instagram_comment_quote_and_wz_error_are_ours(env, monkeypatch):
    """Лид 6963 (08.12): ответ под комментарием приходит в Битрикс как «>>😍… === Исходящее», а отказ Ваззапа
    «=== SYSTEM WZ === 7-дневное окно закрыто» — от имени клиента. Это наши сообщения: бот не пишет в директ, «горит» не загорается."""
    from artgame import chats
    tgs, sent = env
    pub = []
    monkeypatch.setattr(sb, "SEND_COMMENT", lambda wz, text, ref: pub.append((ref, text)))
    ig = WZ.replace("whatsapp/77001112233", "instagram/solar")
    h = hist([("system", ig, t(30, 21)), ("client", "Комментарий к [URL=https://instagram.com/p/x]посту[/URL]:\n😍😍😍", t(30, 21, 36))], line="5")
    h["message"]["2"]["params"] = {"connectorMid": ["0db6"]}
    assert go(h, t(30, 21, 40)) == ["comment:sent"] and pub[-1] == ("0db6", "🥰🙏")
    h["message"]["3"] = {"id": "3", "senderid": "1717", "date": t(30, 21, 41).isoformat(), "params": [],
                         "text": ">>😍😍😍\n \n \n=== Исходящее сообщение, автор: Телефон ===\n🥰🙏"}
    h["message"]["4"] = {"id": "4", "senderid": "1717", "date": t(30, 21, 45).isoformat(), "params": [],
                         "text": "Спасибо!\n\n=== SYSTEM WZ === 7-дневное диалоговое окно закрыто."}
    assert go(h, t(30, 21, 50)) == [] and not sent and len(pub) == 1
    assert chats.last_client_wait(h) is None
    p = sb.parse(h)
    assert [m["who"] for m in p["msgs"] if m["who"] != "system"] == ["client", "out", "out"] and p["msgs"][-2]["text"] == "🥰🙏"
    sb.tag_bot(p["msgs"], ["[коммент 0db6] 🥰🙏"])
    assert p["msgs"][-2]["who"] == "bot"


def test_instagram_voice_is_audio(client, monkeypatch):
    """Ануар 08.12: голосовые Instagram через Ваззап — mp3, type=audio, isvoicenote=false: это голосовое, его расшифровываем
    и даём прослушать в приложении по подписанной ссылке."""
    from artgame import replydraft, voice
    h = hist([("system", WZ, t(30, 21)), ("client", "", t(30, 21, 40), [52419])], line="5")
    h["files"] = {"52419": {"id": 52419, "type": "audio", "extension": "mp3", "isvoicenote": False, "urldownload": "https://x/f.mp3"}}
    p = sb.parse(h)
    assert p["msgs"][-1]["audio"] == [52419] and p["audio"][52419]["ext"] == "mp3"
    monkeypatch.setattr(voice, "DOWNLOAD", lambda fid, url="": b"ID3" + b"\0" * 20)
    u = replydraft.voice_link(52419)
    r = client.get(u)
    assert r.status_code == 200 and r.headers["content-type"] == "audio/mpeg"
    assert client.get(u.replace("sig=", "sig=0")).status_code == 403


def test_lead_taken_when_human_answered(client, monkeypatch):
    """Ануар, «да» HEAD 08.12: МОП ответил клиенту в переписке — лид «Новый лид» → «Взято в работу»; ответ бота не считается."""
    from artgame import bx, bxw, db, leads
    from artgame.config import settings
    monkeypatch.setattr(settings, "bitrix_webhook", "https://x/rest/1/k/")
    st = {"501": "UC_93GBZP", "502": "UC_93GBZP", "503": "UC_JFOWOG"}
    def read(method, params, **kw):
        if method == "crm.status.list":
            return {"result": [{"STATUS_ID": "UC_93GBZP", "NAME": "Новый лид"}, {"STATUS_ID": "UC_CNPAQ4", "NAME": "Взято в работу"},
                               {"STATUS_ID": "UC_JFOWOG", "NAME": "Связаться, указано когда"}]}
        return {"result": {"ID": str(params["id"]), "STATUS_ID": st[str(params["id"])]}}
    calls = []
    monkeypatch.setattr(bx, "read", read)
    monkeypatch.setattr(bxw, "CALL", lambda m, p: calls.append((m, p)) or {"result": True})
    human = hist([("system", WZ, t(30, 11)), ("client", "Роспись", t(30, 11, 5)), ("mop", "Здравствуйте! Какой город?", t(30, 11, 9))])
    botonly = hist([("system", WZ, t(30, 11)), ("client", "Роспись", t(30, 11, 5)), ("mop", "В каком городе ваш объект?", t(30, 11, 6))])
    ds = [{"sid": 1, "entity": "lead", "eid": 501}, {"sid": 2, "entity": "lead", "eid": 502}, {"sid": 3, "entity": "lead", "eid": 503}]
    with db.pool.connection() as c:
        c.execute("INSERT INTO salesbot_msgs (session_id, sent_at, text, sent) VALUES (2, now(), 'В каком городе ваш объект?', true)")
        assert sb.take_answered(c, ds, {1: human, 2: botonly, 3: human}) == [501]
    upd = [p for m, p in calls if m == "crm.lead.update"]
    assert upd == [{"id": 501, "fields": {"STATUS_ID": "UC_CNPAQ4"}, "params": {"REGISTER_SONET_EVENT": "Y"}}]


def test_instagram_story_mentions_silent(env):
    """HEAD 18.12: упоминание в сторис и ответ на сторис без вопроса (партнёр hantso.media, знакомые) — бот не пишет
    продажей и не повторяет «видео не вижу»; МОП не дёргает. Ответ на сторис с вопросом — обычный клиент."""
    tgs, sent = env
    ig = WZ.replace("whatsapp/77001112233", "instagram/liko")
    h = hist([("system", ig, t(30, 21)), ("client", "Reply to video story\r\nГде то я это уже видел", t(30, 21, 40), [9])], line="5")
    p = sb.parse(h)
    assert p["msgs"][-1]["who"] == "story" and sb.waiting_since(p["msgs"]) is None
    assert go(h, t(30, 21, 42)) == [] and not sent
    h = hist([("system", ig, t(30, 21)), ("client", "You mentioned in the story", t(30, 21, 40), [9])], line="5")
    assert go(h, t(30, 21, 42), sid=2) == [] and go(h, t(30, 12, 42), sid=2) == [] and not sent and not tgs
    h = hist([("system", ig, t(30, 21)), ("client", "Reply to story\nСколько стоит такая роспись?", t(30, 21, 40))], line="5")
    assert sb.parse(h)["msgs"][-1]["who"] == "client"
    assert go(h, t(30, 21, 42), sid=3) == ["sent"]
    assert sb.story("Пользователь упомянул вас в своей истории")[0] is True


def test_bot_does_not_repeat_itself():
    assert sb.repeat("Марианна, видео из сторис я, к сожалению, не вижу. Напишите текстом, что вас интересует.",
                     ["Марианна, спасибо! К сожалению, я не вижу видео из сторис. Напишите, пожалуйста, текстом, что вас интересует."])
    assert not sb.repeat("В каком городе объект?", ["Здравствуйте! Пришлите фото стены."])


def test_junk_lead_silent(client, monkeypatch):
    """Лид в «Некачественном» (свои, партнёры) — бот не пишет и «горит» не загорается."""
    from artgame import bx, db, hot
    from artgame.config import settings
    if db.pool is None:
        pytest.skip("нужна база")
    monkeypatch.setattr(settings, "salesbot_on", True)
    monkeypatch.setattr(sb, "_dialogs", lambda: [{"sid": 1, "entity": "lead", "eid": 7092, "bx_user": 0}])
    monkeypatch.setattr(sb, "JUNK", lambda ids: {7092})
    monkeypatch.setattr(bx, "read_many", lambda *a, **k: ({"s1": {"result": hist([("client", "Привет", t(30, 21))])}}, ""))
    monkeypatch.setattr(sb, "handle", lambda *a, **k: (_ for _ in ()).throw(AssertionError("свой — бот молчит")))
    seen = []
    monkeypatch.setattr(hot, "run", lambda conn, ds, hists, v, now: seen.extend(d["junk"] for d in ds) or {})
    monkeypatch.setattr(sb, "take_answered", lambda *a: [])
    sb.run()
    assert seen == [True]


GREET = "=== Исходящее сообщение, автор: Телефон ===\nЗдравствуйте! Вас приветствует творческое объединение ARTGAME\n[URL]https://www.instagram.com/p/Dg3L4fmAfVR/[/URL]"
AD = "Здравствуйте! Хочу получить консультацию\n[URL]https://www.instagram.com/p/Dg3L4fmAfVR/[/URL]"


@pytest.mark.parametrize("greet_first", [True, False])
@pytest.mark.parametrize("hour,minute,after", [(21, 3, 2), (18, 33, 6)])   # лид 7263 — вечером, 7259 — в рабочее время
def test_ad_auto_greeting_is_not_a_human(env, monkeypatch, greet_first, hour, minute, after):
    """24.12, лиды 7259/7263/7187: автоприветствие WhatsApp до или после сообщения клиента — бот всё равно отвечает."""
    tgs, sent = env
    at = t(30, hour, minute)
    pair = [("client", GREET, at), ("client", AD, at)]
    h = hist([("system", "Переданы данные: " + WZ, at)] + (pair if greet_first else pair[::-1]))
    monkeypatch.setattr(sb, "HISTORY", lambda cid: sb.parse(h)["msgs"])
    out = go(h, t(30, hour, minute + after))
    assert len(sent) == 1 and "городе" in sent[0][1], out


def test_auto_greeting_regex():
    from artgame import chats
    assert chats.is_auto(GREET)
    assert chats.is_auto("=== Исходящее сообщение, автор: Телефон ===\nВас приветствует творческое объединение ARTGAME!")
    for x in (GREET.split("\n[URL]")[0] + ". В каком городе объект?",
              GREET.replace("автор: Телефон", "автор: Битрикс24 (Тарапата Анна Сергеевна)"),
              "=== Исходящее сообщение, автор: Телефон ===\nДобрый день! Пришлю расчёт сегодня", AD):
        assert not chats.is_auto(x), x
    h = hist([("client", AD, t(30, 11)), ("client", GREET, t(30, 11))])
    assert chats.last_client_wait(h) == t(30, 11)   # «Сегодня» тоже видит, что клиент ждёт


def test_goodbye_emoji_is_not_waiting():
    from artgame import hot
    for x in ("🤝🤝🤝", "👍🏻", "Спасибо ❤️", ">>Хорошо, обращайтесь!\n \n \n❤️"):
        p = sb.parse(hist([("client", "На лето", t(30, 11)), ("mop", "Хорошо, обращайтесь!", t(30, 11, 5)), ("client", x, t(30, 11, 10))]))
        assert sb.closing(p["msgs"]) and hot.detect(p, V, t(30, 13)) is None, x
    p = sb.parse(hist([("client", "Хочу роспись", t(30, 11)), ("client", "🤝", t(30, 11, 10))]))
    assert hot.detect(p, V, t(30, 13))              # человек ещё не отвечал — горит


def test_history_pages_through_queue_noise(monkeypatch):
    """Битрикс забивает чат «Обращение перенаправлено…»: ответ менеджера глубже 50 сообщений бот обязан увидеть."""
    allm = [{"id": 1, "author_id": 4565, "date": t(30, 10).isoformat(), "text": "Пришлю расчёт", "params": []}] + \
           [{"id": i, "author_id": 0, "date": t(30, 11).isoformat(), "text": "Обращение перенаправлено", "params": []} for i in range(2, 80)]

    def read(method, params, fresh=False):
        ms = [m for m in allm if m["id"] < params.get("LAST_ID", 10**9)][-50:]
        return {"result": {"messages": ms, "users": [{"id": 4565, "type": "user"}], "files": []}}
    monkeypatch.setattr(sb.bx, "read", read)
    got = sb._history(1)
    assert len(got) == 79 and [m["text"] for m in got if m["who"] == "out"] == ["Пришлю расчёт"]


@pytest.mark.parametrize("text,job", [
    ("Вы нанимаете сотрудников?", True), ("Берёте на работу студентов?", True), ("Нужны ли вам художники?", True), ("жұмыс бар ма", True),
    ("можно у вас поработать", True),
    ("Нам нужны художники расписать кафе", False), ("Требуется роспись стены", False), ("Пришлите портфолио ваших работ", False),
    ("Вы принимаете заказы?", False), ("когда можете начать работу", False), ("хотим с вами работать по объекту", False)])
def test_job_regex(text, job):
    assert bool(sb.JOB.search(text)) is job


def _ai(monkeypatch, **out):
    from artgame.config import settings
    monkeypatch.setattr(settings, "anthropic_key", "k")
    calls = []
    monkeypatch.setattr(sb, "ai_reply", lambda *a, **k: calls.append(1) or {"reply": "", "handover": False, "job": False, "facts": {}, **out})
    return calls


@pytest.mark.parametrize("h,m", [(21, 52), (12, 2)])
def test_job_question_gets_own_link(env, h, m):
    """Лид 7401 (29.12): после вопроса бота о городе — «Вы нанимаете сотрудников?» → анкета с номером этого лида, а не «передал»."""
    tgs, sent = env
    q = "В каком городе объект?"
    msgs = [("system", WZ, t(30, h, m - 2)), ("client", "Вы принимаете заказы?", t(30, h, m - 2)), ("mop", q, t(30, h, m - 2)),
            ("client", "Вы нанимаете сотрудников?", t(30, h, m - 1))]
    from artgame import db
    with db.pool.connection() as c:
        c.execute("INSERT INTO salesbot_msgs (session_id, sent_at, text, sent) VALUES (8265, %s, %s, true)", (t(30, h, m - 2), q))
    assert go(hist(msgs), t(30, h, m), eid=7401) == ["vacancy"]
    assert len(sent) == 1 and "?job=art&src=wa&lead=7401" in sent[0][1]


@pytest.mark.parametrize("h", [21, 12])
def test_ai_recognizes_applicant_before_handover(env, monkeypatch, h):
    """Фразы нет в списке, зато есть «университет» (крупный проект) — ИИ узнаёт соискателя, менеджеру не передаём."""
    tgs, sent = env
    calls = _ai(monkeypatch, job=True)
    x = hist([("system", WZ, t(30, h)), ("client", "Мы студенты университета искусств, можем присоединиться к вам с другом?", t(30, h, 1))])
    assert go(x, t(30, h, 3), eid=7401) == ["vacancy"]
    assert "lead=7401" in sent[0][1] and len(sent) == 1 and len(calls) == 1
    assert go(x, t(30, h, 5), eid=7401) == [] and len(sent) == 1 and not tgs


def test_hot_client_ai_asked_once(env, monkeypatch):
    """Обычный крупный клиент: ИИ спрашиваем один раз на сообщение, дальше — как раньше, срочно МОП."""
    tgs, sent = env
    calls = _ai(monkeypatch)
    x = hist([("system", WZ, t(30, 12)), ("client", "Роспись школы, 3 корпуса", t(30, 12))])
    assert go(x, t(30, 12, 2)) == ["hot"] and "Крупный клиент" in tgs[-1][1]
    go(x, t(30, 12, 3)), go(x, t(30, 12, 4))
    assert len(calls) == 1 and not sent


def test_job_link_given_or_stale_is_not_sent(env):
    """МОП уже дал анкету — вторую не шлём; старый вопрос — клиенту не пишем, готовый текст МОП."""
    tgs, sent = env
    ask = ("client", "Вы нанимаете сотрудников?", t(30, 12))
    x = hist([("system", WZ, t(30, 12)), ask, ("mop", "Анкета: https://x/?job=art&src=wa&lead=7391", t(30, 12, 5)),
              ("client", "Есть результаты?", t(30, 12, 9))])
    assert go(x, t(30, 12, 11), eid=7401) == ["vacancy:given"] and not sent and not tgs
    assert go(hist([("system", WZ, t(30, 12)), ask]), t(30, 15), sid=2, eid=7402) == ["vacancy:mop"]
    assert not sent and tgs[-1][0] == 6000 and "lead=7402" in tgs[-1][1]


def test_no_chat_no_ai_call(client, monkeypatch):
    """Лид без переписки (30.12, 12:45 и 12:50): пустое сообщение в Claude не уходит (ошибка 400), черновик — по шагам скрипта."""
    calls = _ai(monkeypatch)
    for msgs in ([], [("system", "Начат новый диалог", t(30, 12))]):
        p = {"msgs": [], "wz": None, "name": ""} if not msgs else sb.parse(hist(msgs))
        c = sb.compose(p, sb.facts(p["msgs"]), V, "whatsapp", t(30, 12), mop="Анна")
        assert c["source"] == "rules" and "В каком городе" in c["reply"]
    assert not calls


def test_draft_for_applicant_has_own_link(client):
    """Черновик МОП в лиде соискателя — анкета с номером этого лида (30.12 ушла чужая: 7391 вместо 7401)."""
    from artgame import replydraft
    p = sb.parse(hist([("client", "Вы нанимаете сотрудников?", t(30, 12))]))
    r = replydraft.smart(p, sb.facts(p["msgs"]), V, "instagram", t(30, 12, 5), "Анна", "lead", {"ID": "7401"})
    assert r["intent"] == "job" and "?job=art&src=instagram&lead=7401" in r["reply"]


def test_transcript_survives_redirect_noise():
    """Сотня «Обращение перенаправлено…» после разговора (лид 7351, 30.12) не вытесняет слова клиента."""
    noise = [("system", "Обращение перенаправлено по правилам очереди", t(30, 12, i % 60)) for i in range(100)]
    p = sb.parse(hist([("client", "Можно узнать подробнее?", t(30, 11))] + noise))
    assert sb.transcript(p) == "Клиент: Можно узнать подробнее?"


def test_picture_size_in_cm_is_not_a_big_object():
    """«110*140 можно узнать цену» (лид 7417, 30.12) — картина в сантиметрах, а не 15 400 м²."""
    def area(s):
        return sb.facts(sb.parse(hist([("client", s, t(30, 12))]))["msgs"]).get("area")
    assert not area("Вот такую картину 110*140 можно узнать цену за сколько будет?")
    assert area("стена 3*5 м") == 15 and area("3 на 5 метров") == 15 and area("3х5м.") == 15
