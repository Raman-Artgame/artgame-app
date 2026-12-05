"""«Написать обращение» (HEAD 08.11): сотрудник пишет — HEAD видит в «Пульте», отвечает, человек видит ответ."""
from conftest import hdr
from test_production import VALS, Copying, team  # noqa: F401


def test_feedback(client, team):  # noqa: F811
    r = client.post("/api/feedback", json={"kind": "bug", "text": "Не грузится фото", "place": "Смена"}, headers=hdr(2000)).json()
    assert r["status"] == "new" and r["role_code"] == "support"
    assert client.post("/api/feedback", json={"kind": "nope", "text": "x x x"}, headers=hdr(2000)).status_code == 422
    assert client.get("/api/feedback", headers=hdr(2000)).status_code == 403                   # чужие — только HEAD
    pulse = client.get("/api/head/pulse", headers=hdr(1000)).json()
    assert [f["text"] for f in pulse["feedback"]] == ["Не грузится фото"]
    assert client.post(f"/api/feedback/{r['id']}", json={"status": "done"}, headers=hdr(3000)).status_code == 403
    a = client.post(f"/api/feedback/{r['id']}", json={"status": "done", "answer": "Починили"}, headers=hdr(1000)).json()
    assert a["status"] == "done" and a["answer"] == "Починили"
    my = client.get("/api/feedback/my", headers=hdr(2000)).json()["items"]
    assert my[0]["answer"] == "Починили" and client.get("/api/feedback/my", headers=hdr(3000)).json()["items"] == []
    assert client.get("/api/head/pulse", headers=hdr(1000)).json()["feedback"] == []


PNG = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="


def test_feedback_files(client, team):  # noqa: F811
    """Скриншоты и фото в обращении (Ануар, «да» HEAD 03.12): до 5 штук, видят автор и HEAD, повтор отправки — одно обращение."""
    uid = "5b0e6a4e-1d1c-4a51-9a7e-3f9a0b1c2d3e"
    body = {"kind": "idea", "text": "Добавить фото", "client_uid": uid, "files": [{"name": "экран.png", "data": PNG}, {"name": "2.png", "data": PNG}]}
    r = client.post("/api/feedback", json=body, headers=hdr(2000)).json()
    assert [f["name"] for f in r["files"]] == ["экран.png", "2.png"] and r["files"][0]["url"].startswith("/api/chatfiles/")
    assert client.post("/api/feedback", json=body, headers=hdr(2000)).json()["id"] == r["id"]   # повтор — то же обращение
    assert len(client.get("/api/feedback/my", headers=hdr(2000)).json()["items"]) == 1
    pulse = client.get("/api/head/pulse", headers=hdr(1000)).json()["feedback"][0]
    assert len(pulse["files"]) == 2 and client.get(pulse["files"][0]["url"]).status_code == 200
    assert len(client.get("/api/feedback", headers=hdr(1000)).json()["items"][0]["files"]) == 2
    six = {"kind": "bug", "text": "много", "files": [{"name": f"{i}.png", "data": PNG} for i in range(6)]}
    assert client.post("/api/feedback", json=six, headers=hdr(2000)).status_code == 422
    bad = {"kind": "bug", "text": "битый", "files": [{"name": "x.png", "data": "data:image/png;base64,@@@@@@@@@@"}]}
    assert client.post("/api/feedback", json=bad, headers=hdr(2000)).status_code == 400
    a = client.post(f"/api/feedback/{r['id']}", json={"status": "done", "answer": "Сделано"}, headers=hdr(1000)).json()
    assert a["status"] == "done" and len(a["files"]) == 2
