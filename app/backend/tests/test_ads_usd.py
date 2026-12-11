"""«Реклама» в $ и ₸ (HEAD 07.12): курс Нацбанка, если в «Значениях» нет mkt.usd_rate; ручной расход можно внести в долларах."""
from artgame import ads, db, meta

from conftest import hdr


def test_meta_spend_in_both_currencies(client, monkeypatch):
    calls = []
    monkeypatch.setattr(ads, "_nb_fetch", lambda day: calls.append(day) or 470.0)
    monkeypatch.setattr(ads, "bx_by_channel", lambda t0, t1, fresh=False: ({}, 0, ""))
    client.post("/api/register", json={"full_name": "HEAD"}, headers=hdr(1000))
    with db.pool.connection() as conn:
        conn.execute("INSERT INTO mkt_meta_day (account, day, spend, currency) VALUES ('act_1', '2026-12-02', 100, 'USD'), ('act_1', '2026-12-03', 50.5, 'USD')")
        assert meta.to_kzt(conn) == 470.0
        meta.push_spend(conn, meta.date(2026, 12, 1), meta.date(2026, 12, 7))
        assert ads.usd_rate(conn)[0] == 470.0
    assert len(calls) == 1                     # курс на день запоминается, Нацбанк дёргаем раз
    d = client.get("/api/mkt/ads?ym=2026-12", headers=hdr(1000)).json()
    ig = next(x for x in d["items"] if x["title"] == meta.CHANNEL)
    assert ig["spend"] == 70735.0 and ig["spend_usd"] == 150.5 and d["rate"] == 470.0 and "Нацбанка" in d["rate_src"]
    assert d["total"]["spend_usd"] == 150.5
    m = client.get("/api/mkt/meta?ym=2026-12", headers=hdr(1000)).json()
    assert "Нацбанка" in m["rate_src"]

    # OLX внесён в долларах → в тенге по курсу, обе суммы видны
    olx = next(x for x in d["items"] if x["title"] == "OLX")
    r = client.post("/api/mkt/spend", json={"channel_id": olx["id"], "ym": "2026-12", "amount": 20, "currency": "USD"}, headers=hdr(1000))
    assert r.status_code == 200
    d = client.get("/api/mkt/ads?ym=2026-12", headers=hdr(1000)).json()
    olx = next(x for x in d["items"] if x["title"] == "OLX")
    assert olx["spend"] == 9400.0 and olx["spend_usd"] == 20.0 and "введено 20 $" in olx["spend_note"]


def test_no_rate_usd_entry_refused(client):
    client.post("/api/register", json={"full_name": "HEAD"}, headers=hdr(1000))
    with db.pool.connection() as conn:
        ch = conn.execute("SELECT id FROM mkt_channels WHERE title='OLX'").fetchone()
    r = client.post("/api/mkt/spend", json={"channel_id": ch["id"], "ym": "2026-12", "amount": 20, "currency": "USD"}, headers=hdr(1000))
    assert r.status_code == 409
    r = client.post("/api/mkt/spend", json={"channel_id": ch["id"], "ym": "2026-12", "amount": 9000}, headers=hdr(1000))
    assert r.status_code == 200
