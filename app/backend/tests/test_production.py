"""Правки HEAD 08.11: смена по шагам (фото до/после, «что сделал»), условия объекта из сделки, траты саппорта,
«Продакшн» (Отчёты → утверждение HEAD → Продакшн), рилс в ФОТ по pay.reels / pay.reels.max."""
import uuid
from datetime import date

import pytest
from psycopg.types.json import Jsonb

from artgame import db, drive
from conftest import hdr
from test_files import JPEG, FakeDrive

T0, T1 = "2026-11-04T09:00:00+05:00", "2026-11-04T19:00:00+05:00"
VALS = {"pay.support.shift": 10000, "pay.chief.shift": 20000, "shift.hours": 10, "norm.mural.medium": 10, "norm.k.height": "0,8",
        "norm.k.outdoor": "0,9", "norm.k.surface": "0,85", "norm.role.support": "0,5", "pay.reels": 5000, "pay.reels.max": 2}


class Copying(FakeDrive):
    def copy(self, fid, parent, name=None):
        i = self._id()
        FakeDrive.store[i] = {**FakeDrive.store[fid], "parents": [parent]}
        return i

    def trash(self, fid):
        FakeDrive.store[fid]["trashed"] = True


@pytest.fixture
def team(client, monkeypatch):
    FakeDrive.store = {}
    monkeypatch.setattr(drive, "Drive", Copying)
    with db.pool.connection() as c:
        c.execute("INSERT INTO constants_versions (checksum, values) VALUES (%s, %s)",
                  ("t", Jsonb({k: {"value": str(v), "status": "Утверждено", "who": "head"} for k, v in VALS.items()})))
        # МОП заполнил сделку: сложность «Средний», в расчёте — высота и сложная поверхность
        c.execute("INSERT INTO objects (id, title, city, bitrix_stage, level, area_m2, address) "
                  "VALUES (731, 'Кафе', 'Астана', 'UC_AV00QK', 'medium', 60, 'Мангилик Ел 1')")
        c.execute("INSERT INTO deal_calc (deal_id, data) VALUES (731, %s)",
                  (Jsonb({"in": {"service": "mural", "level": "medium", "extras": ["height"], "outdoor": False, "surface": True}}),))
    client.post("/api/register", json={"full_name": "HEAD"}, headers=hdr(1000))
    ids = {}
    for tg, role, zones in [(2000, "support", ["mural"]), (3000, "lead_artist", ["mural"]), (5000, "artist", ["mural"])]:
        pid = client.post("/api/register", json={"full_name": f"P{tg}"}, headers=hdr(tg)).json()["id"]
        client.post(f"/api/people/{pid}", json={"role_code": role, "zones": zones}, headers=hdr(1000))
        ids[tg] = pid
    with db.pool.connection() as c:   # HEAD 30.11: саппорт выходит только туда, куда его поставили
        c.execute("INSERT INTO object_crew (object_id, person_id) VALUES (731, %s)", (ids[2000],))
    return ids


def test_shift_in_steps_with_deal_conditions(client, team):
    promo = client.get("/api/work/object/731", headers=hdr(2000)).json()
    assert promo["complexity"] == "medium" and promo["at_height"] and promo["hard_surface"] and not promo["outdoor"]
    assert promo["address"] == "Мангилик Ел 1" and promo["area"] == 60
    assert promo["plan_m2"] == round(10 * 0.8 * 0.85 * 0.5, 2)        # норма саппорта на смену по условиям сделки
    uid = str(uuid.uuid4())
    start = {"client_uid": uid, "object_id": 731, "zone_code": "mural", "started_at": T0, "photo_before": JPEG}
    s = client.post("/api/shifts/start", json=start, headers=hdr(2000)).json()
    assert s["status"] == "open" and s["photo_before"] and s["photo_before_url"]
    assert client.post("/api/shifts/start", json=start, headers=hdr(2000)).json()["id"] == s["id"]   # повтор очереди
    again = {**start, "client_uid": str(uuid.uuid4())}
    assert client.post("/api/shifts/start", json=again, headers=hdr(2000)).status_code == 409       # уже идёт
    assert client.get("/api/shifts/open", headers=hdr(2000)).json()["shift"]["id"] == s["id"]
    assert client.get("/api/work/object/731", headers=hdr(5000)).json()["now"] == ["P2000"]
    assert client.get("/api/review", headers=hdr(3000)).json()["shifts"] == []                      # открытая — не на проверке
    fin = {"client_uid": uid, "ended_at": T1, "area_m2": 3.4, "work_done": "Загрунтовал и разметил стену", "photo_after": JPEG}
    assert client.post("/api/shifts/finish", json={**fin, "work_done": ""}, headers=hdr(2000)).status_code == 422
    f = client.post("/api/shifts/finish", json=fin, headers=hdr(2000)).json()
    assert f["status"] == "submitted" and f["complexity"] == "medium" and f["at_height"] and f["hard_surface"]
    assert float(f["plan_m2"]) == 3.4 and float(f["kpd"]) == 1.0
    assert client.post("/api/shifts/finish", json=fin, headers=hdr(2000)).json()["id"] == s["id"]  # повтор — без изменений
    r = client.get("/api/review", headers=hdr(3000)).json()["shifts"]
    assert r[0]["work_done"] == "Загрунтовал и разметил стену" and r[0]["photo_after_url"]
    # фото легли в МЕДИА / Отчёты сделки
    assert {v["parents"][0] for v in FakeDrive.store.values()} == {"deal-731/МЕДИА/Отчёты"}
    # старый способ: сложность с телефона перекрывается сделкой
    old = client.post("/api/shifts", json={"client_uid": str(uuid.uuid4()), "object_id": 731, "zone_code": "mural", "started_at": T0,
                                           "ended_at": T1, "complexity": "easy"}, headers=hdr(5000)).json()
    assert old["complexity"] == "medium" and old["at_height"]


def test_support_expense_categories(client, team):
    cats = {c["code"] for c in client.get("/api/work/dict", headers=hdr(2000)).json()["categories"]}
    assert cats == {"transport", "purchase"}
    assert "paint" in {c["code"] for c in client.get("/api/work/dict", headers=hdr(5000)).json()["categories"]}
    body = {"client_uid": str(uuid.uuid4()), "object_id": 731, "zone_code": "mural", "category": "paint", "amount": 1000}
    assert client.post("/api/expenses", json=body, headers=hdr(2000)).status_code == 400
    assert client.post("/api/expenses", json={**body, "category": "purchase"}, headers=hdr(2000)).status_code == 200


def upload(client, tg, mt, name="a.mp4"):
    r = client.post("/api/objects/731/uploads", json={"client_uid": str(uuid.uuid4()), "kind": "media", "media_type": mt, "name": name,
                                                      "mime": "video/mp4", "size": 5}, headers=hdr(tg))
    if r.status_code != 200:
        return r
    fid = f"drvM{uuid.uuid4().hex[:8]}"
    FakeDrive.store[fid] = {"parents": [FakeDrive.pending[0]], "size": "5", "mimeType": "video/mp4", "data": b"12345"}
    return client.post(f"/api/files/{r.json()['file_id']}/done", json={"drive_id": fid}, headers=hdr(tg))


def test_production_review_and_reels_pay(client, team):
    assert upload(client, 5000, "reels").status_code == 403                 # художник — без «Продакшна»
    assert upload(client, 3000, "bad").status_code == 400
    got = [upload(client, 3000, "reels").json() for _ in range(3)] + [upload(client, 3000, "video").json()]
    assert all(g["review"] == "pending" for g in got) and FakeDrive.pending[0] == "deal-731/МЕДИА/Отчёты"   # последнее — видео
    assert sum(v["parents"] == ["deal-731/МЕДИА/Рилс"] for v in FakeDrive.store.values()) == 3          # рилс — в «МЕДИА / Рилс» (HEAD 10.11)
    assert client.get("/api/media?scope=review", headers=hdr(3000)).status_code == 403
    assert len(client.get("/api/media?scope=review", headers=hdr(1000)).json()["items"]) == 4
    assert client.get("/api/media?scope=object&object_id=731", headers=hdr(2000)).json()["items"] == []   # саппорт видит только утверждённое
    assert client.post(f"/api/media/{got[0]['id']}/review", json={"approve": True}, headers=hdr(3000)).status_code == 403
    assert client.post(f"/api/media/{got[3]['id']}/review", json={"approve": False}, headers=hdr(1000)).status_code == 400
    for g in got[:3]:
        assert client.post(f"/api/media/{g['id']}/review", json={"approve": True}, headers=hdr(1000)).json()["ok"]
    client.post(f"/api/media/{got[3]['id']}/review", json={"approve": False, "note": "темно"}, headers=hdr(1000))
    # рилс уже в «МЕДИА / Рилс» — в «Продакшн» вторую копию не кладём; фото и видео — в «Продакшн / Фото» и «/ Видео» (HEAD 12.11)
    assert not any(v["parents"][0].startswith("deal-731/МЕДИА/Продакшн") for v in FakeDrive.store.values())
    ph, vd = upload(client, 3000, "photo").json(), upload(client, 3000, "video").json()
    for g in (ph, vd):
        assert client.post(f"/api/media/{g['id']}/review", json={"approve": True}, headers=hdr(1000)).json()["ok"]
    assert sum(v["parents"] == ["deal-731/МЕДИА/Продакшн/Фото"] for v in FakeDrive.store.values()) == 1
    assert sum(v["parents"] == ["deal-731/МЕДИА/Продакшн/Видео"] for v in FakeDrive.store.values()) == 1
    mine = client.get("/api/media?scope=mine", headers=hdr(3000)).json()
    assert mine["reels"] == {"rate": 5000, "max": 2} and {x["review"] for x in mine["items"]} == {"approved", "rejected"}
    assert len(client.get("/api/media?scope=object&object_id=731", headers=hdr(2000)).json()["items"]) == 5   # 3 рилс + фото + видео
    # ФОТ месяца: 3 утверждённых рилс, в месяц оплачиваются до 2
    ym = date.today().strftime("%Y-%m")
    out = client.post(f"/api/fin/payroll/{ym}/compute", headers=hdr(1000)).json()
    lines = {r["name"]: {(l["kind"], float(l["amount"])) for l in r["lines"]} for r in out["rows"]}
    assert ("reels", 10000.0) in lines["P3000"]
    assert {"label": "Рилс после утверждения HEAD (до 2 в месяц)", "amount": 5000} in client.get("/api/fin/my", headers=hdr(3000)).json()["rate"]
    assert client.get("/api/head/pulse", headers=hdr(1000)).json()["media"] == 0


def test_reels_flag_any_person(client, team):
    """HEAD 09.11: «Оплачиваемые рилс» любому человеку (напр. Глебу) — «Продакшн» и рилс в оплату."""
    assert upload(client, 5000, "reels").status_code == 403
    assert client.post(f"/api/people/{team[5000]}", json={"reels": True}, headers=hdr(1000)).json()["reels"] is True
    assert client.get("/api/me", headers=hdr(5000)).json()["reels"] is True
    assert upload(client, 5000, "reels").json()["review"] == "pending"
    assert client.get("/api/media?scope=mine", headers=hdr(5000)).json()["reels"] == {"rate": 5000, "max": 2}
    assert any(x["label"].startswith("Рилс") for x in client.get("/api/fin/my", headers=hdr(5000)).json()["rate"])
    client.post(f"/api/people/{team[5000]}", json={"reels": False}, headers=hdr(1000))
    assert upload(client, 5000, "reels").status_code == 403


def test_designer_media_library(client, team):
    """HEAD 10.11: Главный дизайнер видит в «Продакшн → Медиа» видео всех объектов (кроме возвращённых) и сдаёт рилс HEAD."""
    pid = client.post("/api/register", json={"full_name": "Дизайнер"}, headers=hdr(7000)).json()["id"]
    client.post(f"/api/people/{pid}", json={"role_code": "lead_designer", "zones": ["design"]}, headers=hdr(1000))
    v1, v2 = upload(client, 3000, "video").json(), upload(client, 3000, "video").json()
    upload(client, 3000, "photo")
    client.post(f"/api/media/{v2['id']}/review", json={"approve": False, "note": "темно"}, headers=hdr(1000))
    lib = client.get("/api/media?scope=library&type=video", headers=hdr(7000)).json()["items"]
    assert [x["id"] for x in lib] == [v1["id"]] and lib[0]["url"]
    assert client.get("/api/media?scope=library", headers=hdr(5000)).status_code == 403   # художнику — нет
    r = upload(client, 7000, "reels").json()
    assert r["review"] == "pending"
    assert r["id"] in {x["id"] for x in client.get("/api/media?scope=review", headers=hdr(1000)).json()["items"]}


def test_autopick_to_review(client, team):
    """HEAD 04.12: Claude сам ставит на утверждение лучшее по проекту; в «Продакшн» — только после «Утверждаю»."""
    def put(n, mt, tags, mime="image/jpeg"):
        FakeDrive.store["d" + n] = {"parents": ["rep"], "size": "10", "mimeType": mime, "data": b"x"}
        with db.pool.connection() as c:
            return c.execute("""INSERT INTO files (client_uid, object_id, kind, name, mime, size, drive_id, uploaded_by, status, media_type, ai_tags)
                                VALUES (gen_random_uuid(), 731, 'media', %s, %s, 10, %s, %s, 'ready', %s, %s) RETURNING id""",
                             (n, mime, "d" + n, team[3000], mt, Jsonb(tags))).fetchone()["id"]
    T = lambda st, nice, shot="общий план", ok=True, pr=True: {"stage": st, "nice": nice, "shot": shot, "ok": ok, "project": pr, "desc": n}
    n = "кадр"
    a1 = put("a1", "photo", T("после", 5))
    a2 = put("a2", "photo", T("после", 5))                       # тот же ракурс — после a3
    a3 = put("a3", "photo", T("готово", 4, "деталь крупно"))
    a4 = put("a4", "photo", T("после", 4))
    put("b1", "photo", T("до", 3))                                # HEAD 14.12: «до» в Продакшн не берём
    v1 = put("v1", "video", T("после", 4), "video/mp4")
    put("r1", "reels", T("после", 5), "video/mp4")                # рилс не берём (ФОТ)
    put("x1", "photo", T("после", 5, pr=False))                    # не кадр объекта
    put("x2", "photo", T("после", 5, ok=False))
    assert client.post("/api/media/autopick", headers=hdr(2000)).status_code == 403
    assert client.post("/api/media/autopick", headers=hdr(1000)).json() == {"files": 5, "objects": 1}
    q = client.get("/api/media?scope=review", headers=hdr(1000)).json()["items"]
    assert {x["id"] for x in q} == {a1, a3, a2, a4, v1} and all(x["review_note"] == "Предложил Claude" for x in q)
    assert client.post("/api/media/autopick", headers=hdr(1000)).json() == {"files": 0, "objects": 0}   # повтор — без дублей
    assert client.post(f"/api/media/{a1}/review", json={"approve": True}, headers=hdr(1000)).status_code == 200
    with db.pool.connection() as c:
        f = c.execute("SELECT review, prod_drive_id FROM files WHERE id=%s", (a1,)).fetchone()
    assert f["review"] == "approved" and f["prod_drive_id"]


def test_send_best(client, team, monkeypatch):
    """HEAD 27.12: одна кнопка — лучшее по всем проектам сразу в «Продакшн»; рилс, слабое и «до» остаются."""
    from artgame import bgjob, media
    monkeypatch.setattr(bgjob, "SYNC", True)

    def put(n, mt, st, nice, shot="общий план", review="pending", note=None, mime="image/jpeg"):
        FakeDrive.store["d" + n] = {"parents": ["rep"], "size": "10", "mimeType": mime, "data": b"x"}
        tags = {"stage": st, "nice": nice, "shot": shot, "ok": True, "project": True, "desc": n}
        with db.pool.connection() as c:
            return c.execute("""INSERT INTO files (client_uid, object_id, kind, name, mime, size, drive_id, uploaded_by, status, media_type, ai_tags, review, review_note)
                                VALUES (gen_random_uuid(), 731, 'media', %s, %s, 10, %s, %s, 'ready', %s, %s, %s, %s) RETURNING id""",
                             (n, mime, "d" + n, team[3000], mt, Jsonb(tags), review, note)).fetchone()["id"]
    top = [put(f"p{i}", "photo", "после", 5, shot) for i, shot in enumerate(("общий план", "деталь", "сбоку"))]
    same = [put(f"s{i}", "photo", "готово", 4) for i in range(2)]          # тот же ракурс: влезет один
    weak, before = put("w", "photo", "после", 3, "угол"), put("b", "photo", "до", 5)
    vid = [put(f"v{i}", "video", "после", n, mime="video/mp4") for i, n in enumerate((4, 5))]
    reel = put("r", "reels", "после", 5, mime="video/mp4")
    assert client.post("/api/media/best", headers=hdr(3000)).status_code == 403
    assert client.get("/api/media/best", headers=hdr(1000)).json() == {"status": "none", "items": [], "left": 0}
    j = client.post("/api/media/best", headers=hdr(1000)).json()
    r = j["result"]
    assert j["status"] == "done" and (r["files"], r["objects"], r["failed"]) == (5, 1, 0) and len(j["items"]) == 5
    with db.pool.connection() as c:
        st = {r["id"]: r["review"] for r in c.execute("SELECT id, review FROM files WHERE object_id=731").fetchall()}
        prod = c.execute("SELECT count(*) AS n FROM files WHERE object_id=731 AND prod_drive_id IS NOT NULL").fetchone()["n"]
    assert {st[i] for i in top + [vid[1]]} == {"approved"} and sorted(st[i] for i in same) == ["approved", "pending"] and prod == 5
    assert {st[i] for i in (weak, before, reel, vid[0])} == {"pending"}       # ничего не пропало
    # «Вернуть»: из «Продакшн» ушёл, оригинал на месте, снова сам не отправится
    one = top[0]
    assert client.post(f"/api/media/best/{one}/back", headers=hdr(3000)).status_code == 403
    assert client.post(f"/api/media/best/{weak}/back", headers=hdr(1000)).status_code == 404
    for _ in range(2):
        assert client.post(f"/api/media/best/{one}/back", headers=hdr(1000)).status_code == 200
    with db.pool.connection() as c:
        f = c.execute("SELECT review, prod_drive_id, drive_id FROM files WHERE id=%s", (one,)).fetchone()
    assert (f["review"], f["prod_drive_id"], f["drive_id"]) == ("rejected", None, "dp0")
    assert sum(1 for d in FakeDrive.store.values() if d.get("trashed")) == 1 and not FakeDrive.store["dp0"].get("trashed")   # в корзине только копия
    assert one not in {x["id"] for x in client.get("/api/media/best", headers=hdr(1000)).json()["items"]}
    # Диск не отдал один файл — остальные отправлены, он остался в ленте
    real = media.approve
    more = [put("m1", "photo", "после", 5, "a"), put("m2", "photo", "после", 5, "b")]
    monkeypatch.setattr(media, "approve", lambda conn, f, p, **kw: (_ for _ in ()).throw(OSError("диск")) if f["id"] == more[0] else real(conn, f, p, **kw))
    r = client.post("/api/media/best", headers=hdr(1000)).json()["result"]
    assert r["failed"] == 1 and r["files"] >= 1
    with db.pool.connection() as c:
        assert c.execute("SELECT review FROM files WHERE id=%s", (more[0],)).fetchone()["review"] == "pending"


def test_take_by_project(client, team, monkeypatch):
    """HEAD 29.12: проект на экран, лучшее отмечено; отмеченное — в очередь, остальное — в отчёты; обрыв не теряет очередь."""
    from artgame import bgjob, media
    monkeypatch.setattr(bgjob, "SYNC", True)
    FakeDrive.store["dz"] = {"parents": ["rep"], "size": "10", "mimeType": "image/jpeg", "data": b"x"}

    def put(n, st="после", nice=5, mt="photo", shot="общий план"):
        with db.pool.connection() as c:
            return c.execute("""INSERT INTO files (client_uid, object_id, kind, name, mime, size, drive_id, uploaded_by, status, media_type, ai_tags, review)
                                VALUES (gen_random_uuid(), 731, 'media', %s, 'image/jpeg', 10, 'dz', %s, 'ready', %s, %s, 'pending') RETURNING id""",
                             (n, team[3000], mt, Jsonb({"stage": st, "nice": nice, "shot": shot, "ok": True, "project": True}))).fetchone()["id"]
    a, b, weak, before, reel = put("a"), put("b", shot="деталь"), put("w", nice=2), put("d", st="до"), put("r", mt="reels")
    with db.pool.connection() as c:   # 29.12: ИИ прячет «до» только из подбора самого Claude, загруженное человеком — видно HEAD
        c.execute("UPDATE files SET review_note='Предложил Claude' WHERE id=%s", (before,))
    H = hdr(1000)
    assert client.get("/api/media/best/plan", headers=hdr(3000)).status_code == 403
    assert client.post("/api/media/best/take", json={"ok": [a]}, headers=hdr(3000)).status_code == 403
    o, = client.get("/api/media/best/plan", headers=H).json()["objects"]
    assert {x["id"]: x["pick"] for x in o["items"]} == {a: True, b: True, weak: False} and o["items"][-1]["id"] == weak
    late = put("late", nice=3)
    # выбор куратора отмечен и без автометки (видео смен), забракованный — нет, причина на плитке
    with db.pool.connection() as c:
        c.execute("UPDATE files SET ai_tags=NULL, review_note='Выбрал(а) куратор Анна' WHERE id=%s", (late,))
        c.execute("""UPDATE files SET ai_tags=ai_tags || '{"ok":false,"issue":"вёдра в кадре"}', review_note='Выбрал(а) куратор Анна' WHERE id=%s""", (weak,))
    o, = client.get("/api/media/best/plan", headers=H).json()["objects"]
    assert {x["id"]: (x["pick"], x["doubt"]) for x in o["items"]} == {a: (True, None), b: (True, None), late: (True, None), weak: (False, "вёдра в кадре")}
    # отправка не началась (сервер перезапустили): файл в очереди, из ленты ушёл, при старте уходит сам
    run = media.run_queue
    monkeypatch.setattr(media, "run_queue", lambda: None)
    assert client.post("/api/media/best/take", json={"ok": [a, before, reel], "keep": [b, weak]}, headers=H).status_code == 200
    ids = lambda: {x["id"] for o in client.get("/api/media/best/plan", headers=H).json()["objects"] for x in o["items"]}  # noqa: E731
    assert ids() == {late}
    assert client.get("/api/media/best", headers=H).json()["left"] == 1
    assert {x["id"] for x in client.get("/api/media?scope=review", headers=H).json()["items"]} == {late, reel}
    run()
    with db.pool.connection() as c:
        st = {r["id"]: r["review"] for r in c.execute("SELECT id, review FROM files WHERE object_id=731").fetchall()}
    assert st == {a: "approved", b: "rejected", weak: "rejected", before: "pending", reel: "pending", late: "pending"}
    monkeypatch.setattr(media, "run_queue", run)
    j = client.get("/api/media/best", headers=H).json()
    assert j["left"] == 0 and [x["id"] for x in j["items"]] == [a]
    # Диск не отдал — файл снова в ленте
    monkeypatch.setattr(media, "approve", lambda *k, **kw: (_ for _ in ()).throw(OSError("диск")))
    client.post("/api/media/best/take", json={"ok": [late]}, headers=H)
    assert client.get("/api/media/best", headers=H).json()["result"]["failed"] == 1 and ids() == {late}
    assert client.post("/api/media/best/take", json={"ok": [late], "keep": [late]}, headers=H).status_code == 400


def test_brand_videos_not_synced(client):
    """HEAD 04.12: видео «01 Бренд» остаются на Диске, в приложение не заводятся; фото бренда — заводятся."""
    from artgame import mediasync
    client.post("/api/register", json={"full_name": "HEAD"}, headers=hdr(1000))
    found = [({"id": "brv1", "name": "Wipe 1.mp4", "mimeType": "video/mp4", "size": "10"}, "01 БРЕНД/Бонусный пак"),
             ({"id": "brp1", "name": "logo.png", "mimeType": "image/png", "size": "10"}, "01 БРЕНД/Лого"),
             ({"id": "ctv1", "name": "proc.mp4", "mimeType": "video/mp4", "size": "10"}, "02 КОНТЕНТ/01 Процесс росписи")]
    with db.pool.connection() as c:
        mediasync.sync_drive_unit(c, "src", found)
        got = {r["drive_id"] for r in c.execute("SELECT drive_id FROM files WHERE drive_id IN ('brv1','brp1','ctv1')").fetchall()}
    assert got == {"brp1", "ctv1"}


def test_mediasync_error_retries(client, monkeypatch):
    """04.12: сделка с ошибкой Диска не считается сверенной на 12 часов — повтор через час, номер в отчёте."""
    from artgame import mediasync
    client.post("/api/register", json={"full_name": "HEAD"}, headers=hdr(1000))
    with db.pool.connection() as c:
        c.execute("INSERT INTO objects (id, title, drive_folder) VALUES (7050, 'Больница', 'fold705') ON CONFLICT (id) DO NOTHING")
    monkeypatch.setattr(mediasync.drive, "Drive", lambda: None)

    def boom(d, root):
        raise TimeoutError("drive")
    monkeypatch.setattr(mediasync, "walk", boom)
    r = mediasync.run_objects(40)
    assert {"object_id": 7050, "error": "TimeoutError"} in r["errors"]
    with db.pool.connection() as c:
        t = c.execute("SELECT media_synced_at < now() - interval '10 hours' AS soon FROM objects WHERE id=7050").fetchone()
    assert t["soon"]
