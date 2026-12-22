"""Игра, этап 1 (HEAD 10.12): доступ только HEAD и people.game; опыт из принятых смен; ранг, баллоны, магазин, инвентарь."""
import uuid

from psycopg.types.json import Jsonb

from artgame import db
from conftest import hdr

T0, T1 = "2026-12-04T09:00:00+05:00", "2026-12-04T19:00:00+05:00"
VALS = {"pay.artist.shift": 15000, "pay.artist.hour": 1500, "pay.chief.shift": 20000, "shift.hours": 10,
        "game.xp.shift5": 100, "game.xp.shift4": 80, "game.xp.shift3": 60, "game.rank.writer": 150, "game.rank.master": 10000,
        "game.bal.per100xp": 50, "game.shop.hat": 40, "game.shop.top": 80}


def setup(client, extra=None):
    with db.pool.connection() as conn:
        conn.execute("INSERT INTO constants_versions (checksum, values) VALUES (%s, %s)",
                     ("g", Jsonb({k: {"value": str(v), "status": "Утверждено", "who": "head"} for k, v in {**VALS, **(extra or {})}.items()})))
        conn.execute("INSERT INTO objects (id, title, city, bitrix_stage) VALUES (731, 'Кафе', 'Астана', 'UC_AV00QK')")
    client.post("/api/register", json={"full_name": "HEAD"}, headers=hdr(1000))
    ids = {}
    for tg, role in [(2000, "artist"), (2100, "artist"), (3000, "lead_artist")]:
        ids[tg] = client.post("/api/register", json={"full_name": f"P{tg}"}, headers=hdr(tg)).json()["id"]
        client.post(f"/api/people/{ids[tg]}", json={"role_code": role, "zones": ["mural"]}, headers=hdr(1000))
    return ids


def shift(client, tg, stars, day=4):
    sid = client.post("/api/shifts", json={"client_uid": str(uuid.uuid4()), "object_id": 731, "zone_code": "mural",
                                           "started_at": T0.replace("-04T", f"-{day:02}T"), "ended_at": T1.replace("-04T", f"-{day:02}T")}, headers=hdr(tg)).json()["id"]
    assert client.post(f"/api/shift/{sid}/rate", json={"stars": stars, "note": "за аккуратный контур"}, headers=hdr(3000)).status_code == 200
    assert client.post(f"/api/shift/{sid}/review", json={"approve": True}, headers=hdr(1000)).status_code == 200
    return sid


def test_access_only_head_and_flag(client):
    ids = setup(client)
    assert client.get("/api/me", headers=hdr(2000)).json()["game_on"] is False
    assert client.get("/api/game", headers=hdr(2000)).status_code == 404          # команде игры нет вовсе
    assert client.post("/api/game/buy", json={"item": "hat:capb"}, headers=hdr(2000)).status_code == 404
    assert client.get("/api/me", headers=hdr(1000)).json()["game_on"] is True
    assert client.get("/api/game", headers=hdr(1000)).status_code == 200
    # HEAD открыл одному человеку — видит только он
    assert client.post(f"/api/people/{ids[2000]}", json={"game": True}, headers=hdr(1000)).status_code == 200
    assert client.get("/api/me", headers=hdr(2000)).json()["game_on"] is True
    assert client.get("/api/game", headers=hdr(2100)).status_code == 404
    # второй человек с ролью HEAD игру не открывает и сам её не видит
    h2 = client.post("/api/register", json={"full_name": "H2"}, headers=hdr(1001)).json()["id"]
    client.post(f"/api/people/{h2}", json={"role_code": "head"}, headers=hdr(1000))
    assert client.post(f"/api/people/{ids[2100]}", json={"game": True}, headers=hdr(1001)).status_code == 403
    assert client.get("/api/game", headers=hdr(1001)).status_code == 404
    # HEAD смотрит как сотрудник без доступа: героя видит, запись закрыта
    va = {**hdr(1000), "X-View-As": str(ids[2100])}
    g = client.get("/api/game", headers=va).json()
    assert g["ro"] is True and g["role"] == "artist"
    assert client.get("/api/me", headers=va).json()["game_on"] is True
    assert client.post("/api/game/buy", json={"item": "hat:capb"}, headers=va).status_code == 403


def test_xp_rank_shop_inventory(client):
    ids = setup(client)
    client.post(f"/api/people/{ids[2000]}", json={"game": True}, headers=hdr(1000))
    g = client.get("/api/game", headers=hdr(2000)).json()
    assert (g["xp"], g["rank_name"], g["bal"], g["next"]) == (0, "Той", 0, 150)
    shift(client, 2000, 5)
    s4 = shift(client, 2000, 4, 5)
    g = client.get("/api/game", headers=hdr(2000)).json()
    ev = {e["code"]: e for e in g["events"]}
    assert (ev["shift5"]["n"], ev["shift5"]["xp"], ev["shift4"]["xp"], g["xp"]) == (1, 100, 80, 180)
    assert (g["rank_name"], g["next_name"], g["next"], g["bal"]) == ("Райтер", "Мастер", 10000, 90)
    assert g["missing"] == []                                   # сотруднику список незаданных ключей не показываем
    assert "game.xp.deal" in client.get("/api/game", headers=hdr(1000)).json()["missing"]
    # магазин: цена категории из «Значений»; без цены купить нельзя; чужого кода нет
    assert client.post("/api/game/buy", json={"item": "acc:phones"}, headers=hdr(2000)).status_code == 409
    assert client.post("/api/game/buy", json={"item": "hat:crown"}, headers=hdr(2000)).status_code == 400
    assert client.post("/api/game/fit", json={"fit": {"hat": "capb"}}, headers=hdr(2000)).status_code == 400   # не куплено — не надеть
    g = client.post("/api/game/buy", json={"item": "hat:capb"}, headers=hdr(2000)).json()
    assert (g["bal"], g["inv"]) == (50, ["hat:capb"])
    assert client.post("/api/game/buy", json={"item": "hat:capb"}, headers=hdr(2000)).json()["bal"] == 50      # повтор не списывает
    assert client.post("/api/game/buy", json={"item": "oc:#E60041"}, headers=hdr(2000)).status_code == 409    # 80 > 50
    g = client.post("/api/game/fit", json={"fit": {"hat": "capb"}}, headers=hdr(2000)).json()
    assert g["fit"] == {"hat": "capb"}
    assert client.post("/api/game/fit", json={"fit": {}}, headers=hdr(2000)).json()["fit"] == {}               # базовый образ
    assert client.post("/api/game/nick", json={"nick": "Тимур Tim_01"}, headers=hdr(2000)).json()["nick"] == "Tim_01"
    # смену вернули — опыт ушёл сам
    with db.pool.connection() as conn:
        conn.execute("UPDATE shifts SET status='rejected' WHERE id=%s", (s4,))
    assert client.get("/api/game", headers=hdr(2000)).json()["xp"] == 100


def test_start_date(client):
    ids = setup(client, {"game.start": "15.12.2026"})
    client.post(f"/api/people/{ids[2000]}", json={"game": True}, headers=hdr(1000))
    sid = shift(client, 2000, 5)
    g = client.get("/api/game", headers=hdr(2000)).json()
    assert g["since"] == "2026-12-15"
    with db.pool.connection() as conn:   # отработана до запуска, а принята после — не считается (HEAD 22.12)
        conn.execute("UPDATE shifts SET started_at='2026-12-14T23:00:00+05:00', ended_at='2026-12-15T03:00:00+05:00', checked_at='2026-12-20T12:00:00+05:00' WHERE id=%s", (sid,))
    assert client.get("/api/game", headers=hdr(2000)).json()["xp"] == 0
    with db.pool.connection() as conn:
        conn.execute("UPDATE shifts SET started_at='2026-12-15T00:00:00+05:00', ended_at='2026-12-15T08:00:00+05:00' WHERE id=%s", (sid,))
    assert client.get("/api/game", headers=hdr(2000)).json()["xp"] == 100


def test_role_speed(client):
    """HEAD 13.12: саппорт набирает опыт за смену медленнее Главного. Множитель — по роли смены, только на опыт за саму смену."""
    ids = setup(client, {"game.mult.support": 0.8, "game.mult.lead_artist": 1.2, "game.xp.test": 2})
    client.post(f"/api/people/{ids[2000]}", json={"game": True}, headers=hdr(1000))
    sid = shift(client, 2000, 5)
    g = client.get("/api/game", headers=hdr(2000)).json()
    assert g["xp"] == 100   # художник: ключа game.mult.artist нет → ×1
    with db.pool.connection() as conn:
        conn.execute("UPDATE shifts SET role_code='support' WHERE id=%s", (sid,))
    g = client.get("/api/game", headers=hdr(2000)).json()
    assert g["xp"] == 80 and next(e for e in g["events"] if e["code"] == "shift5")["xp"] == 80
    with db.pool.connection() as conn:
        conn.execute("UPDATE shifts SET role_code='lead_artist' WHERE id=%s", (sid,))
        conn.execute("INSERT INTO study_answers (person_id, book, qid, ch, lvl, ok) VALUES (%s, 'b', 'q1', '1', 1, true)", (ids[2000],))
    g = client.get("/api/game", headers=hdr(2000)).json()
    assert g["xp"] == 120 + 2   # тест — без множителя


def test_world_map(client):
    """HEAD 13.12: «Мир» — Карта славы: города, сданные объекты, кто на них работал. Только у кого есть игра."""
    ids = setup(client)
    client.post(f"/api/people/{ids[2000]}", json={"game": True}, headers=hdr(1000))
    with db.pool.connection() as conn:
        conn.execute("""INSERT INTO objects (id, title, city, bitrix_stage, status, done_on) VALUES
                        (732, 'Школа', 'АЛМАТЫ', 'WON', 'done', '2026-11-20'), (733, 'Сделка в продаже', 'Астана', 'NEW', 'active', NULL),
                        (734, 'Без города', NULL, 'WON', 'done', NULL)""")
    shift(client, 2000, 5)
    assert client.get("/api/game/map", headers=hdr(2100)).status_code == 404
    m = client.get("/api/game/map", headers=hdr(2000)).json()
    by = {c["name"]: c for c in m["cities"]}
    assert set(by) == {"Астана", "АЛМАТЫ"}   # сделка без смен и объект без города на карту не попадают
    a = by["Астана"]
    assert (a["done"], a["work"], a["mine"]) == (0, 1, 1) and [o["id"] for o in a["objects"]] == [731]
    ppl = a["objects"][0]["people"]
    assert len(ppl) == 1 and ppl[0]["me"] and ppl[0]["n"] == 1 and ppl[0]["name"] == "P2000"
    assert by["АЛМАТЫ"]["done"] == 1 and by["АЛМАТЫ"]["objects"][0]["done_on"] == "2026-11-20" and by["АЛМАТЫ"]["objects"][0]["people"] == []
    assert m["my"] == {"objects": 1, "cities": 1}
    assert client.get("/api/game/map", headers=hdr(1000)).json()["my"]["objects"] == 0   # HEAD видит карту, сам смен не закрывал


def test_balloons_and_open_to_team(client):
    """HEAD 14.12: ребята получают баллоны за работу; game.open — дата, с которой игра открыта всей команде без галочек."""
    ids = setup(client)
    shift(client, 2100, 5)
    assert client.get("/api/game", headers=hdr(2100)).status_code == 404   # ключа game.open нет — только HEAD и галочки
    assert client.get("/api/me", headers=hdr(2100)).json()["game_on"] is False
    with db.pool.connection() as conn:
        vals = conn.execute("SELECT values FROM constants_versions ORDER BY id DESC LIMIT 1").fetchone()["values"]
        for day, tag in (("01.01.2099", "o1"), ("01.12.2026", "o2")):
            vals["game.open"] = {"value": day, "status": "Утверждено", "who": "head"}
            conn.execute("INSERT INTO constants_versions (checksum, values) VALUES (%s, %s)", (tag, Jsonb(vals)))
            conn.commit()
            assert (client.get("/api/game", headers=hdr(2100)).status_code == 200) is (tag == "o2")   # дата не наступила — закрыто
    assert client.get("/api/me", headers=hdr(2100)).json()["game_on"] is True
    g = client.get("/api/game", headers=hdr(2100)).json()
    assert (g["xp"], g["bal"], g["bal_got"], g["bal_per100"]) == (100, 50, 50, 50)   # 100 опыта × 50 баллонов за 100
    assert next(e for e in g["events"] if e["code"] == "shift5")["bal"] == 50
    assert client.post("/api/game/buy", json={"item": "hat:capb"}, headers=hdr(2100)).json()["bal"] == 10


def test_open_at_time(client):
    """HEAD 14.12: «открываем игру всем 15 числа в 16.00» — ключ game.open понимает время (Казахстан, UTC+5)."""
    from datetime import datetime, timedelta, timezone
    from artgame import game
    setup(client, {"game.open": "15.12.2026 16:00"})
    kz = timezone(timedelta(hours=5))
    with db.pool.connection() as conn:
        assert game.opened(conn, datetime(2026, 12, 15, 15, 59, tzinfo=kz)) is False
        assert game.opened(conn, datetime(2026, 12, 15, 16, 0, tzinfo=kz)) is True
        assert game.opened(conn, datetime(2026, 12, 15, 11, 0, tzinfo=timezone.utc)) is True   # 16:00 в Казахстане
    assert game._moment("15.12.2026").hour == 0 and game._moment("чепуха") is None
    assert game._moment("15.12.2026 16:00:00").hour == 16   # так Таблица может показать время


def test_team_rating(client):
    """HEAD 22.12: «Команда» — герои и рейтинг по опыту. Место сходится с опытом человека, баллоны других не отдаём."""
    ids = setup(client, {"game.open": "01.12.2026", "game.mult.lead_artist": 1.2})
    shift(client, 2000, 5)
    shift(client, 2100, 5)
    with db.pool.connection() as conn:   # новичок без опыта, гость и тестовый сотрудник
        for tg, name, guest in ((2200, "Без опыта", None), (2300, "Гость", "2099-01-01"), (-5, "Тест · Саппорт", None)):
            conn.execute("INSERT INTO people (tg_id, full_name, role_code, status, guest_until) VALUES (%s, %s, 'support', 'active', %s)", (tg, name, guest))
    client.post("/api/game/buy", json={"item": "hat:capb"}, headers=hdr(2100))
    client.post("/api/game/fit", json={"fit": {"hat": "capb"}}, headers=hdr(2100))
    client.post("/api/game/nick", json={"nick": "Neo"}, headers=hdr(2100))
    t = client.get("/api/game/team", headers=hdr(2000)).json()["people"]
    assert [(x["name"], x["place"], x["xp"]) for x in t] == [("P2000", 1, 100), ("P2100", 1, 100), ("P3000", None, 0), ("Без опыта", None, 0)]
    assert [x["me"] for x in t] == [True, False, False, False]
    assert (t[1]["nick"], t[1]["fit"], t[0]["nick"]) == ("Neo", {"hat": "capb"}, None)
    assert not {"bal", "bal_got", "inv", "events"} & set(t[1])
    shift(client, 2100, 4, 5)
    t = client.get("/api/game/team", headers=hdr(2000)).json()["people"]
    assert [(x["name"], x["place"]) for x in t[:2]] == [("P2100", 1), ("P2000", 2)]
    assert t[0]["xp"] == client.get("/api/game", headers=hdr(2100)).json()["xp"] == 180 and t[0]["rank_name"] == "Райтер"
    assert client.get("/api/game/team", headers=hdr(1000)).json()["people"][0]["name"] == "P2100"   # HEAD видит, сам не в рейтинге


def test_team_closed(client):
    """Пока игра не открыта всем: рейтинг закрыт без доступа, а в нём — только люди с галочкой."""
    ids = setup(client)
    client.post(f"/api/people/{ids[2000]}", json={"game": True}, headers=hdr(1000))
    assert client.get("/api/game/team", headers=hdr(2100)).status_code == 404
    assert [x["name"] for x in client.get("/api/game/team", headers=hdr(2000)).json()["people"]] == ["P2000"]


def test_one_day_one_shift(client):
    """HEAD 22.12: один день — одна смена (лучшая по звёздам), дорога без опыта; пересчёт вниз не уводит баллоны в минус."""
    ids = setup(client, {"game.open": "01.12.2026", "game.xp.photo": 10})
    a, b, c, d = (shift(client, 2000, st, day) for st, day in ((4, 4), (5, 5), (4, 6), (5, 7)))
    client.post("/api/game/buy", json={"item": "oc:#E60041"}, headers=hdr(2000))
    client.post("/api/game/buy", json={"item": "hat:capb"}, headers=hdr(2000))
    g = client.get("/api/game", headers=hdr(2000)).json()
    assert (g["xp"], g["bal"], g["bal_spent"]) == (360, 60, 120)
    with db.pool.connection() as conn:
        conn.execute("UPDATE shifts SET started_at='2026-12-04T20:00:00+05:00', ended_at='2026-12-05T02:00:00+05:00' WHERE id=%s", (b,))   # вторая запись 4 декабря
        conn.execute("UPDATE shifts SET kind='road' WHERE id=%s", (d,))
        conn.execute("INSERT INTO shift_photo_checks (shift_id, status) VALUES (%s, 'ok')", (a,))
    g = client.get("/api/game", headers=hdr(2000)).json()
    ev = {e["code"]: e["n"] for e in g["events"]}
    assert (ev["shift5"], ev["shift4"], ev["photo"], g["xp"]) == (1, 1, 1, 190)   # 4-го — лучшая 5★ и фото другой записи, 6-го — 4★
    assert (g["bal"], g["bal_got"], g["bal_spent"], len(g["inv"])) == (0, 95, 120, 2)
    assert client.get("/api/game/team", headers=hdr(2000)).json()["people"][0]["xp"] == 190


def test_sales_apart(client):
    """HEAD 22.12: у продаж своя лестница (Стажёр → Дилер → …) и свой рейтинг; маркетинг пока не играет."""
    ids = setup(client, {"game.open": "01.12.2026", "game.xp.kp": 200})
    shift(client, 2000, 5)
    with db.pool.connection() as conn:
        conn.execute("UPDATE people SET role_code='mop' WHERE id=%s", (ids[2100],))
        conn.execute("INSERT INTO people (tg_id, full_name, role_code, status) VALUES (2400, 'Маркетинг', 'marketer', 'active')")
        conn.execute("INSERT INTO study_answers (person_id, book, qid, ch, lvl, ok) VALUES (%s, 'b', 'q1', '1', 1, true)", (ids[2100],))
    with db.pool.connection() as conn:
        vals = conn.execute("SELECT values FROM constants_versions ORDER BY id DESC LIMIT 1").fetchone()["values"]
        vals["game.xp.test"] = {"value": "200", "status": "Утверждено", "who": "head"}
        conn.execute("INSERT INTO constants_versions (checksum, values) VALUES ('s2', %s)", (Jsonb(vals),))
    g = client.get("/api/game", headers=hdr(2100)).json()
    assert (g["xp"], g["rank_name"], g["next_name"]) == (200, "Дилер", "Хантер")
    t = {x["name"]: x for x in client.get("/api/game/team", headers=hdr(2000)).json()["people"]}
    assert (t["P2100"]["group"], t["P2100"]["place"], t["P2100"]["rank_name"]) == ("sales", 1, "Дилер")
    assert (t["P2000"]["group"], t["P2000"]["place"]) == ("art", 1) and "Маркетинг" not in t
