"""Каталоги референсов у МОП (HEAD 30.11): 16 утверждённых из миграции, ссылки на Диск только на просмотр/скачивание,
добавляет и прячет — HEAD, художнику раздел закрыт."""
from conftest import hdr


def _people(client):
    client.post("/api/register", json={"full_name": "HEAD"}, headers=hdr(1000))
    m = client.post("/api/register", json={"full_name": "Анна"}, headers=hdr(6000)).json()
    client.post(f"/api/people/{m['id']}", json={"role_code": "mop", "zones": ["sales"]}, headers=hdr(1000))
    a = client.post("/api/register", json={"full_name": "Художник"}, headers=hdr(2000)).json()
    client.post(f"/api/people/{a['id']}", json={"role_code": "artist", "zones": ["mural"]}, headers=hdr(1000))


def test_catalogs(client):
    _people(client)
    r = client.get("/api/catalogs", headers=hdr(6000)).json()
    assert len(r["rows"]) == 16 and not r["is_head"]
    rest = next(x for x in r["rows"] if x["title"].startswith("Рестораны"))
    assert rest["view"] == "https://drive.google.com/file/d/1vkVoWonyy-Z6S-LvAoIkYstT6_y_486h/view"
    assert rest["download"].endswith("id=1vkVoWonyy-Z6S-LvAoIkYstT6_y_486h") and rest["prices_on"] == "2026-11-24"
    assert client.get("/api/catalogs", headers=hdr(2000)).status_code == 403
    # МОП не добавляет и не прячет
    body = {"title": "Отели", "theme": "Еда и гостеприимство", "link": "https://drive.google.com/file/d/1jrqNNvriM6u7iga2RkBLdu4DfANhYW1K/view?usp=drivesdk"}
    assert client.post("/api/catalogs", json=body, headers=hdr(6000)).status_code == 403
    assert client.post(f"/api/catalogs/{rest['id']}/hide", json={"hidden": True}, headers=hdr(6000)).status_code == 403
    # HEAD добавляет по ссылке, повтор — 409, кривая ссылка — 400
    n = client.post("/api/catalogs", json=body, headers=hdr(1000)).json()
    assert n["view"].endswith("/1jrqNNvriM6u7iga2RkBLdu4DfANhYW1K/view")
    assert client.post("/api/catalogs", json=body, headers=hdr(1000)).status_code == 409
    assert client.post("/api/catalogs", json={**body, "link": "https://example.com/какой-то файл"}, headers=hdr(1000)).status_code == 400
    # спрятал — МОП не видит, HEAD видит с пометкой; вернул — снова у МОП
    client.post(f"/api/catalogs/{n['id']}/hide", json={"hidden": True}, headers=hdr(1000))
    assert len(client.get("/api/catalogs", headers=hdr(6000)).json()["rows"]) == 16
    h = client.get("/api/catalogs", headers=hdr(1000)).json()
    assert len(h["rows"]) == 17 and h["is_head"] and next(x for x in h["rows"] if x["id"] == n["id"])["hidden"]
    client.post(f"/api/catalogs/{n['id']}/hide", json={"hidden": False}, headers=hdr(1000))
    assert len(client.get("/api/catalogs", headers=hdr(6000)).json()["rows"]) == 17
