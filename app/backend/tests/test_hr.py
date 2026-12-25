"""HEAD 26.11 «отдел HR»: анкета кандидата без входа → фото и резюме на Диск → «Кандидаты» у HEAD → строка в базе кандидатов,
«Принять» → строка в «Сотрудниках» и роль при входе с тем же телефоном."""
from artgame import db, drive, hr, hr_sheets
from conftest import hdr

PNG = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
PDF = "data:application/pdf;base64,JVBERi0xLjQK"


class FakeDrive:
    up: list = []

    def child(self, parent, name):
        return f"{parent}/{name}"

    def upload(self, parent, name, data, mime):
        FakeDrive.up.append((parent, name, mime))
        return f"drv-{len(FakeDrive.up)}"


ANS = {"full_name": "Садыкова Айгерим", "phone": "+7 777 123-45-67", "city": "Астана", "birth": "03.05.2000", "years": "3–5 лет", "m2": "10–20 м²", "lead": "да, бригада из 4", "schedule": "Полный день", "income": "300 000",
       "style": ["Реализм", "Орнамент, этно", "Поп-арт", "Минимализм"], "style_other": "гризайль", "theme": ["Детская", "Марсиане"],
       "paints": ["Фасадная"], "junk": "x", "resume_text": "Расписала 3 кафе"}


def test_candidate_path(client, monkeypatch):
    FakeDrive.up = []
    monkeypatch.setattr(drive, "Drive", FakeDrive)
    rows, staff = {}, []
    monkeypatch.setattr(hr_sheets, "find_prior", lambda ph: {"sheet": "Художники", "status": "Резерв", "contact": "окт 2026"})
    monkeypatch.setattr(hr_sheets, "base_upsert", lambda sheet, c, lvl, url: rows.__setitem__(c["phone"], (sheet, hr_sheets.status_of(c), lvl, url)) or 5)
    monkeypatch.setattr(hr_sheets, "staff_append", lambda c, title, sup: staff.append((c["full_name"], title, sup)) or 60)
    client.post("/api/register", json={"full_name": "HEAD"}, headers=hdr(1000))

    # анкета открыта без входа; ставок в ней нет (HEAD 26.11: «не выкатывать все наши условия»)
    f = client.get("/api/hr/form/art").json()
    assert "{start}" not in str(f) and "Все начинают с Саппорта, даже опытные" in str(f)   # ставки ещё нет — без цифры
    with db.pool.connection() as c:
        c.execute("""INSERT INTO constants_versions (values, checksum) VALUES (%s, 'h0')""",
                  ('{"pay.support.shift": {"value": "10 000", "status": "Утверждено"}, "pay.artist.shift": {"value": "15 000", "status": "Утверждено"}}',))
    f = client.get("/api/hr/form/art").json()
    assert "Все начинают с Саппорта, даже опытные: 10 000 ₸ за смену 10 ч" in str(f) and "15 000" not in str(f)
    for d in ("print", "mop", "design", "video"):
        assert client.get(f"/api/hr/form/{d}").status_code == 200
    assert f["title"][0] == "Художник по росписи" and len(f["steps"]) == 8 and "levels" not in f
    assert f["steps"][1]["intro"][0][1][0].startswith("Все начинают с Саппорта")
    assert f["steps"][-1]["title"][0] == "Ожидания" and "если по итогам берём" in str(f["steps"][1]["intro"])
    assert client.get("/api/hr/form/nope").status_code == 404

    bad = client.post("/api/hr/apply", json={"dir": "art", "answers": {**ANS, "phone": "12"}})
    assert bad.status_code == 422
    r = client.post("/api/hr/apply", json={"dir": "art", "answers": ANS, "src": "instagram"}).json()
    tok = r["token"]
    assert not r["again"]
    # фото и резюме — в папку кандидата латиницей
    assert client.post(f"/api/hr/c/{tok}/file", json={"kind": "photo", "data": PNG}).json()["n"] == 1
    assert client.post(f"/api/hr/c/{tok}/file", json={"kind": "resume", "data": PDF}).json()["n"] == 1
    assert client.post(f"/api/hr/c/{tok}/file", json={"kind": "resume", "data": "data:text/html;base64,PGI+"}).status_code == 400
    assert FakeDrive.up[0][0].endswith("/Kandidaty/" + FakeDrive.up[0][0].split("/Kandidaty/")[1])
    assert "sadykova-aygerim-87771234567" in FakeDrive.up[0][0] and FakeDrive.up[0][1] == "foto-01.png"
    assert FakeDrive.up[1][1] == "rezyume-sadykova-aygerim.pdf"
    assert client.post(f"/api/hr/c/{tok}/done").json()["ok"]
    m = client.get(f"/api/hr/c/{tok}").json()
    assert {k: m[k] for k in ("dir", "done", "files")} == {"dir": "art", "done": True, "files": {"photo": 1, "resume": 1}}
    assert len(m["photos"]) == 1 and m["photos"][0]["thumb"].startswith("/api/hr/files/")
    # HEAD 27.11: кандидат убирает лишнее фото — из анкеты пропадает, на Диске переезжает в «udaleno»; номер не повторяется
    moved = []
    monkeypatch.setattr(FakeDrive, "move", lambda self, fid, parent, name=None: moved.append((fid, parent)), raising=False)
    extra = client.post(f"/api/hr/c/{tok}/file", json={"kind": "photo", "data": PNG}).json()
    assert extra["n"] == 2 and FakeDrive.up[-1][1] == "foto-02.png"
    assert client.delete(f"/api/hr/c/{tok}/file/{extra['id']}").json()["ok"]
    assert moved and moved[0][1].endswith("/udaleno") and client.get(f"/api/hr/c/{tok}").json()["files"]["photo"] == 1
    assert client.delete(f"/api/hr/c/{tok}/file/{extra['id']}").status_code == 404
    assert client.delete(f"/api/hr/c/{'x' * 20}/file/{extra['id']}").status_code == 404
    assert rows["87771234567"][:3] == ("Художники", "Пригласить", "Художник")

    # заполнил второй раз, пока ведём, — та же карточка
    assert client.post("/api/hr/apply", json={"dir": "art", "answers": ANS}).json() == {"token": tok, "again": True}

    # HEAD: доска; чужим не видно
    assert client.get("/api/hr/candidates", headers=hdr(5555)).status_code == 403
    b = client.get("/api/hr/candidates", headers=hdr(1000)).json()
    assert b["new"] == 1 and len(b["items"]) == 1
    it = b["items"][0]
    assert it["phone"] == "87771234567" and it["prior"]["status"] == "Резерв" and it["thumb"].startswith("/api/hr/files/")
    cid = it["id"]
    cd = client.get(f"/api/hr/candidates/{cid}", headers=hdr(1000)).json()
    a = cd["answers"]
    assert a["style"] == ["Реализм", "Орнамент, этно", "Поп-арт"] and a["style_other"] == "гризайль"
    assert a["theme"] == ["Детская"] and "junk" not in a and a["resume_text"] == "Расписала 3 кафе"
    assert cd["hint"]["code"] == "artist" and cd["hint"]["score"] == 7 and "руководил людьми" in cd["hint"]["why"]
    assert cd["roles"][0] == ["support", "Саппорт"] and a["schedule"] == "Полный день"
    assert len(cd["files"]) == 2 and cd["files"][1]["url"].startswith("https://drive.google.com/file/d/")

    # шаги: звёзды и заметка, резерв без причины нельзя
    r = client.post(f"/api/hr/candidates/{cid}", json={"stage": "interview", "stars": 4, "note": "сильная в шрифтах"}, headers=hdr(1000)).json()
    assert r["stage"] == "interview" and r["stars"] == 4
    assert client.post(f"/api/hr/candidates/{cid}", json={"stage": "reserve"}, headers=hdr(1000)).status_code == 400
    assert client.post(f"/api/hr/candidates/{cid}", json={"stage": "hired", "hired_role": "head"}, headers=hdr(1000)).status_code == 400
    with db.pool.connection() as c:
        c.execute("""INSERT INTO constants_versions (values, checksum) VALUES (%s, 'h1')""",
                  ('{"pay.support.shift": {"value": "10 000", "status": "Утверждено"}}',))
    client.post(f"/api/hr/candidates/{cid}", json={"stage": "trial", "trial_on": "2026-11-28"}, headers=hdr(1000))
    r = client.post(f"/api/hr/candidates/{cid}", json={"stage": "hired"}, headers=hdr(1000)).json()
    assert r["stage"] == "hired" and r["hired_role"] == "support"
    assert rows["87771234567"][1] == "В команде" and staff == [("Садыкова Айгерим", "Саппорт", True)]

    # входит в приложение с тем же телефоном — роль и зона уже стоят, HEAD не ждёт
    me = client.post("/api/register", json={"full_name": "Айгерим Садыкова", "phone": "8 (777) 123 45 67"}, headers=hdr(7777)).json()
    me = client.get("/api/me", headers=hdr(7777)).json()
    assert me["role_code"] == "support" and me["status"] == "active" and "mural" in me["zones"]
    assert client.get(f"/api/hr/candidates/{cid}", headers=hdr(1000)).json()["person_id"] == me["id"]
    # пробная смена — в ФОТ только потому, что приняли (HEAD 26.11)
    with db.pool.connection() as c:
        acc = c.execute("SELECT a.amount, a.detail FROM fin_accruals a JOIN fin_payees f ON f.id=a.payee_id WHERE f.person_id=%s", (me["id"],)).fetchall()
    assert len(acc) == 1 and float(acc[0]["amount"]) == 10000 and "Пробная смена 28.11" in acc[0]["detail"]
    assert client.get(f"/api/hr/candidates/{cid}", headers=hdr(1000)).json()["trial_paid"]
    # чужой телефон — как раньше, ждёт роль
    client.post("/api/register", json={"full_name": "Кто-то", "phone": "87000000000"}, headers=hdr(7778))
    assert client.get("/api/me", headers=hdr(7778)).json()["status"] == "pending"
    p = client.get("/api/head/pulse", headers=hdr(1000)).json()
    assert p["hr"] == {"new": 0, "waiting": 0, "trial_late": 0, "guest_wait": 0, "trial_done": [], "co_new": 0, "interview_late": 0, "noapp": 0, "agree_late": 0}

    # знакомство (HEAD 26.11): принятый сначала читает правила роли и ТБ и принимает соглашение — до этого смены закрыты
    assert me["onboard"] == ["duties", "safety", "nda"]
    import pytest
    from fastapi import HTTPException
    from artgame import onboard, work
    with db.pool.connection() as c, pytest.raises(HTTPException) as ex:
        work.check_zone(c, me, "mural", 1)
    assert ex.value.status_code == 403 and "знакомство" in ex.value.detail
    ob = client.get("/api/onboard", headers=hdr(7777)).json()
    assert ob["required"] and [s["doc"] for s in ob["steps"]] == ["duties", "safety", "nda"] and ob["nda"]["draft"]
    assert client.post("/api/onboard/ack", json={"doc": "duties", "version": "app", "sha256": "abcd1234ef"}, headers=hdr(7777)).json()["pending"] == ["safety", "nda"]
    client.post("/api/onboard/ack", json={"doc": "safety", "version": "app", "sha256": "abcd1234ef"}, headers=hdr(7777))
    nda = {"doc": "nda", "version": ob["nda"]["version"], "sha256": ob["nda"]["sha256"], "full_name": "Садыкова Айгерим Маратовна", "agree": True}
    assert client.post("/api/onboard/ack", json={**nda, "sha256": "old-version-sha"}, headers=hdr(7777)).status_code == 409
    assert client.post("/api/onboard/ack", json={**nda, "agree": False}, headers=hdr(7777)).status_code == 400
    assert client.post("/api/onboard/ack", json=nda, headers=hdr(7777)).json()["pending"] == []
    assert client.get("/api/me", headers=hdr(7777)).json()["onboard"] == []
    with db.pool.connection() as c:
        row = c.execute("SELECT * FROM onboard_acks WHERE person_id=%s AND doc='nda'", (me["id"],)).fetchone()
    assert row["full_name"] == "Садыкова Айгерим Маратовна" and row["sha256"] == onboard.NDA_SHA and row["phone"]
    cd = client.get(f"/api/hr/candidates/{cid}", headers=hdr(1000)).json()["onboard"]
    assert cd["done"] and all(s["done"] for s in cd["steps"])
    # новая версия соглашения — принять заново; старые сотрудники без «отправить на ознакомление» не трогаем
    monkeypatch.setattr(onboard, "NDA_SHA", "v2sha")
    assert client.get("/api/me", headers=hdr(7777)).json()["onboard"] == ["nda"]
    with db.pool.connection() as c:
        c.execute("UPDATE people SET status='active', role_code='artist' WHERE tg_id=7778")
    assert client.get("/api/me", headers=hdr(7778)).json()["onboard"] == []
    pid = client.get("/api/me", headers=hdr(7778)).json()["id"]
    assert client.post(f"/api/onboard/send/{pid}", headers=hdr(7777)).status_code == 403
    assert client.post(f"/api/onboard/send/{pid}", headers=hdr(1000)).json()["ok"]
    assert client.get("/api/me", headers=hdr(7778)).json()["onboard"] == ["duties", "safety", "nda"]


def test_rejected_status_and_latin():
    assert hr.latin("Шынәсіл Әділет") == "shynasil-adilet"
    assert hr_sheets.phone("+7 (777) 123-45-67") == hr_sheets.phone("7771234567") == "87771234567"
    assert hr_sheets.status_of({"stage": "rejected", "self_refused": True}) == "Не актуален"
    assert hr_sheets.status_of({"stage": "rejected", "self_refused": False}) == "Не приглашать"


def test_delete_test_candidate(client, monkeypatch):
    """HEAD 28.11 «просто удали»: тестовая анкета — из приложения, строка базы очищается, папка — в корзину."""
    monkeypatch.setattr(drive, "Drive", FakeDrive)
    trashed, cleared = [], []
    monkeypatch.setattr(FakeDrive, "trash", lambda self, fid: trashed.append(fid), raising=False)
    monkeypatch.setattr(hr_sheets, "find_prior", lambda ph: None)
    monkeypatch.setattr(hr_sheets, "base_upsert", lambda sheet, c, lvl, url: 7)
    monkeypatch.setattr(hr_sheets, "base_clear", lambda sheet, ph: cleared.append((sheet, ph)) or 7)
    client.post("/api/register", json={"full_name": "HEAD"}, headers=hdr(1000))
    tok = client.post("/api/hr/apply", json={"dir": "art", "answers": {**ANS, "full_name": "Данила", "phone": "89774100011"}}).json()["token"]
    client.post(f"/api/hr/c/{tok}/file", json={"kind": "photo", "data": PNG})
    client.post(f"/api/hr/c/{tok}/done")
    cid = client.get("/api/hr/candidates", headers=hdr(1000)).json()["items"][0]["id"]
    assert client.delete(f"/api/hr/candidates/{cid}", headers=hdr(5555)).status_code == 403
    assert client.delete(f"/api/hr/candidates/{cid}", headers=hdr(1000)).json() == {"ok": True, "left": []}
    assert client.get("/api/hr/candidates", headers=hdr(1000)).json()["items"] == []
    assert cleared == [("Художники", "89774100011")] and trashed and client.get(f"/api/hr/c/{tok}").status_code == 404
    with db.pool.connection() as c:
        assert c.execute("SELECT count(*) AS n FROM candidate_files").fetchone()["n"] == 0


def test_trial_day_review(client, monkeypatch):
    """HEAD 28.11: пробный день — под руководством куратора ГИП сделки; он оценивает звёздами, 7 пунктами, итогом и
    подробным комментарием; HEAD видит оценку в карточке и строку в Пульте, если не оценено."""
    from datetime import date, timedelta, datetime, timedelta
    from artgame import notify
    monkeypatch.setattr(drive, "Drive", FakeDrive)
    monkeypatch.setattr(hr_sheets, "find_prior", lambda ph: None)
    monkeypatch.setattr(hr_sheets, "base_upsert", lambda sheet, c, lvl, url: 7)
    sent = []
    monkeypatch.setattr(notify, "SEND", lambda tg, text, rows=None: sent.append((tg, text)))
    from artgame.config import settings
    monkeypatch.setattr(settings, "head_tg_id", 1000)
    client.post("/api/register", json={"full_name": "HEAD"}, headers=hdr(1000))
    client.post("/api/register", json={"full_name": "Гип Главный"}, headers=hdr(2001))
    with db.pool.connection() as c:
        gip = c.execute("UPDATE people SET status='active', role_code='lead_artist' WHERE tg_id=2001 RETURNING id").fetchone()["id"]
        c.execute("INSERT INTO objects (id, title, city, bitrix_stage, gip_person_id) VALUES (881, 'Кафе Нур', 'Астана', 'UC_AV00QK', %s)", (gip,))
    tok = client.post("/api/hr/apply", json={"dir": "art", "answers": ANS}).json()["token"]
    client.post(f"/api/hr/c/{tok}/done")
    cid = client.get("/api/hr/candidates", headers=hdr(1000)).json()["items"][0]["id"]
    objs = client.get(f"/api/hr/candidates/{cid}", headers=hdr(1000)).json()["objects"]
    assert {"id": 881, "title": "Кафе Нур", "city": "Астана", "gip": "Гип Главный"} in objs   # список проектов в работе (HEAD 28.11)
    from artgame import tgbot, hrbot
    bot = []
    monkeypatch.setattr(tgbot, "CALL", lambda m, **kw: bot.append((kw.get("chat_id"), kw.get("text"), kw.get("reply_markup"))))
    sec = {"X-Telegram-Bot-Api-Secret-Token": tgbot.hook_secret()}
    # кандидат после анкеты жмёт «Получать ответы в Telegram» → бот привязывает (HEAD 28.11)
    client.post("/api/tg/hook", json={"message": {"chat": {"id": 7777, "type": "private"}, "from": {"first_name": "Айгерим"},
                                                  "text": f"/start c_{tok}"}}, headers=sec)
    assert bot[-1][0] == 7777 and "готово" in bot[-1][1] and client.get(f"/api/hr/c/{tok}").json()["bot"]
    # HEAD назначает пробную без даты — день выбирает кандидат, бот сам пишет ему
    client.post(f"/api/hr/candidates/{cid}", json={"stage": "trial", "trial_object": 881}, headers=hdr(1000))
    t = client.get(f"/api/hr/candidates/{cid}", headers=hdr(1000)).json()["trial"]
    assert t["by"] == gip and t["invite"]["state"] == "pick" and t["cand_bot"]
    assert any(c == 7777 and "Выберите удобный день" in x and "?me=" in kb["inline_keyboard"][-1][0]["url"]
               and kb["inline_keyboard"][0][0]["callback_data"].startswith(f"tr_d_{cid}_") for c, x, kb in bot)
    assert any(tg == 2001 and "Пробный день кандидата: Садыкова Айгерим" in x and "Кафе Нур" in x for tg, x in sent)
    me = client.get(f"/api/hr/c/{tok}").json()["status"]
    assert me["step"] == "trial" and me["state"] == "pick" and len(me["days"]) == 14 and "who_phone" not in me
    assert client.get("/api/hr/trials", headers=hdr(2001)).json()["items"] == []   # день ещё не выбран
    from zoneinfo import ZoneInfo
    tmr = (datetime.now(ZoneInfo("Asia/Almaty")).date() + timedelta(days=1)).isoformat()   # «завтра» по Алматы: после полуночи там UTC ещё вчера
    assert client.post(f"/api/hr/c/{tok}/trial-day", json={"day": date.today().isoformat()}).status_code == 400
    assert client.post(f"/api/hr/c/{tok}/trial-day", json={"day": tmr}).json()["ok"]
    assert any(tg == 2001 and "предложен" in x for tg, x in sent)
    # куратор ГИП подтверждает с временем и местом — кандидат получает приглашение с телефоном куратора
    mine = client.get("/api/hr/trials", headers=hdr(2001)).json()["items"]
    assert [x["state"] for x in mine] == ["wait"] and mine[0]["phone"] == "87771234567"
    # HEAD 09.12: куратор видит анкету целиком (без желаемого дохода); чужой — нет
    cc = client.get(f"/api/hr/trials/{cid}/cand", headers=hdr(2001)).json()
    assert cc["full_name"] == "Садыкова Айгерим" and cc["qa"] and "photos" in cc
    assert "300 000" not in str(cc) and "Расписала 3 кафе" == cc["resume_text"]
    assert client.get(f"/api/hr/trials/{cid}/cand", headers=hdr(5555)).status_code in (403, 404)
    assert client.post(f"/api/hr/trials/{cid}/confirm", json={"day": tmr, "time": "9:30"}, headers=hdr(5555)).status_code in (403, 404)
    r = client.post(f"/api/hr/trials/{cid}/confirm", json={"day": tmr, "time": "09:30", "place": "ТРЦ Mega, вход 3", "bring": "рабочую одежду"},
                    headers=hdr(2001)).json()
    assert r["sent"]
    inv = [x for c, x, _ in bot if c == 7777 and "ждём вас на пробный день" in x][-1]
    assert "09:30" in inv and "ТРЦ Mega" in inv and "Гип Главный" in inv and "рабочую одежду" in inv
    me = client.get(f"/api/hr/c/{tok}").json()["status"]
    assert me["state"] == "ok" and me["time"] == "09:30" and me["who"] == "Гип Главный"
    # накануне в 18:00 — напоминание обоим, один раз
    from datetime import datetime
    with db.pool.connection() as conn, conn.transaction():
        assert hrbot.tick(conn, datetime.now(hrbot.ALMATY).replace(hour=17))["remind"] == 0
        assert hrbot.tick(conn, datetime.now(hrbot.ALMATY).replace(hour=18))["remind"] == 1
        assert hrbot.tick(conn, datetime.now(hrbot.ALMATY).replace(hour=19))["remind"] == 0
    assert any(c == 7777 and x.startswith("Напоминаем: завтра") for c, x, _ in bot) and any(tg == 2001 and "Завтра пробный день" in x for tg, x in sent)
    # день прошёл, оценки нет — Пульт HEAD и одно напоминание куратору
    with db.pool.connection() as conn:
        conn.execute("UPDATE candidates SET trial_on=current_date - 1 WHERE id=%s", (cid,))
    t = client.get(f"/api/hr/candidates/{cid}", headers=hdr(1000)).json()["trial"]
    assert t["late"] and not t["at"]
    assert client.get("/api/head/pulse", headers=hdr(1000)).json()["hr"]["trial_late"] == 1
    with db.pool.connection() as conn, conn.transaction():
        assert hrbot.tick(conn, datetime.now(hrbot.ALMATY).replace(hour=11))["nag"] == 1
    mine = client.get("/api/hr/trials", headers=hdr(2001)).json()["items"]
    assert [x["id"] for x in mine] == [cid] and mine[0]["object"] == "Кафе Нур"
    card = client.get(f"/api/hr/trials/{cid}", headers=hdr(2001)).json()
    assert len(card["items"]) == 7 and "300 000" not in str(card)
    assert client.get(f"/api/hr/trials/{cid}", headers=hdr(5555)).status_code in (403, 404)
    wheel = {k: 7 for k, _, _ in card["wheel"]} | {"time": 10, "speed": 3}   # шкала 1–10 (HEAD 01.12)   # HEAD 01.12: колесо баланса, 12 пунктов
    assert len(card["wheel"]) == 12
    good = {"stars": 4, "wheel": wheel, "verdict": "take", "comment": "Пришла вовремя, сразу включилась в подготовку. " * 4, "next_kind": "date", "next_day": tmr, "next_note": "Кафе Нур, 9:00"}
    assert client.post(f"/api/hr/trials/{cid}", json={**good, "next_kind": ""}, headers=hdr(2001)).status_code == 400   # HEAD 01.12: обязательно
    assert client.post(f"/api/hr/trials/{cid}", json={**good, "next_day": None}, headers=hdr(2001)).status_code == 400
    assert client.post(f"/api/hr/trials/{cid}", json={**good, "wheel": {**wheel, "team": 0}}, headers=hdr(2001)).status_code == 400
    assert client.post(f"/api/hr/trials/{cid}", json={**good, "wheel": {**wheel, "team": 11}}, headers=hdr(2001)).status_code == 400
    assert client.post(f"/api/hr/trials/{cid}", json={**good, "comment": "норм"}, headers=hdr(2001)).status_code == 400
    assert client.post(f"/api/hr/trials/{cid}", json={**good, "verdict": "x"}, headers=hdr(2001)).status_code == 400
    assert client.post(f"/api/hr/trials/{cid}", json=good, headers=hdr(2001)).json()["ok"]
    assert client.post(f"/api/hr/trials/{cid}", json=good, headers=hdr(2001)).status_code == 409
    assert any(tg == 1000 and "★★★★" in x and "Брать" in x for tg, x in sent)
    t = client.get(f"/api/hr/candidates/{cid}", headers=hdr(1000)).json()["trial"]
    assert t["stars"] == 4 and t["verdict"] == "Брать" and t["reviewer"] == "Гип Главный" and len(t["wheel"]) == 12 and not t["late"]
    assert ["Пунктуальность", 10] in t["wheel"] and ["Скорость", 3] in t["wheel"]
    assert client.get("/api/hr/trials", headers=hdr(2001)).json()["items"] == []
    hp = client.get("/api/head/pulse", headers=hdr(1000)).json()["hr"]
    assert hp["trial_late"] == 0
    # HEAD 01.12: оценка куратора — на Пульте, пока HEAD не решил
    assert [(x["id"], x["stars"], x["verdict"], x["by"]) for x in hp["trial_done"]] == [(cid, 4, "Брать", "Гип Главный")] and "вовремя" in hp["trial_done"][0]["comment"]
    assert any(tg == 1000 and "Реши в Пульте" in x and "вовремя" in x for tg, x in sent)
    assert hp["trial_done"][0]["next"] == f"{tmr[8:10]}.{tmr[5:7]}, Кафе Нур, 9:00" and any("Следующий выход: " + tmr[8:10] in x for _, x in sent)
    assert client.post(f"/api/hr/trials/{cid}/noshow", headers=hdr(2001)).status_code == 409
    # решение HEAD — бот сам пишет кандидату
    client.post(f"/api/hr/candidates/{cid}", json={"stage": "hired", "hired_role": "support"}, headers=hdr(1000))
    assert any(c == 7777 and "вы в команде ARTGAME" in x and "web_app" in kb["inline_keyboard"][0][0] for c, x, kb in bot)
    assert client.get("/api/head/pulse", headers=hdr(1000)).json()["hr"]["trial_done"] == []

    # второй кандидат без Telegram: «Не пришёл» — итог без звёзд, HEAD узнаёт сразу
    tok2 = client.post("/api/hr/apply", json={"dir": "art", "answers": {**ANS, "phone": "87019998877", "full_name": "Ким Олег"}}).json()["token"]
    client.post(f"/api/hr/c/{tok2}/done")
    assert any(tg == 1000 and "Новая анкета: Ким Олег" in x for tg, x in sent)
    cid2 = [x for x in client.get("/api/hr/candidates", headers=hdr(1000)).json()["items"] if x["full_name"] == "Ким Олег"][0]["id"]
    client.post(f"/api/hr/candidates/{cid2}", json={"stage": "trial", "trial_on": tmr, "trial_object": 881}, headers=hdr(1000))
    t = client.get(f"/api/hr/candidates/{cid2}", headers=hdr(1000)).json()["trial"]
    assert t["invite"]["state"] == "wait" and not t["cand_bot"]
    client.post(f"/api/hr/trials/{cid2}/confirm", json={"day": tmr, "time": "10:00", "place": "Кафе Нур"}, headers=hdr(2001))
    assert client.post(f"/api/hr/candidates/{cid2}/invite-sent", headers=hdr(1000)).json()["sent_at"]
    assert client.post(f"/api/hr/trials/{cid2}/noshow", headers=hdr(2001)).json()["ok"]
    t = client.get(f"/api/hr/candidates/{cid2}", headers=hdr(1000)).json()["trial"]
    assert t["noshow"] and t["verdict"] == "Не брать"
    assert any(tg == 1000 and "Ким Олег: не пришёл" in x for tg, x in sent)


def test_guest_week(client, monkeypatch):
    """HEAD 28.11: гостевая неделя — вход через бот, только смены; через 3 смены куратор рекомендует, HEAD решает;
    нет решения 2 дня — продление; «Принять» снимает гостя и начисляет пробную."""
    from datetime import date, datetime, timedelta
    from artgame import notify, tgbot, hrbot
    monkeypatch.setattr(drive, "Drive", FakeDrive)
    monkeypatch.setattr(hr_sheets, "find_prior", lambda ph: None)
    monkeypatch.setattr(hr_sheets, "base_upsert", lambda sheet, c, lvl, url: 7)
    monkeypatch.setattr(hr_sheets, "staff_append", lambda *a, **k: None)
    sent, bot = [], []
    monkeypatch.setattr(notify, "SEND", lambda tg, text, rows=None: sent.append((tg, text)))
    monkeypatch.setattr(tgbot, "CALL", lambda m, **kw: bot.append((kw.get("chat_id"), kw.get("text"))))
    from artgame.config import settings
    monkeypatch.setattr(settings, "head_tg_id", 1000)
    client.post("/api/register", json={"full_name": "HEAD"}, headers=hdr(1000))
    client.post("/api/register", json={"full_name": "Гип Главный"}, headers=hdr(2001))
    with db.pool.connection() as c:
        gip = c.execute("UPDATE people SET status='active', role_code='lead_artist' WHERE tg_id=2001 RETURNING id").fetchone()["id"]
        c.execute("INSERT INTO objects (id, title, city, bitrix_stage, gip_person_id) VALUES (882, 'Кафе Гость', 'Астана', 'UC_AV00QK', %s)", (gip,))
    tok = client.post("/api/hr/apply", json={"dir": "art", "answers": ANS}).json()["token"]
    client.post(f"/api/hr/c/{tok}/done")
    cid = client.get("/api/hr/candidates", headers=hdr(1000)).json()["items"][0]["id"]
    client.post(f"/api/hr/candidates/{cid}", json={"stage": "trial", "trial_object": 882}, headers=hdr(1000))
    with db.pool.connection() as conn:
        conn.execute("UPDATE candidates SET tg_id=7777 WHERE id=%s", (cid,))
    first = (date.today() + timedelta(days=2)).isoformat()
    pv = client.get(f"/api/hr/candidates/{cid}/guest-text?first_on={first}&note=Кафе Гость, 9:00", headers=hdr(1000)).json()["text"]
    assert "Первый выход" in pv and "Кафе Гость, 9:00" in pv and "Гип Главный" in pv and "Начать смену" in pv   # HEAD видит до нажатия
    r = client.post(f"/api/hr/candidates/{cid}", json={"stage": "guest", "hired_role": "support", "guest_first_on": first, "guest_first_note": "Кафе Гость, 9:00"}, headers=hdr(1000))
    assert r.status_code == 200 and r.json()["stage"] == "guest" and r.json()["guest_info_at"]
    # HEAD 01.12 «непонятно, что ей делать»: человеку — день, место, куратор, как начать; куратору — кто к нему выходит
    assert any(x and x == pv for _, x in bot)
    assert any(tg == 2001 and "выходит к тебе" in x for tg, x in sent + bot)
    # входит через бот с тем же телефоном — роль стоит, гость на 7 дней
    client.post("/api/register", json={"full_name": "Айгерим Садыкова", "phone": "+7 777 123 45 67"}, headers=hdr(7777))
    me = client.get("/api/me", headers=hdr(7777)).json()
    assert me["role_code"] == "support" and me["guest_until"]
    with db.pool.connection() as conn:
        pid = me["id"]
        assert conn.execute("SELECT trial_acc FROM candidates WHERE id=%s", (cid,)).fetchone()["trial_acc"] is None   # пробная — при приёме
        for i in range(3):
            conn.execute("""INSERT INTO shifts (client_uid, person_id, object_id, zone_code, started_at, ended_at)
                            VALUES (gen_random_uuid(), %s, 882, 'mural', now() + %s * interval '1 hour', now() + %s * interval '1 hour')""",
                         (pid, i, i + 1))
    g = client.get(f"/api/hr/candidates/{cid}", headers=hdr(1000)).json()["guest"]
    assert g["in_app"] and g["shifts"] == 3 and not g["asked"]
    with db.pool.connection() as conn, conn.transaction():
        assert hrbot.tick(conn).get("guest") == 1
    assert any(tg == 2001 and "Гостевая неделя" in x for tg, x in sent) and any(tg == 1000 and "Решение — в Пульте" in x for tg, x in sent)
    assert client.get("/api/head/pulse", headers=hdr(1000)).json()["hr"]["guest_wait"] == 1
    # куратор рекомендует
    mine = client.get("/api/hr/trials", headers=hdr(2001)).json()["items"]
    assert [x["state"] for x in mine] == ["guest"] and mine[0]["shifts"] == 3
    rec = {"stars": 4, "verdict": "take", "comment": "Выходил вовремя, проклейку освоил, фон пока медленно. Брать саппортом, толк будет."}
    assert client.post(f"/api/hr/trials/{cid}/guest", json={**rec, "comment": "ок"}, headers=hdr(2001)).status_code == 400
    assert client.post(f"/api/hr/trials/{cid}/guest", json=rec, headers=hdr(2001)).json()["ok"]
    assert any(tg == 1000 and "Реши в Пульте" in x for tg, x in sent)
    # нет решения 2 дня — продление само
    with db.pool.connection() as conn, conn.transaction():
        conn.execute("UPDATE candidates SET guest_asked_at=now() - interval '3 days' WHERE id=%s", (cid,))
        assert hrbot.tick(conn).get("extended") == 1
    g = client.get(f"/api/hr/candidates/{cid}", headers=hdr(1000)).json()["guest"]
    assert g["extended"] == 1 and not g["asked"]
    # HEAD: продлить вручную и принять
    assert client.post(f"/api/hr/candidates/{cid}/guest-extend", headers=hdr(1000)).json()["ok"]
    assert client.post(f"/api/hr/candidates/{cid}/guest-extend", headers=hdr(7777)).status_code == 403
    with db.pool.connection() as conn:
        conn.execute("UPDATE candidates SET tg_id=7777 WHERE id=%s", (cid,))
    c = client.post(f"/api/hr/candidates/{cid}", json={"stage": "hired", "hired_role": "support"}, headers=hdr(1000)).json()
    assert c["stage"] == "hired"
    assert client.get("/api/me", headers=hdr(7777)).json()["guest_until"] is None
    assert any(x and "вы в команде ARTGAME" in x for _, x in bot)
    # HEAD 01.12 «нажал гостевая неделя и потом принять — откати»: шаг назад — снова гость; ещё раз — снова решение после пробной
    cleared = []
    monkeypatch.setattr(hr_sheets, "staff_clear", lambda ph: cleared.append(ph))
    with db.pool.connection() as conn:
        conn.execute("UPDATE candidates SET staff_at=now() WHERE id=%s", (cid,))
    u = client.post(f"/api/hr/candidates/{cid}/undo", headers=hdr(1000)).json()
    assert u["stage"] == "guest" and "снова гостевая неделя" in u["undone"] and cleared == ["87771234567"]
    assert client.get("/api/me", headers=hdr(7777)).json()["guest_until"]
    # HEAD 08.12 (Гюзаль: «0 смен», а смены есть): откат к гостю не стирает дату прихода, смены недели видны
    with db.pool.connection() as conn:
        k = conn.execute("""SELECT count(*) AS n FROM shifts WHERE person_id=(SELECT id FROM people WHERE tg_id=7777)
                            AND status IN ('submitted','approved')""").fetchone()["n"]
        assert k > 0 and conn.execute("SELECT hired_at FROM candidates WHERE id=%s", (cid,)).fetchone()["hired_at"]
    assert client.get(f"/api/hr/candidates/{cid}", headers=hdr(1000)).json()["guest"]["shifts"] == k
    with db.pool.connection() as conn:   # старые карточки, где откат уже стёр дату, — тоже не 0
        conn.execute("UPDATE candidates SET hired_at=NULL WHERE id=%s", (cid,))
    assert client.get(f"/api/hr/candidates/{cid}", headers=hdr(1000)).json()["guest"]["shifts"] == k
    pipe = next(x for x in client.get("/api/hr/candidates", headers=hdr(1000)).json()["items"] if x["id"] == cid)["pipe"]
    assert "смены закрыты" not in pipe["now"] and "(0 смен)" not in pipe["now"]
    ex = client.post(f"/api/hr/candidates/{cid}/guest-info", headers=hdr(1000)).json()
    assert ex["sent"] and ex["text"].startswith("Предыдущее сообщение отправлено по ошибке")   # HEAD 01.12 «добавь»
    assert not client.post(f"/api/hr/candidates/{cid}/guest-info", headers=hdr(1000)).json()["text"].startswith("Предыдущее")   # один раз
    # HEAD 01.12: «первый выход не указан» — HEAD ставит день и место прямо в блоке гостя
    d3 = (date.today() + timedelta(days=3)).isoformat()
    ex = client.post(f"/api/hr/candidates/{cid}/guest-info", json={"first_on": d3, "note": "Школа BI, 9:00"}, headers=hdr(1000)).json()
    assert "Школа BI, 9:00" in ex["text"] and "куратор напишет" not in ex["text"]
    c = client.get(f"/api/hr/candidates/{cid}", headers=hdr(1000)).json()
    assert c["guest_first_on"] == d3 and c["guest_first_note"] == "Школа BI, 9:00" and c["guest_info_at"]
    with db.pool.connection() as conn:
        assert conn.execute("SELECT count(*) AS n FROM fin_accruals WHERE ref=%s AND status='active'", (f"candidate:{cid}",)).fetchone()["n"] == 0
        conn.execute("UPDATE shifts SET status='cancelled' WHERE person_id=(SELECT id FROM people WHERE tg_id=7777)")
    u = client.post(f"/api/hr/candidates/{cid}/undo", headers=hdr(1000)).json()
    assert u["stage"] == "trial" and client.get("/api/me", headers=hdr(7777)).json()["role_code"] is None
    assert client.post(f"/api/hr/candidates/{cid}/undo", headers=hdr(1000)).status_code == 409


def test_trial_window_move(client, monkeypatch):
    """HEAD 28.11 (кейс Льва): окно дат вместо одной даты — кандидат выбирает день кнопкой в боте, куратор подтверждает;
    «Не смогу, перенести» отменяет день и снова даёт выбор; «Другие даты» — текстом куратору и HEAD; HEAD переносит окно."""
    from datetime import date, timedelta
    from artgame import notify, tgbot
    monkeypatch.setattr(drive, "Drive", FakeDrive)
    monkeypatch.setattr(hr_sheets, "find_prior", lambda ph: None)
    monkeypatch.setattr(hr_sheets, "base_upsert", lambda sheet, c, lvl, url: 7)
    sent, bot = [], []
    monkeypatch.setattr(notify, "SEND", lambda tg, text, rows=None: sent.append((tg, text)))
    monkeypatch.setattr(tgbot, "CALL", lambda m, **kw: bot.append((m, kw.get("chat_id"), kw.get("text"), kw.get("reply_markup"))))
    from artgame.config import settings
    monkeypatch.setattr(settings, "head_tg_id", 1000)
    client.post("/api/register", json={"full_name": "HEAD"}, headers=hdr(1000))
    client.post("/api/register", json={"full_name": "Гип Главный"}, headers=hdr(2001))
    with db.pool.connection() as c:
        gip = c.execute("UPDATE people SET status='active', role_code='lead_artist' WHERE tg_id=2001 RETURNING id").fetchone()["id"]
        c.execute("INSERT INTO objects (id, title, city, bitrix_stage, gip_person_id) VALUES (883, 'Школа BI', 'Астана', 'UC_AV00QK', %s)", (gip,))
    tok = client.post("/api/hr/apply", json={"dir": "art", "answers": ANS}).json()["token"]
    client.post(f"/api/hr/c/{tok}/done")
    cid = client.get("/api/hr/candidates", headers=hdr(1000)).json()["items"][0]["id"]
    sec = {"X-Telegram-Bot-Api-Secret-Token": tgbot.hook_secret()}
    hook = lambda body: client.post("/api/tg/hook", json=body, headers=sec)  # noqa: E731
    press = lambda data, who=7777: hook({"callback_query": {"id": "q", "from": {"id": who}, "data": data}})  # noqa: E731
    hook({"message": {"chat": {"id": 7777, "type": "private"}, "from": {"first_name": "А"}, "text": f"/start c_{tok}"}})
    d = lambda n: date.today() + timedelta(days=n)  # noqa: E731
    # HEAD: окно на 3 дня через 3 дня
    assert client.post(f"/api/hr/candidates/{cid}", json={"stage": "trial", "trial_object": 883, "trial_from": d(3).isoformat()},
                       headers=hdr(1000)).status_code == 400
    client.post(f"/api/hr/candidates/{cid}", json={"stage": "trial", "trial_object": 883, "trial_from": d(3).isoformat(),
                                                     "trial_to": d(5).isoformat()}, headers=hdr(1000))
    m = [x for x in bot if x[0] == "sendMessage" and x[1] == 7777][-1]
    assert f"с {d(3):%d.%m} по {d(5):%d.%m}" in m[2]
    days = [b["callback_data"] for row in m[3]["inline_keyboard"][:-1] for b in row]
    assert days == [f"tr_d_{cid}_{d(i):%Y%m%d}" for i in (3, 4, 5)] and m[3]["inline_keyboard"][-1][0]["text"] == "Другие даты"
    me = client.get(f"/api/hr/c/{tok}").json()["status"]
    assert me["days"] == [d(i).isoformat() for i in (3, 4, 5)]
    # чужая кнопка и день вне окна — нет
    press(f"tr_d_{cid}_{d(4):%Y%m%d}", who=9999)
    assert [x for x in bot if x[0] == "answerCallbackQuery"][-1][2] == "Кнопка не ваша"
    press(f"tr_d_{cid}_{d(9):%Y%m%d}")
    assert [x for x in bot if x[0] == "answerCallbackQuery"][-1][2] == "Выбери день из списка"
    # кандидат жмёт день → куратору «подтверди»
    press(f"tr_d_{cid}_{d(4):%Y%m%d}")
    assert any(tg == 2001 and f"предложен {d(4):%d.%m}" in x for tg, x in sent)
    r = client.post(f"/api/hr/trials/{cid}/confirm", json={"day": d(4).isoformat(), "time": "10:00", "place": "Школа BI"}, headers=hdr(2001)).json()
    assert r["sent"]
    inv = [x for x in bot if x[0] == "sendMessage" and x[1] == 7777 and "ждём вас" in (x[2] or "")][-1]
    assert [b["callback_data"] for b in inv[3]["inline_keyboard"][0]] == [f"tr_ok_{cid}", f"tr_mv_{cid}"]
    press(f"tr_ok_{cid}")
    assert any(tg == 2001 and "подтвердил: придёт" in x for tg, x in sent)
    assert client.get(f"/api/hr/candidates/{cid}", headers=hdr(1000)).json()["trial"]["invite"]["coming"]
    # «Не смогу, перенести» — день отменён, снова выбор из окна; куратору и HEAD
    sent.clear()
    press(f"tr_mv_{cid}")
    assert any(tg == 2001 and "день отменён" in x for tg, x in sent) and any(tg == 1000 and "Ничего делать не нужно" in x for tg, x in sent)
    me = client.get(f"/api/hr/c/{tok}").json()["status"]
    assert me["state"] == "pick" and me["day"] is None
    press(f"tr_ok_{cid}")
    assert [x for x in bot if x[0] == "answerCallbackQuery"][-1][2] == "Это приглашение уже неактуально"
    # ни один день не подходит — «Другие даты»
    sent.clear()
    assert client.post(f"/api/hr/c/{tok}/trial-other", json={"text": "с 7 декабря свободен"}).json()["ok"]
    assert any(tg == 2001 and "с 7 декабря свободен" in x for tg, x in sent) and any(tg == 1000 and "с 7 декабря" in x for tg, x in sent)
    assert client.get(f"/api/hr/c/{tok}").json()["status"]["other"] == "с 7 декабря свободен"
    # HEAD переносит окно — кандидату новые дни кнопками
    assert client.post(f"/api/hr/trials/{cid}/move", json={"date_from": d(8).isoformat(), "date_to": d(7).isoformat()}, headers=hdr(1000)).status_code == 400
    assert client.post(f"/api/hr/trials/{cid}/move", json={"date_from": d(8).isoformat(), "date_to": d(10).isoformat()}, headers=hdr(5555)).status_code in (403, 404)
    assert client.post(f"/api/hr/trials/{cid}/move", json={"date_from": d(8).isoformat(), "date_to": d(10).isoformat()}, headers=hdr(1000)).json()["bot"]
    m = [x for x in bot if x[0] == "sendMessage" and x[1] == 7777][-1]
    assert "переносим" in m[2] and m[3]["inline_keyboard"][0][0]["callback_data"] == f"tr_d_{cid}_{d(8):%Y%m%d}"
    me = client.get(f"/api/hr/c/{tok}").json()["status"]
    assert me["days"][0] == d(8).isoformat() and me["other"] is None
    # куратор тоже может перенести своё
    assert client.post(f"/api/hr/trials/{cid}/move", json={"date_from": d(2).isoformat(), "date_to": d(3).isoformat()}, headers=hdr(2001)).json()["ok"]
    assert any(tg == 1000 and "перенёс" in x for tg, x in sent)


def test_hr_nudges(client, monkeypatch):
    """HEAD 28.11: анкета раскрыта только при первом просмотре; сигналы HEAD — куратор 12 ч не подтверждает, кандидат сутки без «Старт»."""
    from datetime import datetime, timedelta
    from artgame import notify, hrbot
    monkeypatch.setattr(drive, "Drive", FakeDrive)
    monkeypatch.setattr(hr_sheets, "find_prior", lambda ph: None)
    monkeypatch.setattr(hr_sheets, "base_upsert", lambda sheet, c, lvl, url: 7)
    sent = []
    monkeypatch.setattr(notify, "SEND", lambda tg, text, rows=None: sent.append((tg, text)))
    from artgame.config import settings
    monkeypatch.setattr(settings, "head_tg_id", 1000)
    client.post("/api/register", json={"full_name": "HEAD"}, headers=hdr(1000))
    client.post("/api/register", json={"full_name": "Гип Главный"}, headers=hdr(2001))
    with db.pool.connection() as c:
        gip = c.execute("UPDATE people SET status='active', role_code='lead_artist' WHERE tg_id=2001 RETURNING id").fetchone()["id"]
        c.execute("INSERT INTO objects (id, title, city, bitrix_stage, gip_person_id) VALUES (884, 'Кафе Сигнал', 'Астана', 'UC_AV00QK', %s)", (gip,))
    tok = client.post("/api/hr/apply", json={"dir": "art", "answers": ANS}).json()["token"]
    client.post(f"/api/hr/c/{tok}/done")
    cid = client.get("/api/hr/candidates", headers=hdr(1000)).json()["items"][0]["id"]
    assert client.get(f"/api/hr/candidates/{cid}", headers=hdr(1000)).json()["first_view"] is True
    assert client.get(f"/api/hr/candidates/{cid}", headers=hdr(1000)).json()["first_view"] is False
    from datetime import date
    client.post(f"/api/hr/candidates/{cid}", json={"stage": "trial", "trial_object": 884}, headers=hdr(1000))
    client.post(f"/api/hr/c/{tok}/trial-day", json={"day": (date.today() + timedelta(days=2)).isoformat()})
    inv = client.get(f"/api/hr/candidates/{cid}", headers=hdr(1000)).json()["trial"]["invite"]
    assert inv["state"] == "wait" and inv["wait_at"]
    later = datetime.now(hrbot.ALMATY) + timedelta(hours=13)
    with db.pool.connection() as conn, conn.transaction():
        n = hrbot.tick(conn, later)
        assert n.get("gip_late") == 1 and n.get("nostart") is None   # «Старт» — через сутки после шага
        n = hrbot.tick(conn, later + timedelta(hours=12))
        assert n.get("gip_late") is None and n.get("nostart") == 1
        assert not hrbot.tick(conn, later + timedelta(hours=13)).get("nostart")
    assert any(tg == 1000 and "12 ч не подтверждает" in x for tg, x in sent) and any(tg == 2001 and "Напоминаю" in x for tg, x in sent)
    assert any(tg == 1000 and "не нажимает «Старт»" in x for tg, x in sent)


def test_invite_direct(client, monkeypatch):
    """HEAD 28.11 «зайти сразу в приложение человеку, которого мы знаем»: без анкеты и пробной — роль по телефону, бот даёт вход."""
    from artgame import tgbot
    monkeypatch.setattr(drive, "Drive", FakeDrive)
    monkeypatch.setattr(hr_sheets, "base_upsert", lambda sheet, c, lvl, url: 7)
    monkeypatch.setattr(hr_sheets, "staff_append", lambda *a, **k: None)
    bot = []
    monkeypatch.setattr(tgbot, "CALL", lambda m, **kw: bot.append((kw.get("chat_id"), kw.get("text"), kw.get("reply_markup"))))
    client.post("/api/register", json={"full_name": "HEAD"}, headers=hdr(1000))
    lv = client.get("/api/hr/candidates", headers=hdr(1000)).json()["levels"]["art"]
    role = lv[0][0]
    assert client.post("/api/hr/invite", json={"full_name": "Знакомый Арман", "phone": "8701 555 11 22", "dir": "art", "role": role},
                       headers=hdr(2002)).status_code == 403
    # HEAD 03.12: гость без куратора — дыра (некому назначить первый выход и дать рекомендацию)
    bad = client.post("/api/hr/invite", json={"full_name": "Знакомый Арман", "phone": "8701 555 11 22", "dir": "art", "role": role, "guest": True},
                      headers=hdr(1000))
    assert bad.status_code == 400 and "куратор" in bad.json()["detail"]
    head_id = client.get("/api/me", headers=hdr(1000)).json()["id"]
    r = client.post("/api/hr/invite", json={"full_name": "Знакомый Арман", "phone": "8701 555 11 22", "dir": "art", "role": role, "guest": True,
                                            "trial_by": head_id}, headers=hdr(1000)).json()
    assert r["stage"] == "guest" and r["source"] == "invite" and r["token"] and r["trial_by_id"] == head_id
    assert client.post("/api/hr/invite", json={"full_name": "Знакомый Арман", "phone": "87015551122", "dir": "art", "role": role},
                       headers=hdr(1000)).status_code == 409
    assert client.post("/api/hr/invite", json={"full_name": "Кто-то", "phone": "87015550000", "dir": "art", "role": "head"},
                       headers=hdr(1000)).status_code == 400
    # ссылка на бот → «Старт» → кнопка «Открыть ARTGAME»
    sec = {"X-Telegram-Bot-Api-Secret-Token": tgbot.hook_secret()}
    client.post("/api/tg/hook", json={"message": {"chat": {"id": 8888, "type": "private"}, "from": {"first_name": "А"}, "text": f"/start c_{r['token']}"}}, headers=sec)
    assert any(c == 8888 and "гостевую неделю" in (x or "") and kb["inline_keyboard"][-1][0].get("web_app") for c, x, kb in bot)
    # входит в приложение с тем же телефоном — роль и гость сразу
    client.post("/api/register", json={"full_name": "Арман Знакомый", "phone": "+7 701 555 11 22"}, headers=hdr(8888))
    me = client.get("/api/me", headers=hdr(8888)).json()
    assert me["role_code"] == role and me["guest_until"]
    # HEAD 07.12 (HANTSO): маркетолог — задача в отделе встаёт сама при входе
    assert client.post("/api/hr/invite", json={"full_name": "Лиана Hantso", "phone": "87015559900", "dir": "video", "role": "marketer", "mkt_job": "smm"},
                       headers=hdr(1000)).status_code == 200
    client.post("/api/register", json={"full_name": "Лиана Hantso", "phone": "+7 701 555 99 00"}, headers=hdr(8890))
    me = client.get("/api/me", headers=hdr(8890)).json()
    assert me["role_code"] == "marketer" and me["mkt_job"] == "smm"


def test_guest_day_by_curator(client, monkeypatch):
    """HEAD 01.12: день первого выхода гостя вписывает куратор (HEAD — только решения); в указаниях и в кабинете — условия
    из «Значений»; на гостевой неделе пробная оплачивается."""
    from datetime import date, timedelta
    from artgame import notify, tgbot, hrbot
    monkeypatch.setattr(drive, "Drive", FakeDrive)
    monkeypatch.setattr(hr_sheets, "find_prior", lambda ph: None)
    monkeypatch.setattr(hr_sheets, "base_upsert", lambda sheet, c, lvl, url: 7)
    monkeypatch.setattr(hr_sheets, "staff_append", lambda *a, **k: None)
    sent, bot = [], []
    monkeypatch.setattr(notify, "SEND", lambda tg, text, rows=None: sent.append((tg, text)))
    monkeypatch.setattr(tgbot, "CALL", lambda m, **kw: bot.append((kw.get("chat_id"), kw.get("text"))))
    from artgame import bxsync
    monkeypatch.setattr(bxsync, "push", lambda *a, **k: None)
    from artgame.config import settings
    monkeypatch.setattr(settings, "head_tg_id", 1000)
    client.post("/api/register", json={"full_name": "HEAD"}, headers=hdr(1000))
    client.post("/api/register", json={"full_name": "Гип Главный"}, headers=hdr(2001))
    with db.pool.connection() as c:
        c.execute("""INSERT INTO constants_versions (values, checksum) VALUES (%s, 'h1')""",
                  ('{"pay.support.shift": {"value": "10 000", "status": "Утверждено"}, "pay.support.hour": {"value": "1 000", "status": "Утверждено"}}',))
        gip = c.execute("UPDATE people SET status='active', role_code='lead_artist' WHERE tg_id=2001 RETURNING id").fetchone()["id"]
        c.execute("INSERT INTO objects (id, title, city, bitrix_stage, gip_person_id) VALUES (883, 'Кафе Гость', 'Астана', 'UC_AV00QK', %s)", (gip,))
    tok = client.post("/api/hr/apply", json={"dir": "art", "answers": ANS}).json()["token"]
    client.post(f"/api/hr/c/{tok}/done")
    cid = client.get("/api/hr/candidates", headers=hdr(1000)).json()["items"][0]["id"]
    client.post(f"/api/hr/candidates/{cid}", json={"stage": "trial", "trial_object": 883}, headers=hdr(1000))
    with db.pool.connection() as conn:
        conn.execute("UPDATE candidates SET tg_id=7777, trial_on=current_date - 1, trial_by=%s WHERE id=%s", (gip, cid))
    # HEAD: «Гостевая неделя» без дня — человеку указания с условиями, куратору «договорись и впиши»
    r = client.post(f"/api/hr/candidates/{cid}", json={"stage": "guest", "hired_role": "support"}, headers=hdr(1000)).json()
    assert r["stage"] == "guest"
    txt = [x for tg, x in bot if tg == 7777][-1]
    assert "куратор свяжется" in txt and "10 000 ₸" in txt and "1 000 ₸ в час" in txt and "по понедельникам" in txt and "Пробный день тоже оплачиваем" in txt
    assert any(tg == 2001 and "Договорись с ним о первом выходе" in x for tg, x in sent + bot)
    # вход: пробная начисляется сразу (не ждём приёма)
    client.post("/api/register", json={"full_name": "Айгерим Садыкова", "phone": "+7 777 123 45 67"}, headers=hdr(7777))
    assert client.get(f"/api/hr/candidates/{cid}", headers=hdr(1000)).json()["trial_paid"]
    # кабинет гостя — условия
    me = client.get("/api/hr/guest/me", headers=hdr(7777)).json()
    assert me["guest"] and me["curator"] == "Гип Главный" and not me["first_on"] and any("10 000 ₸" in t for t in me["terms"])
    # куратор: карточка «договорись о первом выходе» → день и место → бот человеку, в команду объекта
    mine = client.get("/api/hr/trials", headers=hdr(2001)).json()["items"]
    assert [x["state"] for x in mine] == ["guestday"]
    d2 = (date.today() + timedelta(days=2)).isoformat()
    assert client.post(f"/api/hr/trials/{cid}/guest-day", json={"day": d2, "note": "к"}, headers=hdr(2001)).status_code == 422
    assert client.post(f"/api/hr/trials/{cid}/guest-day", json={"day": d2, "note": "Кафе Гость, 9:00"}, headers=hdr(7777)).status_code == 404
    g = client.post(f"/api/hr/trials/{cid}/guest-day", json={"day": d2, "note": "Кафе Гость, 9:00"}, headers=hdr(2001)).json()
    assert g["sent"] and "Кафе Гость, 9:00" in g["text"] and [x for tg, x in bot if tg == 7777][-1] == g["text"]
    assert client.get("/api/hr/trials", headers=hdr(2001)).json()["items"] == []
    with db.pool.connection() as conn:
        assert conn.execute("SELECT 1 FROM object_crew WHERE object_id=883 AND person_id=(SELECT id FROM people WHERE tg_id=7777)").fetchone()
        # уже спрошенного куратора тик не дёргает ещё раз
        assert not hrbot.tick(conn).get("guest_day")
    assert client.get("/api/hr/guest/me", headers=hdr(7777)).json()["first_on"] == d2
    # откат «принят → гость» начисление за пробную не трогает (HEAD 01.12 «на гостевой — выплачиваем»)
    client.post(f"/api/hr/candidates/{cid}", json={"stage": "hired", "hired_role": "support"}, headers=hdr(1000))
    client.post(f"/api/hr/candidates/{cid}/undo", headers=hdr(1000))
    c = client.get(f"/api/hr/candidates/{cid}", headers=hdr(1000)).json()
    assert c["stage"] == "guest" and c["trial_paid"]
