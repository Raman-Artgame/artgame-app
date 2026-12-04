"""Каталоги референсов у МОП (HEAD 30.11): 16 утверждённых из миграции, ссылки на Диск только на просмотр/скачивание,
добавляет и прячет — HEAD, художнику раздел закрыт."""
from conftest import hdr


def _people(client):
    client.post("/api/register", json={"full_name": "HEAD"}, headers=hdr(1000))
    m = client.post("/api/register", json={"full_name": "Анна"}, headers=hdr(6000)).json()
    client.post(f"/api/people/{m['id']}", json={"role_code": "mop", "zones": ["sales"]}, headers=hdr(1000))
    a = client.post("/api/register", json={"full_name": "Художник"}, headers=hdr(2000)).json()
    client.post(f"/api/people/{a['id']}", json={"role_code": "artist", "zones": ["mural"]}, headers=hdr(1000))
    d = client.post("/api/register", json={"full_name": "Дизайнер"}, headers=hdr(3000)).json()
    client.post(f"/api/people/{d['id']}", json={"role_code": "designer_asst", "zones": ["design"]}, headers=hdr(1000))


def test_catalogs(client):
    _people(client)
    r = client.get("/api/catalogs", headers=hdr(6000)).json()
    assert len(r["rows"]) == 18 and not r["is_head"]
    rest = next(x for x in r["rows"] if x["title"].startswith("Рестораны"))
    assert rest["view"] == "https://drive.google.com/file/d/1vkVoWonyy-Z6S-LvAoIkYstT6_y_486h/view"
    assert rest["download"].endswith("id=1vkVoWonyy-Z6S-LvAoIkYstT6_y_486h") and rest["prices_on"] == "2026-11-24"
    assert client.get("/api/catalogs", headers=hdr(2000)).status_code == 403
    assert {"Торговые центры и магазины", "Каллиграфия"} <= {x["title"] for x in r["rows"]}
    assert all(x["status"] == "ready" for x in r["rows"]), "МОП не видит каталоги на переделке"
    # дизайнер видит и готовые, и 4 на переделке с замечанием; «Готов» ставит только HEAD
    dz = client.get("/api/catalogs", headers=hdr(3000)).json()
    todo = [x for x in dz["rows"] if x["status"] == "rework"]
    assert dz["is_design"] and len(dz["rows"]) == 22 and len(todo) == 4 and all(x["note"] for x in todo)
    hotel = next(x for x in todo if x["title"] == "Отели")
    assert client.post(f"/api/catalogs/{hotel['id']}/ready", headers=hdr(3000)).status_code == 403
    assert client.post(f"/api/catalogs/{hotel['id']}/ready", headers=hdr(1000)).json()["status"] == "ready"
    assert len(client.get("/api/catalogs", headers=hdr(6000)).json()["rows"]) == 19
    # МОП не добавляет и не прячет
    body = {"title": "Ещё каталог", "theme": "Еда и гостеприимство", "link": "https://drive.google.com/file/d/1AAAAbbbbCCCCddddEEEEffffGGGGhhh/view?usp=drivesdk"}
    assert client.post("/api/catalogs", json=body, headers=hdr(6000)).status_code == 403
    assert client.post(f"/api/catalogs/{rest['id']}/hide", json={"hidden": True}, headers=hdr(6000)).status_code == 403
    # HEAD добавляет по ссылке, повтор — 409, кривая ссылка — 400
    n = client.post("/api/catalogs", json=body, headers=hdr(1000)).json()
    assert n["view"].endswith("/1AAAAbbbbCCCCddddEEEEffffGGGGhhh/view")
    assert client.post("/api/catalogs", json=body, headers=hdr(1000)).status_code == 409
    assert client.post("/api/catalogs", json={**body, "link": "https://example.com/какой-то файл"}, headers=hdr(1000)).status_code == 400
    # спрятал — МОП не видит, HEAD видит с пометкой; вернул — снова у МОП
    client.post(f"/api/catalogs/{n['id']}/hide", json={"hidden": True}, headers=hdr(1000))
    assert len(client.get("/api/catalogs", headers=hdr(6000)).json()["rows"]) == 19
    h = client.get("/api/catalogs", headers=hdr(1000)).json()
    assert len(h["rows"]) == 23 and h["is_head"] and next(x for x in h["rows"] if x["id"] == n["id"])["hidden"]
    client.post(f"/api/catalogs/{n['id']}/hide", json={"hidden": False}, headers=hdr(1000))
    assert len(client.get("/api/catalogs", headers=hdr(6000)).json()["rows"]) == 20


def test_catalog_pdf_through_server(client, monkeypatch):
    """PDF каталога через сервер — планшет кладёт его в копию для работы без сети (HEAD 04.12)."""
    from artgame import drive
    got = []

    class D:
        def stream(self, fid, rng=None):
            got.append(fid)
            yield b"%PDF-1.4 test"
    monkeypatch.setattr(drive, "Drive", D)
    _people(client)
    rows = client.get("/api/catalogs", headers=hdr(6000)).json()["rows"]
    r = client.get(f"/api/catalogs/{rows[0]['id']}/pdf", headers=hdr(6000))
    assert r.status_code == 200 and r.content.startswith(b"%PDF") and r.headers["content-type"] == "application/pdf"
    assert got and got[0] in rows[0]["view"]
    assert client.get(f"/api/catalogs/{rows[0]['id']}/pdf", headers=hdr(2000)).status_code == 403   # художнику — нет
    dz = [x for x in client.get("/api/catalogs", headers=hdr(3000)).json()["rows"] if x["status"] == "rework"]
    assert client.get(f"/api/catalogs/{dz[0]['id']}/pdf", headers=hdr(6000)).status_code == 404   # МОП не видит на переделке
