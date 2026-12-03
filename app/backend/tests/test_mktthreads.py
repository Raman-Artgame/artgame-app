"""Threads-агент (HEAD 03.12): план недели → черновики «у HEAD» → «Утвердить все» → публикация сама в своё время;
комментарии — черновик ответа по кнопке, заказ — МОП; статистика; отдельный бюджет 10 $."""
from datetime import date, datetime, timezone

from conftest import hdr

from artgame import db, mktbudget, mktthreads, notify


def test_agent(client, monkeypatch):
    out, calls = [], []
    monkeypatch.setattr(notify, "SEND", lambda tg, text, rows=None: out.append((tg, text, rows)))
    monkeypatch.setattr(mktthreads, "WAIT", 0)

    def ai(kind, system, user, schema, max_tokens=4000):
        if kind == "threads_plan":
            assert "Работы 35%" in user and "Нейрослоп" in system
            return {"posts": [{"day": 3, "slot": 0, "pillar": "Работы", "topic": "Стена за 5 ночей", "angle": "история"},
                              {"day": 4, "slot": 1, "pillar": "Вовлечение", "topic": "Роспись или печать?", "angle": "вопрос"}], "why": "баланс",
                    "_usd": 0.4, "_model": "claude-opus-5-5"}
        if kind == "threads_post":
            return {"texts": [{"n": 0, "text": "Пять ночей, одна стена."}, {"n": 1, "text": "Угадаете, где роспись?"}], "_usd": 0.05, "_model": "x"}
        return {"kind": "order" if "сколько" in user else "thanks", "draft": "Спасибо! Напишите нам в директ", "_usd": 0.001, "_model": "x"}
    monkeypatch.setattr(mktthreads, "AI", ai)

    def tapi(method, path, params=None):
        calls.append((method, path, params))
        if path == "me/threads":
            return {"id": "c1"}
        if path == "me/threads_publish":
            return {"id": "m1"}
        if path == "me":
            return {"username": "artgame.world"}
        if path.endswith("/replies"):
            return {"data": [{"id": "r1", "text": "Класс!", "username": "aru"}, {"id": "r2", "text": "сколько стоит такое?", "username": "bek"},
                             {"id": "r3", "text": "наш ответ", "username": "artgame.world"}]}
        if path.endswith("/insights"):
            return {"data": [{"name": "views", "values": [{"value": 1200}]}, {"name": "likes", "values": [{"value": 40}]}]}
        return {"permalink": "https://www.threads.com/@artgame.world/post/x"}
    monkeypatch.setattr(mktthreads, "TAPI", tapi)
    client.post("/api/register", json={"full_name": "Раман Холопов"}, headers=hdr(1000))
    m = client.post("/api/register", json={"full_name": "Дана МОП"}, headers=hdr(4000)).json()["id"]
    client.post(f"/api/people/{m}", json={"role_code": "mop"}, headers=hdr(1000))
    k = client.post("/api/register", json={"full_name": "Кристина"}, headers=hdr(2700)).json()["id"]
    client.post(f"/api/people/{k}", json={"role_code": "marketer", "zones": ["marketing"], "mkt_job": "lead"}, headers=hdr(1000))
    assert client.get("/api/mkt/threads", headers=hdr(2700)).status_code == 403
    client.post(f"/api/mkt/places/access/{k}", json={"places": ["threads"]}, headers=hdr(1000))
    r = mktthreads.plan_week(date(2026, 12, 7))                                  # понедельник
    assert r["n"] == 2 and mktthreads.plan_week(date(2026, 12, 7))["skip"]
    assert "план недели с 07.12 — 2 постов" in out[-1][1] and out[-1][2][0][0]["callback_data"] == "thr_all_20261207"
    d = client.get("/api/mkt/threads", headers=hdr(2700)).json()
    assert [x["status"] for x in d["posts"]] == ["pending", "pending"] and d["budget"]["budget"] == 10
    assert mktthreads.publish(datetime(2026, 12, 10, 12, tzinfo=timezone.utc)) == []          # не утверждено — не выходит
    assert mktthreads.on_button(2700, "thr_all_20261207")[0] == "Утверждает только HEAD"
    assert mktthreads.on_button(1000, "thr_all_20261207")[0].startswith("Утверждено: 2")
    assert mktthreads.publish(datetime(2026, 12, 10, 3, tzinfo=timezone.utc)) == []           # 08:00 Астаны — рано
    done = mktthreads.publish(datetime(2026, 12, 10, 8, tzinfo=timezone.utc))                 # 13:00 — пост на 12:30 выходит
    assert len(done) == 1 and calls[0][2]["text"] == "Пять ночей, одна стена."
    # комментарии: спасибо — черновик по кнопке; «сколько стоит» — МОП тоже; свои — пропускаем
    assert mktthreads.replies() == 2
    texts = [t for _, t, _ in out]
    assert any("Спрашивают про заказ" in t for t in texts) and any(tg == 4000 for tg, _, _ in out)
    assert mktthreads.on_button(2700, "thr_r_r1")[0] == "Ответ уйдёт в течение 10 минут"
    assert mktthreads.send_replies() == 1 and calls[-2][2]["reply_to_id"] == "r1"
    assert mktthreads.stats() == 1
    with db.pool.connection() as c:
        assert c.execute("SELECT views FROM mkt_threads_stats").fetchone()["views"] == 1200
        assert mktbudget.state(c, "threads")["spent"] > 0.4 and mktbudget.state(c)["spent"] == 0      # отдельный котёл
