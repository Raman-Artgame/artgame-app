"""«Откуда заявки» (HEAD 03.12): кодовое слово публикации в первых сообщениях клиента → заявка засчитана, комментарий в Битрикс."""
from conftest import hdr

from artgame import db, mktsrc


def test_codes(client):
    client.post("/api/register", json={"full_name": "Раман Холопов"}, headers=hdr(1000))
    i = client.post("/api/register", json={"full_name": "Айгерим SMM"}, headers=hdr(2000)).json()["id"]
    client.post(f"/api/people/{i}", json={"role_code": "marketer", "zones": ["marketing"], "mkt_job": "smm"}, headers=hdr(1000))
    r = client.post("/api/mkt/posts", json={"title": "Лофт-кафе до/после", "plan_date": "2026-12-10", "code": " «лофт» "}, headers=hdr(2000)).json()
    assert r["code"] == "ЛОФТ"
    assert client.post("/api/mkt/posts", json={"title": "x", "code": "Лофт"}, headers=hdr(2000)).status_code == 409
    assert client.post("/api/mkt/posts", json={"title": "x", "code": "два слова"}, headers=hdr(2000)).status_code == 400
    assert client.post(f"/api/mkt/posts/{r['id']}", json={"title": "Лофт-кафе", "plan_date": "2026-12-10", "code": "ЛОФТ"}, headers=hdr(2000)).status_code == 200
    notes = []
    msgs = [{"who": "client", "text": "Здравствуйте! лофт"}, {"who": "bot", "text": "Добрый день"}]
    with db.pool.connection() as c:
        assert mktsrc.attribute(c, {"entity": "lead", "eid": 501, "sid": 9}, msgs, "instagram", note=lambda *a: notes.append(a))["code"] == "ЛОФТ"
        assert mktsrc.attribute(c, {"entity": "lead", "eid": 501, "sid": 9}, msgs, "instagram", note=lambda *a: notes.append(a)) is None   # один раз
        assert mktsrc.attribute(c, {"entity": "lead", "eid": 502}, [{"who": "client", "text": "хочу как в лофтовом стиле"}], "whatsapp") is None
    assert notes[0][:2] == ("lead", 501) and "Лофт-кафе" in notes[0][2]
    post = next(x for x in client.get("/api/mkt/posts?ym=2026-12", headers=hdr(2000)).json()["items"] if x["id"] == r["id"])
    assert post["code_leads"] == 1
    assert client.get("/api/mkt/leadsrc", headers=hdr(2000)).status_code == 403          # «Итоги» — HEAD и руководитель
    d = client.get("/api/mkt/leadsrc", headers=hdr(1000)).json()
    assert d["total"] == 1 and d["items"][0]["ig"] == 1 and d["codes"] == 1
