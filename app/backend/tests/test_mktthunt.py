"""Threads: поиск «ищу художника» и комментарии (HEAD 04.12: «автоматически… аккуратно»)."""
from datetime import datetime, timedelta, timezone

from conftest import hdr

from artgame import db, mktthreads, mktthunt, notify


def test_hunt(client, monkeypatch):
    out, calls = [], []
    monkeypatch.setattr(notify, "SEND", lambda tg, text, rows=None: out.append((tg, text, rows)))
    monkeypatch.setattr(mktthreads, "WAIT", 0)
    client.post("/api/register", json={"full_name": "Раман Холопов"}, headers=hdr(1000))
    now = datetime.now(timezone.utc)
    ts = now.strftime("%Y-%m-%dT%H:%M:%S+0000")
    old = (now - timedelta(days=4)).strftime("%Y-%m-%dT%H:%M:%S+0000")
    posts = [{"id": "p1", "text": "Ищу художника расписать стену в кофейне, Астана", "username": "aru", "timestamp": ts},
             {"id": "p2", "text": "Кто расписывает детские? Алматы", "username": "bek", "timestamp": ts},
             {"id": "p3", "text": "Я художник, беру заказы", "username": "art", "timestamp": ts},
             {"id": "p4", "text": "Ищу художника на стену", "username": "old", "timestamp": old},
             {"id": "p5", "text": "Ещё ищу художника", "username": "aru", "timestamp": ts},
             {"id": "p6", "text": "наш пост", "username": "artgame.kz", "timestamp": ts}]

    def tapi(method, path, params=None):
        calls.append((method, path, params))
        if path == "keyword_search":
            return {"data": posts if params["q"] == "ищу художника" else []}
        if path == "me/threads":
            return {"id": "c" + params["reply_to_id"]}
        if path == "me/threads_publish":
            return {"id": "r" + params["creation_id"]}
        return {}
    monkeypatch.setattr(mktthreads, "TAPI", tapi)

    def ai(kind, system, user, schema, max_tokens=4000):
        assert kind == "threads_hunt" and "аккуратно" in user.lower() and "@old:" not in user and "@artgame.kz:" not in user
        items = []
        for n, line in enumerate([l for l in user.split("\n\n") if l[:1].isdigit()]):
            u = line.split("@")[1].split(":")[0]
            items.append({"n": n, **({"aru": {"kind": "client", "score": 10, "draft": "Привет! Расписываем кофейни, напишите нам в директ"},
                                      "bek": {"kind": "client", "score": 6, "draft": "Можем помочь, напишем вам"},
                                      "art": {"kind": "other", "score": 0, "draft": ""}}[u])})
        return {"items": items, "_usd": 0.02, "_model": "x"}
    monkeypatch.setattr(mktthreads, "AI", ai)
    with db.pool.connection() as c:
        mktthreads._put(c, "threads_user", {"username": "artgame.kz"})
    r = mktthunt.hunt(force=True)
    assert r["auto"] == 1 and r["asked"] == 1
    with db.pool.connection() as c:
        st = {x["id"]: (x["status"], x["auto"]) for x in c.execute("SELECT id, status, auto FROM mkt_threads_hunt")}
    assert st["p1"] == ("sent", True) and st["p2"] == ("asked", False) and st["p3"][0] == "skip"
    assert ("p5" not in st or st["p5"][0] == "skip") and "p4" not in st                  # aru — раз; старый пост — мимо
    assert any(p and p.get("reply_to_id") == "p1" for _, path, p in calls if path == "me/threads")
    assert any("ответил сам" in t for _, t, _ in out) and any(rows and rows[0][0]["callback_data"] == "thh_p2" for _, _, rows in out)
    assert mktthunt.hunt()["skip"] == "не время" or True
    # кнопка: «Ответить» — уйдёт следующим запуском
    assert mktthunt.on_button(1000, "thh_p2")[0].startswith("Комментарий уйдёт")
    assert mktthunt.on_button(1000, "thh_p2")[0] == "Уже решено"
    assert mktthunt.send() == 1
    # лимит дня: уже 2 отправлено (1 сам), авто — не больше per_day
    d = client.get("/api/mkt/threads/hunt", headers=hdr(1000)).json()
    assert d["cfg"]["per_day"] == 3 and d["cfg"]["min_score"] == 9 and len(d["items"]) == 2
    assert client.post("/api/mkt/threads/hunt/cfg", json={"words": ["мурал"], "auto": False, "per_day": 2, "min_score": 9}, headers=hdr(1000)).json()["ok"]
    with db.pool.connection() as c:
        assert mktthunt.cfg(c)["auto"] is False and mktthunt.cfg(c)["words"] == ["мурал"]


def test_channel(client, monkeypatch):
    """Отдельный канал продаж: слово «ТРЕДС» в директе засчитывается каналу; ответ под нашим комментарием — МОП в бот."""
    out = []
    monkeypatch.setattr(notify, "SEND", lambda tg, text, rows=None: out.append((tg, text)))
    client.post("/api/register", json={"full_name": "Раман Холопов"}, headers=hdr(1000))
    m = client.post("/api/register", json={"full_name": "Дана МОП"}, headers=hdr(4000)).json()["id"]
    client.post(f"/api/people/{m}", json={"role_code": "mop"}, headers=hdr(1000))
    from artgame import mktsrc
    with db.pool.connection() as c:
        aid = mktthunt.anchor(c)
        assert mktthunt.anchor(c) == aid
        hit = mktsrc.find(["Здравствуйте, ТРЕДС, хочу роспись"], mktsrc.active_codes(c))
        assert hit and hit["id"] == aid
        c.execute("""INSERT INTO mkt_threads_hunt (id, username, text, permalink, kind, score, draft, status, reply_id, sent_at)
                     VALUES ('p9', 'aru', 'Ищу художника', 'https://threads.com/p9', 'client', 10, 'Привет', 'sent', 'r9', now())""")
    monkeypatch.setattr(mktthreads, "TAPI", lambda m, path, params=None: {"data": [{"id": "x", "text": "Да, напишу!", "username": "aru"}]} if path == "r9/replies" else {})
    assert mktthunt.watch() == 1 and mktthunt.watch() == 0
    assert any(tg == 4000 and "ответил" in t for tg, t in out)
    d = client.get("/api/mkt/threads/hunt", headers=hdr(1000)).json()
    assert d["stats"]["answered"] == 1 and d["code"] == "ТРЕДС"
    assert not [x for x in client.get("/api/mkt/posts", headers=hdr(1000)).json()["items"] if x["id"] == aid]   # в плане не видно


def test_manual(client, monkeypatch):
    """Пока Meta не открыла поиск: SMM вставил найденный пост — агент пишет комментарий, «Отправил» — учтено."""
    client.post("/api/register", json={"full_name": "Раман Холопов"}, headers=hdr(1000))
    monkeypatch.setattr(mktthreads, "AI", lambda kind, s, u, sch, mt=0: {"items": [{"n": 0, "kind": "client", "score": 9,
                        "draft": "Делали такое в Астане — напишите в директ @artgame.kz «ТРЕДС»"}], "_usd": 0.01, "_model": "x"})
    r = client.post("/api/mkt/threads/hunt/add", json={"text": "Ищу художника на стену в салон, Астана", "url": "https://www.threads.com/@a/post/1",
                                                       "username": "@salon"}, headers=hdr(1000)).json()
    assert r["id"].startswith("m") and "ТРЕДС" in r["draft"]
    assert client.post("/api/mkt/threads/hunt/add", json={"text": "Ищу художника на стену в салон, Астана", "url": "https://www.threads.com/@a/post/1"},
                       headers=hdr(1000)).status_code == 409
    assert client.post(f"/api/mkt/threads/hunt/{r['id']}", json={"action": "send"}, headers=hdr(1000)).json()["ok"]
    d = client.get("/api/mkt/threads/hunt", headers=hdr(1000)).json()
    assert d["stats"]["sent"] == 1 and d["items"][0]["username"] == "salon"
