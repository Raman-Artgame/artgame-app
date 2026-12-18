"""Советы по контент-плану (HEAD 03.12): просрочка, неутверждённое на ближайшие дни, пробелы в ленте, объём, столпы."""
from datetime import date

from artgame import mktcal


def test_recs():
    t0, t1, today = date(2026, 12, 1), date(2027, 1, 1), date(2026, 12, 3)
    it = lambda d, kind="reels", st="approved": {"plan_date": date(2026, 12, d), "kind": kind, "status": st}
    items = [it(1, st="draft"), it(4, st="pending"), it(5), it(9, "stories"), it(12), it(20, "post"), it(24), it(28), it(31)]
    g = mktcal.gaps(items, t0, t1, today)
    assert g[0] == (date(2026, 12, 6), date(2026, 12, 11))          # сторис ленту не закрывают
    assert (date(2026, 12, 3), date(2026, 12, 3)) not in g          # 1 день — не пробел
    norms = [{"kind": "reels", "title": "Рилс", "per_month": 12, "planned": 7, "done": 0}]
    pillars = {"items": [{"title": "Работы", "short": 2}, {"title": "Команда", "short": 0}], "none": 3}
    r = mktcal.recs(items, norms, pillars, t0, t1, today)
    txt = " | ".join(x["text"] for x in r)
    assert r[0]["tone"] == "hot" and "Просрочено 1" in txt and "ближайшие 2 дня выходят 1" in txt
    assert "Пробел 6 дек–11 дек" in txt and "Добавь ещё 5" in txt and "«Работы» +2" in txt
    assert len(r) <= 6
    ok = mktcal.recs([it(d) for d in range(3, 32, 2)], [], None, t0, t1, today)
    assert ok[0]["tone"] == "ok"


def test_post_person(client):
    """Кто в кадре у публикации (HEAD 03.12) — видно в плане месяца."""
    from conftest import hdr
    client.post("/api/register", json={"full_name": "Раман Холопов"}, headers=hdr(1000))
    a = client.post("/api/register", json={"full_name": "Ангелина Вдовина"}, headers=hdr(2100)).json()["id"]
    r = client.post("/api/mkt/posts", json={"title": "Лицо ARTGAME: тренд", "plan_date": "2026-12-10", "person_id": a}, headers=hdr(1000))
    assert r.status_code == 200 and r.json()["person"] == "Ангелина Вдовина"
    assert client.post("/api/mkt/posts", json={"title": "x", "person_id": 999999}, headers=hdr(1000)).status_code == 400
    d = client.get("/api/mkt/posts", params={"ym": "2026-12"}, headers=hdr(1000)).json()
    assert d["items"][0]["person_id"] == a and "recs" in d and isinstance(d["gaps"], list)
