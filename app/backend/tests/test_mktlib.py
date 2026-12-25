"""Рубрики и поиск «Медиа», исходники в рубрику, сценарий → HEAD → съёмка с папкой, креативы рекламы."""
import pytest
import datetime as _dt
FUT = (_dt.date.today() + _dt.timedelta(days=7)).isoformat()   # дата съёмки всегда впереди: прошедшие съёмки не показываются
from conftest import hdr
from test_files import FakeDrive

from artgame import db, drive


@pytest.fixture
def team(client, monkeypatch):
    monkeypatch.setattr(drive, "Drive", FakeDrive)
    FakeDrive.tree = {}
    client.post("/api/register", json={"full_name": "HEAD"}, headers=hdr(1000))
    for tg, job in [(2000, "smm"), (2100, "video"), (2950, "target")]:
        i = client.post("/api/register", json={"full_name": f"М{tg}"}, headers=hdr(tg)).json()["id"]
        client.post(f"/api/people/{i}", json={"role_code": "marketer", "zones": ["marketing"], "mkt_job": job}, headers=hdr(1000))
    a = client.post("/api/register", json={"full_name": "Художник"}, headers=hdr(3000)).json()["id"]
    client.post(f"/api/people/{a}", json={"role_code": "artist", "zones": ["mural"]}, headers=hdr(1000))
    with db.pool.connection() as c:
        c.execute("INSERT INTO objects (id, title, city) VALUES (731, 'Кафе Алма', 'Астана'), (745, 'Школа', 'Шымкент') ON CONFLICT DO NOTHING")
        for i, (obj, name, mt, rv, ts) in enumerate([(731, "Стена до.jpg", "photo", "approved", "2026-11-10"), (745, "Таймлапс.mp4", "video", "pending", "2025-06-01"),
                                                      (745, "Брак.mp4", "video", "rejected", "2026-11-01")]):
            c.execute("""INSERT INTO files (id, client_uid, object_id, kind, name, mime, size, drive_id, uploaded_by, status, media_type, review, created_at)
                         VALUES (%s, gen_random_uuid(), %s, 'media', %s, 'x/y', 1, %s, %s, 'ready', %s, %s, %s)""", (900 + i, obj, name, f"d{i}", a, mt, rv, ts))


def test_library_tags_search(client, team):
    assert client.get("/api/mkt/library", headers=hdr(3000)).status_code == 403
    d = client.get("/api/mkt/library", headers=hdr(2000)).json()
    assert [x["id"] for x in d["items"]] == [900, 901] and d["years"] == [2026, 2025] and d["cities"] == ["Астана", "Шымкент"] and d["can_tag"]
    rub = {r["title"]: r["id"] for r in d["rubrics"]}
    assert len(rub) == 14 and "До/после" in rub and "Отсъемы в процессе" in rub and "Процесс росписи" in rub
    assert client.post("/api/mkt/files/900/tags", json={"rubric_ids": [rub["До/после"], rub["Готовые работы"], 99999]}, headers=hdr(2000)).json()["tags"] == [rub["До/после"], rub["Готовые работы"]]
    assert client.post("/api/mkt/files/900/tags", json={"rubric_ids": [rub["До/после"]]}, headers=hdr(3000)).status_code == 403
    q = lambda s: [x["id"] for x in client.get("/api/mkt/library?" + s, headers=hdr(2000)).json()["items"]]  # noqa: E731
    assert q(f"tag={rub['До/после']}") == [900] and q("year=2025") == [901] and q("city=Шымкент") == [901] and q("q=кафе стена") == [900]
    assert q("q=745") == [901] and q("type=video") == [901] and q("best=1") == [900] and q("q=нет такого") == []
    client.post("/api/mkt/files/900/tags", json={"rubric_ids": []}, headers=hdr(1000))
    assert q(f"tag={rub['До/после']}") == []


def test_src_upload_to_rubric(client, team):
    rub = {r["title"]: r["id"] for r in client.get("/api/mkt/rubrics", headers=hdr(2000)).json()}
    up = {"client_uid": "33333333-3333-4333-8333-333333333333", "name": "Интервью.mp4", "mime": "video/mp4", "size": 7}
    assert client.post("/api/mkt/src/uploads", json=up, headers=hdr(2000)).status_code == 400                       # без рубрики
    assert client.post("/api/mkt/src/uploads", json={**up, "rubric_id": rub["Эксперт"]}, headers=hdr(2000)).status_code == 400   # без названия
    assert client.post("/api/mkt/src/uploads", json={**up, "rubric_id": rub["До/после"], "title": "x"}, headers=hdr(2000)).status_code == 400   # метка, не папка
    assert client.post("/api/mkt/src/uploads", json={**up, "mime": "application/zip", "rubric_id": rub["Эксперт"], "title": "x"}, headers=hdr(2000)).status_code == 400
    # папка рубрики на Диске с номером впереди — находим её, а не плодим вторую
    FakeDrive.tree = {"1EZ0NkwjOkQbb7fDzshqnZPNxHVubDF75": [{"id": "rub-expert", "name": "05 ЭКСПЕРТ", "mimeType": drive.FOLDER}]}
    r = client.post("/api/mkt/src/uploads", json={**up, "rubric_id": rub["Эксперт"], "title": "Интервью: Раман/цены"}, headers=hdr(2000)).json()
    parent = FakeDrive.pending[0]
    assert parent.startswith("rub-expert/Исходники/20") and parent.endswith(" Интервью Раман цены") and r["folder"] == parent.split("/")[-1]
    assert client.post(f"/api/mkt/src/uploads/{r['file_id']}/done", json={"drive_id": "nope-nope-nope"}, headers=hdr(2000)).status_code >= 400
    FakeDrive.store["drvsrc00001"] = {"parents": [parent], "size": "7", "mimeType": "video/mp4", "data": b"1234567"}
    assert client.post(f"/api/mkt/src/uploads/{r['file_id']}/done", json={"drive_id": "drvsrc00001"}, headers=hdr(2100)).status_code == 404   # чужая загрузка
    f = client.post(f"/api/mkt/src/uploads/{r['file_id']}/done", json={"drive_id": "drvsrc00001"}, headers=hdr(2000)).json()
    assert f["kind"] == "src" and f["url"]
    items = client.get(f"/api/mkt/library?tag={rub['Эксперт']}&q=интервью", headers=hdr(1000)).json()["items"]
    assert [x["name"] for x in items] == ["Интервью.mp4"] and items[0]["object_title"] is None and items[0]["src_folder"].endswith("цены")
    assert client.post("/api/mkt/src/uploads", json={**up, "rubric_id": rub["Эксперт"], "title": "x"}, headers=hdr(2000)).json()["done"] is True


def test_idea_approval_to_shoot(client, team):
    rub = {r["title"]: r["id"] for r in client.get("/api/mkt/rubrics", headers=hdr(2000)).json()}
    i = client.post("/api/mkt/ideas", json={"title": "Как мы считаем цену", "kind": "reels"}, headers=hdr(2000)).json()["id"]
    assert client.post(f"/api/mkt/ideas/{i}/submit", headers=hdr(2000)).status_code == 400            # нет сценария
    client.post(f"/api/mkt/ideas/{i}", json={"title": "Как мы считаем цену", "text": "Кадр 1: стена"}, headers=hdr(2000))
    assert client.post(f"/api/mkt/ideas/{i}/submit", headers=hdr(2000)).status_code == 400            # нет рубрики
    body = {"title": "Как мы считаем цену", "text": "Кадр 1: стена", "rubric_id": rub["Эксперт"]}
    client.post(f"/api/mkt/ideas/{i}", json=body, headers=hdr(2000))
    assert client.post(f"/api/mkt/ideas/{i}/shoot", json={"shoot_date": "2026-12-01"}, headers=hdr(2100)).status_code == 409   # не утверждено
    assert client.post(f"/api/mkt/ideas/{i}/submit", headers=hdr(2000)).json() == {"status": "pending"}
    assert client.post(f"/api/mkt/ideas/{i}/review", json={"approve": True}, headers=hdr(2000)).status_code == 403
    assert client.post(f"/api/mkt/ideas/{i}/review", json={"approve": False}, headers=hdr(1000)).status_code == 400
    assert client.post(f"/api/mkt/ideas/{i}/review", json={"approve": False, "note": "короче"}, headers=hdr(1000)).json() == {"status": "rejected"}
    client.post(f"/api/mkt/ideas/{i}/submit", headers=hdr(2000))
    assert client.post(f"/api/mkt/ideas/{i}/review", json={"approve": True}, headers=hdr(1000)).json() == {"status": "approved"}
    # поправили сценарий после утверждения — снова черновик
    client.post(f"/api/mkt/ideas/{i}", json={**body, "text": "Кадр 1: другая стена"}, headers=hdr(2000))
    it = client.get("/api/mkt/ideas", headers=hdr(2000)).json()
    assert it["items"][0]["status"] == "new" and it["items"][0]["rubric"] == "Эксперт" and it["can_shoot"] and not it["head"]
    client.post(f"/api/mkt/ideas/{i}/submit", headers=hdr(2000))
    client.post(f"/api/mkt/ideas/{i}/review", json={"approve": True}, headers=hdr(1000))
    client.post(f"/api/mkt/ideas/{i}", json=body | {"text": "Кадр 1: другая стена", "status": "new"}, headers=hdr(2000))   # статус сменой не снять
    assert client.get("/api/mkt/ideas", headers=hdr(2000)).json()["items"][0]["status"] == "approved"
    assert client.post(f"/api/mkt/ideas/{i}/shoot", json={"shoot_date": "2026-12-01"}, headers=hdr(2950)).status_code == 403   # таргетолог съёмки не ставит
    r = client.post(f"/api/mkt/ideas/{i}/shoot", json={"shoot_date": "2026-12-01", "at_time": "10:00"}, headers=hdr(2100)).json()
    assert r["folder"] == "Эксперт / Исходники / 2026-12-01 Как мы считаем цену" and not r["warn"]
    scen = [v for v in FakeDrive.store.values() if (v.get("parents") or [""])[0].endswith("/Эксперт/Исходники/2026-12-01 Как мы считаем цену")]
    assert scen and "другая стена".encode() in scen[0]["data"]
    sh = client.get("/api/mkt/shoots?ym=2026-12", headers=hdr(2100)).json()["items"]
    assert sh[0]["id"] == r["shoot_id"] and sh[0]["idea_title"] == "Как мы считаем цену" and sh[0]["drive_folder"]
    assert client.get("/api/mkt/ideas", headers=hdr(2000)).json()["items"][0]["status"] == "work"
    # исходник — прямо в папку съёмки
    up = {"client_uid": "44444444-4444-4444-8444-444444444444", "name": "дубль1.mp4", "mime": "video/mp4", "size": 3, "shoot_id": r["shoot_id"]}
    assert client.post("/api/mkt/src/uploads", json=up, headers=hdr(2100)).json()["folder"] == "2026-12-01 Как мы считаем цену"
    assert FakeDrive.pending[0] == sh[0]["drive_folder"]
    # идея HEAD утверждается сразу
    h = client.post("/api/mkt/ideas", json={"title": "Мысль", "text": "с телефона", "rubric_id": rub["HR"]}, headers=hdr(1000)).json()["id"]
    assert client.post(f"/api/mkt/ideas/{h}/submit", headers=hdr(1000)).json() == {"status": "approved"}


def test_agency_tz_to_object_shoot(client, team, monkeypatch):
    """HEAD 22.12: ТЗ агентства ссылкой → «На утверждение» у HEAD → вернул/утвердил (бот автору) → съёмка на объекте ждёт ГИП."""
    from artgame import notify, projcard
    sent, told = [], []
    monkeypatch.setattr(notify, "SEND", lambda tg, text, rows=None: sent.append((tg, text)))
    monkeypatch.setattr(projcard, "_tell", lambda conn, pid, text: told.append((pid, text)))
    rub = {r["title"]: r["id"] for r in client.get("/api/mkt/rubrics", headers=hdr(2000)).json()}
    doc = "https://docs.google.com/document/d/abc/edit"
    assert client.post("/api/mkt/ideas", json={"title": "x", "doc_url": "javascript:alert(1)"}, headers=hdr(2100)).status_code == 422
    i = client.post("/api/mkt/ideas", json={"title": "Первый рилс — Yakuza Sushi", "doc_url": doc, "rubric_id": rub["Эксперт"],
                                            "object_id": 731}, headers=hdr(2100)).json()["id"]
    assert client.post(f"/api/mkt/ideas/{i}/submit", headers=hdr(2100)).json() == {"status": "pending"}     # без текста, но со ссылкой на ТЗ
    assert any(tg == 1000 and doc in t for tg, t in sent)
    assert client.get("/api/head/pulse", headers=hdr(1000)).json()["posts"] >= 1
    client.post(f"/api/mkt/ideas/{i}/review", json={"approve": False, "note": "второй сценарий короче"}, headers=hdr(1000))
    assert any(tg == 2100 and "второй сценарий короче" in t for tg, t in sent)
    client.post(f"/api/mkt/ideas/{i}/submit", headers=hdr(2100))
    client.post(f"/api/mkt/ideas/{i}/review", json={"approve": True}, headers=hdr(1000))
    r = client.post(f"/api/mkt/ideas/{i}/shoot", json={"shoot_date": FUT, "at_time": "12:00"}, headers=hdr(2100)).json()
    assert r["status"] == "proposed" and told and "Кафе Алма" in told[0][1]
    assert client.get("/api/mkt/ideas", headers=hdr(2100)).json()["items"][0]["doc_url"] == doc


def test_shoot_in_one_place(client, team, monkeypatch):
    """HEAD 22.12: дата, ТЗ и сценарии одной отправкой; ГИП — дата, HEAD — сценарии; переписка по съёмке."""
    from artgame import notify, projcard
    sent, told = [], []
    monkeypatch.setattr(notify, "SEND", lambda tg, text, rows=None: sent.append((tg, text)))
    monkeypatch.setattr(projcard, "_tell", lambda conn, pid, text: told.append((pid, text)))
    doc = "https://docs.google.com/document/d/tz/edit"
    body = {"title": "Yakuza: процесс", "shoot_date": FUT, "at_time": "12:00", "doc_url": doc,
            "scenarios": [{"title": "Первый рилс", "text": "Детали интерьера"}, {"title": "Второй рилс"}]}
    assert client.post("/api/objects/731/shoots", json=body, headers=hdr(3000)).status_code == 403          # художник не предлагает
    r = client.post("/api/objects/731/shoots", json=body, headers=hdr(2100)).json()
    assert r["status"] == "proposed" and r["scenarios"] == 2
    assert len([t for tg, t in sent if tg == 1000]) == 1 and doc in sent[-1][1] and "Второй рилс" in sent[-1][1]   # HEAD — одно сообщение
    assert told   # дата — ГИП (нет ГИП → HEAD)
    room = client.get(f"/api/shoots/{r['id']}/room", headers=hdr(2100)).json()
    assert [x["status"] for x in room["scenarios"]] == ["pending", "pending"] and room["shoot"]["doc_url"] == doc
    assert client.get(f"/api/shoots/{r['id']}/room", headers=hdr(3000)).status_code == 403
    q = [x for x in client.get("/api/mkt/ideas", headers=hdr(1000)).json()["items"] if x["status"] == "pending"]
    assert {x["title"] for x in q} == {"Первый рилс", "Второй рилс"} and all(x["for_shoot"]["id"] == r["id"] for x in q)
    s1, s2 = room["scenarios"]
    client.post(f"/api/mkt/ideas/{s1['id']}/review", json={"approve": True}, headers=hdr(1000))
    client.post(f"/api/mkt/ideas/{s2['id']}/review", json={"approve": False, "note": "короче"}, headers=hdr(1000))
    # агентство правит возвращённый и отправляет снова — рубрика не нужна, сценарий остаётся при съёмке
    client.post(f"/api/mkt/ideas/{s2['id']}", json={"title": "Второй рилс", "text": "Короче", "object_id": 731, "doc_url": doc}, headers=hdr(2100))
    assert client.post(f"/api/mkt/ideas/{s2['id']}/submit", headers=hdr(2100)).json() == {"status": "pending"}
    # переписка: агентство пишет — ГИП/HEAD получают сообщение
    told.clear()
    room = client.post(f"/api/shoots/{r['id']}/msgs", json={"text": "Можно с 12 до 14?"}, headers=hdr(2100)).json()
    assert room["msgs"][0]["text"] == "Можно с 12 до 14?" and told
    assert [x["status"] for x in room["scenarios"]] == ["approved", "pending"]
    room = client.post(f"/api/shoots/{r['id']}/scenarios", json={"scenarios": [{"title": "Третий", "text": "x"}]}, headers=hdr(2100)).json()
    assert len(room["scenarios"]) == 3


def test_shoot_accepted_by_gip(client, team, monkeypatch):
    """Агентство 22.12: «Принято» от Куратора ГИП (ТЗ прочитал), старое «Принято» гаснет, если ТЗ или дата поменялись."""
    from artgame import notify, projcard
    told = []
    monkeypatch.setattr(notify, "SEND", lambda tg, text, rows=None: None)
    monkeypatch.setattr(projcard, "_tell", lambda conn, pid, text: told.append((pid, text)))
    with db.pool.connection() as c:
        gid = c.execute("UPDATE objects SET gip_person_id=(SELECT id FROM people WHERE full_name='Художник') WHERE id=731 RETURNING gip_person_id").fetchone()["gip_person_id"]
    doc = "https://docs.google.com/document/d/tz/edit"
    r = client.post("/api/objects/731/shoots", json={"title": "Yakuza", "shoot_date": FUT, "doc_url": doc,
                                                     "scenarios": [{"title": "Рилс", "text": "x"}]}, headers=hdr(2100)).json()
    assert any(pid == gid and doc in t for pid, t in told)          # ссылка на ТЗ — в сообщении ГИП
    room = client.get(f"/api/shoots/{r['id']}/room", headers=hdr(2100)).json()
    assert not room["acks"]["ready"] and room["acks"]["who"][0]["id"] == gid
    assert client.post(f"/api/shoots/{r['id']}/ack", headers=hdr(2100)).status_code == 403     # агентство само не принимает
    assert client.post(f"/api/shoots/{r['id']}/answer", json={"ok": True}, headers=hdr(3000)).status_code == 200
    room = client.get(f"/api/shoots/{r['id']}/room", headers=hdr(2100)).json()
    assert not room["acks"]["ready"] and room["acks"]["who"][0]["ok"]   # дата и ТЗ — да, но кто снимается, ещё не решено (HEAD 24.12)
    room = client.post(f"/api/shoots/{r['id']}/assign", json={}, headers=hdr(3000)).json()
    assert room["acks"]["ready"] and room["shooter"] == "Художник"   # «Снимаюсь сам»
    items = client.get("/api/objects/731/shoots", headers=hdr(2100)).json()["items"]
    assert [x["ready"] for x in items if x["id"] == r["id"]] == [True]
    # добавили сценарий — «Принято» больше не действует, ГИП получает сообщение и жмёт снова
    told.clear()
    room = client.post(f"/api/shoots/{r['id']}/scenarios", json={"scenarios": [{"title": "Ещё", "text": "y"}]}, headers=hdr(2100)).json()
    assert not room["acks"]["ready"] and room["acks"]["who"][0]["stale"] and any(pid == gid for pid, _ in told)
    mine = client.get("/api/shoots/mine", headers=hdr(3000)).json()
    assert [x["need_ack"] for x in mine["items"] if x["id"] == r["id"]] == [True] and mine["waiting"] >= 1
    room = client.post(f"/api/shoots/{r['id']}/ack", headers=hdr(3000)).json()
    assert room["acks"]["ready"]


def test_shoot_curator_assigns(client, team, monkeypatch):
    """HEAD 24.12: кто снимается, решает Куратор ГИП — сам или человек с объекта; «Не смогу» возвращается куратору;
    молчит куратор — напоминание через сутки и HEAD за день; агентство напрямую на объект не зовёт."""
    from datetime import datetime, timedelta, timezone
    from artgame import notify, projcard, shootroom
    from artgame.marketing import on_button
    sent, told = [], []
    monkeypatch.setattr(notify, "SEND", lambda tg, text, rows=None: sent.append((tg, text, rows)))
    monkeypatch.setattr(projcard, "_tell", lambda conn, pid, text: told.append((pid, text)))
    v = client.post("/api/register", json={"full_name": "Владимир"}, headers=hdr(3100)).json()["id"]
    client.post(f"/api/people/{v}", json={"role_code": "artist", "zones": ["mural"]}, headers=hdr(1000))
    with db.pool.connection() as c:
        gid = c.execute("UPDATE objects SET gip_person_id=(SELECT id FROM people WHERE full_name='Художник') WHERE id=731 RETURNING gip_person_id").fetchone()["gip_person_id"]
        vid = c.execute("SELECT id FROM people WHERE tg_id=3100").fetchone()["id"]
        c.execute("INSERT INTO object_crew (object_id, person_id) VALUES (731, %s) ON CONFLICT DO NOTHING", (vid,))
    day = (datetime.now(timezone.utc).date() + timedelta(days=1)).isoformat()
    r = client.post("/api/objects/731/shoots", json={"title": "Yakuza", "shoot_date": day, "wish": "Владимир Грузков"}, headers=hdr(2100)).json()
    assert any(pid == gid and "Хотят снять: Владимир Грузков" in t for pid, t in told)
    assert client.post(f"/api/shoots/{r['id']}/assign", json={}, headers=hdr(2100)).status_code == 403          # агентство не назначает
    assert client.post(f"/api/shoots/{r['id']}/assign", json={"person_id": 1}, headers=hdr(3000)).status_code == 400  # не с объекта
    room = client.post(f"/api/shoots/{r['id']}/assign", json={"person_id": vid}, headers=hdr(3000)).json()
    assert room["shoot"]["status"] == "planned" and room["shooter"] == "Владимир" and not room["acks"]["ready"]
    tg, text, rows = sent[-1]
    assert tg == 3100 and "Форма ARTGAME" in text and rows[0][1]["callback_data"] == f"sb_n_{r['id']}"
    told.clear()
    assert on_button(3100, f"sb_n_{r['id']}")[0].startswith("Передали куратору")
    assert any(pid == gid and "Назначьте другого" in t for pid, t in told)
    mine = client.get("/api/shoots/mine", headers=hdr(3000)).json()
    assert [x["need_ack"] for x in mine["items"] if x["id"] == r["id"]] == [True]
    client.post(f"/api/shoots/{r['id']}/assign", json={"person_id": vid}, headers=hdr(3000))
    on_button(3100, f"sb_y_{r['id']}")
    assert client.get(f"/api/shoots/{r['id']}/room", headers=hdr(2100)).json()["acks"]["ready"]
    # куратор молчит: через сутки — ему, за день до даты — HEAD (по одному разу)
    s2 = client.post("/api/objects/731/shoots", json={"title": "Садик", "shoot_date": day}, headers=hdr(2100)).json()
    with db.pool.connection() as c:
        c.execute("UPDATE mkt_shoots SET created_at=now() - interval '30 hours' WHERE id=%s", (s2["id"],))
        told.clear()
        assert shootroom.tick(c) == 2 and shootroom.tick(c) == 0
    head = [pid for pid, t in told if "не решил, кто снимается" in t]
    assert any(pid == gid and "ждёт вас" in t for pid, t in told) and len(head) == 1
    # прямое приглашение «в кадр» на объект — только через куратора
    with db.pool.connection() as c:
        c.execute("UPDATE mkt_shoots SET on_cam=ARRAY[%s]::bigint[] WHERE id=%s", (vid, s2["id"]))
    assert "Куратор ГИП" in client.post(f"/api/mkt/shoots/{s2['id']}/send", headers=hdr(2100)).json()["detail"]


def test_ad_creative_saved_on_approve(client, team):
    with db.pool.connection() as c:
        c.execute("""INSERT INTO files (id, client_uid, object_id, kind, name, mime, size, drive_id, uploaded_by, status, media_type)
                     SELECT 950, gen_random_uuid(), 0, 'pub', 'Баннер.jpg', 'image/jpeg', 1, 'drvban', id, 'ready', 'photo' FROM people LIMIT 1""")
    FakeDrive.copied = []
    FakeDrive.copy = lambda self, fid, parent, name=None: FakeDrive.copied.append((fid, parent, name)) or "copy1"
    ad = {"title": "Акция декабрь", "kind": "ad", "plan_date": "2026-12-05", "caption": "т", "file_ids": [950], "ad_brief": {"audience": "кафе", "budget_day": 10}}
    p = client.post("/api/mkt/posts", json=ad, headers=hdr(2950)).json()
    client.post(f"/api/mkt/posts/{p['id']}/submit", headers=hdr(2950))
    for _ in range(2):      # руководителя отдела нет — сразу у HEAD
        st = client.get("/api/mkt/posts?ym=2026-12", headers=hdr(1000)).json()["items"][0]["status"]
        if st == "check":
            client.post(f"/api/mkt/posts/{p['id']}/check", json={"approve": True}, headers=hdr(1000))
    r = client.post(f"/api/mkt/posts/{p['id']}/review", json={"approve": True}, headers=hdr(1000)).json()
    assert r["status"] == "approved" and r["ad_saved"] == "Реклама / 2026-12"
    assert FakeDrive.copied == [("drvban", f"{drive.MKT_READY_ID}/Реклама/2026-12", "Баннер.jpg")]


def test_creatives_list(client, team):
    """HEAD 24.12: креативы таргета своим списком в «Рекламе» — те же публикации вида «Реклама», с ценой заявки из Meta."""
    with db.pool.connection() as c:
        c.execute("""INSERT INTO files (id, client_uid, object_id, kind, name, mime, size, drive_id, uploaded_by, status, media_type)
                     SELECT 951, gen_random_uuid(), 0, 'pub', 'Макет.jpg', 'image/jpeg', 1, 'drvm', id, 'ready', 'photo' FROM people LIMIT 1""")
    ad = {"title": "Роспись для бизнеса", "kind": "ad", "plan_date": "2026-12-24", "file_ids": [951], "ad_brief": {"audience": "кафе", "budget_day": 10}}
    x = client.post("/api/mkt/posts", json=ad, headers=hdr(2950)).json()
    client.post(f"/api/mkt/posts/{x['id']}/submit", headers=hdr(2950))
    d = client.get("/api/mkt/creatives", headers=hdr(2950)).json()
    assert d["can_new"] and [i["title"] for i in d["items"]] == ["Роспись для бизнеса"] and d["items"][0]["stats"] is None
    assert len(d["items"][0]["files"]) == 1
    assert client.get("/api/mkt/creatives", headers=hdr(3000)).status_code == 403
    with db.pool.connection() as c:
        c.execute("UPDATE mkt_posts SET ad_ids=ARRAY['a1'], status='approved' WHERE id=%s", (x["id"],))
        c.execute("""INSERT INTO mkt_meta_ad_day (ad_id, day, account, spend, currency, messages) VALUES
                     ('a1', '2026-12-20', 'act_1', 30, 'USD', 4), ('a1', '2026-12-21', 'act_1', 10, 'USD', 4)""")
    st = client.get("/api/mkt/creatives", headers=hdr(1000)).json()["items"][0]["stats"]
    assert st["spend"] == 40 and st["msgs"] == 8 and st["cpl"] == 5 and st["currency"] == "USD"


def test_brand_memo_from_book(client, team):
    """Памятка у креативов — только строки Книги бренда; ни одна не потерялась при правке книги."""
    from artgame.adcreative import MEMO
    m = client.get("/api/mkt/brand_memo", headers=hdr(2950)).json()["sections"]
    assert [(x["title"], len(x["use"]), len(x["avoid"])) for x in m] == [(t, len(u), len(a)) for t, u, a in MEMO]
    assert m[0]["avoid"][0] == "ИИ-картинка, выданная за реальный объект." and m[1]["use"][0].startswith("Compacta для заголовков")
    assert client.get("/api/mkt/brand_memo", headers=hdr(3000)).status_code == 403


def test_library_project_category(client, team, monkeypatch):
    """HEAD 25.11: фильтр «Медиа» по утверждённой категории проекта из сделки (подкатегория уточняет)."""
    from artgame import bx
    enums = {"UF_CRM_ARTGAME_PROJECT_CATEGORY": {"43253": "Еда и гостеприимство", "43255": "Игры и развлечения", "43257": "Спорт", "43259": "Дети и образование"},
             "UF_CRM_ARTGAME_PROJECT_SUBCATEGORY": {"43273": "1.2. Рестораны, кафе, фастфуд", "43295": "4.2. Школы и вузы", "43293": "4.1. Детские сады"}}
    monkeypatch.setattr(bx, "enum_map", lambda code: enums[code])
    deals = {("UF_CRM_ARTGAME_PROJECT_CATEGORY", "43253"): [731], ("UF_CRM_ARTGAME_PROJECT_CATEGORY", "43259"): [745],
             ("UF_CRM_ARTGAME_PROJECT_SUBCATEGORY", "43293"): []}
    monkeypatch.setattr(bx, "read_all", lambda m, prm, fresh=False: [{"ID": str(i)} for i in deals.get(next(iter(prm["filter"].items())), [])])
    d = client.get("/api/mkt/library", headers=hdr(2000)).json()
    cats = {c["name"]: c for c in d["cats"]}
    assert [s["name"] for s in cats["Дети и образование"]["subs"]] == ["4.2. Школы и вузы", "4.1. Детские сады"]
    assert [s["id"] for s in cats["Еда и гостеприимство"]["subs"]] == ["43273"] and cats["Игры и развлечения"]["subs"] == []
    q = lambda s: [x["id"] for x in client.get("/api/mkt/library?" + s, headers=hdr(2000)).json()["items"]]  # noqa: E731
    assert q("cat=43253") == [900] and q("cat=43259") == [901] and q("cat=43259&sub=43293") == [] and q("cat=43255") == []


def test_library_sync_from_drive(client, team, monkeypatch):
    """HEAD 26.11: то, что разложено в «МЕДИА» сделки руками, само появляется в «Медиа»; второй раз не заводится."""
    from artgame import mediasync
    F = drive.FOLDER
    tree = {
        "root731": [{"id": "m731", "name": "МЕДИА", "mimeType": F}, {"id": "dz", "name": "ДИЗАЙН", "mimeType": F}],
        "m731": [{"id": "pr", "name": "Продакшн", "mimeType": F}, {"id": "rp", "name": "Отчёты", "mimeType": F}, {"id": "rl", "name": "Рилс", "mimeType": F}],
        "pr": [{"id": "pf", "name": "Фото", "mimeType": F}, {"id": "pv", "name": "Видео", "mimeType": F}],
        "pf": [{"id": "g1", "name": "Готово 1.jpg", "mimeType": "image/jpeg", "size": "10", "imageMediaMetadata": {"time": "2025:06:01 12:00:00"}},
               {"id": "d0", "name": "Стена до.jpg", "mimeType": "image/jpeg", "size": "1"}],          # уже есть в базе (drive_id d0)
        "pv": [{"id": "g2", "name": "Пролёт.mov", "mimeType": "video/quicktime", "size": "20", "createdTime": "2026-10-25T00:00:00Z",
                "modifiedTime": "2025-09-03T10:00:00Z"}],
        "rp": [{"id": "sub", "name": "день 2", "mimeType": F}, {"id": "doc", "name": "акт.pdf", "mimeType": "application/pdf"}],
        "sub": [{"id": "g3", "name": "IMG_1.jpg", "mimeType": "image/jpeg", "size": "5"}],
        "rl": [{"id": "g4", "name": "Рилс.mp4", "mimeType": "video/mp4", "size": "30"}],
    }
    monkeypatch.setattr(mediasync, "_ls", lambda d, parent: tree.get(parent, []))
    with db.pool.connection() as c:
        c.execute("UPDATE files SET drive_id='d0' WHERE id=900")
        c.execute("UPDATE objects SET drive_folder='root731' WHERE id=731")
    assert client.post("/api/mkt/library/sync", headers=hdr(2000)).status_code == 403
    r = client.post("/api/mkt/library/sync", headers=hdr(1000)).json()
    assert r["added"] == 4 and r["left"] == 0 and not r["errors"]
    with db.pool.connection() as c:
        got = {x["drive_id"]: x for x in c.execute("SELECT * FROM files WHERE note LIKE 'Диск:%%'").fetchall()}
    assert set(got) == {"g1", "g2", "g3", "g4"}
    assert (got["g1"]["media_type"], got["g1"]["review"], got["g1"]["created_at"].year) == ("photo", "approved", 2025)
    assert (got["g2"]["media_type"], got["g2"]["created_at"].year) == ("video", 2025)        # раньше из «создан/изменён»
    assert (got["g3"]["review"], got["g3"]["note"]) == (None, "Диск: МЕДИА/Отчёты/день 2")    # отчёт: без решения, не в очередь HEAD
    assert got["g4"]["media_type"] == "reels"
    q = lambda s: {x["name"] for x in client.get("/api/mkt/library?" + s, headers=hdr(2000)).json()["items"]}  # noqa: E731
    assert {"Готово 1.jpg", "Пролёт.mov", "IMG_1.jpg", "Рилс.mp4"} <= q("object_id=731") and "Готово 1.jpg" in q("year=2025&best=1")
    assert "IMG_1.jpg" not in q("best=1")
    with db.pool.connection() as c:
        c.execute("UPDATE objects SET media_synced_at=NULL")
    assert client.post("/api/mkt/library/sync", headers=hdr(1000)).json()["added"] == 0       # повтор ничего не дублирует


def test_library_sync_content_and_ready(client, team, monkeypatch):
    """HEAD 30.11: «чтобы они работали только с приложения» — рубрики «02 КОНТЕНТ» и «03 ВЫШЛО» видны в «Медиа» с меткой рубрики."""
    from artgame import mediasync
    F = drive.FOLDER
    C, R = drive.MKT_CONTENT_ID, drive.MKT_READY_ID
    tree = {
        C: [{"id": "r9", "name": "09 Акции, события и коллаборации", "mimeType": F}, {"id": "r6", "name": "06 Обучение", "mimeType": F},
            {"id": "wk", "name": "00 В работе", "mimeType": F}, {"id": "r10", "name": "10 Отсъемы в процессе", "mimeType": F}],
        "r9": [{"id": "a1", "name": "акция.jpg", "mimeType": "image/jpeg", "size": "3"}],
        "r6": [{"id": "mk", "name": "Мастер-классы", "mimeType": F}, {"id": "txt", "name": "план.docx", "mimeType": "application/msword"}],
        "mk": [{"id": "a2", "name": "DJI_1.mp4", "mimeType": "video/mp4", "size": "9"}],
        "wk": [{"id": "a3", "name": "монтаж.mp4", "mimeType": "video/mp4", "size": "9"}],          # ведёт приложение — не читаем
        "r10": [{"id": "a4", "name": "943_IMG_4160.MOV", "mimeType": "video/quicktime", "size": "9"}],
        R: [{"id": "gr", "name": "Готовые ролики (проверить, выходили ли)", "mimeType": F}, {"id": "ad", "name": "Реклама", "mimeType": F},
            {"id": "b0", "name": "Art Game (logo).mp4", "mimeType": "video/mp4", "size": "7"}],
        "gr": [{"id": "e5", "name": "05 Эксперт", "mimeType": F}, {"id": "b1", "name": "игротека.MOV", "mimeType": "video/quicktime", "size": "8"}],
        "e5": [{"id": "b2", "name": "Захар мы продаем эмоции.MOV", "mimeType": "video/quicktime", "size": "8"}],
        "ad": [{"id": "b3", "name": "Баннер.jpg", "mimeType": "image/jpeg", "size": "1"}],
    }
    monkeypatch.setattr(mediasync, "_ls", lambda d, parent: tree.get(parent, []))
    assert client.post("/api/mkt/library/sync_drive", headers=hdr(2000)).status_code == 403
    added, cur = 0, 0
    while cur is not None:
        r = client.post(f"/api/mkt/library/sync_drive?cursor={cur}", headers=hdr(1000)).json()
        assert not r["errors"]
        added, cur = added + r["added"], r["next"]
    assert added == 6
    with db.pool.connection() as c:
        got = {x["drive_id"]: x for x in c.execute("""SELECT f.*, (SELECT array_agg(r.title) FROM file_tags t JOIN mkt_rubrics r ON r.id=t.rubric_id
                                                       WHERE t.file_id=f.id) AS rub FROM files f WHERE f.note LIKE 'Диск: 0%%'""").fetchall()}
    assert set(got) == {"a1", "a2", "a4", "b0", "b1", "b2"}  # a3 и b3 — папки приложения, их не читаем
    assert (got["a1"]["kind"], got["a1"]["media_type"], got["a1"]["rub"]) == ("src", "photo", ["Акции, события, коллаборации"])
    assert (got["a2"]["kind"], got["a2"]["media_type"], got["a2"]["rub"], got["a2"]["src_folder"]) == \
        ("src", "video", ["Обучение"], "02 КОНТЕНТ/06 Обучение/Мастер-классы")
    assert got["a4"]["rub"] == ["Отсъемы в процессе"]
    assert (got["b2"]["kind"], got["b2"]["media_type"], got["b2"]["rub"]) == ("pub", "reels", ["Эксперт"])
    assert got["b0"]["rub"] is None and got["b1"]["rub"] is None
    names = lambda s: {x["name"] for x in client.get("/api/mkt/library?" + s, headers=hdr(2000)).json()["items"]}  # noqa: E731
    assert {"Захар мы продаем эмоции.MOV", "игротека.MOV", "Art Game (logo).mp4"} <= names("type=reels&vid=ready")
    assert "DJI_1.mp4" in names("type=video&vid=raw&q=мастер")
    r = client.post("/api/mkt/library/sync_drive", headers=hdr(1000)).json()
    assert r["added"] == 0                                                                   # повтор ничего не дублирует


def test_post_parts_and_media_state(client, team):
    """HEAD 26.11: у публикации исходники, монтаж и финал; исходник в «Медиа» — «в работе», после выхода — «вышло»."""
    st = lambda s: [x["id"] for x in client.get("/api/mkt/library?" + s, headers=hdr(2000)).json()["items"]]  # noqa: E731
    assert st("state=free") == [900, 901] and st("state=work") == [] and st("vid=raw") == [900, 901] and st("vid=ready") == []
    assert client.post("/api/mkt/posts", json={"title": "x", "src_ids": [99999]}, headers=hdr(2000)).status_code == 400
    p = client.post("/api/mkt/posts", json={"title": "Кафе до/после", "kind": "reels", "plan_date": "2026-11-28", "object_id": 731,
                                             "src_ids": [900], "draft_ids": [901], "file_ids": [901]}, headers=hdr(2000)).json()
    assert [f["id"] for f in p["srcs"]] == [900] and [f["id"] for f in p["drafts"]] == [901]
    assert st("state=work") == [900, 901] and st("state=free") == []
    items = {x["id"]: x for x in client.get("/api/mkt/library", headers=hdr(2000)).json()["items"]}
    assert items[900]["state"] == "work" and items[900]["vid"] == "raw"
    client.post(f"/api/mkt/posts/{p['id']}/submit", headers=hdr(2000))
    client.post(f"/api/mkt/posts/{p['id']}/review", json={"approve": True}, headers=hdr(1000))
    assert client.post(f"/api/mkt/posts/{p['id']}/published", json={"url": "https://instagram.com/reel/x"}, headers=hdr(2000)).status_code == 200
    assert st("state=out") == [900, 901] and st("state=work") == []


def test_was_published_from_ig(client, team):
    """HEAD 01.12: «папкой Вышло заняться полноценно» — готовый ролик до приложения отмечаем «Уже выходило» и привязываем к посту Instagram."""
    with db.pool.connection() as c:
        c.execute("""INSERT INTO files (id, client_uid, object_id, kind, name, mime, size, drive_id, uploaded_by, status, media_type, src_folder, note)
                     VALUES (950, gen_random_uuid(), 0, 'pub', 'игротека.MOV', 'video/quicktime', 8, 'drvpub1', (SELECT id FROM people WHERE tg_id=1000),
                             'ready', 'reels', '03 ВЫШЛО/Готовые ролики', 'Диск: 03 ВЫШЛО/Готовые ролики'),
                            (951, gen_random_uuid(), 0, 'pub', 'второй.mp4', 'video/mp4', 8, 'drvpub2', (SELECT id FROM people WHERE tg_id=1000),
                             'ready', 'reels', '03 ВЫШЛО/Готовые ролики', 'Диск: 03 ВЫШЛО/Готовые ролики')""")
        c.execute("""INSERT INTO mkt_ig_media (id, kind, media_type, permalink, caption, posted_at, views) VALUES
                     ('ig1', 'REELS', 'VIDEO', 'https://www.instagram.com/reel/AbC123/', 'Игротека в ТРЦ. Расписали за 3 дня', '2026-10-14 15:00+05', 5400),
                     ('ig2', 'STORY', 'VIDEO', 'https://www.instagram.com/stories/x/1/', 'сторис', '2026-10-15 15:00+05', 10)""")
    FakeDrive.store.update({"drvpub1": {"parents": ["gr"], "size": "8"}, "drvpub2": {"parents": ["gr"], "size": "8"}})
    assert client.get("/api/mkt/ig/unlinked", headers=hdr(3000)).status_code == 403
    assert client.get("/api/mkt/ig/unlinked", headers=hdr(2100)).status_code == 403          # видеограф не публикует
    ig = client.get("/api/mkt/ig/unlinked", headers=hdr(2000)).json()
    assert [x["id"] for x in ig] == ["ig1"]                                                    # сторис не предлагаем
    assert client.post("/api/mkt/files/900/was_published", json={"ig_id": "ig1"}, headers=hdr(2000)).status_code == 404   # не готовое
    assert client.post("/api/mkt/files/950/was_published", json={"url": "https://ya.ru"}, headers=hdr(2000)).status_code == 400
    r = client.post("/api/mkt/files/950/was_published", json={"ig_id": "ig1"}, headers=hdr(2000)).json()
    assert r["title"] == "Игротека в ТРЦ" and r["when"] == "2026-10-14" and r["saved"].startswith("03 ВЫШЛО / 2026 / 10")
    with db.pool.connection() as c:
        post = c.execute("SELECT * FROM mkt_posts WHERE id=%s", (r["post_id"],)).fetchone()
        f = c.execute("SELECT name, note FROM files WHERE id=950").fetchone()
    assert post["status"] == "published" and post["url"].endswith("AbC123/") and post["kind"] == "reels" and post["file_ids"] == [950]
    assert f["note"] == "final" and "2026" in f["name"]
    assert client.get("/api/mkt/ig/unlinked", headers=hdr(2000)).json() == []                # пост уже привязан
    assert client.post("/api/mkt/files/950/was_published", json={"ig_id": "ig1"}, headers=hdr(2000)).status_code == 409
    assert client.post("/api/mkt/files/951/was_published", json={"ig_id": "ig1"}, headers=hdr(2000)).status_code == 409
    assert client.post("/api/mkt/files/951/was_published", json={"url": "https://www.instagram.com/p/Zz9/"}, headers=hdr(2000)).status_code == 400  # нет даты
    r2 = client.post("/api/mkt/files/951/was_published", json={"url": "https://www.instagram.com/p/Zz9/", "when": "2026-09-01"}, headers=hdr(2000)).json()
    assert r2["title"] == "второй" and r2["when"] == "2026-09-01"
    out = {x["id"]: x["state"] for x in client.get("/api/mkt/library?vid=ready", headers=hdr(2000)).json()["items"]}
    assert out[950] == "out" and out[951] == "out"


def test_library_more(client, team, monkeypatch):
    from artgame import mktlib
    monkeypatch.setattr(mktlib, "PAGE", 1)
    d = client.get("/api/mkt/library", headers=hdr(2000)).json()
    assert len(d["items"]) == 1 and d["more"]
    d2 = client.get("/api/mkt/library?offset=1", headers=hdr(2000)).json()
    assert not d2["more"] and {x["id"] for x in d2["items"]}.isdisjoint({x["id"] for x in d["items"]})


def test_media_everything_nightly(client, team, monkeypatch):
    """HEAD 03.12: «подтянуть все фотографии и видео, что есть на Диске, и в маркетинге, и в проектах» — сами, каждую ночь.
    Кроме мест «Продакшн/Рилс/Отчёты» читаются остальные папки «МЕДИА», «ДИЗАЙН / Фото объекта» и «01 БРЕНД» (без пака)."""
    from artgame import mediasync
    from artgame.brand import BRAND_ID
    F = drive.FOLDER
    tree = {
        "root731": [{"id": "m731", "name": "МЕДИА", "mimeType": F}, {"id": "dz", "name": "ДИЗАЙН", "mimeType": F}],
        "m731": [{"id": "vd", "name": "Видео", "mimeType": F}, {"id": "pr", "name": "Продакшн", "mimeType": F}],
        "vd": [{"id": "v1", "name": "943_IMG_1.MOV", "mimeType": "video/quicktime", "size": "9"}],
        "pr": [{"id": "pf", "name": "Фото", "mimeType": F}, {"id": "px", "name": "Разное", "mimeType": F}],
        "pf": [{"id": "p1", "name": "готово.jpg", "mimeType": "image/jpeg", "size": "9"}],
        "px": [{"id": "p2", "name": "дрон.mp4", "mimeType": "video/mp4", "size": "9"}],
        "dz": [{"id": "fo", "name": "Фото объекта", "mimeType": F}, {"id": "ok", "name": "Утвержденные дизайны", "mimeType": F}],
        "fo": [{"id": "w1", "name": "стена.jpg", "mimeType": "image/jpeg", "size": "9"}],
        "ok": [{"id": "sk", "name": "эскиз.jpg", "mimeType": "image/jpeg", "size": "9"}],              # эскизы — не «Медиа»
        BRAND_ID: [{"id": "ft", "name": "Футажи", "mimeType": F}, {"id": "pk", "name": "Пак элементов — новые", "mimeType": F}],
        "ft": [{"id": "b1", "name": "логотип.jpg", "mimeType": "image/jpeg", "size": "9"}],
        "pk": [{"id": "b2", "name": "плашка.png", "mimeType": "image/png", "size": "9"}],
    }
    monkeypatch.setattr(mediasync, "_ls", lambda d, parent: tree.get(parent, []))
    with db.pool.connection() as c:
        c.execute("UPDATE objects SET drive_folder='root731' WHERE id=731")
    r = mediasync.nightly()
    assert r["added"] == 5 and r["errors"] == 0
    with db.pool.connection() as c:
        got = {x["drive_id"]: x for x in c.execute("SELECT * FROM files WHERE note LIKE 'Диск:%%'").fetchall()}
        assert c.execute("SELECT value FROM mkt_settings WHERE key='media_sync'").fetchone()
    assert set(got) == {"v1", "p1", "p2", "w1", "b1"}
    assert (got["v1"]["review"], got["v1"]["note"]) == (None, "Диск: МЕДИА/Видео")
    assert got["p1"]["review"] == "approved" and got["p2"]["review"] is None
    assert (got["w1"]["note"], got["w1"]["media_type"]) == ("Диск: ДИЗАЙН/Фото объекта", "photo")
    assert (got["b1"]["kind"], got["b1"]["src_folder"]) == ("src", "01 БРЕНД/Футажи")
    lib = lambda s: client.get("/api/mkt/library?" + s, headers=hdr(2000)).json()  # noqa: E731
    names = lambda s: {x["name"] for x in lib(s)["items"]}  # noqa: E731
    assert names("src=brand&type=video") == set() and names("src=brand") == {"логотип.jpg"}   # видео «Бренда» в приложение не заводим (164)
    assert "логотип.jpg" not in names("src=rub&type=video") and "943_IMG_1.MOV" in names("src=proj&type=video")
    d = lib("type=video")
    assert d["counts"]["brand"] == 1 and d["counts"]["proj"] >= 4 and d["last_sync"]["added"] == 5
    assert next(x for x in lib("src=brand")["items"] if x["name"] == "логотип.jpg")["drive_url"].endswith("/b1/view")
    with db.pool.connection() as c:
        c.execute("UPDATE objects SET media_synced_at=NULL")
    assert mediasync.nightly()["added"] == 0                                                     # повтор ничего не дублирует


def test_library_live_from_shifts(client, team):
    """HEAD 07.12: фото и видео смен — отдельным разделом «Живое со смен», в «Всё» и обложки не попадают."""
    with db.pool.connection() as c:
        a = c.execute("SELECT id FROM people WHERE full_name='Художник'").fetchone()["id"]
        for i, (name, mime) in enumerate([("до.jpg", "image/jpeg"), ("после.mp4", "video/mp4")]):
            c.execute("""INSERT INTO files (id, client_uid, object_id, kind, name, mime, size, drive_id, uploaded_by, status)
                         VALUES (%s, gen_random_uuid(), 731, 'photo', %s, %s, 1, %s, %s, 'ready')""", (950 + i, name, mime, f"s{i}", a))
    q = lambda s: client.get("/api/mkt/library?" + s, headers=hdr(2000)).json()  # noqa: E731
    assert [x["id"] for x in q("")["items"]] == [900, 901]
    d = q("src=shift")
    assert sorted(x["id"] for x in d["items"]) == [950, 951] and d["counts"]["shift"] == 2
    assert d["items"][0]["object_title"] == "Кафе Алма"
    assert [x["id"] for x in q("src=shift&type=video")["items"]] == [951]


def test_library_hide(client, team):
    """HEAD 07.12: «Скрыть» хлам из «Медиа» — пропадает у всех, у HEAD в «Скрытых», можно вернуть."""
    ids = lambda s, tg=2000: [x["id"] for x in client.get("/api/mkt/library?" + s, headers=hdr(tg)).json()["items"]]  # noqa: E731
    assert client.post("/api/mkt/files/hide", json={"ids": [900]}, headers=hdr(2000)).status_code == 403
    assert client.post("/api/mkt/files/hide", json={"ids": [900, 901]}, headers=hdr(1000)).json()["n"] == 2
    assert ids("") == [] and ids("", 1000) == []
    assert sorted(ids("src=hidden", 1000)) == [900, 901] and ids("src=hidden") == []
    assert client.get("/api/mkt/library", headers=hdr(1000)).json()["counts"]["hidden"] == 2
    client.post("/api/mkt/files/hide", json={"ids": [901], "hide": False}, headers=hdr(1000))
    assert ids("") == [901]
