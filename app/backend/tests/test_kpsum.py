"""Сумма КП в сделку сама (HEAD 04.12: сделка 1223 — файл КП есть, сумма 0)."""
from artgame import bx, bxw, kpsum
from artgame.config import settings
from conftest import hdr
from test_bx import DEALS, bxc, fake  # noqa: F401


def test_sum_from_kp_file_and_agree(bxc, monkeypatch):
    c, ids = bxc
    c.post(f"/api/people/{ids[6000]}", json={"bitrix_user_id": 4565}, headers=hdr(1000))
    monkeypatch.setattr(settings, "bitrix_webhook", "https://x.bitrix24.kz/rest/1/key/")
    calls = []

    def fake_call(method, params):
        calls.append((method, params))
        if method == "crm.item.get":
            return {"result": {"item": {"id": 1601, bxw.F_KP: [{"id": 7, "urlMachine": "https://x/kp7"}, {"id": 9, "urlMachine": "https://x/kp9"}]}}}
        if method == "crm.deal.update":
            DEALS["1601"].update({k: v for k, v in params["fields"].items() if not isinstance(v, (dict, list))})
        return {"result": True}
    monkeypatch.setattr(bxw, "CALL", fake_call)
    monkeypatch.setitem(DEALS, "1601", dict(DEALS["1601"]))
    for k, v in {"OPPORTUNITY": "0.00", bxw.F_KP: [{"id": 9}], "ASSIGNED_BY_ID": "4565"}.items():
        monkeypatch.setitem(DEALS["1601"], k, v)
    bx._cache.clear()
    got = []
    monkeypatch.setattr(kpsum, "DOWNLOAD", lambda f: got.append(f["urlMachine"]) or b"%PDF-1.4")
    monkeypatch.setattr(settings, "anthropic_key", "k")
    monkeypatch.setattr(kpsum.doccheck, "read", lambda data, mime: ({"total": 1310000}, "ai", ""))
    assert 1601 in kpsum.candidates()
    # робот сам НЕ пишет (HEAD 04.12) — только предложение на Пульт
    assert kpsum.propose(1601) == {"asked": True, "total": 1310000}
    assert got == ["https://x/kp9"]   # последний файл КП
    assert not any(m == "crm.deal.update" for m, _ in calls)
    assert kpsum.propose(1601)["asked"] is False   # тот же файл — второй раз не спрашиваем
    pulse = c.get("/api/head/pulse", headers=hdr(1000)).json()
    ask = pulse["kp_sums"][0]
    assert ask["deal_id"] == 1601 and ask["total"] == 1310000
    # МОП решать не может
    assert c.post("/api/head/kp-sum/1601", json={"action": "write"}, headers=hdr(6000)).status_code == 403
    # HEAD: своя сумма
    r = c.post("/api/head/kp-sum/1601", json={"action": "write", "total": 1200000}, headers=hdr(1000))
    assert r.status_code == 200, r.text
    upd = next(p for m, p in calls if m == "crm.deal.update")["fields"]
    assert upd == {"OPPORTUNITY": 1200000, "IS_MANUAL_OPPORTUNITY": "Y"}
    assert any(m == "crm.timeline.comment.add" and "утвердил HEAD (в файле КП было 1 310 000 ₸)" in p["fields"]["COMMENT"] for m, p in calls)
    assert c.get("/api/head/pulse", headers=hdr(1000)).json()["kp_sums"] == []
    assert c.post("/api/head/kp-sum/1601", json={"action": "skip"}, headers=hdr(1000)).status_code == 404
    # сумма уже есть — не спрашиваем
    assert kpsum.propose(1601) == {"asked": False, "why": "сумма в сделке уже есть"}
