"""HR «Воронка» (HEAD 03.12 «чтобы я всё видел, кто где и как из кандидатов… дыры и всё починить»):
строка воронки (что сейчас, кто ведёт, застрял), история карточки, «позвали — анкету не заполнили», сигналы HEAD, метки в «Команде»."""
from datetime import date, datetime, timedelta, timezone

from psycopg.types.json import Jsonb

from artgame import db, drive, hrbot, hrpipe, hr_sheets, tgbot
from conftest import hdr

ANS = {"full_name": "Бекова Дана", "phone": "8 777 000 11 22", "city": "Алматы"}


class FakeDrive:
    def child(self, parent, name):
        return f"{parent}/{name}"

    def upload(self, parent, name, data, mime):
        return "drv"


def _setup(client, monkeypatch):
    monkeypatch.setattr(drive, "Drive", FakeDrive)
    monkeypatch.setattr(hr_sheets, "find_prior", lambda ph: None)
    monkeypatch.setattr(hr_sheets, "base_upsert", lambda *a, **k: 5)
    monkeypatch.setattr(hr_sheets, "staff_append", lambda *a, **k: None)
    sent = []
    monkeypatch.setattr(tgbot, "CALL", lambda m, **kw: sent.append((kw.get("chat_id"), kw.get("text"))))
    client.post("/api/register", json={"full_name": "HEAD"}, headers=hdr(1000))
    return sent


def test_pipe_history_and_lead(client, monkeypatch):
    _setup(client, monkeypatch)
    # бот продаж позвал двоих соискателей; один заполнил анкету по ссылке с &lead=
    with db.pool.connection() as conn:
        for sid, lead, name in ((1, 501, "Ержан"), (2, 502, "Мира")):
            conn.execute("""INSERT INTO salesbot_dialogs (session_id, entity, entity_id, channel, facts) VALUES (%s,'lead',%s,'whatsapp',%s)""",
                         (sid, lead, Jsonb({"job": "art", "job_name": name, "city": "Алматы"})))
    r = client.post("/api/hr/apply", json={"dir": "art", "answers": ANS, "src": "wa", "lead": "501"}).json()
    tok = r["token"]
    b = client.get("/api/hr/candidates", headers=hdr(1000)).json()
    assert [x["name"] for x in b["invited"]] == ["Мира"]        # Ержан заполнил — из списка ушёл
    c = b["items"][0]
    assert c["lead_id"] == 501 and c["pipe"]["wait"] == "cand" and "Готово" in c["pipe"]["now"]
    assert client.post(f"/api/hr/c/{tok}/done").json()["ok"]
    cid = c["id"]
    c = client.get("/api/hr/candidates", headers=hdr(1000)).json()["items"][0]
    assert c["pipe"] == {"now": "Новая анкета — свяжись", "who": "HEAD", "wait": "head", "hot": False, "days": 0}
    # собеседование вчера, итога нет — горит и в воронке, и на Пульте, и HEAD в Telegram один раз
    client.post(f"/api/hr/candidates/{cid}", json={"stage": "interview", "meet_on": str(date.today() - timedelta(days=1))}, headers=hdr(1000))
    c = client.get("/api/hr/candidates", headers=hdr(1000)).json()["items"][0]
    assert c["pipe"]["hot"] and "итог" in c["pipe"]["now"]
    assert client.get("/api/head/pulse", headers=hdr(1000)).json()["hr"]["interview_late"] == 1
    sent = []
    monkeypatch.setattr(hrbot, "to_staff", lambda tg, text: sent.append((tg, text)))
    with db.pool.connection() as conn:
        noon = datetime.now(hrbot.ALMATY).replace(hour=12)
        assert hrpipe.tick(conn, noon) == {"interview_late": 1}
        assert hrpipe.tick(conn, noon) == {}
    assert sent and "Бекова Дана" in sent[0][1]
    # история карточки — по шагам, кто нажал
    h = client.get(f"/api/hr/candidates/{cid}/history", headers=hdr(1000)).json()["items"]
    assert h[0]["text"].startswith("Заполнил анкету") and h[0]["who"] is None
    assert "Этап: Собеседование" in h[-1]["text"] and h[-1]["who"] == "HEAD"
    assert client.get(f"/api/hr/candidates/{cid}/history", headers=hdr(2002)).status_code == 403


def test_noapp_signal_and_team_marks(client, monkeypatch):
    _setup(client, monkeypatch)
    head_id = client.get("/api/me", headers=hdr(1000)).json()["id"]
    role = client.get("/api/hr/candidates", headers=hdr(1000)).json()["levels"]["art"][0][0]
    g = client.post("/api/hr/invite", json={"full_name": "Гость Тест", "phone": "87010001122", "dir": "art", "role": role, "guest": True,
                                            "trial_by": head_id}, headers=hdr(1000)).json()
    c = next(x for x in client.get("/api/hr/candidates", headers=hdr(1000)).json()["items"] if x["id"] == g["id"])
    assert c["pipe"]["now"] == "Гость ещё не вошёл в приложение" and not c["pipe"]["hot"]
    with db.pool.connection() as conn:
        conn.execute("UPDATE candidates SET hired_at=now() - interval '30 hours' WHERE id=%s", (g["id"],))
    c = next(x for x in client.get("/api/hr/candidates", headers=hdr(1000)).json()["items"] if x["id"] == g["id"])
    assert c["pipe"]["hot"]
    assert client.get("/api/head/pulse", headers=hdr(1000)).json()["hr"]["noapp"] == 1
    sent = []
    monkeypatch.setattr(hrbot, "to_staff", lambda tg, text: sent.append(text))
    with db.pool.connection() as conn:
        assert hrpipe.tick(conn)["noapp"] == 1 and not hrpipe.tick(conn)
    assert "сутки не входит" in sent[0]
    # вошёл — роль гостя, в «Команде» метки гость и новичок
    client.post("/api/register", json={"full_name": "Гость Тест", "phone": "+7 701 000 11 22"}, headers=hdr(3003))
    me = client.get("/api/me", headers=hdr(3003)).json()
    if me.get("role_code") is None:   # регистрация с телефоном отдельным шагом
        with db.pool.connection() as conn:
            from artgame import hr
            conn.execute("UPDATE people SET phone='87010001122' WHERE tg_id=3003")
            hr.on_register(conn, me["id"], "87010001122")
    row = next(x for x in client.get("/api/people", headers=hdr(1000)).json() if x["full_name"] == "Гость Тест")
    assert row["guest_until"] and row["newbie"] and row["onboard_left"] >= 1
    # HEAD 08.12 (Гюзаль): гость вошёл, но знакомство не прошёл — смены закрыты; видно в воронке и карточке, сигнал один раз
    c = next(x for x in client.get("/api/hr/candidates", headers=hdr(1000)).json()["items"] if x["id"] == g["id"])
    assert c["pipe"]["now"].startswith("Не прошёл знакомство") and c["pipe"]["hot"]
    card = client.get(f"/api/hr/candidates/{g['id']}", headers=hdr(1000)).json()
    assert card["onboard"] and not card["onboard"]["done"] and card["guest"]["shifts"] == 0
    sent.clear()
    with db.pool.connection() as conn:
        assert not hrpipe.tick(conn).get("ob_nag")   # меньше суток — молчим
        conn.execute("UPDATE people SET onboard_from=now() - interval '30 hours' WHERE tg_id=3003")
        assert hrpipe.tick(conn)["ob_nag"] == 1 and not hrpipe.tick(conn).get("ob_nag")
    assert any("пройди знакомство" in t for t in sent) and any("смены у него закрыты" in t for t in sent)
    with db.pool.connection() as conn:   # неделя кончилась с 0 сменами — в строке видна причина
        conn.execute("UPDATE candidates SET guest_asked_at=now() WHERE id=%s", (g["id"],))
    c = next(x for x in client.get("/api/hr/candidates", headers=hdr(1000)).json()["items"] if x["id"] == g["id"])
    assert "знакомство не пройдено" in c["pipe"]["now"]


def test_state_text():
    now = datetime.now(timezone.utc)
    base = {"stage_at": now, "submitted_at": now, "meet_on": None, "trial_by": None, "by_name": None, "trial_on": None,
            "trial_reviewed_at": None, "trial_review": None, "trial_verdict": None, "tg_id": None, "person_id": None, "hired_at": None,
            "trial_time": None, "reason": None}
    s = hrpipe.state({**base, "stage": "trial"})
    assert s["now"].startswith("Пробная без куратора") and s["who"] == "куратор не назначен" and s["wait"] == "head"
    s = hrpipe.state({**base, "stage": "trial", "trial_by": 5, "by_name": "Алина", "trial_state": "wait", "trial_on": date.today(),
                      "trial_wait_at": now - timedelta(hours=13)})
    assert s["who"] == "Алина" and s["wait"] == "curator" and s["hot"]
    s = hrpipe.state({**base, "stage": "trial", "trial_by": 5, "by_name": "Алина", "trial_reviewed_at": now, "trial_verdict": "take"})
    assert s == {"now": "Пробная оценена: брать — реши", "who": "Алина", "wait": "head", "hot": True, "days": 0}
    assert hrpipe.state({**base, "stage": "reserve", "reason": "уехал"})["now"] == "В резерве: уехал"


def test_evaluators_include_can_gip_and_extra_role(client):
    """HEAD 08.12: Анна (МОП, галочка куратора ГИП) — в «Кто оценивает» пробную."""
    from artgame import hrtrial
    client.post("/api/register", json={"full_name": "Анна Тарапата"}, headers=hdr(5101))
    client.post("/api/register", json={"full_name": "Ира Вторая"}, headers=hdr(5102))
    client.post("/api/register", json={"full_name": "Оля МОП"}, headers=hdr(5103))
    with db.pool.connection() as c:
        c.execute("UPDATE people SET status='active', role_code='mop', can_gip=true WHERE tg_id=5101")
        c.execute("UPDATE people SET status='active', role_code='mop', extra_roles='{lead_artist}' WHERE tg_id=5102")
        c.execute("UPDATE people SET status='active', role_code='mop' WHERE tg_id=5103")
        names = [n for _, n in hrtrial.evaluators(c)]
    assert "Анна Тарапата" in names and "Ира Вторая" in names and "Оля МОП" not in names


def test_lead_team_access(client):
    """HEAD 09.12: «Команда» у среднего звена — база людей без комментариев, «Позвать на проект»; статусы и приём — только HEAD."""
    client.post("/api/register", json={"full_name": "HEAD"}, headers=hdr(1000))
    for tg, n in [(6101, "Ержан Главный"), (6102, "Лев Художник"), (6103, "Анна МОП")]:
        client.post("/api/register", json={"full_name": n}, headers=hdr(tg))
    with db.pool.connection() as c:
        c.execute("UPDATE people SET status='active', role_code='lead_artist' WHERE tg_id=6101")
        c.execute("UPDATE people SET status='active', role_code='artist' WHERE tg_id=6102")
        c.execute("UPDATE people SET status='active', role_code='mop', can_gip=true WHERE tg_id=6103")
        lev = c.execute("SELECT id FROM people WHERE tg_id=6102").fetchone()["id"]
        c.execute("INSERT INTO objects (id, title, city, bitrix_stage) VALUES (991, 'Кафе', 'Астана', 'UC_AV00QK') ON CONFLICT DO NOTHING")
        tid = c.execute("""INSERT INTO talent (kind, sheet, name, phone, city, status, comment, key)
                           VALUES ('person', 'Художники', 'Рауан', '87015556677', 'Астана', 'Пригласить', 'HEAD: тайный комментарий', 'Рауан')
                           RETURNING id""").fetchone()["id"]
    assert client.get("/api/me", headers=hdr(6101)).json()["team_lead"] is True
    assert client.get("/api/me", headers=hdr(6103)).json()["team_lead"] is True
    assert client.get("/api/me", headers=hdr(6102)).json()["team_lead"] is False
    assert client.get("/api/team/people", headers=hdr(6102)).status_code == 403
    ppl = client.get("/api/team/people", headers=hdr(6101)).json()["items"]
    assert any(x["full_name"] == "Лев Художник" for x in ppl) and "hour_rate" not in ppl[0] and "pays" not in ppl[0]
    base = client.get("/api/hr/base?kind=person", headers=hdr(6103)).json()["items"]
    assert base and "comment" not in base[0] and "тайный" not in str(base)
    assert client.get("/api/hr/base?kind=person", headers=hdr(6102)).status_code == 403
    r = client.post(f"/api/hr/base/{tid}/contact", json={"kind": "project", "object_id": 991}, headers=hdr(6101))
    assert r.status_code == 200 and r.json()["contact"]["kind"] == "project" and "comment" not in r.json()
    assert client.post(f"/api/hr/base/{tid}/status", json={"status": "fired", "note": "x"}, headers=hdr(6101)).status_code == 403
    d = client.get(f"/api/hr/dossier?person={lev}", headers=hdr(6101)).json()
    assert d["base"] == [] and d["events"] == [] and "work" in d
    assert client.get(f"/api/hr/dossier?talent={tid}", headers=hdr(6101)).status_code == 403
    assert client.get("/api/hr/trials/all", headers=hdr(6101)).json()["items"] == []


def test_lead_designer_sees_people_only(client):
    """HEAD 22.12: у Главного дизайнера в «Команде» — люди с контактами и «Мои кандидаты»; «База» и «Подрядчики» закрыты и на сервере."""
    client.post("/api/register", json={"full_name": "HEAD"}, headers=hdr(1000))
    for tg, n in [(6201, "Глеб Дизайнер"), (6202, "Ержан Главный")]:
        client.post("/api/register", json={"full_name": n}, headers=hdr(tg))
    with db.pool.connection() as c:
        c.execute("UPDATE people SET status='active', role_code='lead_designer', can_gip=true WHERE tg_id=6201")
        c.execute("UPDATE people SET status='active', role_code='lead_artist', phone='87071112233' WHERE tg_id=6202")
    me = client.get("/api/me", headers=hdr(6201)).json()
    assert me["team_lead"] is True and me["team_people_only"] is True
    assert client.get("/api/me", headers=hdr(6202)).json()["team_people_only"] is False
    ppl = client.get("/api/team/people", headers=hdr(6201)).json()["items"]
    assert next(x for x in ppl if x["full_name"] == "Ержан Главный")["phone"]
    assert client.get("/api/hr/trials/all", headers=hdr(6201)).status_code == 200
    assert client.get("/api/hr/base?kind=person", headers=hdr(6201)).status_code == 403
    assert client.get("/api/hr/base?kind=contractor", headers=hdr(6201)).status_code == 403
    assert client.get("/api/hr/base?kind=person", headers=hdr(6202)).status_code == 200
