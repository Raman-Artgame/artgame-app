"""Постоянные рубрики «Идей» под людей в кадре и генератор сценариев (HEAD 03.12)."""
from conftest import hdr

from artgame import db, mktgen


def _team(client):
    client.post("/api/register", json={"full_name": "Раман Холопов"}, headers=hdr(1000))
    i = client.post("/api/register", json={"full_name": "Айгерим SMM"}, headers=hdr(2000)).json()["id"]
    client.post(f"/api/people/{i}", json={"role_code": "marketer", "zones": ["marketing"], "mkt_job": "smm"}, headers=hdr(1000))
    k = client.post("/api/register", json={"full_name": "Куаныш Ахметов"}, headers=hdr(3000)).json()["id"]
    client.post(f"/api/people/{k}", json={"role_code": "artist", "zones": ["mural"]}, headers=hdr(1000))
    return k


def test_series_and_generator(client, monkeypatch):
    k = _team(client)
    seen = {}

    def fake(ctx):
        seen["ctx"] = ctx
        return {"title": "Таймлапс на казахском", "hook": "Рука с кистью", "shots": ["0–3 с: стена", "3–8 с: руки"],
                "on_screen": "Сурет салу", "sound": "трендовый бит", "cta": "Подпишись", "tips": "Свет сбоку",
                "pillar": "Работы", "why": "руки художника"}
    monkeypatch.setattr(mktgen, "GENERATE", fake)
    from artgame import mktbudget
    class U:
        input_tokens, output_tokens, cache_read_input_tokens, cache_creation_input_tokens = 10000, 2000, 5000, 0
    assert abs(mktbudget.cost("claude-opus-5-5", U) - (10000 * 4 + 2000 * 20 + 5000 * 0.4) / 1e6) < 1e-9
    d = client.get("/api/mkt/series", headers=hdr(2000)).json()
    titles = [s["title"] for s in d["items"]]
    assert titles[:3] == ["Основатель говорит", "Лицо ARTGAME", "Қазақша"] and len(titles) == 8
    kz = next(s for s in d["items"] if s["title"] == "Қазақша")
    assert kz["person_hint"].startswith("Куаныш") and kz["lang"] == "kz"
    # HEAD связывает рубрику с человеком; маркетологу нельзя
    assert client.post(f"/api/mkt/series/{kz['id']}", json={"person_id": k}, headers=hdr(2000)).status_code == 403
    assert client.post(f"/api/mkt/series/{kz['id']}", json={"person_id": k, "on_camera": "контент на казахском"}, headers=hdr(1000)).json()["ok"]
    with db.pool.connection() as c:
        c.execute("INSERT INTO objects (id, title, city) VALUES (731, 'Кафе Алма', 'Астана') ON CONFLICT DO NOTHING")
    r = client.post("/api/mkt/scenario", json={"series_id": kz["id"], "object_id": 731, "hint": "зимой"}, headers=hdr(2000)).json()
    assert r["person_id"] == k and r["title"] == "Таймлапс на казахском" and "1. 0–3 с: стена" in r["text"]
    assert "казахский" in seen["ctx"] and "Куаныш Ахметов (контент на казахском)" in seen["ctx"] and "Кафе Алма" in seen["ctx"]
    # сохранили идеей → видна с рубрикой и человеком; HEAD вернул → в следующий раз генератор знает, что так не надо
    i = client.post("/api/mkt/ideas", json={"title": r["title"], "text": r["text"], "kind": "reels", "series_id": kz["id"],
                                            "person_id": k, "object_id": 731}, headers=hdr(2000)).json()["id"]
    it = next(x for x in client.get("/api/mkt/ideas", headers=hdr(2000)).json()["items"] if x["id"] == i)
    assert (it["series"], it["person"]) == ("Қазақша", "Куаныш Ахметов")
    with db.pool.connection() as c:
        c.execute("UPDATE mkt_ideas SET status='rejected' WHERE id=%s", (i,))
    client.post("/api/mkt/scenario", json={"series_id": kz["id"], "seen": ["Первый вариант"], "nope": "скучно"}, headers=hdr(2000))
    assert "не понравился: скучно" in seen["ctx"] and "Столп: Работы" in r["text"]
    # бренд в системном промпте: нейрослоп и пять столпов из Книги бренда
    assert "Погрузитесь в" in mktgen.SYSTEM and "Пять столпов" in mktgen.SYSTEM and len(mktgen.SYSTEM) > 4000
    assert "так не надо): Таймлапс на казахском" in seen["ctx"] and "Первый вариант" in seen["ctx"] and "не на объекте" in seen["ctx"]
    # общий бюджет ИИ маркетинга 15 $ в месяц (ai.budget.marketing): кончился — 429 у всех, включая HEAD
    from artgame import mktbudget
    assert client.get("/api/mkt/series", headers=hdr(2000)).json()["budget"]["budget"] == 15
    with db.pool.connection() as c:
        mktbudget.record(c, "trend", 14.95)
    r = client.post("/api/mkt/scenario", json={"series_id": kz["id"]}, headers=hdr(1000))
    assert r.status_code == 429 and "15 $" in r.json()["detail"]
    with db.pool.connection() as c:
        c.execute("DELETE FROM mkt_ai_use")
    # нет ключа — понятная ошибка, не 500
    monkeypatch.setattr(mktgen, "GENERATE", lambda ctx: (_ for _ in ()).throw(RuntimeError("no key")))
    assert client.post("/api/mkt/scenario", json={"series_id": kz["id"]}, headers=hdr(1000)).status_code == 502


def test_shoot_cast_and_bot(client, monkeypatch):
    """HEAD 03.12: у съёмки «Кто в кадре» и площадка; сценарий уходит человеку в бот, он отвечает кнопкой, автору — ответ."""
    from artgame import marketing, notify
    k = _team(client)
    out = []
    monkeypatch.setattr(notify, "SEND", lambda tg, text, rows=None: out.append((tg, text, rows)))
    i = client.post("/api/mkt/ideas", json={"title": "Руки крупно", "text": "Кадры:\n1. стена\n2. руки", "kind": "reels"}, headers=hdr(2000)).json()["id"]
    sid = client.post("/api/mkt/shoots", json={"title": "Студия: руки", "shoot_date": "2026-12-05", "at_time": "11:00", "place": "Студия на Кенесары",
                                               "place_kind": "studio", "idea_id": i, "on_cam": [k]}, headers=hdr(2000)).json()["id"]
    d = client.get("/api/mkt/shoots?ym=2026-12", headers=hdr(2000)).json()
    s = next(x for x in d["items"] if x["id"] == sid)
    assert s["place_kind"] == "studio" and s["cam"] == [{"id": k, "name": "Куаныш Ахметов", "answer": None}] and d["places"]["studio"] == "Студия"
    assert any(f["id"] == k for f in d["faces"])
    r = client.post(f"/api/mkt/shoots/{sid}/send", headers=hdr(2000)).json()
    assert r == {"sent": ["Куаныш Ахметов"], "miss": []}
    tg, text, rows = out[-1]
    assert tg == 3000 and "Тебя снимаем 5 дек в 11:00" in text and "Студия на Кенесары" in text and "2. руки" in text
    assert [b["callback_data"] for b in rows[0]] == [f"sh_y_{sid}", f"sh_l_{sid}", f"sh_n_{sid}"]
    assert marketing.on_button(9999, f"sh_y_{sid}")[0] == "Эта съёмка не ваша"
    assert marketing.on_button(3000, f"sh_y_{sid}")[0] == "Отлично, ждём!"
    assert out[-1][0] == 2000 and "Куаныш Ахметов — ✅ Буду" in out[-1][1]
    s = next(x for x in client.get("/api/mkt/shoots?ym=2026-12", headers=hdr(2000)).json()["items"] if x["id"] == sid)
    assert s["cam"][0]["answer"] == "yes" and s["sent_at"]
    assert marketing.on_button(3000, "tr_ok_1") is None                                             # чужая кнопка — не наша


def test_founder_not_alina(client):
    """HEAD 03.12: «Основатель говорит» — Раман или Дмитрий Яковлев, не Алина Холопова."""
    a = client.post("/api/register", json={"full_name": "Алина Холопова"}, headers=hdr(4000)).json()["id"]
    r = client.post("/api/register", json={"full_name": "Раман Холопов"}, headers=hdr(1000)).json()["id"]
    from pathlib import Path
    sql = (Path(__file__).parent.parent / "migrations" / "155_mkt_founder_fix.sql").read_text()
    with db.pool.connection() as c:
        c.execute("UPDATE people SET bitrix_user_id=17 WHERE id=%s", (r,))
        c.execute("UPDATE mkt_series SET person_id=%s WHERE title='Основатель говорит'", (a,))
        c.execute("UPDATE people SET on_camera='Раман — основатель, экспертность' WHERE id=%s", (a,))
        c.execute(sql)
        s = c.execute("SELECT person_id, person_hint FROM mkt_series WHERE title='Основатель говорит'").fetchone()
        alina = c.execute("SELECT on_camera FROM people WHERE id=%s", (a,)).fetchone()
        c.execute("UPDATE people SET bitrix_user_id=NULL WHERE id=%s", (r,))
    assert s["person_id"] == r and "Дмитрий Яковлев" in s["person_hint"]
    assert alina["on_camera"] is None


def test_scenario_in_background(client, monkeypatch):
    """HEAD 07.12 «нажимал, а сценарий нигде не появлялся»: сценарий пишется в фоне, экран спрашивает готовность,
    готовый сразу лежит в «Идеях» черновиком."""
    client.post("/api/register", json={"full_name": "Раман Холопов"}, headers=hdr(1000))
    monkeypatch.setattr(mktgen, "GENERATE", lambda ctx: {"title": "Фоновый", "hook": "х", "shots": ["a"], "on_screen": "", "sound": "", "cta": "",
                                                          "tips": "", "pillar": "Работы", "why": "", "_usd": 0.1, "_model": "claude-opus-5-5"})
    sid = client.get("/api/mkt/series", headers=hdr(1000)).json()["items"][0]["id"]
    job = client.post("/api/mkt/scenario", json={"series_id": sid, "bg": True}, headers=hdr(1000)).json()["job"]
    r = client.get(f"/api/mkt/scenario/{job}", headers=hdr(1000)).json()
    assert r["status"] == "done" and r["title"] == "Фоновый" and r["idea_id"]
    monkeypatch.setattr(mktgen, "GENERATE", lambda ctx: (_ for _ in ()).throw(RuntimeError("x")))
    job = client.post("/api/mkt/scenario", json={"series_id": sid, "bg": True}, headers=hdr(1000)).json()["job"]
    assert client.get(f"/api/mkt/scenario/{job}", headers=hdr(1000)).json()["status"] == "error"


def test_pick_and_shot_journal(client, monkeypatch):
    """HEAD 07.12: выбрал сгенерированное → HEAD без выбора рубрики Диска; съёмка; первый исходник → «Отснято» само."""
    from artgame import mktlib
    client.post("/api/register", json={"full_name": "Раман Холопов"}, headers=hdr(1000))
    i = client.post("/api/register", json={"full_name": "Лиана"}, headers=hdr(2200)).json()["id"]
    client.post(f"/api/people/{i}", json={"role_code": "marketer", "zones": ["marketing"], "mkt_job": "smm"}, headers=hdr(1000))
    with db.pool.connection() as c:
        sid = c.execute("SELECT id FROM mkt_series WHERE title='Процесс'").fetchone()["id"]
        iid = c.execute("""INSERT INTO mkt_ideas (title, text, kind, series_id, status, author_id) VALUES ('Т', 'сценарий', 'reels', %s, 'new', %s)
                           RETURNING id""", (sid, i)).fetchone()["id"]
    assert client.post(f"/api/mkt/ideas/{iid}/submit", headers=hdr(2200)).json()["status"] == "pending"
    assert client.post(f"/api/mkt/ideas/{iid}/review", json={"approve": True}, headers=hdr(1000)).json()["status"] == "approved"
    with db.pool.connection() as c:
        assert c.execute("SELECT r.title FROM mkt_ideas i JOIN mkt_rubrics r ON r.id=i.rubric_id WHERE i.id=%s", (iid,)).fetchone()["title"] == "Процесс росписи"
        c.execute("""INSERT INTO mkt_shoots (title, shoot_date, idea_id, status, author_id, drive_folder, folder_name)
                     VALUES ('Т', current_date, %s, 'planned', %s, 'FOLDER1', '2026-12-07 Т')""", (iid, i))
        c.execute("UPDATE mkt_ideas SET status='work' WHERE id=%s", (iid,))
        mktlib.shot_done(c, "FOLDER1", i)
    it = next(x for x in client.get("/api/mkt/ideas", headers=hdr(2200)).json()["items"] if x["id"] == iid)
    assert it["status"] == "done" and it["shoot_status"] == "done" and it["drive_folder"] == "FOLDER1"
