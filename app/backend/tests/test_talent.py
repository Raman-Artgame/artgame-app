"""HR → База (HEAD 28.11): перенос из таблицы, рейтинг из комментария, ручная оценка HEAD, подрядчики для куратора ГИП."""
from artgame import db, talent
from conftest import hdr

ROWS = [
    {"kind": "person", "sheet": "Художники", "name": "Кадырхан", "phone": "87011112233", "city": "Астана", "status": "Пригласить",
     "comment": "Отлично рисует, всегда готов выйти"},
    {"kind": "person", "sheet": "Художники", "name": "Артем", "phone": "87012223344", "city": "Алматы", "status": "Не приглашать",
     "comment": "Очень плохо, после не выходил"},
    {"kind": "person", "sheet": "Художники", "name": "Рауан", "phone": "87782726944", "city": "Астана", "status": "Не актуален",
     "comment": "Был суппортом, перестал выходить"},
    {"kind": "person", "sheet": "Художники", "name": "Евгений Старый", "phone": "87021110499", "city": "Астана", "status": "В команде",
     "comment": "Теперь сотрудник — художник с 28.03.2026. Классный парень!"},
    {"kind": "person", "sheet": "Продажи", "name": "Без комментария", "phone": "", "city": "Астана", "status": "Резерв", "comment": ""},
    {"kind": "contractor", "sheet": "Подрядчики", "category": "Печать", "city": "Астана", "name": "ПринтЛаб", "phone": "87013334455",
     "service": "Широкоформатная печать", "price": "от 3000/м²", "rating_2gis": "4.8", "status": "Работаем", "comment": "Хорошо, аккуратно"},
]


def test_talent_base(client, monkeypatch):
    monkeypatch.setattr(talent, "ROWS", lambda: [dict(r) for r in ROWS])
    assert talent.score("Отлично, будет толк", None)[0] == 5
    assert talent.score("слабый, медленно", None)[0] == 2
    assert talent.score("", "Не приглашать") == (1, "статус «Не приглашать»")
    assert talent.reliability("после пробной не вышла") == "risk"

    client.post("/api/register", json={"full_name": "HEAD"}, headers=hdr(1000))
    client.post("/api/register", json={"full_name": "Гип Куратор", "phone": "+7 701 111 22 33"}, headers=hdr(2001))
    client.post("/api/register", json={"full_name": "Просто Художник"}, headers=hdr(2002))
    with db.pool.connection() as c:
        gip = c.execute("UPDATE people SET status='active', role_code='lead_artist' WHERE tg_id=2001 RETURNING id").fetchone()["id"]
        c.execute("UPDATE people SET status='active', role_code='artist' WHERE tg_id=2002")
        c.execute("INSERT INTO objects (id, title, city, bitrix_stage, gip_person_id) VALUES (901, 'Кафе База', 'Астана', 'UC_AV00QK', %s)", (gip,))

    n = client.post("/api/hr/base/sync", headers=hdr(1000)).json()
    assert n == {"rows": 6, "new": 6}
    r = client.get("/api/hr/base", headers=hdr(1000)).json()
    assert r["total"] == 5 and r["synced_at"]
    by = {x["name"]: x for x in r["items"]}
    assert by["Кадырхан"]["rating"] == 5 and by["Кадырхан"]["reliable"] == "ok" and by["Кадырхан"]["worked"]   # телефон куратора — в команде
    assert by["Артем"]["rating"] == 1 and by["Артем"]["reliable"] == "risk"
    assert by["Без комментария"]["rating"] is None
    # HEAD 28.11 «как поймём, кто выходил?»: из слов комментария, с причиной у «Не актуален»
    assert by["Рауан"]["worked"] and by["Рауан"]["worked_note"] == "Был суппортом, перестал выходить" and by["Рауан"]["why"] == "Был суппортом, перестал выходить"
    assert not by["Артем"]["worked"] and by["Артем"]["why"] == "Очень плохо, после не выходил"
    assert r["summary"]["worked"] == 3 and r["summary"]["no"] == 2 and r["by_status"]["Не актуален"] == 1 and r["by_sheet"]["Художники"] == 4
    assert {x["name"] for x in client.get("/api/hr/base?worked=true", headers=hdr(1000)).json()["items"]} == {"Кадырхан", "Рауан", "Евгений Старый"}
    # HEAD 28.11 «Субботин уволен — как они в команде?»: табличное «В команде» без активного аккаунта — «Работал раньше»
    ev = by["Евгений Старый"]
    assert ev["status"] == "Работал раньше" and ev["sheet_status"] == "В команде" and r["by_status"].get("В команде") is None
    assert by["Кадырхан"]["status"] == "Пригласить"
    assert client.post(f"/api/hr/base/{ev['id']}/status", json={"status": "fired"}, headers=hdr(1000)).status_code == 400   # без причины
    assert client.post(f"/api/hr/base/{ev['id']}/status", json={"status": "fired", "note": "x"}, headers=hdr(2001)).status_code == 403
    f = client.post(f"/api/hr/base/{ev['id']}/status", json={"status": "fired", "note": "Уволен за прогулы"}, headers=hdr(1000)).json()
    assert f["status"] == "Уволен" and f["why"] == "Уволен за прогулы" and f["head_status"] == "fired"
    client.post("/api/hr/base/sync", headers=hdr(1000))   # перенос решение HEAD не трогает
    assert {x["name"] for x in client.get("/api/hr/base?view=no", headers=hdr(1000)).json()["items"]} == {"Артем", "Рауан", "Евгений Старый"}
    assert client.get("/api/hr/base?status=Уволен", headers=hdr(1000)).json()["items"][0]["name"] == "Евгений Старый"
    assert client.post(f"/api/hr/base/{ev['id']}/status", json={"status": "team"}, headers=hdr(1000)).json()["status"] == "В команде"
    assert client.post(f"/api/hr/base/{ev['id']}/status", json={"status": ""}, headers=hdr(1000)).json()["status"] == "Работал раньше"
    assert {x["name"] for x in client.get("/api/hr/base?view=no", headers=hdr(1000)).json()["items"]} == {"Артем", "Рауан"}
    assert r["items"][-1]["name"] == "Артем"   # «Не приглашать» — в конце
    assert [x["name"] for x in client.get("/api/hr/base?q=отлично", headers=hdr(1000)).json()["items"]] == ["Кадырхан"]
    assert len(client.get("/api/hr/base?min=4&risk=false", headers=hdr(1000)).json()["items"]) == 2

    # HEAD правит оценку — повторный перенос её не трогает
    kid = by["Кадырхан"]["id"]
    assert client.post(f"/api/hr/base/{kid}", json={"rating": 3}, headers=hdr(1000)).json()["rating_src"] == "head"
    assert client.post("/api/hr/base/sync", headers=hdr(1000)).json()["new"] == 0
    assert client.get("/api/hr/base?q=кадырхан", headers=hdr(1000)).json()["items"][0]["rating"] == 3

    # люди — только HEAD; подрядчики — и куратору ГИП, обычному художнику нет
    assert client.get("/api/hr/base", headers=hdr(2001)).status_code == 403
    assert client.get("/api/hr/base?kind=contractor", headers=hdr(2002)).status_code == 403
    k = client.get("/api/hr/base?kind=contractor", headers=hdr(2001)).json()
    assert k["total"] == 1 and k["sheets"] == ["Печать"] and k["items"][0]["rating"] == 4
    tid = k["items"][0]["id"]
    assert client.post(f"/api/hr/base/{tid}/rate", json={"stars": 2}, headers=hdr(2001)).status_code == 400
    x = client.post(f"/api/hr/base/{tid}/rate", json={"stars": 2, "comment": "Сорвали срок на два дня", "object_id": 901}, headers=hdr(2001)).json()
    assert x["rating"] == 2 and x["rating_src"] == "curator"
    assert client.post(f"/api/hr/base/{tid}", json={"rating": 5}, headers=hdr(2001)).status_code == 403

    # раз в сутки: второй вызов в тот же день — пропуск
    with db.pool.connection() as conn:
        assert talent.daily(conn) is None


def test_hiring_stats(client):
    client.post("/api/register", json={"full_name": "HEAD"}, headers=hdr(1000))
    with db.pool.connection() as c:
        for i, (src, stage) in enumerate([("instagram", "new"), ("instagram", "trial"), ("olx", "hired"), ("olx", "rejected")]):
            c.execute("""INSERT INTO candidates (token, dir, full_name, phone, source, stage, submitted_at)
                         VALUES (%s, 'art', 'Тест', '8701000000' || %s, %s, %s, now())""", (f"tok{i:020d}", i, src, stage))
    s = client.get("/api/hr/base/stats", headers=hdr(1000)).json()
    assert s["total"] == {"forms": 4, "talked": 2, "trial": 2, "hired": 1}
    assert {x["k"]: x["hired"] for x in s["sources"]} == {"instagram": 0, "olx": 1}
    assert s["weeks"][-1]["n"] == 4 and s["base"]["people"] == 0
