"""«Чат» (HEAD 11.11): «HEAD» — объявления + вопросы (все HEAD); личные — любой ↔ любой (видят двое); в бот — только объявления."""
from conftest import hdr
from test_production import VALS, Copying, team  # noqa: F401

from artgame import db, dm, tgbot


def _second_head(client):
    pid = client.post("/api/register", json={"full_name": "Алина"}, headers=hdr(6000)).json()["id"]
    client.post(f"/api/people/{pid}", json={"role_code": "head"}, headers=hdr(1000))
    return pid


def test_chat_hq_and_pm(client, team, monkeypatch):  # noqa: F811
    """«HEAD» — объявления + вопросы (все HEAD, чужие сотрудники не видят); личные — любой ↔ любой, видят двое."""
    sent = []
    monkeypatch.setattr(dm, "SEND", lambda tg, text: sent.append((tg, text)) or 900 + len(sent))
    alina = _second_head(client)
    raman = client.get("/api/me", headers=hdr(1000)).json()["id"]
    lst = client.get("/api/dm/list", headers=hdr(2000)).json()
    assert [x["full_name"] for x in lst["people"]][:2] == ["HEAD", "Алина"] and len(lst["people"]) == 4   # HEAD сверху, себя нет
    # вопрос в «HEAD» и личное другому сотруднику
    client.post("/api/dm/room/hq", json={"text": "Не грузится фото"}, headers=hdr(2000))
    client.post(f"/api/dm/pm/{team[3000]}", json={"text": "Привет, ты завтра на объекте?"}, headers=hdr(2000))
    assert client.post(f"/api/dm/pm/{team[2000]}", json={"text": "x"}, headers=hdr(2000)).status_code == 404      # сам себе нельзя
    assert sent == []
    # P3000 видит личное, не видит вопрос P2000; отвечает
    assert client.get("/api/dm/unread", headers=hdr(3000)).json() == {"n": 1}
    assert client.get("/api/dm/room/hq", headers=hdr(3000)).json()["items"] == []
    l3 = client.get("/api/dm/list", headers=hdr(3000)).json()["people"]
    assert l3[0]["id"] == team[2000] and l3[0]["unread"] == 1
    d = client.get(f"/api/dm/pm/{team[2000]}", headers=hdr(3000)).json()
    assert [(x["mine"], x["text"]) for x in d["items"]] == [(False, "Привет, ты завтра на объекте?")]
    client.post(f"/api/dm/pm/{team[2000]}", json={"text": "Да, с 9"}, headers=hdr(3000))
    # HEAD не видит личного чата сотрудников
    assert [x["text"] for x in client.get(f"/api/dm/pm/{team[2000]}", headers=hdr(1000)).json()["items"]] == []
    # оба HEAD видят вопрос, Алина отвечает — Раман видит подпись
    assert client.get("/api/dm/unread", headers=hdr(1000)).json() == {"n": 1}
    assert client.get("/api/dm/unread", headers=hdr(6000)).json() == {"n": 1}
    assert [g["last_text"] for g in client.get("/api/dm/threads", headers=hdr(6000)).json()["group"]] == ["Не грузится фото"]
    client.post(f"/api/dm/with/{team[2000]}", json={"text": "Посмотрим"}, headers=hdr(6000))
    assert client.get("/api/dm/unread", headers=hdr(1000)).json() == {"n": 0}
    g = client.get(f"/api/dm/with/{team[2000]}", headers=hdr(1000)).json()["items"]
    assert [(x["author"], x["text"]) for x in g] == [("P2000", "Не грузится фото"), ("Алина", "Посмотрим")]
    # личное Раман ↔ сотрудник, Алина не видит
    client.post(f"/api/dm/pm/{team[2000]}", json={"text": "Лично"}, headers=hdr(1000))
    assert client.get(f"/api/dm/pm/{team[2000]}", headers=hdr(6000)).json()["items"] == []
    assert client.get("/api/dm/unread", headers=hdr(2000)).json() == {"n": 3}                   # ответ Алины + P3000 + Раман
    # объявление — в «HEAD» каждому и в бот
    b = client.post("/api/dm/broadcast", json={"text": "Сбор в 9"}, headers=hdr(6000)).json()
    assert b["sent"] == 3 and sorted(x[0] for x in sent) == [1000, 2000, 3000, 5000, 6000] and "Алина" in sent[0][1]   # + копия всем HEAD (15.11)
    assert client.get("/api/dm/threads", headers=hdr(1000)).json()["broadcasts"][0]["in_bot"] == 3
    hq = client.get("/api/dm/room/hq", headers=hdr(2000)).json()["items"]
    # HEAD 01.12: в «HEAD» — только переписка; объявление — в ленте «Объявления»
    assert [(x["author"], x["text"], x["broadcast"]) for x in hq] == [("P2000", "Не грузится фото", False), ("Алина", "Посмотрим", False)]
    lst = client.get("/api/dm/list", headers=hdr(2000)).json()
    assert lst["news"]["unread"] == 1 and lst["news"]["last_text"] == "Сбор в 9" and lst["hq"]["last_text"] == "Посмотрим"
    news = client.get("/api/dm/room/news", headers=hdr(2000)).json()["items"]
    assert [(x["author"], x["text"], x["broadcast"]) for x in news] == [("Алина", "Сбор в 9", True)]
    assert client.post("/api/dm/room/news", json={"text": "я тоже"}, headers=hdr(2000)).status_code == 400
    assert client.get("/api/dm/unread", headers=hdr(2000)).json() == {"n": 2}                   # HEAD и объявления прочитаны, личные — нет
    assert client.post("/api/dm/broadcast", json={"text": "x", "roles": ["mop"]}, headers=hdr(1000)).status_code == 409
    # HEAD 24.12: инструкция только Кураторам ГИП активных объектов
    assert client.post("/api/dm/broadcast", json={"text": "x", "gips": True}, headers=hdr(1000)).status_code == 409
    with db.pool.connection() as c:
        c.execute("INSERT INTO objects (id, title, status, gip_person_id) VALUES (9901, 'Кафе', 'active', %s)", (team[3000],))
    sent.clear()
    assert client.post("/api/dm/broadcast", json={"text": "Съёмки — через вас", "gips": True}, headers=hdr(1000)).json()["sent"] == 1
    assert 3000 in [x[0] for x in sent] and 2000 not in [x[0] for x in sent]
    assert client.get("/api/dm/threads", headers=hdr(2000)).status_code == 403
    assert client.get("/api/head/pulse", headers=hdr(1000)).json()["dm"]["unread"] == 0


def test_feedback_all_heads(client, team):  # noqa: F811
    _second_head(client)
    client.post("/api/feedback", json={"kind": "bug", "text": "Не грузится фото"}, headers=hdr(2000))
    for h in (1000, 6000):
        assert [f["text"] for f in client.get("/api/head/pulse", headers=hdr(h)).json()["feedback"]] == ["Не грузится фото"]
        assert client.get("/api/feedback", headers=hdr(h)).status_code == 200


def test_from_telegram(client, team, monkeypatch):  # noqa: F811
    bot = []
    monkeypatch.setattr(tgbot, "CALL", lambda m, **p: bot.append((m, p)))
    h = {"X-Telegram-Bot-Api-Secret-Token": tgbot.hook_secret()}
    up = lambda chat, text: {"message": {"chat": {"id": chat, "type": "private"}, "from": {"first_name": "T"}, "text": text}}  # noqa: E731
    client.post("/api/tg/hook", json=up(5000, "Краска закончилась"), headers=h)               # сотрудник → «Руководство»
    assert bot[-1][1]["text"].startswith("✓ Передал руководству")
    g = client.get("/api/dm/room/hq", headers=hdr(5000)).json()["items"]
    assert [(x["text"], x["via"]) for x in g] == [("Краска закончилась", "tg")]
    client.post("/api/tg/hook", json=up(1000, "просто так"), headers=h)                        # HEAD — подсказка
    assert "в приложении" in bot[-1][1]["text"]
    client.post("/api/tg/hook", json=up(5000, "/start"), headers=h)
    assert bot[-1][0] == "sendPhoto"
    client.post("/api/tg/hook", json=up(777, "кто я"), headers=h)
    assert bot[-1][0] == "sendPhoto"


def test_chat_attachments(client, team):  # noqa: F811
    """HEAD 24.11: «в чаты нужно добавить функцию прикрепления файлов и фото» — «HEAD», личный чат; видят те же, кто видит чат."""
    import base64
    import io
    import uuid
    from PIL import Image
    buf = io.BytesIO()
    Image.new("RGB", (900, 600), (200, 30, 60)).save(buf, "JPEG")
    jpg = "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()
    pdf = "data:application/pdf;base64," + base64.b64encode(b"%PDF-1.4 smeta").decode()
    html = "data:text/html;base64," + base64.b64encode(b"<script>alert(1)</script>").decode()
    uid = str(uuid.uuid4())
    # личный чат: файл без текста; повтор той же отправки второе сообщение не создаёт
    for _ in range(2):
        assert client.post(f"/api/dm/pm/{team[3000]}", json={"file": {"name": "Смета.pdf", "data": pdf}, "client_uid": uid}, headers=hdr(2000)).status_code == 200
    d = client.get(f"/api/dm/pm/{team[2000]}", headers=hdr(3000)).json()["items"]
    assert len(d) == 1 and d[0]["text"] == "" and d[0]["file"]["name"] == "Смета.pdf" and d[0]["file"]["thumb"] is None
    r = client.get(d[0]["file"]["url"])
    assert r.content == b"%PDF-1.4 smeta" and r.headers["content-type"] == "application/pdf" and r.headers["content-disposition"].startswith("inline")
    assert client.get(d[0]["file"]["url"].replace("sig=", "sig=0")).status_code == 403            # ссылка подписана
    assert client.get("/api/dm/list", headers=hdr(3000)).json()["people"][0]["last_text"] == "📎 файл"
    # «HEAD»: фото с подписью от сотрудника, файл в ответ от HEAD
    client.post("/api/dm/room/hq", json={"text": "Вот стена", "file": {"name": "стена.jpg", "data": jpg}}, headers=hdr(2000))
    client.post(f"/api/dm/with/{team[2000]}", json={"file": {"name": "x.html", "data": html}}, headers=hdr(1000))
    hq = client.get("/api/dm/room/hq", headers=hdr(2000)).json()["items"]
    assert [(x["text"], x["file"]["name"]) for x in hq] == [("Вот стена", "стена.jpg"), ("", "x.html")]
    t = client.get(hq[0]["file"]["thumb"])
    assert t.status_code == 200 and Image.open(io.BytesIO(t.content)).size == (640, 427)
    h = client.get(hq[1]["file"]["url"])                                                           # html с нашего адреса не открываем
    assert h.headers["content-disposition"].startswith("attachment") and h.headers["content-type"] == "application/octet-stream"
    assert client.get("/api/dm/threads", headers=hdr(1000)).json()["group"][0]["last_text"] == "📎 файл"
    # пустое и слишком большое — отказ
    assert client.post("/api/dm/room/hq", json={"text": " "}, headers=hdr(2000)).status_code == 400
    big = "data:application/zip;base64," + base64.b64encode(b"0" * (20 * 1024 * 1024 + 1)).decode()
    r = client.post("/api/dm/room/hq", json={"file": {"name": "big.zip", "data": big}}, headers=hdr(2000))
    assert r.status_code == 413 and "20 МБ" in r.json()["detail"]


def test_old_system_notices_moved(client, team):  # noqa: F811
    """HEAD 01.12: старые «Сделка № … закрыта» из диалога «HEAD» — не в переписке, а в «Прошлых уведомлениях»; ничего не удалено."""
    import pathlib
    with db.pool.connection() as conn:
        head = conn.execute("SELECT id FROM people WHERE tg_id=1000").fetchone()["id"]
        for t in ("✅ Сделка № 1700 «Школа» закрыта. Паспорт сохранён.", "Живой ответ"):
            conn.execute("INSERT INTO dm (person_id, from_head, author_id, text) VALUES (%s, true, %s, %s)", (team[2000], head, t))
        conn.execute(pathlib.Path(__file__).parent.parent.joinpath("migrations/128_dm_system.sql").read_text())
    hq = client.get("/api/dm/room/hq", headers=hdr(2000)).json()["items"]
    assert [x["text"] for x in hq] == ["Живой ответ"]
    assert [x["text"] for x in client.get("/api/dm/room/sys", headers=hdr(2000)).json()["items"]] == ["✅ Сделка № 1700 «Школа» закрыта. Паспорт сохранён."]
    lst = client.get("/api/dm/list", headers=hdr(2000)).json()
    assert lst["sys"] == 1 and lst["hq"]["last_text"] == "Живой ответ"
    assert client.get("/api/dm/unread", headers=hdr(2000)).json()["n"] == 0   # переписку прочитали; уведомление в счётчик не идёт


def test_pm_to_head_notifies_bot(client, team, monkeypatch):  # noqa: F811
    """HEAD 04.12: МОП написал HEAD лично — HEAD не узнал. Теперь: одно уведомление в боте, новое заменяет старое,
    прочитал — убрано; сотруднику о личном бот по-прежнему молчит."""
    monkeypatch.setattr(dm, "_real", lambda tg: bool(tg and tg > 0))
    sent, bot = [], []
    monkeypatch.setattr(dm, "PM_SEND", lambda tg, text: sent.append((tg, text)) or 700 + len(sent))
    monkeypatch.setattr(dm, "BOT", lambda m, **p: bot.append((m, p)))
    with db.pool.connection() as conn:
        raman = conn.execute("SELECT id FROM people WHERE tg_id=1000").fetchone()["id"]
    client.post(f"/api/dm/pm/{raman}", json={"text": "Не получается указать ГИП по Колледжу"}, headers=hdr(2000))
    assert sent == [(1000, sent[0][1])] and "ГИП по Колледжу" in sent[0][1] and "Личное от" in sent[0][1]
    client.post(f"/api/dm/pm/{raman}", json={"text": "Как это сделать?"}, headers=hdr(2000))
    assert len(sent) == 2 and "Как это сделать?" in sent[1][1] and "Непрочитанных личных: 2" in sent[1][1]
    assert bot == [("deleteMessage", {"chat_id": 1000, "message_id": 701})]          # прежнее уведомление убрано
    client.post(f"/api/dm/pm/{team[3000]}", json={"text": "Привет"}, headers=hdr(2000))   # сотруднику — бот молчит
    client.post(f"/api/dm/pm/{team[2000]}", json={"text": "Ок"}, headers=hdr(3000))
    assert len(sent) == 2
    client.get(f"/api/dm/pm/{team[2000]}", headers=hdr(1000))                        # HEAD прочитал — уведомление удалено
    assert bot[-1] == ("deleteMessage", {"chat_id": 1000, "message_id": 702}) and len(sent) == 2
    with db.pool.connection() as conn:
        assert conn.execute("SELECT count(*) AS n FROM dm_notice").fetchone()["n"] == 0
