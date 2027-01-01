"""HEAD 28.11: рубрика «Отдел продаж» на Пульте — провалы, ждут ответа, не заполнено, по МОП, причины потерь."""
import json
from datetime import datetime, timedelta, timezone

from artgame import bx, leads, mophints, salesdesk
from conftest import hdr

NOW = datetime.now(timezone.utc)
ago = lambda h: (NOW - timedelta(hours=h)).isoformat()  # noqa: E731


def deal(i, stage="PREPARATION", mgr="Ануар Минкеев", **kw):
    d = {"id": i, "title": f"{i} · Кафе — Астана", "stage": stage, "stage_name": stage, "category": 0, "sum": 100000, "area": 10,
         "city": "Астана", "object": "Кафе", "kind": "Кафе", "price": "calc", "has_kp": True, "paid": 0, "start": "", "end": "",
         "created": ago(24 * 10), "manager": mgr, "manager_id": 4565}
    d.update(kw)
    return d


def test_missing_by_stage():
    assert salesdesk.missing(deal(1, has_kp=False, object=""), 2) == ["объект", "КП"]
    assert salesdesk.missing(deal(2, stage="NEW", created=ago(5), object=""), 2) == []          # новая — МОП ещё собирает
    assert salesdesk.missing(deal(3, stage="UC_AV00QK"), 2) == ["оплата", "старт работ", "срок сдачи"]
    assert salesdesk.missing(deal(4, category=13, object=""), 2) == []                         # воронка дизайна не считается


def test_sales_desk(client, monkeypatch, tmp_path):
    deals = [deal(1745, has_kp=False), deal(1749), deal(1738, mgr="Анна Тарапата")]
    monkeypatch.setattr(bx, "my_deals", lambda p, fresh=False, manager=None: {"deals": deals})
    monkeypatch.setattr(leads, "my_leads", lambda p, fresh=False: {"leads": [{"id": 6505, "manager": "Анна Тарапата"}]})
    q = {"hot": [
        {"entity": "deal", "id": 1749, "title": "1749 · Кафе", "why": "клиент ждёт ответа в WhatsApp 26 ч", "action": "chat", "since": ago(26)},
        {"entity": "lead", "id": 6505, "title": "Мади", "why": "новый лид без ответа 2 ч", "action": "call", "since": ago(2)},
        {"entity": "deal", "id": 1738, "title": "1738 · Кафе", "why": "пора вернуться: пришлю КП", "due": (NOW - timedelta(days=3)).date().isoformat()},
    ], "today": [{"entity": "deal", "id": 1745, "title": "1745", "why": "КП без ответа 3 дн.", "action": "call"}], "later": []}
    monkeypatch.setattr(bx, "today", lambda p, fresh=False: {"queue": q})
    monkeypatch.setattr(bx, "users", lambda: [{"id": 4565, "name": "Ануар Минкеев"}, {"id": 15, "name": "Анна Тарапата"}])
    monkeypatch.setattr(bx, "_vals", lambda: {})
    monkeypatch.setattr(bx, "read_all", lambda m, params, fresh=False: [
        {"ID": "1663", "TITLE": "1663 · Гараж", "OPPORTUNITY": "200000", "ASSIGNED_BY_ID": "4565", "MOVED_TIME": "2026-11-16"},
        {"ID": "1673", "TITLE": "1673 · Гараж", "OPPORTUNITY": "300000", "ASSIGNED_BY_ID": "15", "MOVED_TIME": "2026-11-17"}])
    (tmp_path / "LOST-REVIEW-20261128.json").write_text(json.dumps([
        {"deal_id": 1663, "cause": "mop", "quote": "Уже нет, нашли уже", "note": "ответ через 5 дней"},
        {"deal_id": 1673, "cause": "price", "quote": "Дороговато"}, {"deal_id": 1, "cause": "мусор"}]), encoding="utf-8")
    monkeypatch.setattr(mophints, "_dir", lambda: str(tmp_path))
    client.post("/api/register", json={"full_name": "HEAD"}, headers=hdr(1000))
    r = client.get("/api/head/sales", headers=hdr(1000)).json()
    assert [(x["id"], x["tag"], x["mop"]) for x in r["fail"]] == [(1749, "продажи", "Ануар Минкеев"), (1738, "продажи", "Анна Тарапата")]
    assert "не вернулся" in r["fail"][1]["text"] and r["fail"][1]["side"] == "пришлю КП"
    assert [(x["entity"], x["id"], x["mop"]) for x in r["wait"]] == [("lead", 6505, "Анна Тарапата"), ("deal", 1745, "Ануар Минкеев")]
    assert [(x["id"], x["text"]) for x in r["empty"]] == [(1745, "нет: КП")]
    lost = {x["id"]: x for x in r["lost"]}
    assert lost[1663]["cause"] == "mop" and lost[1663]["by"] == "bot" and "разбор с МОП (Ануар)" in lost[1663]["action"]
    assert r["lost"][0]["id"] == 1663 and r["causes"] == {"mop": 1, "design": 0, "price": 1, "client": 0}
    an = next(m for m in r["mops"] if m["name"] == "Ануар Минкеев")
    assert (an["fail"], an["wait"], an["empty"], an["lost_mop"]) == (1, 1, 1, 1)
    # HEAD меняет причину: цитата бота остаётся, метка «вы подтвердили»
    assert client.post("/api/head/sales/lost/1663", json={"cause": "client"}, headers=hdr(1000)).json() == {"ok": True}
    assert client.post("/api/head/sales/lost/1663", json={"cause": "x"}, headers=hdr(1000)).status_code == 400
    r = client.get("/api/head/sales", headers=hdr(1000)).json()
    x = next(x for x in r["lost"] if x["id"] == 1663)
    assert (x["cause"], x["by"], x["quote"]) == ("client", "head", "Уже нет, нашли уже") and "action" not in x
