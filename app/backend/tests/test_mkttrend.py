"""Агент трендов (HEAD 03.12): Instagram → отбор → идеи под бренд → 👍/👎/«В идеи»."""
from conftest import hdr

from artgame import db, meta, mkttrend


def _team(client):
    client.post("/api/register", json={"full_name": "Раман Холопов"}, headers=hdr(1000))
    i = client.post("/api/register", json={"full_name": "Айгерим SMM"}, headers=hdr(2000)).json()["id"]
    client.post(f"/api/people/{i}", json={"role_code": "marketer", "zones": ["marketing"], "mkt_job": "smm"}, headers=hdr(1000))


def _posts():
    return [{"permalink": f"https://instagram.com/p/{i}", "source": "#muralart" if i % 2 else "@aesop", "caption": f"пост {i}",
             "media_type": "VIDEO", "likes": 100 * i, "comments": i, "followers": None if i % 2 else 50000, "posted_at": None}
            for i in range(1, 7)]


def test_trend_run_vote_take(client, monkeypatch):
    _team(client)
    seen = {}
    monkeypatch.setattr(mkttrend, "COLLECT", lambda conn, c, errors: _posts())
    monkeypatch.setattr(mkttrend, "PICK", lambda pool: [{"n": 0, "why": "ракурс снизу"}, {"n": 1, "why": "звук процесса"}, {"n": 99, "why": "мимо"}])

    def write(conn, refs, c):
        seen["refs"], seen["c"] = refs, c
        sc = {"hook": "кисть", "shots": ["0–3 с: стена"], "on_screen": "", "sound": "голос", "cta": "", "tips": "", "pillar": "Работы", "why": "руки"}
        return [{**sc, "ref": 0, "title": "Ракурс снизу на фасад", "trend": "камера с пола", "adapt": "снимаем мурал снизу", "series": "Процесс"},
                {**sc, "ref": 1, "title": "Звук баллона", "trend": "ASMR", "adapt": "звук нашей работы", "series": "нет такой"}]
    monkeypatch.setattr(mkttrend, "WRITE", write)
    # маркетолог-SMM собрать не может, HEAD может; сбор — синхронно через run()
    assert client.post("/api/mkt/trends/run", headers=hdr(2000)).status_code == 403
    st = mkttrend.run(1)
    assert st["ideas"] == 2 and st["posts"] == 6 and len(seen["refs"]) == 2 and seen["refs"][0]["why"] == "ракурс снизу"
    d = client.get("/api/mkt/trends", headers=hdr(1000)).json()
    a = next(x for x in d["items"] if x["title"] == "Ракурс снизу на фасад")
    assert a["series"] == "Процесс" and a["ref_url"].startswith("https://instagram.com/p/") and "Столп: Работы" in a["text"]
    assert d["cfg"]["per_week"] == 8 and "muralart" in d["cfg"]["hashtags"] and d["run"]["ideas"] == 2
    # второй прогон: те же посты уже были — новых нет
    st2 = mkttrend.run(1)
    assert st2["ideas"] == 0 and "Новых постов нет" in st2["errors"][0]
    # 👎 с причиной уходит в следующую подборку; «В идеи» — обычная идея с референсом
    b = next(x for x in d["items"] if x["title"] == "Звук баллона")
    assert client.post(f"/api/mkt/trends/{b['id']}/vote", json={"v": "nope", "reason": "скучно"}, headers=hdr(1000)).json()["ok"]
    r = client.post(f"/api/mkt/trends/{a['id']}/take", headers=hdr(1000)).json()
    with db.pool.connection() as c:
        idea = c.execute("SELECT * FROM mkt_ideas WHERE id=%s", (r["idea_id"],)).fetchone()
        nope = c.execute("SELECT status, reason FROM mkt_trends WHERE id=%s", (b["id"],)).fetchone()
    assert "Референс: https://instagram.com/p/" in idea["text"] and idea["series_id"] == a["series_id"]
    assert (nope["status"], nope["reason"]) == ("nope", "скучно")
    # настройки — только HEAD; чистим # и @
    assert client.post("/api/mkt/trends/cfg", json={"hashtags": ["#A"], "accounts": ["@b"], "per_week": 5}, headers=hdr(2000)).status_code == 403
    client.post("/api/mkt/trends/cfg", json={"hashtags": ["#Mural", "mural"], "accounts": ["@Aesop"], "per_week": 5}, headers=hdr(1000))
    cfg = client.get("/api/mkt/trends", headers=hdr(1000)).json()["cfg"]
    assert cfg["hashtags"] == ["mural"] and cfg["accounts"] == ["aesop"] and cfg["per_week"] == 5


def test_trend_meta_error_is_shown(client, monkeypatch):
    _team(client)
    def boom(conn, c, errors):
        raise meta.MetaError("Meta: нет доступа (код 10)")
    monkeypatch.setattr(mkttrend, "COLLECT", boom)
    st = mkttrend.run(1)
    assert st["ideas"] == 0 and "нет доступа" in st["errors"][0]
    assert client.get("/api/mkt/trends", headers=hdr(1000)).json()["run"]["running"] is False


def test_collect_meta_errors_one_line(client, monkeypatch):
    """HEAD 07.12: вместо сырых «(#10) Public Content Access…» — одна понятная строка; аккаунты идут дальше."""
    monkeypatch.setattr(meta, "ig_account", lambda: {"id": "1"})
    calls = []

    def fake_get(path, params=None):
        calls.append(path)
        if path == "ig_hashtag_search":
            raise meta.MetaError("(#10) Instagram Public Content Access feature must be reviewed")
        if (params or {}).get("fields", "").startswith("business_discovery.username(bad)"):
            raise meta.MetaError("(#110) no user")
        return {"business_discovery": {"followers_count": 5000, "media": {"data": [
            {"id": "m1", "permalink": "https://instagram.com/p/x", "caption": "ok", "media_type": "VIDEO", "like_count": 10, "comments_count": 1}]}}}
    monkeypatch.setattr(meta, "get", fake_get)
    errors = []
    with db.pool.connection() as conn:
        out = mkttrend.collect(conn, {"hashtags": ["a", "b", "c"], "accounts": ["good", "bad"]}, errors)
    assert calls.count("ig_hashtag_search") == 1          # после отказа Meta остальные хэштеги не дёргаем
    assert errors == [mkttrend.NO_TAGS, "Не открылись аккаунты (не бизнес-аккаунт или нет такого): @bad"]
    assert len(out) == 1
