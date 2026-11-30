"""«Ответ клиенту» из «Сегодня» (HEAD 30.11): готовый текст по скрипту от имени МОП, отправка только по нажатию."""
from datetime import datetime, timedelta, timezone

from artgame import bx, bxw, replydraft, salesbot
from artgame.config import settings
from conftest import hdr

NOW = datetime.now(timezone.utc)
LEAD = {"ID": "3001", "NAME": "Дана", "TITLE": "Заявка", "ASSIGNED_BY_ID": "4565"}


def hist(msgs):
    m = {str(i): {"id": str(i), "senderid": who, "date": (NOW - timedelta(minutes=ago)).isoformat(), "text": text, "params": []}
         for i, (who, text, ago) in enumerate(msgs, 1)}
    return {"chatId": 2411, "message": m, "chat": {"2411": {"entityId": "wz_whatsapp_x|3|84ce|1717"}},
            "users": {"1717": {"id": "1717", "name": "Дана Ахметова", "connector": True},
                      "4565": {"id": "4565", "name": "Ануар", "connector": False}}}


def setup(client, monkeypatch, h, session=8255, dialog=None):
    def fake(method, params):
        if method == "im.dialog.messages.get":
            return {"result": dialog or {"messages": [], "users": [], "files": []}}
        if method == "crm.lead.get":
            return {"result": {**LEAD, "ID": str(params["id"]), "ASSIGNED_BY_ID": "4565" if params["id"] == 3001 else "1"}}
        if method == "crm.activity.list":
            return {"result": [{"ID": "1", "ASSOCIATED_ENTITY_ID": str(session)}] if session else []}
        if method == "imopenlines.session.history.get":
            return {"result": h}
        raise AssertionError(method)
    monkeypatch.setattr(bx, "READ", fake)
    monkeypatch.setattr(salesbot, "vals", lambda: {**salesbot.DEF, "mural.easy.a": 17000, "mural.hard.a": 27000, "min_order": 120000})
    monkeypatch.setattr(settings, "anthropic_key", "")
    bx._cache.clear()
    replydraft._cache.clear()
    client.post("/api/register", json={"full_name": "HEAD"}, headers=hdr(1000))
    pid = client.post("/api/register", json={"full_name": "Ануар Минкеев"}, headers=hdr(6000)).json()["id"]
    client.post(f"/api/people/{pid}", json={"role_code": "mop", "zones": ["sales"], "bitrix_user_id": 4565}, headers=hdr(1000))


def test_draft_and_send(client, monkeypatch):
    setup(client, monkeypatch, hist([("1717", "Здравствуйте, сколько стоит роспись в детской?", 42)]))
    r = client.get("/api/bx/reply/lead/3001", headers=hdr(6000)).json()
    # от имени МОП; спросила цену — сначала ориентир, потом вопрос скрипта (город); не «ассистент» (30.11 «топорно»)
    assert r["text"].startswith("Здравствуйте, Дана! Это Ануар, ARTGAME.") and "роспись стоит от" in r["text"]
    assert "в каком городе" in r["text"] and "ассистент" not in r["text"] and r["intent"] == "price"
    assert r["channel"] == "whatsapp" and r["chat"] and r["waiting_min"] >= 41 and r["last"][0]["who"] == "client"
    assert client.get("/api/bx/reply/lead/3002", headers=hdr(6000)).status_code == 403   # чужой лид
    # без ключа записи кнопки нет
    monkeypatch.setattr(settings, "bitrix_webhook", "")
    assert not client.get("/api/bx/reply/lead/3001?fresh=1", headers=hdr(6000)).json()["can_send"]
    assert client.post("/api/bx/reply/lead/3001/send", json={"text": "x"}, headers=hdr(6000)).status_code == 409
    monkeypatch.setattr(settings, "bitrix_webhook", "https://x.bitrix24.kz/rest/1/key/")
    calls = []
    monkeypatch.setattr(bxw, "CALL", lambda m, p: calls.append((m, p)) or {"result": True})
    assert client.get("/api/bx/reply/lead/3001", headers=hdr(6000)).json()["can_send"]
    assert client.post("/api/bx/reply/lead/3001/send", json={"text": "Здравствуйте! В каком городе объект?"}, headers=hdr(6000)).json()["ok"]
    assert calls == [("imopenlines.crm.message.add", {"CRM_ENTITY_TYPE": "lead", "CRM_ENTITY": 3001, "USER_ID": 4565,
                                                       "CHAT_ID": 2411, "MESSAGE": "Здравствуйте! В каком городе объект?"})]
    # Битрикс отказал — понятная ошибка, ничего не «отправлено»
    monkeypatch.setattr(bxw, "CALL", lambda m, p: (_ for _ in ()).throw(RuntimeError("insufficient_scope")))
    r = client.post("/api/bx/reply/lead/3001/send", json={"text": "привет"}, headers=hdr(6000))
    assert r.status_code == 502 and "Скопируйте" in r.json()["detail"]
    monkeypatch.setattr(settings, "reply_send", False)
    assert not client.get("/api/bx/reply/lead/3001?fresh=1", headers=hdr(6000)).json()["can_send"]


def test_handover_and_no_chat(client, monkeypatch):
    setup(client, monkeypatch, hist([("4565", "Здравствуйте!", 60), ("1717", "Дадите скидку? И договор пришлите", 5)]))
    r = client.get("/api/bx/reply/lead/3001", headers=hdr(6000)).json()
    assert r["handover"] and r["text"] == ""   # скидку и договор МОП решает сам
    replydraft._cache.clear()
    bx._cache.clear()
    monkeypatch.setattr(bx, "READ", lambda m, p: {"result": {**LEAD}} if m == "crm.lead.get" else {"result": []})
    r = client.get("/api/bx/reply/lead/3001", headers=hdr(6000)).json()
    assert not r["chat"] and not r["can_send"] and r["text"].startswith("Здравствуйте, Дана! Это Ануар")


def test_deal_known_facts(client, monkeypatch):
    setup(client, monkeypatch, hist([("1717", "Здравствуйте! Когда сможете начать?", 15)]))
    deal = {"ID": "1601", "ASSIGNED_BY_ID": "4565", bx.CITY: "12077", bx.AREA: "25", bx.SERVICE: "19285"}
    real = bx.READ

    def read(m, p):
        if m == "crm.deal.get":
            return {"result": deal}
        if m == "crm.deal.fields":
            return {"result": {bx.CITY: {"items": [{"ID": "12077", "VALUE": "KZ, Астана"}]},
                               bx.SERVICE: {"items": [{"ID": "19285", "VALUE": "Роспись стен"}]}}}
        return real(m, p)
    monkeypatch.setattr(bx, "READ", read)
    bx._cache.clear()
    r = client.get("/api/bx/reply/deal/1601", headers=hdr(6000)).json()
    # город, услуга и площадь есть в сделке — не спрашиваем, следующий вопрос скрипта — срок
    assert "К какому сроку" in r["text"] and "В каком городе" not in r["text"] and r["can_send"] is False


def test_old_client_cancel_reads_whole_chat(client, monkeypatch):
    """Скрин HEAD 30.11 (сделка 1733): в последнем диалоге только «заказчик отменил проект», раньше — расчёт и «думаем».
    Было: «Здравствуйте, Alex! Это Raman, ARTGAME. К какому сроку нужно?». Стало: по смыслу + «Закрыть неуспешно»."""
    ago = lambda d: (NOW - timedelta(days=d)).isoformat()   # noqa: E731
    dialog = {"messages": [
        {"id": 10, "author_id": 1717, "date": ago(17), "text": "Здравствуйте, вы занимаетесь муралами? 600 м2, сколько будет стоить?", "params": {}},
        {"id": 11, "author_id": 1717, "date": ago(14), "text": "=== Исходящее сообщение, автор: Битрикс24 (Минкеев Ануар) ===\nПо стоимости выходит 7.2 млн с НДС", "params": {}},
        {"id": 12, "author_id": 1717, "date": ago(11), "text": "Добрый день, ещё пока думаем, стены ещё не готовы", "params": {}},
        {"id": 13, "author_id": 4565, "date": ago(1), "text": "Добрый день! Есть новости для нас?", "params": {}}],
        "users": [{"id": 1717, "connector": True, "type": "extranet"}, {"id": 4565, "connector": False}], "files": []}
    setup(client, monkeypatch, hist([("1717", "Здравствуйте, заказчик отменил проект", 5)]), dialog=dialog)
    deal = {"ID": "1733", "ASSIGNED_BY_ID": "4565", "STAGE_ID": "NEW", "OPPORTUNITY": "0"}
    real = bx.READ
    monkeypatch.setattr(bx, "READ", lambda m, p: {"result": deal} if m == "crm.deal.get" else
                        {"result": {}} if m == "crm.deal.fields" else real(m, p))
    bx._cache.clear()
    r = client.get("/api/bx/reply/deal/1733", headers=hdr(6000)).json()
    assert r["intent"] == "lost" and r["lose"] and r["reason"] == "postponed" and r["label"] == "Клиент отказывается"
    assert "жаль" in r["text"] and "Это Ануар" not in r["text"] and "К какому сроку" not in r["text"]
    assert r["said"] == "Здравствуйте, заказчик отменил проект"
