"""Доп. задания от HEAD (05.12): Глеб предлагает → HEAD ставит сумму → «Готово» с фото → «Принять» → строка в ФОТ месяца принятия."""
import uuid
from datetime import datetime, timedelta

from conftest import hdr
from test_production import VALS, Copying, team  # noqa: F401

DUE = (datetime.now() + timedelta(days=5)).date().isoformat()
FILE = [{"name": "image.jpg", "data": "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="}]
PNG = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="


def test_extra_task_flow(client, team):  # noqa: F811
    pid = client.post("/api/register", json={"full_name": "Глеб"}, headers=hdr(7300)).json()["id"]
    client.post(f"/api/people/{pid}", json={"role_code": "lead_designer", "zones": ["design"]}, headers=hdr(1000))
    body = {"title": "Вывеска для шоурума", "descr": "Как объяснил HEAD устно", "due": DUE, "client_uid": str(uuid.uuid4()),
            "files": [{"name": "ref.png", "data": PNG}]}
    assert client.post("/api/xtasks", json=body, headers=hdr(7300)).status_code == 403          # не включено
    client.post(f"/api/people/{pid}", json={"extra_tasks": True}, headers=hdr(1000))
    t = client.post("/api/xtasks", json=body, headers=hdr(7300)).json()
    assert t["status"] == "proposed" and len(t["files"]) == 1 and t["amount"] is None
    assert client.post("/api/xtasks", json=body, headers=hdr(7300)).json()["id"] == t["id"]   # повтор не дублирует
    assert client.post(f"/api/xtasks/{t['id']}/decide", json={"action": "take", "amount": 30000}, headers=hdr(7300)).status_code == 403
    assert client.post(f"/api/xtasks/{t['id']}/done", json={"note": "сделал"}, headers=hdr(7300)).status_code == 409   # ещё не взято
    w = client.post(f"/api/xtasks/{t['id']}/decide", json={"action": "take", "amount": 30000}, headers=hdr(1000)).json()
    assert w["status"] == "work" and w["amount"] == 30000
    d = client.post(f"/api/xtasks/{t['id']}/done", json={"note": "Макет готов, файлы в печать", "files": [{"name": "res.png", "data": PNG}]}, headers=hdr(7300)).json()
    assert d["status"] == "done" and len(d["done_files"]) == 1
    assert client.post(f"/api/xtasks/{t['id']}/decide", json={"action": "return"}, headers=hdr(1000)).status_code == 400   # без комментария
    r = client.post(f"/api/xtasks/{t['id']}/decide", json={"action": "return", "note": "Добавь размеры"}, headers=hdr(1000)).json()
    assert r["status"] == "work" and r["head_note"] == "Добавь размеры"
    client.post(f"/api/xtasks/{t['id']}/done", json={"note": "Размеры добавил", "files": FILE}, headers=hdr(7300))
    a = client.post(f"/api/xtasks/{t['id']}/decide", json={"action": "accept"}, headers=hdr(1000)).json()
    ym = datetime.now().strftime("%Y-%m")
    assert a["status"] == "accepted" and a["pay_ym"][:4] == ym[:4]
    assert [x["id"] for x in client.get("/api/xtasks", headers=hdr(1000)).json()["items"]] == []   # открытых нет
    row = next(x for x in client.post(f"/api/fin/payroll/{a['pay_ym']}/compute", headers=hdr(1000)).json()["rows"] if x["name"] == "Глеб")
    xt = [line for line in row["lines"] if line["kind"] == "extra_task"]
    assert len(xt) == 1 and float(xt[0]["amount"]) == 30000 and "Вывеска" in xt[0]["detail"]
    # HEAD даёт задание сам — сразу в работе; художнику без галочки — тоже можно (галочка — для предложений сотрудника)
    h = client.post("/api/xtasks", json={"title": "Обработать фото объекта", "person_id": pid, "amount": 10000, "due": DUE}, headers=hdr(1000)).json()
    assert h["status"] == "work" and h["amount"] == 10000
    assert client.post("/api/xtasks", json={"title": "Без суммы", "person_id": pid}, headers=hdr(1000)).status_code == 400
    mine = client.get("/api/xtasks/my", headers=hdr(7300)).json()
    assert mine["on"] and [x["status"] for x in mine["items"]] == ["work", "accepted"]


def test_chain_bot_and_payroll(client, team, monkeypatch):  # noqa: F811
    """HEAD 22.12: Глеб оформил → пришло HEAD в бот → сумма → готово → «Принять» в боте → строка сразу в ФОТ, один раз, без смен и зоны."""
    from artgame import feedback, notify, xtasks
    sent = []
    assert feedback.settings.bot_token   # без токена бот молчит
    monkeypatch.setattr(notify, "SEND", lambda tg, text, rows=None: sent.append((tg, text, rows)))
    pid = client.post("/api/register", json={"full_name": "Gleb Fokin"}, headers=hdr(7300)).json()["id"]
    client.post(f"/api/people/{pid}", json={"role_code": "lead_designer", "zones": []}, headers=hdr(1000))
    assert client.get("/api/me", headers=hdr(7300)).json()["xt_on"] is False
    client.post(f"/api/people/{pid}", json={"extra_tasks": True}, headers=hdr(1000))
    me = client.get("/api/me", headers=hdr(7300)).json()
    assert me["xt_on"] is True and me["xt_name"] == xtasks.NAME
    assert client.get("/api/me", headers=hdr(1000)).json()["xt_on"] is False   # у HEAD — блок на Пульте
    sent.clear()
    uid = str(uuid.uuid4())
    body = {"title": "Вывеска <3 м", "descr": "Со слов HEAD", "client_uid": uid, "due": DUE}
    t = client.post("/api/xtasks", json=body, headers=hdr(7300)).json()
    client.post("/api/xtasks", json=body, headers=hdr(7300))   # повтор — второго сообщения нет
    assert [x[0] for x in sent] == [1000] and "Вывеска &lt;3 м" in sent[0][1] and sent[0][2][0][0]["web_app"]["url"].endswith(f"/?go=xt:{t['id']}")
    assert client.get("/api/head/pulse", headers=hdr(1000)).json()["xtasks"] == 1
    assert xtasks.on_button(1000, f"xt_ok_{t['id']}")[0].startswith("«Принять»")   # ещё не готово
    client.post(f"/api/xtasks/{t['id']}/decide", json={"action": "take", "amount": 30000}, headers=hdr(1000))
    assert sent[-1][0] == 7300 and "30 000 ₸" in sent[-1][1]
    client.post(f"/api/xtasks/{t['id']}/done", json={"note": "Готово, файлы на Диске", "files": FILE}, headers=hdr(7300))
    assert sent[-1][0] == 1000 and sent[-1][2][0][0]["callback_data"] == f"xt_ok_{t['id']}"
    assert xtasks.on_button(7300, f"xt_ok_{t['id']}")[0] == "Принимает только HEAD"
    assert xtasks.on_button(1000, "av_ok_1") is None
    assert "30 000 ₸" in xtasks.on_button(1000, f"xt_ok_{t['id']}")[0]
    assert xtasks.on_button(1000, f"xt_ok_{t['id']}")[0].startswith("«Принять»")   # второе нажатие не платит дважды
    ym = client.get("/api/xtasks?open_only=false", headers=hdr(1000)).json()["items"][0]["pay_ym"]

    def lines(p):
        row = next(x for x in p["rows"] if x["name"] == "Gleb Fokin")
        return [float(x["amount"]) for x in row["lines"] if x["kind"] == "extra_task"]
    assert lines(client.get(f"/api/fin/payroll/{ym}", headers=hdr(1000)).json()) == [30000]     # сразу, без «Пересчитать»
    assert lines(client.post(f"/api/fin/payroll/{ym}/compute", headers=hdr(1000)).json()) == [30000]   # пересчёт не удваивает
    mine = client.get(f"/api/fin/my?ym={ym}", headers=hdr(7300)).json()
    assert [float(x["amount"]) for x in mine["lines"] if x["kind"] == "extra_task"] == [30000]


def test_flow_steps_due_comments(client, team, monkeypatch):  # noqa: F811
    """HEAD 22.12 «дедлайны, процессы, фотографии»: шаги с фото, перенос срока с согласия, комментарии, возврат, напоминания."""
    from artgame import db, notify, xtasks
    from artgame.finance import TZ
    sent = []
    monkeypatch.setattr(notify, "SEND", lambda tg, text, rows=None: sent.append((tg, text, rows)))
    G, H = hdr(7300), hdr(1000)
    pid = client.post("/api/register", json={"full_name": "Gleb Fokin"}, headers=G).json()["id"]
    client.post(f"/api/people/{pid}", json={"role_code": "lead_designer", "zones": [], "extra_tasks": True}, headers=H)
    post = lambda path, body, h: client.post(f"/api/xtasks{path}", json=body, headers=h)   # noqa: E731
    today = datetime.now(TZ).date()
    day = lambda n: (today + timedelta(days=n)).isoformat()   # noqa: E731
    assert post("", {"title": "Вчера", "due": day(-1)}, G).status_code == 400
    t = post("", {"title": "Вывеска", "steps": ["Эскиз", " ", "Макет"]}, G).json()
    u = f"/{t['id']}"
    assert [x["title"] for x in t["steps"]] == ["Эскиз", "Макет"]
    s1, s2 = (x["id"] for x in t["steps"])
    assert post(f"{u}/steps/{s1}", {"done": True}, G).status_code == 409          # ещё не в работе
    assert post(f"{u}/decide", {"action": "take", "amount": 30000}, H).status_code == 400   # без срока в работу нельзя
    t = post(f"{u}/decide", {"action": "take", "amount": 30000, "due": day(3)}, H).json()
    assert t["due"] == day(3) and t["late"] is False
    # шаги: чужой не трогает, HEAD за исполнителя не отмечает, фото — к шагу
    assert post(f"{u}/steps/{s1}", {"done": True}, hdr(3000)).status_code == 403
    assert post(f"{u}/steps/{s1}", {"done": True}, H).status_code == 403
    t = post(f"{u}/steps/{s1}", {"done": True, "files": FILE}, G).json()
    assert t["steps"][0]["done_at"] and len(t["steps"][0]["files"]) == 1
    t = post(f"{u}/steps", {"title": "Печать"}, G).json()
    t = post(f"{u}/steps/{t['steps'][-1]['id']}", {"remove": True}, G).json()
    assert len(t["steps"]) == 2
    # комментарии — в обе стороны, повтор отправки не двоит, чужой не пишет
    sent.clear()
    c = {"text": "Неон <белый>?", "client_uid": str(uuid.uuid4())}
    post(f"{u}/comment", c, G); t = post(f"{u}/comment", c, G).json()
    assert [x["text"] for x in t["feed"] if x["kind"] == "comment"] == ["Неон <белый>?"] and [x[0] for x in sent] == [1000] and "&lt;белый&gt;" in sent[0][1]
    post(f"{u}/comment", {"text": "Да", "client_uid": str(uuid.uuid4())}, H)
    assert sent[-1][0] == 7300
    assert post(f"{u}/comment", {"text": "Я", "client_uid": str(uuid.uuid4())}, hdr(3000)).status_code == 403
    # перенос срока: с причиной и согласием; старая кнопка новую просьбу не утвердит
    assert post(f"{u}/due", {"due": day(5)}, G).status_code == 400
    t = post(f"{u}/due", {"due": day(5), "note": "Жду цвет от HEAD"}, G).json()
    assert t["due"] == day(3) and t["due_asked"] == day(5)
    assert client.get("/api/head/pulse", headers=H).json()["xtasks"] == 1
    old = sent[-1][2][0][0]["callback_data"]
    post(f"{u}/due", {"due": day(6), "note": "Нужно ещё"}, G)
    assert "уже решена" in xtasks.on_button(1000, old)[0]
    assert xtasks.on_button(7300, sent[-1][2][0][0]["callback_data"])[0] == "Принимает только HEAD"
    assert "перенесён" in xtasks.on_button(1000, sent[-1][2][0][0]["callback_data"])[0]
    assert client.get("/api/xtasks/my", headers=G).json()["items"][0]["due"] == day(6)
    # напоминания: за день — исполнителю, после срока — ему и HEAD, по одному разу
    at = lambda n, h=10: datetime.combine(today + timedelta(days=n), datetime.min.time(), TZ) + timedelta(hours=h)   # noqa: E731
    sent.clear()
    assert xtasks.remind(at(4)) == 0 and xtasks.remind(at(5, 7)) == 0
    assert xtasks.remind(at(5)) == 1 and xtasks.remind(at(5)) == 0 and sent[0][0] == 7300
    assert xtasks.remind(at(6)) == 0
    assert xtasks.remind(at(7)) == 2 and {x[0] for x in sent[1:]} == {7300, 1000} and xtasks.remind(at(8)) == 0
    with db.pool.connection() as conn:
        conn.execute("UPDATE extra_tasks SET due=%s WHERE id=%s", (today - timedelta(days=1), t["id"]))
    assert client.get("/api/xtasks", headers=H).json()["items"][0]["late"] is True
    # сдача: без фото нельзя; вернул с правкой; второе фото с тем же именем — новое
    assert post(f"{u}/done", {"note": "Готово"}, G).status_code == 400
    a = post(f"{u}/done", {"note": "Готово", "files": FILE}, G).json()
    assert post(f"{u}/due", {"due": day(9), "note": "поздно"}, G).status_code == 409
    r = post(f"{u}/decide", {"action": "return", "note": "Крупнее логотип"}, H).json()
    assert r["returned"] and r["status_title"] == "вернул с правкой"
    b = post(f"{u}/done", {"note": "Увеличил", "files": FILE}, G).json()
    assert b["returned"] is False and a["done_files"][0]["url"].split("?")[0] != b["done_files"][0]["url"].split("?")[0]
    assert "30 000 ₸" in xtasks.on_button(1000, f"xt_ok_{t['id']}")[0]
    ev = [x["text"] for x in client.get("/api/xtasks/my", headers=G).json()["items"][0]["feed"] if x["kind"] == "event"]
    assert ev[0].startswith("Оформил") and any("Вернул с правкой: Крупнее" in x for x in ev) and ev[-1].startswith("Принял: 30 000 ₸")
