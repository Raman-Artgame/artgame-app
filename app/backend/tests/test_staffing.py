"""HEAD 28.11 «Нужны люди»: куратор ГИП просит людей на объект → бот спрашивает своих свободных «Да/Нет»,
первые «Да» — в команду объекта, остальным «уже набрали»; люди из «Базы» с контактами — только HEAD; не набрали за сутки — HEAD."""
from datetime import date, datetime, timedelta, timezone

from artgame import db, notify, staffing, tgbot
from conftest import hdr


def test_staff_request(client, monkeypatch):
    from artgame.config import settings
    monkeypatch.setattr(settings, "head_tg_id", 1000)
    sent, bot = [], []
    monkeypatch.setattr(notify, "SEND", lambda tg, text: sent.append((tg, text)))
    monkeypatch.setattr(tgbot, "CALL", lambda m, **kw: bot.append((kw.get("chat_id"), kw.get("text"), kw.get("reply_markup"))))
    client.post("/api/register", json={"full_name": "HEAD"}, headers=hdr(1000))
    for tg, name in ((2001, "Гип Главный"), (3001, "Арман Саппорт"), (3002, "Бек Саппорт"), (3003, "Вика Занята"),
                     (3004, "Гена Шымкент"), (3005, "Дана Принтер")):
        assert client.post("/api/register", json={"full_name": name}, headers=hdr(tg)).status_code == 200, name
    with db.pool.connection() as c:
        c.execute("UPDATE people SET status='active', role_code='lead_artist', city='Астана' WHERE tg_id=2001")
        c.execute("UPDATE people SET status='active', role_code='support', city='Астана' WHERE tg_id IN (3001,3002,3003)")
        c.execute("UPDATE people SET status='active', role_code='support', city='Шымкент' WHERE tg_id=3004")
        c.execute("UPDATE people SET status='active', role_code='print_operator', city='Астана' WHERE tg_id=3005")
        gip = c.execute("SELECT id FROM people WHERE tg_id=2001").fetchone()["id"]
        busy = c.execute("SELECT id FROM people WHERE tg_id=3003").fetchone()["id"]
        c.execute("INSERT INTO objects (id, title, city, bitrix_stage, gip_person_id) VALUES (891, 'Кафе Люди', 'Астана', 'UC_AV00QK', %s)", (gip,))
        c.execute("INSERT INTO objects (id, title, city, bitrix_stage) VALUES (892, 'Другой', 'Астана', 'UC_AV00QK')")
        day = date.today() + timedelta(days=2)
        c.execute("""INSERT INTO shifts (client_uid, person_id, object_id, zone_code, started_at, ended_at, status)
                     VALUES (gen_random_uuid(), %s, 892, 'mural', %s::date + time '12:00', %s::date + time '20:00', 'submitted')""", (busy, day, day))
        for i, (name, city, st, rel, rating) in enumerate((("Ерлан База", "Астана", "Резерв", None, 5), ("Жанна Нельзя", "Астана", "Не приглашать", None, 5),
                                                          ("Зарина Риск", "Астана", "Резерв", "risk", 4), ("Ислам Алматы", "Алматы", "Резерв", None, 5))):
            c.execute("""INSERT INTO talent (sheet, name, phone, city, status, reliable, rating, rating_src, key)
                         VALUES ('Художники', %s, %s, %s, %s, %s, %s, 'comment', %s)""", (name, f"8777000000{i}", city, st, rel, rating, f"8777000000{i}"))

    body = {"need": 1, "roles": ["support"], "date_from": day.isoformat(), "date_to": (day + timedelta(days=1)).isoformat(), "note": "Грунт, 2 дня"}
    # чужой не может
    assert client.post("/api/staff/objects/891", json=body, headers=hdr(3001)).status_code == 403
    assert client.post("/api/staff/objects/891", json={**body, "date_to": (day - timedelta(days=1)).isoformat()}, headers=hdr(2001)).status_code == 400
    r = client.post("/api/staff/objects/891", json=body, headers=hdr(2001)).json()
    names = [f["name"] for f in r["offers"]]
    # свободные саппорты: свой город первым; занятая на другом объекте, принтер и ГИП не попадают; база куратору не видна
    assert names == ["Арман Саппорт", "Бек Саппорт", "Гена Шымкент"] and r["asked"] == 3 and r["city"] == "Астана"
    asked = [b for b in bot if b[2]]
    assert len(asked) == 3 and "Кафе Люди" in asked[0][1] and "Грунт, 2 дня" in asked[0][1] and "Пойдёшь?" in asked[0][1]
    assert any(tg == 1000 and "нужны люди на № 891" in t for tg, t in sent)
    # HEAD видит ещё людей из базы: Астана, без «Не приглашать» и «ненадёжных»
    h = client.get("/api/staff/objects/891", headers=hdr(1000)).json()
    base = [f for f in h["items"][0]["offers"] if f["base"]]
    assert [f["name"] for f in base] == ["Ерлан База"] and base[0]["phone"] == "87770000000" and base[0]["rating"] == 5
    assert client.get("/api/staff/objects/891", headers=hdr(3001)).json() == {"can_edit": False, "items": []}
    assert client.post(f"/api/staff/offers/{base[0]['id']}/yes", headers=hdr(2001)).status_code == 403   # базу отмечает HEAD

    # «Нет» от Бека, «Да» от Армана — в команду, заявка набрана, Гене «уже набрали»
    sec = {"X-Telegram-Bot-Api-Secret-Token": tgbot.hook_secret()}
    press = lambda data, who: client.post("/api/tg/hook", json={"callback_query": {"id": "q", "from": {"id": who}, "data": data}}, headers=sec)  # noqa: E731
    by = {f["name"]: f["id"] for f in r["offers"]}
    press(f"st_y_{by['Арман Саппорт']}", 3002)   # чужая кнопка — ничего
    press(f"st_n_{by['Бек Саппорт']}", 3002)
    press(f"st_y_{by['Арман Саппорт']}", 3001)
    with db.pool.connection() as c:
        crew = [x["full_name"] for x in c.execute("SELECT pe.full_name FROM object_crew oc JOIN people pe ON pe.id=oc.person_id WHERE oc.object_id=891").fetchall()]
        st = {x["full_name"]: x["status"] for x in c.execute("SELECT pe.full_name, f.status FROM staff_offers f JOIN people pe ON pe.id=f.person_id").fetchall()}
    assert crew == ["Арман Саппорт"] and st == {"Арман Саппорт": "yes", "Бек Саппорт": "no", "Гена Шымкент": "late"}
    assert any(tg == 3004 and "уже набрали" in t for tg, t in sent) and any(b[0] == 3001 and "в команде объекта" in (b[1] or "") for b in bot + [(t, x, None) for t, x in sent])
    assert any(tg == 2001 and "Набрали людей на № 891" in t for tg, t in sent)
    g = client.get("/api/staff/objects/891", headers=hdr(2001)).json()["items"][0]
    assert g["status"] == "filled" and g["yes"] == 1
    press(f"st_y_{by['Гена Шымкент']}", 3004)
    with db.pool.connection() as c:
        assert c.execute("SELECT count(*) AS n FROM object_crew WHERE object_id=891").fetchone()["n"] == 1

    # вторая заявка: двое, отметка вручную; не набрали за сутки — HEAD один раз
    r2 = client.post("/api/staff/objects/891", json={**body, "need": 2}, headers=hdr(1000)).json()
    own = [f for f in r2["offers"] if not f["base"]]
    assert "Арман Саппорт" not in [f["name"] for f in own]   # уже в команде
    assert client.post(f"/api/staff/offers/{own[0]['id']}/yes", headers=hdr(2001)).json()["yes"] == 1
    with db.pool.connection() as c, c.transaction():
        assert staffing.tick(c) == 0
        assert staffing.tick(c, datetime.now(timezone.utc) + timedelta(hours=25)) == 1
        assert staffing.tick(c, datetime.now(timezone.utc) + timedelta(hours=26)) == 0
    assert any(tg == 1000 and "за сутки набрали 1 из 2" in t for tg, t in sent)
    c2 = client.post(f"/api/staff/requests/{r2['id']}/close", headers=hdr(2001)).json()
    assert c2["status"] == "closed" and all(f["status"] != "sent" for f in c2["offers"])
