"""Отзывы клиентов ботом после сдачи (HEAD 03.12): через 2 дня МОП — кнопка «Отправить клиенту», ответ — маркетингу и в конвейер."""
from datetime import date, datetime, timedelta, timezone

from conftest import hdr

from artgame import db, mktreview, notify


def test_review(client, monkeypatch):
    out, sent = [], []
    monkeypatch.setattr(notify, "SEND", lambda tg, text, rows=None: out.append((tg, text, rows)))
    monkeypatch.setattr(mktreview, "SEND", lambda person, deal_id, text: sent.append((person["id"], deal_id, text)))
    client.post("/api/register", json={"full_name": "Раман Холопов"}, headers=hdr(1000))
    mop = client.post("/api/register", json={"full_name": "Дана МОП"}, headers=hdr(4000)).json()["id"]
    client.post(f"/api/people/{mop}", json={"role_code": "mop"}, headers=hdr(1000))
    smm = client.post("/api/register", json={"full_name": "Айгерим SMM"}, headers=hdr(2000)).json()["id"]
    client.post(f"/api/people/{smm}", json={"role_code": "marketer", "zones": ["marketing"], "mkt_job": "smm"}, headers=hdr(1000))
    d0 = date(2026, 12, 1)
    with db.pool.connection() as c:
        mktreview.on_close(c, 905, "Кофейня Нура", mop, d0)
        c.execute("INSERT INTO objects (id, title, city, done_on, publish_ok) VALUES (905, 'Кофейня Нура', 'Астана', %s, true) ON CONFLICT DO NOTHING", (d0,))
    assert mktreview.daily(d0) == 0 and mktreview.daily(d0 + timedelta(days=2)) == 1
    tg, text, rows = out[-1]
    assert tg == 4000 and "Попросим отзыв" in text and "«Кофейня Нура»" in text and rows[0][0]["callback_data"] == "rv_s_905"
    assert mktreview.on_button(2000, "rv_s_905")[0] == "Это не ваша сделка"
    assert mktreview.on_button(4000, "rv_s_905")[0].startswith("Отправлено")
    assert sent[0][1] == 905 and "можно ли показать объект" in sent[0][2]
    assert mktreview.on_button(4000, "rv_s_905")[0] == "Уже сделано"
    later = datetime.now(timezone.utc) + timedelta(minutes=5)
    msgs = [{"who": "client", "text": "Всё супер, художники молодцы! Показывайте", "at": later, "files": ["image"]}]
    with db.pool.connection() as c:
        assert mktreview.on_dialog(c, {"entity": "deal", "eid": 905}, msgs)
    assert out[-1][0] == 2000 and "художники молодцы" in out[-1][1]
    cv = next(x for x in client.get("/api/mkt/conveyor", headers=hdr(2000)).json()["items"] if x["id"] == 905)
    assert cv["review"]["status"] == "got" and cv["review"]["files"] == 1


def test_review_map_links(client):
    """HEAD 07.12: в просьбе об отзыве — ссылки на наши карточки 2ГИС и Google из «Площадок», сначала город сделки."""
    client.post("/api/register", json={"full_name": "Раман Холопов"}, headers=hdr(1000))
    with db.pool.connection() as c:
        c.execute("INSERT INTO objects (id, title, city) VALUES (906, 'Школа', 'Шымкент') ON CONFLICT DO NOTHING")
        assert "картах" not in mktreview.text_for(c, 906, "Школа")          # карточек нет — ссылок не выдумываем
        for pl, url, city in [("2gis", "https://2gis.kz/astana/firm/1", "Астана"), ("2gis", "https://2gis.kz/shymkent/firm/2", "Шымкент"),
                              ("google_maps", "https://maps.app.goo.gl/x", None), ("yandex_maps", "https://yandex.kz/maps/org/3", None)]:
            c.execute("INSERT INTO mkt_listings (platform, title, url, city) VALUES (%s, 'ARTGAME', %s, %s)", (pl, url, city))
        t = mktreview.text_for(c, 906, "Школа")
    assert "2ГИС: https://2gis.kz/shymkent/firm/2" in t and "Google Карты: https://maps.app.goo.gl/x" in t
    assert "astana" not in t and "yandex" not in t
