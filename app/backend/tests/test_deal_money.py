"""Итоги оплат сделки считает приложение (HEAD 10.11): «Поступило», «Долг», «Упущено» — по журналу денег, а не роботом FIN03.
Формулы сверены с тем, что FIN03 записал в 321 сделку (10.11): поступило = сумма поступлений, долг = сумма − поступило,
у проигранных долг 0 и остаток в «Упущено», без НДС = сумма / 1,16."""
from artgame import bx, bxw, db, deal_money as dm, fin_bx
from artgame.config import settings
from conftest import hdr
from test_finance import YM, setup, uid

A1, D1 = "UF_CRM_ARTGAME_FIN03_PAY1_AMOUNT", "UF_CRM_ARTGAME_FIN03_PAY1_DATE"
A2, D2 = "UF_CRM_ARTGAME_FIN03_PAY2_AMOUNT", "UF_CRM_ARTGAME_FIN03_PAY2_DATE"
REC, DEBT, LOST, NET, VAT = (dm.F[k] for k in ("received", "debt", "lost", "net", "vat"))


def deal(i, stage="UC_AV00QK", sem="P", opp=0, created="2026-11-02T10:00:00+03:00", moved="2026-11-02T10:00:00+03:00", **f):
    return {"ID": str(i), "TITLE": f"Сделка {i}", "CATEGORY_ID": "0", "STAGE_ID": stage, "STAGE_SEMANTIC_ID": sem,
            "OPPORTUNITY": f"{opp:.2f}", "CURRENCY_ID": "KZT", "DATE_CREATE": created, "MOVED_TIME": moved, **f}


def test_formulas_like_fin03():
    # Айболит 10.11: 800 000 внесено без даты, FIN03 стоял — «Поступило» пустое, долг старый
    d = deal(1347, opp=1_600_000, **{A1: "800000|KZT", D1: "", DEBT: "800000|KZT"})
    t = dm.target(d, None, 16)
    assert t["received"] == 800_000 and t["debt"] == 800_000 and t["lost"] == 0 and t["overpaid"] == 0
    assert t["net"] == 1379310.34 and t["vat"] == 220689.66          # как у FIN03: round(сумма / 1,16, 2)
    assert dm.managed(d, None) and dm.changes(d, t) == {"received": 800_000, "net": 1379310.34, "vat": 220689.66}
    # проиграна 09.11 без оплат: долг 0, остаток — «Упущено»
    d = deal(1305, stage="APOLOGY", sem="F", opp=480_000, moved="2026-11-09T12:45:00+03:00")
    assert dm.managed(d, None) and dm.changes(d, dm.target(d, None, 16)) == {"lost": 480_000, "net": 413793.1, "vat": 66206.9}
    # старая выигранная сделка без поступлений, которую FIN03 не вёл: не трогаем — иначе ложный долг
    old = deal(181, stage="WON", sem="S", opp=952_000, created="2025-10-23T10:00:00+03:00", moved="2025-11-07T10:00:00+03:00")
    assert not dm.managed(old, None)
    # FIN03 уже вёл сделку: ведём и мы; «без НДС» у старой сделки без этого поля не заводим
    old[REC], old[DEBT] = "0|KZT", "952000|KZT"
    assert dm.managed(old, None) and dm.changes(old, dm.target(old, None, 16)) == {}
    # «Поступило» вбито руками без поступления — возвращается к журналу, долг снова виден
    d = deal(1611, stage="WON", sem="S", opp=110_000, **{REC: "110000|KZT", DEBT: "0|KZT", NET: "94827.59|KZT", VAT: "15172.41|KZT"})
    assert dm.changes(d, dm.target(d, None, 16)) == {"received": 0, "debt": 110_000}
    # переплата и два поступления
    d = deal(963, stage="WON", sem="S", opp=150_000, **{A1: "150000|KZT", D1: "2026-03-01", A2: "130000|KZT", D2: "2026-04-01"})
    t = dm.target(d, None, 16)
    assert t["received"] == 280_000 and t["debt"] == 0 and t["overpaid"] == 130_000
    assert dm._money_str(1379310.34, "KZT") == "1379310.34|KZT" and dm._money_str(150000.0, "") == "150000|KZT"


def test_ledger_is_the_source(client, monkeypatch):
    """Журнал — источник: поступление из сделки + наличные HEAD; отмена HEAD сразу убирает деньги из итога; запись только
    изменённых полей и только при ARTGAME_PAY_PUSH; повторный проход ничего не пишет."""
    setup(client, monkeypatch)
    deals = {831: deal(831, opp=1_000_000, **{A1: "300000|KZT", D1: "2026-11-03T03:00:00+05:00", REC: "300000|KZT", DEBT: "700000|KZT"}),
             900: deal(900, stage="LOSE", sem="F", opp=200_000, moved="2026-11-05T10:00:00+03:00")}

    def read(method, params, fresh=False, **k):
        assert method == "crm.deal.list"
        return {"result": [dict(d) for d in deals.values()]}

    def read_all(method, params, fresh=False, **k):
        ids = (params.get("filter") or {}).get("ID")
        return [dict(d) for i, d in deals.items() if ids is None or i in [int(x) for x in ids]]

    monkeypatch.setattr(bx, "read", read)
    monkeypatch.setattr(bx, "read_all", read_all)
    wrote = []

    def call(method, params):
        assert method == "crm.deal.update"
        wrote.append((params["id"], params["fields"]))
        deals[params["id"]].update(params["fields"])   # Битрикс принял
        return {"result": True}

    monkeypatch.setattr(bxw, "CALL", call)
    monkeypatch.setattr(settings, "bitrix_webhook", "https://bx.example/rest/1/x/")
    monkeypatch.setattr(dm, "PAUSE", 0)
    with db.pool.connection() as conn, conn.transaction():
        assert fin_bx.import_payments(conn)["added"] == 1   # поступление 1 сделки 831 — в журнал
    # HEAD принял наличными ещё 200 000 по сделке 831
    cash = client.post("/api/fin/ledger", json={"client_uid": uid(), "op_date": "2026-11-06", "account": "cash", "amount": 200000,
                                                "article": "client_payment", "deal_id": 831}, headers=hdr(1000)).json()
    assert cash["deal_id"] == 831

    # запись выключена: только сверка
    chk = client.get("/api/fin/deal-money", headers=hdr(1000)).json()
    assert chk["push"] is False and {r["id"] for r in chk["rows"]} == {831, 900}
    r831 = next(r for r in chk["rows"] if r["id"] == 831)["fields"]
    assert r831["Поступило"] == {"bitrix": 300000, "app": 500000} and r831["Долг"] == {"bitrix": 700000, "app": 500000}
    with db.pool.connection() as conn:
        assert dm.push(conn)["written"] == 0 and not wrote
    assert client.get("/api/fin/deal-money", headers=hdr(6000)).status_code == 403   # сверку видит только HEAD

    monkeypatch.setattr(settings, "pay_push", True)
    with db.pool.connection() as conn:
        out = dm.push(conn)
    assert out["written"] == 2 and not out["errors"]
    got = dict(wrote)
    assert got[831][REC] == "500000|KZT" and got[831][DEBT] == "500000|KZT"
    assert got[900][LOST] == "200000|KZT" and DEBT not in got[900]
    wrote.clear()
    with db.pool.connection() as conn:
        assert dm.push(conn)["diff"] == 0 and not wrote   # всё совпало — ничего не пишем
        log = conn.execute("SELECT data FROM audit_log WHERE action='deal_money_push' AND entity_id='831'").fetchone()["data"]
    assert log["bx"] == "ok" and log["fields"]["Поступило"] == [300000, 500000]

    # HEAD отменил наличные — итог сделки обновляется сразу (фоном после ответа), без таймера
    assert client.post(f"/api/fin/ledger/{cash['id']}/cancel", headers=hdr(1000)).json()["ok"]
    assert wrote == [(831, {REC: "300000|KZT", DEBT: "700000|KZT"})]
    # HEAD отменил и поступление из сделки: из поля сделки оно обратно не считается
    wrote.clear()
    with db.pool.connection() as conn:
        row = conn.execute("SELECT id FROM fin_ledger WHERE source='bitrix' AND deal_id=831 AND status='active'").fetchone()
    client.post(f"/api/fin/ledger/{row['id']}/cancel", headers=hdr(1000))
    assert wrote == [(831, {REC: "0|KZT", DEBT: "1000000|KZT"})]
    # ручная правка «Поступило» в Битриксе возвращается к журналу на следующем проходе
    wrote.clear()
    deals[831][REC] = "1000000|KZT"
    with db.pool.connection() as conn:
        assert dm.push(conn)["written"] == 1
    assert wrote == [(831, {REC: "0|KZT"})]


def test_card_and_lock_follow_ledger(client, monkeypatch):
    """Карточка и замок «Аванс поступил» видят оплату из журнала, даже когда поле FIN03 в сделке пустое."""
    setup(client, monkeypatch)
    d = deal(1347, opp=1_600_000, **{DEBT: "800000|KZT"})
    assert dm.card(d)["received"] == 0
    client.post("/api/fin/ledger", json={"client_uid": uid(), "op_date": "2026-11-10", "account": "kaspi", "amount": 800000,
                                         "article": "client_payment", "deal_id": 1347}, headers=hdr(1000))
    c = dm.card(d)
    assert c["received"] == 800_000 and c["debt"] == 800_000
    led = [x for x in client.get("/api/fin/ledger", params={"ym": YM}, headers=hdr(1000)).json() if x["deal_id"] == 1347]
    assert len(led) == 1


def test_mop_enters_payment_with_receipt(client, monkeypatch):
    """«Внести оплату» (HEAD 10.11): МОП в своей сделке — сумма, дата, счёт, фото чека; чек — в «Приходы чеки» сделки,
    оплата сразу в «Поступило» со статусом «на сверке»; HEAD ✓ сверяет, ✕ отменяет; повтор из офлайн-очереди не задваивает."""
    from datetime import date, timedelta

    from artgame import drive
    from test_finance import JPG
    ids = setup(client, monkeypatch)
    client.post(f"/api/people/{ids[6000]}", json={"bitrix_user_id": 4565}, headers=hdr(1000))
    deals = {"1347": {**deal(1347, opp=1_600_000), "ASSIGNED_BY_ID": "4565"},
             "1400": {**deal(1400, opp=500_000), "ASSIGNED_BY_ID": "4693"},
             "1647": {**deal(1647, stage="PREPARATION", opp=90_000), "ASSIGNED_BY_ID": "4565"}}
    monkeypatch.setattr(bx, "READ", lambda m, p: {"result": deals.get(str(p["id"]))} if m == "crm.deal.get" else {"result": []})
    saved = []
    monkeypatch.setattr(drive, "save_income_receipt", lambda conn, name, data, deal_id: saved.append((deal_id, name)) or "drv-income")
    today = str(dm.datetime.now(dm.TZ).date())   # дата по Алматы, как у сервера
    pay = {"client_uid": uid(), "amount": 800000, "op_date": today, "account": "kaspi", "receipt": JPG, "note": "аванс 50%"}
    r = client.post("/api/bx/deals/1347/payment", json=pay, headers=hdr(6000))
    assert r.status_code == 200, r.text
    row = r.json()["row"]
    assert row["source"] == "app" and row["article_code"] == "client_payment" and row["checked_at"] is None and row["receipt_url"]
    assert r.json()["pay"]["received"] == 800_000 and r.json()["pay"]["debt"] == 800_000 and r.json()["pay"]["on_check"] == 800_000
    assert saved == [(1347, f"{today} приход 800000 Сделка 1347")]
    assert client.post("/api/bx/deals/1347/payment", json=pay, headers=hdr(6000)).json()["row"]["id"] == row["id"]   # повтор очереди
    # чужая сделка, будущая дата, счёт «История», без чека — нельзя
    assert client.post("/api/bx/deals/1400/payment", json={**pay, "client_uid": uid()}, headers=hdr(6000)).status_code == 403
    tomorrow = str(dm.datetime.now(dm.TZ).date() + timedelta(days=1))
    assert client.post("/api/bx/deals/1347/payment", json={**pay, "client_uid": uid(), "op_date": tomorrow}, headers=hdr(6000)).status_code == 400
    assert client.post("/api/bx/deals/1347/payment", json={**pay, "client_uid": uid(), "account": "hist"}, headers=hdr(6000)).status_code == 400
    assert client.post("/api/bx/deals/1347/payment", json={**pay, "client_uid": uid(), "receipt": ""}, headers=hdr(6000)).status_code == 422
    # вторая сделка; воронки «Дизайн РК» больше нет (HEAD 01.12) — статья всегда «Оплата клиента»
    r = client.post("/api/bx/deals/1647/payment", json={**pay, "client_uid": uid(), "amount": 90000}, headers=hdr(6000))
    assert r.json()["row"]["article_code"] == "client_payment"
    # замок «Аванс поступил» открыт по журналу
    from artgame import fill
    st = fill.state(deals["1347"], {"stage": "UC_AV00QK", "pay": dm.card(deals["1347"])}, None)
    assert next(x for x in st["items"] if x["key"] == "paid")["ok"]

    # HEAD: две оплаты на сверке, в Пульте тоже
    chk = client.get("/api/fin/payments/check", headers=hdr(1000)).json()
    assert [x["deal_id"] for x in chk] == [1347, 1647] and chk[0]["author"] == "P6000" and chk[0]["receipt_url"]
    pulse = client.get("/api/head/pulse", headers=hdr(1000)).json()["review"]
    assert pulse["payments"] == 2 and pulse["payments_sum"] == 890_000
    assert client.get("/api/fin/payments/check", headers=hdr(6000)).status_code == 403
    assert client.post(f"/api/fin/ledger/{row['id']}/check", headers=hdr(1000)).json()["ok"]
    assert client.post(f"/api/fin/ledger/{row['id']}/check", headers=hdr(1000)).status_code == 409
    second = chk[1]["id"]
    assert client.post(f"/api/fin/ledger/{second}/cancel", headers=hdr(1000)).json()["ok"]   # ✕ — ошибочная
    assert client.get("/api/fin/payments/check", headers=hdr(1000)).json() == []
    assert dm.card(deals["1647"])["received"] == 0
    # оплату, которую внёс сам HEAD, сверять не нужно
    r = client.post("/api/bx/deals/1400/payment", json={**pay, "client_uid": uid(), "amount": 250000}, headers=hdr(1000)).json()
    assert r["row"]["checked_at"] and client.get("/api/fin/payments/check", headers=hdr(1000)).json() == []
    items = dm.card(deals["1347"])["items"]
    assert len(items) == 1 and items[0]["on_check"] is False and items[0]["account_title"]


def test_count_only_after_check(client, monkeypatch):
    """Если HEAD выберет «считать после ✓»: оплата МОП не входит в «Поступило», пока HEAD её не сверил."""
    ids = setup(client, monkeypatch)
    from artgame import drive
    from test_finance import JPG
    from datetime import date
    client.post(f"/api/people/{ids[6000]}", json={"bitrix_user_id": 4565}, headers=hdr(1000))
    d = {**deal(1347, opp=1_600_000), "ASSIGNED_BY_ID": "4565"}
    monkeypatch.setattr(bx, "READ", lambda m, p: {"result": d})
    monkeypatch.setattr(drive, "save_income_receipt", lambda *a: "drv")
    monkeypatch.setattr(dm, "COUNT_UNCHECKED", False)
    row = client.post("/api/bx/deals/1347/payment", json={"client_uid": uid(), "amount": 800000, "op_date": str(date.today()),
                                                          "account": "cash", "receipt": JPG}, headers=hdr(6000)).json()["row"]
    assert dm.card(d)["received"] == 0 and dm.card(d)["on_check"] == 800_000
    client.post(f"/api/fin/ledger/{row['id']}/check", headers=hdr(1000))
    assert dm.card(d)["received"] == 800_000


def test_payments_desk_and_history(client, monkeypatch):
    """«Вносит оплаты клиентов» (HEAD 10.11, Анна): галочка в «Команде» → вкладка «Оплаты», любая сделка по номеру или
    названию, с фото чека; без галочки нельзя. Оплата до 01.11.2026 — в счёт «История»: долг сделки уменьшает, деньги ноября нет."""
    from datetime import date

    from artgame import drive
    from test_finance import JPG
    ids = setup(client, monkeypatch)
    deals = {"1579": {**deal(1579, stage="WON", sem="S", opp=300_000), "TITLE": "1579 · ДЕТСКАЯ ПЛОЩАДКА — АСТАНА", "ASSIGNED_BY_ID": "4565"},
             "1611": {**deal(1611, stage="WON", sem="S", opp=110_000), "TITLE": "1611 · УЙДОМДОНЕР — АСТАНА", "ASSIGNED_BY_ID": "4565"},
             "1631": {**deal(1631, stage="FINAL_INVOICE", opp=500_000), "TITLE": "1631 · THE RIBS — АСТАНА", "ASSIGNED_BY_ID": "4565"}}

    def read(m, p):
        if m == "crm.deal.get":
            return {"result": deals.get(str(p["id"]))}
        if m == "crm.deal.list":
            f = p["filter"]
            return {"result": [d for d in deals.values() if ("ID" not in f or int(d["ID"]) in f["ID"])
                               and ("STAGE_ID" not in f or d["STAGE_ID"] in f["STAGE_ID"])
                               and ("%TITLE" not in f or f["%TITLE"].lower() in d["TITLE"].lower())]}
        return {"result": []}
    monkeypatch.setattr(bx, "READ", read)
    monkeypatch.setattr(bx, "stages", lambda: {"WON": {"name": "Сделка успешна", "semantic": "success"}, "FINAL_INVOICE": {"name": "Отправка счета/договора", "semantic": "process"}})
    monkeypatch.setattr(bx, "users", lambda: [{"id": 4565, "name": "Ануар Минкеев"}])
    monkeypatch.setattr(drive, "save_income_receipt", lambda *a: "drv")
    anna = ids[3000]   # Главный художник, вносит оплаты по всем сделкам
    pay = {"client_uid": uid(), "amount": 300000, "op_date": "2026-10-20", "account": "kaspi", "receipt": JPG}
    # без галочки — ни поиска, ни оплаты
    assert client.get("/api/pay/deals?q=1579", headers=hdr(3000)).status_code == 403
    assert client.post("/api/bx/deals/1579/payment", json=pay, headers=hdr(3000)).status_code == 403
    assert client.post(f"/api/people/{anna}", json={"pays": True}, headers=hdr(1000)).json()["pays"] is True
    assert [x["pays"] for x in client.get("/api/people", headers=hdr(1000)).json() if x["id"] == anna] == [True]
    found = client.get("/api/pay/deals?q=площадка", headers=hdr(3000)).json()
    assert [(x["id"], x["stage_name"], x["sum"], x["manager"]) for x in found] == [(1579, "Сделка успешна", 300000, "Ануар Минкеев")]
    assert [x["id"] for x in client.get("/api/pay/deals?q=1611", headers=hdr(3000)).json()] == [1611]
    assert client.get("/api/pay/deals?q=а", headers=hdr(3000)).json() == []   # одна буква — не ищем
    d = client.get("/api/pay/deals/1579", headers=hdr(3000)).json()
    assert d["title"].startswith("1579") and d["pay"]["received"] == 0 and d["pay"]["debt"] == 300_000
    # октябрьская оплата (нашли задним числом): счёт «История», долг сделки закрыт, HEAD сверяет
    r = client.post("/api/bx/deals/1579/payment", json=pay, headers=hdr(3000)).json()
    assert r["row"]["account_code"] == "hist" and r["row"]["period"] == "2026-10" and "до ноября" in r["row"]["note"]
    assert r["pay"]["received"] == 300_000 and r["pay"]["debt"] == 0
    assert [x["deal_id"] for x in client.get("/api/fin/payments/check", headers=hdr(1000)).json()] == [1579]
    # ноябрьская — на выбранный счёт; «История» на ноябрь не выбрать; раньше 2025 года — нельзя
    r = client.post("/api/bx/deals/1611/payment", json={**pay, "client_uid": uid(), "amount": 110000, "op_date": str(date.today()),
                                                        "account": "cash"}, headers=hdr(3000)).json()
    assert r["row"]["account_code"] == "cash" and r["pay"]["debt"] == 0
    assert client.post("/api/bx/deals/1611/payment", json={**pay, "client_uid": uid(), "op_date": str(date.today()), "account": "hist"},
                       headers=hdr(3000)).status_code == 400
    assert client.post("/api/bx/deals/1611/payment", json={**pay, "client_uid": uid(), "op_date": "2024-12-31"}, headers=hdr(3000)).status_code == 400
    # «Ждём оплату» (HEAD 28.11): со счётом и дальше, где по журналу долг; Анна без Битрикса видит всех; «Мои оплаты» — со статусом
    w = client.get("/api/pay/waiting", headers=hdr(3000)).json()
    assert w["all"] and [(x["id"], x["debt"], x["manager"]) for x in w["items"]] == [(1631, 500_000, "Ануар Минкеев")] and w["debt"] == 500_000
    mine = client.get("/api/pay/mine", headers=hdr(3000)).json()
    assert [(x["deal_id"], x["state"]) for x in mine] == [(1611, "check"), (1579, "check")] and mine[0]["title"].startswith("1611")
    assert client.get("/api/pay/waiting", headers=hdr(6000)).status_code == 403   # МОП без галочки — свои долги в «Сделках»
    # галочку сняли — снова нельзя; у МОП без галочки поиска «Оплаты» нет (свои сделки — в «Сделках»)
    client.post(f"/api/people/{anna}", json={"pays": False}, headers=hdr(1000))
    assert client.get("/api/pay/deals/1611", headers=hdr(3000)).status_code == 403
    assert client.get("/api/pay/deals?q=1611", headers=hdr(6000)).status_code == 403


def test_undated_slot_gets_date_and_receipt(client, monkeypatch):
    """«Дата и чек» (HEAD 10.11): Анна вносила оплаты в «Поступление 1» без даты (525, 1317, 1329, 1587). В приложении к такой
    оплате указывают дату и фото чека: она заменяет поле сделки, «Поступило» не задваивается, импорт поле больше не читает."""
    from artgame import drive
    from test_finance import JPG
    ids = setup(client, monkeypatch)
    deals = {"1317": {**deal(1317, opp=160_000, **{A1: "80000|KZT", D1: "", REC: "0|KZT", DEBT: "160000|KZT"}),
                      "TITLE": "1317 · КИБЕРКЛУБ CYBORG — ШЫМКЕНТ", "ASSIGNED_BY_ID": "4565"},
             "1329": {**deal(1329, stage="WON", sem="S", opp=250_000, **{A1: "250000|KZT", D1: ""}),
                      "TITLE": "1329 · КОРЕЙСКИЙ МАГАЗИН РАМИ — АСТАНА", "ASSIGNED_BY_ID": "4565"},
             "1277": {**deal(1277, opp=300_000, **{A1: "150000|KZT", D1: "2026-10-20"}), "ASSIGNED_BY_ID": "4565"}}
    monkeypatch.setattr(bx, "READ", lambda m, p: {"result": deals.get(str(p["id"]))} if m == "crm.deal.get" else {"result": []})
    monkeypatch.setattr(bx, "read_all", lambda m, p, fresh=False, **k: [dict(d) for d in deals.values()])
    monkeypatch.setattr(drive, "save_income_receipt", lambda *a: "drv")
    client.post(f"/api/people/{ids[3000]}", json={"pays": True}, headers=hdr(1000))
    with db.pool.connection() as conn, conn.transaction():
        assert fin_bx.import_payments(conn)["added"] == 1   # открытая 1317: без даты — днём, когда импорт увидел; закрытая 1329 — нет
    c = dm.card(deals["1317"])
    assert c["received"] == 80_000 and [(x["source"], x["slot"]) for x in c["items"]] == [("bitrix", 1)] and c["history"] == []
    c = dm.card(deals["1329"])
    assert c["received"] == 250_000 and c["debt"] == 0 and c["history"] == [{"n": 1, "slot": 1, "date": "", "amount": 250_000}]
    assert dm.card(deals["1277"])["history"][0]["slot"] is None   # с датой — «Дата и чек» не нужна

    pay = {"client_uid": uid(), "amount": 80000, "op_date": "2026-11-04", "account": "kaspi", "receipt": JPG, "slot": 1}
    r = client.post("/api/bx/deals/1317/payment", json=pay, headers=hdr(3000))
    assert r.status_code == 200, r.text
    row = r.json()["row"]
    assert row["source"] == "app" and row["source_ref"] == "deal:1317:pay1" and "вместо «Поступление 1» без даты" in row["note"]
    c = r.json()["pay"]
    assert c["received"] == 80_000 and c["debt"] == 80_000 and c["on_check"] == 80_000   # не 160 000
    assert [(x["source"], x["status"], x["slot"]) for x in c["items"]] == [("app", "active", None)]   # строка импорта заменена
    assert client.post("/api/bx/deals/1317/payment", json=pay, headers=hdr(3000)).json()["row"]["id"] == row["id"]   # повтор очереди
    with db.pool.connection() as conn, conn.transaction():
        assert fin_bx.import_payments(conn) == {"deals": 3, "added": 0, "changed": 0}   # поле больше не читаем
    assert dm.card(deals["1317"])["received"] == 80_000

    # закрытая сделка, оплата в октябре: «История», «Поступило» 250 000, а не 500 000
    r = client.post("/api/bx/deals/1329/payment", json={**pay, "client_uid": uid(), "amount": 250000, "op_date": "2026-10-15"},
                    headers=hdr(3000)).json()
    assert r["row"]["account_code"] == "hist" and r["pay"]["received"] == 250_000 and r["pay"]["debt"] == 0 and r["pay"]["history"] == []
    # второй раз к той же оплате, к оплате с датой, к пустому полю — нельзя
    assert client.post("/api/bx/deals/1329/payment", json={**pay, "client_uid": uid()}, headers=hdr(3000)).status_code == 409
    assert client.post("/api/bx/deals/1277/payment", json={**pay, "client_uid": uid()}, headers=hdr(3000)).status_code == 400
    assert client.post("/api/bx/deals/1317/payment", json={**pay, "client_uid": uid(), "slot": 2}, headers=hdr(3000)).status_code == 400
    # HEAD ✕: оплаты нет — и поле сделки обратно не считается
    assert client.post(f"/api/fin/ledger/{row['id']}/cancel", headers=hdr(1000)).json()["ok"]
    c = dm.card(deals["1317"])
    assert c["received"] == 0 and c["debt"] == 160_000 and not any(x["slot"] for x in c["items"]) and c["history"] == []


def test_cash_without_photo(client, monkeypatch):
    """Наличные (HEAD 10.11): оплату наличными вносят без фото чека, HEAD сверяет сам; безналичную без фото внести нельзя.
    До ноября счёт — «История», наличные — отметкой в комментарии."""
    from datetime import date

    from artgame import drive
    ids = setup(client, monkeypatch)
    client.post(f"/api/people/{ids[6000]}", json={"bitrix_user_id": 4565}, headers=hdr(1000))
    d = {**deal(1611, opp=110_000), "ASSIGNED_BY_ID": "4565"}
    monkeypatch.setattr(bx, "READ", lambda m, p: {"result": d})
    saved = []
    monkeypatch.setattr(drive, "save_income_receipt", lambda *a: saved.append(a) or "drv")
    pay = {"client_uid": uid(), "amount": 110000, "op_date": str(date.today()), "account": "kaspi"}
    assert client.post("/api/bx/deals/1611/payment", json=pay, headers=hdr(6000)).status_code == 400   # Kaspi без фото — нельзя
    r = client.post("/api/bx/deals/1611/payment", json={**pay, "account": "cash"}, headers=hdr(6000))
    assert r.status_code == 200, r.text
    row = r.json()["row"]
    assert row["account_code"] == "cash" and row["receipt_file_id"] is None and row["receipt_url"] is None and not saved
    assert r.json()["pay"]["received"] == 110_000 and r.json()["pay"]["debt"] == 0
    assert [(x["deal_id"], x["receipt_url"]) for x in client.get("/api/fin/payments/check", headers=hdr(1000)).json()] == [(1611, None)]
    # до ноября: «История», наличные — отметкой; без отметки «наличные» и без фото — нельзя
    r = client.post("/api/bx/deals/1611/payment", json={**pay, "client_uid": uid(), "amount": 5000, "op_date": "2026-10-20", "account": "hist",
                                                        "cash": True}, headers=hdr(6000)).json()
    assert r["row"]["account_code"] == "hist" and "до ноября · наличными" in r["row"]["note"]
    assert client.post("/api/bx/deals/1611/payment", json={**pay, "client_uid": uid(), "op_date": "2026-10-20", "account": "hist"},
                       headers=hdr(6000)).status_code == 400


def test_artamonov_account_until_year_end(client, monkeypatch):
    """ИП Артамонов (HEAD 11.11): временный счёт для оплат клиентов — только оплаты по дату valid_until (31.12.2026)."""
    from datetime import timedelta

    from artgame import drive
    from test_finance import JPG
    ids = setup(client, monkeypatch)
    client.post(f"/api/people/{ids[6000]}", json={"bitrix_user_id": 4565}, headers=hdr(1000))
    d = {**deal(1611, opp=110_000), "ASSIGNED_BY_ID": "4565"}
    monkeypatch.setattr(bx, "READ", lambda m, p: {"result": d})
    monkeypatch.setattr(drive, "save_income_receipt", lambda *a: "drv")
    full = client.get("/api/bx/deals/1611/full", headers=hdr(6000)).json()
    acc = {a["code"]: a for a in full["pay"]["accounts"]}
    assert acc["artamonov"]["title"] == "ИП Артамонов" and acc["artamonov"]["valid_until"] == "2026-12-31" and acc["kaspi"]["valid_until"] is None
    today = dm.datetime.now(dm.TZ).date()
    with db.pool.connection() as c:              # срок настоящего счёта уже прошёл (31.12.2026) — «последний день» ставим сегодня
        c.execute("UPDATE fin_accounts SET valid_until=%s WHERE code='artamonov'", (today,))
    pay = {"client_uid": uid(), "amount": 60000, "op_date": str(today), "account": "artamonov", "receipt": JPG}
    r = client.post("/api/bx/deals/1611/payment", json=pay, headers=hdr(6000))
    assert r.status_code == 200, r.text
    assert r.json()["row"]["account_code"] == "artamonov" and r.json()["pay"]["received"] == 60_000
    # после срока счёт для новых оплат закрыт, внесённое остаётся
    with db.pool.connection() as c:
        c.execute("UPDATE fin_accounts SET valid_until=%s WHERE code='artamonov'", (today - timedelta(days=1),))
    r = client.post("/api/bx/deals/1611/payment", json={**pay, "client_uid": uid()}, headers=hdr(6000))
    assert r.status_code == 400 and "ИП Артамонов" in r.text
    assert client.post("/api/bx/deals/1611/payment", json={**pay, "client_uid": uid(), "op_date": str(today - timedelta(days=1))},
                       headers=hdr(6000)).status_code == 200
    assert client.get("/api/bx/deals/1611/full", headers=hdr(6000)).json()["pay"]["received"] == 120_000


def test_push_holds_manual_total_without_app_payments(client, monkeypatch):
    """11.11: «Поступило», вписанное в Битриксе руками, приложение не обнуляет, пока по сделке нет ни одной оплаты в приложении
    (1557, 1579, 1611); Айболит с «Поступлением 1» без итога — пишется сразу. После оплаты в приложении итоги ведёт журнал."""
    setup(client, monkeypatch)
    deals = {1579: deal(1579, stage="WON", sem="S", opp=300_000, **{REC: "300000|KZT"}),
             1347: deal(1347, opp=1_600_000, **{A1: "800000|KZT", DEBT: "800000|KZT"})}
    monkeypatch.setattr(bx, "read", lambda m, p, fresh=False, **k: {"result": [dict(d) for d in deals.values()]})
    monkeypatch.setattr(bx, "read_all", lambda m, p, fresh=False, **k: [dict(d) for i, d in deals.items()
                                                                         if i in [int(x) for x in (p.get("filter") or {}).get("ID", deals)]])
    wrote = []

    def call(method, params):
        wrote.append((params["id"], params["fields"]))
        deals[params["id"]].update(params["fields"])
        return {"result": True}

    monkeypatch.setattr(bxw, "CALL", call)
    monkeypatch.setattr(settings, "bitrix_webhook", "https://bx.example/rest/1/x/")
    monkeypatch.setattr(settings, "pay_push", True)
    monkeypatch.setattr(dm, "PAUSE", 0)
    chk = client.get("/api/fin/deal-money", headers=hdr(1000)).json()
    assert chk["held"] == 1 and {r["id"]: r["hold"] for r in chk["rows"]} == {1347: False, 1579: True}
    with db.pool.connection() as conn:
        out = dm.push(conn)
    assert out["held"] == 1 and [i for i, _ in wrote] == [1347] and wrote[0][1][REC] == "800000|KZT"
    # Анна внесла оплату 1579 в приложении — сделку ведёт журнал: «Поступило» уже 300 000, фоном дописаны только «без НДС» и НДС
    wrote.clear()
    client.post("/api/fin/ledger", json={"client_uid": uid(), "op_date": "2026-11-06", "account": "kaspi", "amount": 300000,
                                         "article": "client_payment", "deal_id": 1579}, headers=hdr(1000))
    assert [(i, sorted(f)) for i, f in wrote] == [(1579, sorted([NET, VAT]))]
    with db.pool.connection() as conn:
        out = dm.push(conn)
    assert out["held"] == 0 and out["diff"] == 0


def test_fok_field_rows_cancelled_after_reentry(client, monkeypatch):
    """ФОК 943 (HEAD 11.11): оплаты из полей «Поступление 1–2» (21.10 — 1 276 000, 28.10 — 1 914 000) Анна внесла заново
    в приложении с чеками, строки из полей задваивали «Поступило». Миграция 048 отменяет ровно их (не удаляет): в списке оплат
    сделки их нет, итог — по оплатам с чеками, импорт истории из полей их не возвращает, чужие сделки не трогаются."""
    from datetime import date
    from pathlib import Path
    ids = setup(client, monkeypatch)
    d = deal(943, opp=9_787_500, **{A1: "1276000|KZT", D1: "2026-10-21T03:00:00+05:00", A2: "1914000|KZT", D2: "2026-10-28T03:00:00+05:00"})
    rows = [("2026-10-21", "hist", 1276000, "bitrix", "deal:943:pay1"), ("2026-10-28", "hist", 1914000, "bitrix", "deal:943:pay2"),
            ("2026-10-28", "hist", 2914000, "app", None), ("2026-11-03", "kaspi", 3000000, "app", None),
            ("2026-11-11", "kaspi", 1276000, "app", None),
            ("2026-10-21", "hist", 1276000, "bitrix", "deal:944:pay1")]   # та же сумма и дата у другой сделки
    with db.pool.connection() as conn:
        for day, acc, amount, src, ref in rows:
            conn.execute("""INSERT INTO fin_ledger (client_uid, op_date, account_code, direction, amount, article_code, period, deal_id,
                                                    source, source_ref, created_by)
                            VALUES (%s,%s,%s,'in',%s,'client_payment',%s,%s,%s,%s,%s)""",
                         (uid(), day, acc, amount, day[:7], 944 if ref == "deal:944:pay1" else 943, src, ref,
                          ids[3000] if src == "app" else None))
    before = dm.card(d)
    assert before["received"] == 10_380_000 and before["overpaid"] == 592_500 and before["debt"] == 0
    sql = (Path(__file__).parents[1] / "migrations" / "049_fok943_dubli.sql").read_text()
    with db.pool.connection() as conn:
        conn.execute(sql)
        conn.execute(sql)   # повторный прогон ничего не меняет
        st = {r["source_ref"]: r["status"] for r in conn.execute("SELECT source_ref, status FROM fin_ledger WHERE source='bitrix'").fetchall()}
        fixed = conn.execute("SELECT data FROM audit_log WHERE action='ledger_fix' ORDER BY id").fetchall()
    assert st == {"deal:943:pay1": "cancelled", "deal:943:pay2": "cancelled", "deal:944:pay1": "active"}
    assert [(x["data"]["ref"], x["data"]["amount"]) for x in fixed] == [("deal:943:pay1", 1276000), ("deal:943:pay2", 1914000)]
    c = dm.card(d)
    assert c["received"] == 7_190_000 and c["debt"] == 2_597_500 and c["overpaid"] == 0 and c["history"] == []
    assert [(x["amount"], x["source"]) for x in c["items"]] == [(1_276_000, "app"), (3_000_000, "app"), (2_914_000, "app")]
    # импорт истории из полей сделки отменённые строки не возвращает
    monkeypatch.setattr(bx, "read_all", lambda m, p, fresh=False, **k: [dict(d)])
    with db.pool.connection() as conn, conn.transaction():
        assert fin_bx.import_payments(conn, since=date(2026, 1, 1), until=fin_bx.START, ids=[943]) == {"deals": 1, "added": 0, "changed": 0}
    assert dm.card(d)["received"] == 7_190_000


def test_fok_advance_moved_to_history(client, monkeypatch):
    """ФОК 943 (HEAD 11.11 «да»): аванс 1 276 000 Анна внесла датой 11.11 на Kaspi, а пришёл он 21.10. Миграция 050 переносит
    ровно эту оплату на 21.10 в «Историю» (как оплату до ноября): итог сделки тот же, у Kaspi и в ноябре её больше нет;
    повторный прогон ничего не меняет; если таких строк не одна — ничего не трогает."""
    from pathlib import Path
    ids = setup(client, monkeypatch)
    d = deal(943, opp=9_787_500)
    note = "943 · ФОК — АТЫРАУ · внёс Анна Тарапата · Аванс"

    def add(day, acc, amount, deal_id=943):
        with db.pool.connection() as conn:
            return conn.execute("""INSERT INTO fin_ledger (client_uid, op_date, account_code, direction, amount, article_code, period, deal_id,
                                                           note, source, created_by)
                                   VALUES (%s,%s,%s,'in',%s,'client_payment',%s,%s,%s,'app',%s) RETURNING id""",
                                (uid(), day, acc, amount, day[:7], deal_id, note, ids[3000])).fetchone()["id"]
    sql = (Path(__file__).parents[1] / "migrations" / "050_fok943_avans_data.sql").read_text()
    avans = add("2026-11-11", "kaspi", 1276000)
    add("2026-10-28", "hist", 2914000)
    add("2026-11-03", "kaspi", 3000000)
    other = add("2026-11-11", "kaspi", 1276000, deal_id=944)   # та же оплата у другой сделки — не трогаем
    before = dm.card(d)
    with db.pool.connection() as conn:
        conn.execute(sql)
        conn.execute(sql)   # повторно: строки от 11.11 больше нет — пропуск
        rows = {r["id"]: r for r in conn.execute("SELECT * FROM fin_ledger").fetchall()}
        log = conn.execute("SELECT data FROM audit_log WHERE action='ledger_fix'").fetchall()
    a = rows[avans]
    assert (str(a["op_date"]), a["account_code"], a["period"], a["status"]) == ("2026-10-21", "hist", "2026-10", "active")
    assert a["note"] == "943 · ФОК — АТЫРАУ · внёс Анна Тарапата · до ноября · Аванс"
    assert (str(rows[other]["op_date"]), rows[other]["account_code"]) == ("2026-11-11", "kaspi")
    assert [x["data"]["to"] for x in log] == [["2026-10-21", "hist", "2026-10"]]
    after = dm.card(d)
    assert after["received"] == before["received"] == 7_190_000 and after["debt"] == 2_597_500
    # две одинаковые строки — непонятно, какую переносить: ничего не меняем
    add("2026-11-11", "kaspi", 1276000)
    add("2026-11-11", "kaspi", 1276000)
    with db.pool.connection() as conn:
        conn.execute(sql)
        assert conn.execute("SELECT count(*) AS n FROM fin_ledger WHERE deal_id=943 AND op_date='2026-11-11'").fetchone()["n"] == 2


def test_test_deal_out_of_money(client, monkeypatch):
    """HEAD 11.11 «1409 нужно удалить это же тест?»: тестовая сделка (в названии «ТЕСТ») в деньги приложения не идёт.
    Миграция 054 отменяет приход 50 000, который импорт 10.11 поставил ей ноябрём (поле без даты, Kaspi); импорт её больше не читает,
    итоги в неё не пишутся, оплату в неё не внести, в поиске «Оплат» её нет. Сделку, проигранную на своей стадии («Другое»,
    UC_ZK5C91), импорт считает закрытой: её поле без даты в деньги ноября не идёт. «ТЕСТО» в названии — не тест."""
    from pathlib import Path

    from artgame import drive
    from test_finance import JPG
    ids = setup(client, monkeypatch)
    t = "1409 · ТЕСТ ARTGAME — ДОКУМЕНТЫ — НЕ КЛИЕНТ — АЛМАТЫ"
    deals = {"1409": {**deal(1409, stage="UC_ZK5C91", sem="F", opp=200_000, moved="2026-11-08T10:14:05+03:00",
                             **{A1: "50000|KZT", D1: "2026-10-18T03:00:00+03:00", A2: "50000|KZT", D2: "", REC: "95000|KZT", LOST: "105000|KZT",
                                "UF_CRM_ARTGAME_FIN03_PAY3_AMOUNT": "20000|KZT", "UF_CRM_ARTGAME_FIN03_PAY3_DATE": "2026-11-09"}),
                      "TITLE": t, "ASSIGNED_BY_ID": "15"},   # «Поступление 3» с датой ноября — тоже не деньги
             "1501": {**deal(1501, stage="UC_ZK5C91", sem="F", opp=300_000, moved="2026-11-05T10:00:00+03:00", **{A1: "100000|KZT", D1: ""}),
                      "TITLE": "1501 · ПЕКАРНЯ ТЕСТО — АСТАНА", "ASSIGNED_BY_ID": "4565"}}

    def read(m, p):
        if m == "crm.deal.get":
            return {"result": deals.get(str(p["id"]))}
        f = p.get("filter") or {}
        return {"result": [dict(d) for d in deals.values() if ("ID" not in f or int(d["ID"]) in [int(x) for x in f["ID"]])
                           and ("%TITLE" not in f or f["%TITLE"].lower() in d["TITLE"].lower())]}

    monkeypatch.setattr(bx, "READ", read)
    monkeypatch.setattr(bx, "read_all", lambda m, p, fresh=False, **k: read(m, p)["result"])
    monkeypatch.setattr(bx, "stages", lambda: {})
    monkeypatch.setattr(bx, "users", lambda: [])
    monkeypatch.setattr(drive, "save_income_receipt", lambda *a: "drv")
    with db.pool.connection() as conn:   # как было на test: импорт 10.11 записал «Поступление 2» без даты приходом ноября
        row = conn.execute("""INSERT INTO fin_ledger (client_uid, op_date, account_code, direction, amount, article_code, period, deal_id,
                                                      note, source, source_ref)
                              VALUES (%s,'2026-11-10','kaspi','in',50000,'client_payment','2026-11',1409,%s,'bitrix','deal:1409:pay2')
                              RETURNING id""", (uid(), f"{t} · поступление 2 · дата не указана в сделке")).fetchone()["id"]
        other = conn.execute("""INSERT INTO fin_ledger (client_uid, op_date, account_code, direction, amount, article_code, period, deal_id,
                                                        note, source) VALUES (%s,'2026-11-10','kaspi','in',70000,'client_payment','2026-11',1410,
                                                        '1410 · КАФЕ — АСТАНА','app') RETURNING id""", (uid(),)).fetchone()["id"]
    assert [x["title"] for x in client.get("/api/fin/kpi/cash_in?ym=2026-11", headers=hdr(1000)).json()["items"]] == ["1410 · КАФЕ — АСТАНА", t]
    sql = (Path(__file__).parents[1] / "migrations" / "054_test_1409_otmena.sql").read_text()
    with db.pool.connection() as conn:
        conn.execute(sql)
        conn.execute(sql)   # повторно ничего не меняет
        st = {r["id"]: r["status"] for r in conn.execute("SELECT id, status FROM fin_ledger").fetchall()}
        log = conn.execute("SELECT entity_id, data FROM audit_log WHERE action='ledger_fix'").fetchall()
    assert st == {row: "cancelled", other: "active"}
    assert [(x["entity_id"], x["data"]["amount"], x["data"]["to"]) for x in log] == [(str(row), 50000, "cancelled")]
    assert [x["title"] for x in client.get("/api/fin/kpi/cash_in?ym=2026-11", headers=hdr(1000)).json()["items"]] == ["1410 · КАФЕ — АСТАНА"]
    # импорт: тестовую не читает, проигранную на своей стадии считает закрытой — поле без даты в ноябрь не идёт
    with db.pool.connection() as conn, conn.transaction():
        assert fin_bx.import_payments(conn) == {"deals": 2, "added": 0, "changed": 0}
        assert [x["id"] for x in dm.plan(conn)] == [1501]   # тестовая — без сверки и записи итогов
    # оплату в тестовую не внести, в поиске «Оплат» её нет
    pay = {"client_uid": uid(), "amount": 50000, "op_date": "2026-11-10", "account": "kaspi", "receipt": JPG}
    r = client.post("/api/bx/deals/1409/payment", json=pay, headers=hdr(1000))
    assert r.status_code == 400 and "Тестовая" in r.json()["detail"]
    assert client.get("/api/pay/deals/1409", headers=hdr(1000)).status_code == 400
    assert client.get("/api/pay/deals?q=1409", headers=hdr(1000)).json() == []
    assert [x["id"] for x in client.get("/api/pay/deals?q=тест", headers=hdr(1000)).json()] == [1501]   # «ТЕСТО» — живая сделка
    assert bx.is_test({"TITLE": "Тестовая сделка"}) and not bx.is_test({"TITLE": "КОНТЕСТ"}) and not bx.is_test({})


def test_closed_deal_keeps_undated_payment(client, monkeypatch):
    """Поле «Поступление» без даты импорт записал приходом (сделка была открыта); сделку потом закрыли — приход остаётся,
    «Поступило» не падает и ложного долга нет. Новое поле без даты у закрытой сделки в текущий месяц не переносим."""
    setup(client, monkeypatch)
    d = deal(1502, opp=160_000, **{A1: "80000|KZT", D1: ""})
    deals = {1502: d}
    monkeypatch.setattr(bx, "read_all", lambda m, p, fresh=False, **k: [dict(x) for x in deals.values()])
    with db.pool.connection() as conn, conn.transaction():
        assert fin_bx.import_payments(conn)["added"] == 1
    for stage, sem in (("WON", "S"), ("UC_ZK5C91", "F")):
        d.update(STAGE_ID=stage, STAGE_SEMANTIC_ID=sem)
        with db.pool.connection() as conn, conn.transaction():
            assert fin_bx.import_payments(conn) == {"deals": 1, "added": 0, "changed": 0}
            assert dm.target(d, dm.ledger(conn).get(1502), 16)["received"] == 80_000
    d[A2] = "20000|KZT"   # закрытая сделка, новое поле без даты — не в ноябрь
    with db.pool.connection() as conn, conn.transaction():
        assert fin_bx.import_payments(conn) == {"deals": 1, "added": 0, "changed": 0}
        assert [(float(r["amount"]), r["status"]) for r in conn.execute("SELECT amount, status FROM fin_ledger")] == [(80000.0, "active")]


def test_act_goes_to_its_field():
    """АВР из приложения — в поле «АВР» блока «Документы», а не в «Прочие» (HEAD 11.11)."""
    assert bxw.KIND_FIELD["avr"] == "UF_CRM_ARTGAME_DOC05_ACTS" and bxw.F_ACTS in bxw.WRITABLE and bxw.F_ACTS in bxw.MULTI_FILE
    assert bxw.kind_of("ARTGAME_avr_1347.pdf") == "avr" and bx.FILES[bxw.F_ACTS] == "АВР"


def test_aibolit_advance_to_cash(client, monkeypatch):
    """Айболит 1347 (HEAD 16.11 «заменить оплату на наличные, Анна неправильно написала»): миграция 072 меняет счёт ровно
    у аванса 800 000 от 09.11 с «Переводы HEAD» на «Наличные». Сумма, дата и итог сделки те же; остаток от 16.11 (уже
    «Наличные») и такая же оплата другой сделки не трогаются; повторный прогон и две одинаковые строки — ничего не меняют."""
    from pathlib import Path
    ids = setup(client, monkeypatch)
    d = deal(1347, opp=1_600_000)

    def add(day, acc, amount, deal_id=1347, note="1347 · ТЦ АЙБОЛИТ — КАРАГАНДА · Аванс 50%"):
        with db.pool.connection() as conn:
            return conn.execute("""INSERT INTO fin_ledger (client_uid, op_date, account_code, direction, amount, article_code, period, deal_id,
                                                           note, source, created_by)
                                   VALUES (%s,%s,%s,'in',%s,'client_payment',%s,%s,%s,'app',%s) RETURNING id""",
                                (uid(), day, acc, amount, day[:7], deal_id, note, ids[3000])).fetchone()["id"]
    sql = (Path(__file__).parents[1] / "migrations" / "072_aibolit_nalichnye.sql").read_text()
    avans = add("2026-11-09", "head", 800000)
    rest = add("2026-11-16", "cash", 800000, note="1347 · ТЦ АЙБОЛИТ — КАРАГАНДА · Остаток")
    other = add("2026-11-09", "head", 800000, deal_id=1349)
    before = dm.card(d)
    with db.pool.connection() as conn:
        conn.execute(sql)
        conn.execute(sql)   # повторно: на «Переводы HEAD» её больше нет — пропуск
        rows = {r["id"]: r for r in conn.execute("SELECT * FROM fin_ledger").fetchall()}
        log = conn.execute("SELECT data FROM audit_log WHERE action='ledger_fix'").fetchall()
    a = rows[avans]
    assert (str(a["op_date"]), a["account_code"], float(a["amount"]), a["status"]) == ("2026-11-09", "cash", 800000, "active")
    assert rows[rest]["account_code"] == "cash" and rows[other]["account_code"] == "head"
    assert [(x["data"]["from"], x["data"]["to"]) for x in log] == [("head", "cash")]
    after = dm.card(d)
    assert after["received"] == before["received"] == 1_600_000 and after["debt"] == before["debt"] == 0
    # две одинаковые строки — непонятно, какую менять: ничего не трогаем
    two = [add("2026-11-09", "head", 800000), add("2026-11-09", "head", 800000)]
    with db.pool.connection() as conn:
        conn.execute(sql)
        assert {conn.execute("SELECT account_code FROM fin_ledger WHERE id=%s", (i,)).fetchone()["account_code"] for i in two} == {"head"}


def test_alina_table_payments(client, monkeypatch):
    """Таблица Алины (HEAD 16.11 «да»): миграция 074 отменяет строки из полей «Поступление», которых у Алины нет, и вносит
    её оплаты с её датами: до ноября — «История», сразу сверены; ноябрьские — на свой счёт, без чека, на сверке у HEAD.
    Новая оплата занимает своё «Поступление N»: импорт полей её не задваивает, даже если поле в сделке потом поправят.
    Сделку, у которой в журнале не то, что было при сверке, миграция не трогает; повторный прогон ничего не меняет."""
    from datetime import date
    from pathlib import Path
    ids = setup(client, monkeypatch)
    A3, D3 = "UF_CRM_ARTGAME_FIN03_PAY3_AMOUNT", "UF_CRM_ARTGAME_FIN03_PAY3_DATE"
    A4, D4 = "UF_CRM_ARTGAME_FIN03_PAY4_AMOUNT", "UF_CRM_ARTGAME_FIN03_PAY4_DATE"

    def add(deal_id, n, amount, day, src="bitrix", acc="hist", ref=True):
        with db.pool.connection() as conn:
            return conn.execute("""INSERT INTO fin_ledger (client_uid, op_date, account_code, direction, amount, article_code, period, deal_id,
                                                           note, source, source_ref, created_by)
                                   VALUES (%s,%s,%s,'in',%s,'client_payment',%s,%s,%s,%s,%s,%s) RETURNING id""",
                                (uid(), day, acc, amount, day[:7], deal_id, f"{deal_id} · поступление {n}", src,
                                 f"deal:{deal_id}:pay{n}" if ref else None, ids[3000] if src == "app" else None)).fetchone()["id"]
    old = {"677": add(677, 1, 8370000, "2026-03-14"), "1091.1": add(1091, 1, 10000000, "2026-08-09"),
           "1091.2": add(1091, 2, 500000, "2026-08-31"), "1281.1": add(1281, 1, 1267000, "2026-09-01"),
           "1281.2": add(1281, 2, 203000, "2026-08-13"), "489.1": add(489, 1, 225000, "2026-02-09"),
           "489.2": add(489, 2, 25000, "2026-02-11"), "1187.2": add(1187, 2, 175000, "2026-09-06"),
           "545": add(545, 1, 2000000, "2026-03-01"), "944": add(944, 1, 8370000, "2026-03-14"),
           "981": add(981, 1, 5645000, "2026-08-01"), "1575": add(1575, 1, 100000, "2026-10-10"),
           "871": add(871, 1, 488000, "2026-06-05"), "1479.1": add(1479, 1, 188000, "2026-01-01"),
           "1479.2": add(1479, 2, 188000, "2026-03-07"), "1019.1": add(1019, 1, 300000, "2026-07-22"),
           "1019.2": add(1019, 2, 347200, "2026-07-13")}
    add(545, 9, 50000, "2026-11-05", src="app", acc="kaspi", ref=False)   # у 545 появилась оплата после сверки — не трогаем
    sql = (Path(__file__).parents[1] / "migrations" / "074_alina_sverka.sql").read_text()
    with db.pool.connection() as conn:
        conn.execute(sql)
        snap = conn.execute("SELECT id, deal_id, status, source, source_ref, op_date, amount, account_code, checked_at, note FROM fin_ledger ORDER BY id").fetchall()
        n_log = conn.execute("SELECT count(*) AS n FROM audit_log WHERE action='ledger_fix'").fetchone()["n"]
        conn.execute(sql)   # повторно: «поступило» уже не как при сверке — всё пропускается
        assert conn.execute("SELECT id, deal_id, status, source, source_ref, op_date, amount, account_code, checked_at, note FROM fin_ledger ORDER BY id").fetchall() == snap
        assert conn.execute("SELECT count(*) AS n FROM audit_log WHERE action='ledger_fix'").fetchone()["n"] == n_log
    rows = {r["id"]: r for r in snap}
    st = {k: rows[i]["status"] for k, i in old.items()}
    assert st == {"677": "cancelled", "1091.1": "cancelled", "1091.2": "cancelled", "1281.1": "cancelled", "1281.2": "cancelled",
                  "489.1": "active", "489.2": "cancelled", "1187.2": "cancelled", "545": "active", "944": "active",
                  "981": "cancelled", "1575": "cancelled", "871": "cancelled", "1479.1": "cancelled", "1479.2": "cancelled",
                  "1019.1": "active", "1019.2": "active"}   # 1019 HEAD 17.11 «оставить»
    new = {(r["source_ref"]): r for r in snap if r["source"] == "app" and r["source_ref"]}
    assert {k: (str(r["op_date"]), float(r["amount"]), r["account_code"], r["checked_at"] is not None) for k, r in new.items()} == {
        "deal:677:pay1": ("2026-04-28", 1800000, "hist", True), "deal:677:pay2": ("2026-07-09", 2000000, "hist", True),
        "deal:1091:pay1": ("2026-08-16", 2500000, "hist", True), "deal:1091:pay2": ("2026-08-22", 1400000, "hist", True),
        "deal:1091:pay3": ("2026-08-28", 2000000, "hist", True), "deal:1091:pay4": ("2026-10-02", 4000000, "hist", True),
        "deal:1281:pay1": ("2026-08-06", 735000, "hist", True), "deal:1187:pay2": ("2026-09-06", 174000, "hist", True),
        "deal:1445:pay1": ("2026-10-19", 600300, "hist", True), "deal:1693:pay1": ("2026-11-12", 150000, "artamonov", False),
        "deal:981:pay1": ("2026-07-27", 1320000, "hist", True), "deal:981:pay2": ("2026-08-18", 955000, "hist", True),
        "deal:981:pay3": ("2026-08-25", 1200000, "hist", True), "deal:981:pay4": ("2026-09-21", 730000, "hist", True),
        "deal:1575:pay1": ("2026-10-14", 130000, "hist", True),
        "deal:871:pay1": ("2026-06-04", 244000, "hist", True), "deal:871:pay2": ("2026-07-09", 310000, "hist", True),
        "deal:1479:pay1": ("2026-02-07", 188000, "hist", True)}
    assert new["deal:1091:pay1"]["note"] == "1091 · ШКОЛА — АСТАНА · по таблице Алины · до ноября · переводы 15–16.08 на номер Raman K."
    # оплаты сверх четырёх полей «Поступление» — без своего поля, как внесённые в приложении
    extra = sorted((r["deal_id"], str(r["op_date"]), float(r["amount"]), r["account_code"], r["checked_at"] is not None)
                   for r in snap if r["source"] == "app" and r["source_ref"] is None and r["deal_id"] in (981, 1091))
    assert extra == [(981, "2026-10-07", 300000, "hist", True), (981, "2026-10-14", 70000, "hist", True),
                     (981, "2026-10-28", 100000, "hist", True), (981, "2026-11-03", 100000, "artamonov", False),
                     (981, "2026-11-05", 100000, "artamonov", False), (981, "2026-11-09", 100000, "artamonov", False),
                     (981, "2026-11-10", 100000, "artamonov", False), (981, "2026-11-12", 50000, "artamonov", False),
                     (1091, "2026-10-14", 4000000, "hist", True), (1091, "2026-10-29", 3000000, "hist", True),
                     (1091, "2026-11-16", 5260000, "artamonov", False)]
    assert {r["note"] for r in snap if r["deal_id"] == 1091 and r["source"] == "app" and str(r["op_date"]) == "2026-11-16"} == {
        "1091 · ШКОЛА — АСТАНА · по таблице Алины · без чека"}
    # итоги сделок по журналу (суммы сделок Битрикс получит задачей на сервере)
    f677 = {A1: "8370000|KZT", D1: "2026-03-14T03:00:00+03:00"}
    f1091 = {A1: "10000000|KZT", D1: "2026-08-09T03:00:00+03:00", A2: "500000|KZT", D2: "2026-08-31T03:00:00+03:00"}
    c = dm.card(deal(677, stage="UC_BMKDS4", opp=8_390_000, **f677))
    assert (c["received"], c["debt"], c["history"], c["on_check"]) == (3_800_000, 4_590_000, [], 0)
    c = dm.card(deal(1091, stage="UC_BMKDS4", opp=22_160_000, **f1091))
    assert (c["received"], c["debt"], c["overpaid"], c["on_check"]) == (22_160_000, 0, 0, 5_260_000)
    assert dm.card(deal(1281, stage="UC_BMKDS4", opp=1_470_000))["debt"] == 735_000
    assert dm.card(deal(1693, stage="UC_BMKDS4", opp=150_000))["on_check"] == 150_000
    c = dm.card(deal(981, stage="UC_BMKDS4", opp=5_650_000, **{A1: "5645000|KZT", D1: "2026-08-01T03:00:00+03:00"}))
    assert (c["received"], c["debt"], c["on_check"]) == (5_125_000, 525_000, 450_000)   # школе QCS осталось 525 000
    c = dm.card(deal(1575, stage="WON", sem="S", opp=130_000, **{A1: "100000|KZT", D1: "2026-10-10T03:00:00+03:00"}))
    assert (c["received"], c["debt"]) == (130_000, 0)
    assert dm.card(deal(545, stage="WON", sem="S", opp=2_000_000, **{A1: "2000000|KZT", D1: "2026-03-01"}))["received"] == 2_050_000
    # импорт полей сделки: старые значения и значения Алины, вписанные в поля потом, ничего не добавляют
    for f in (f677, {A1: "1800000|KZT", D1: "2026-04-28T03:00:00+03:00", A2: "2000000|KZT", D2: "2026-07-09T03:00:00+03:00"}):
        monkeypatch.setattr(bx, "read_all", lambda m, p, fresh=False, f=f, **k: [deal(677, stage="UC_BMKDS4", opp=8_390_000, **f)])
        with db.pool.connection() as conn, conn.transaction():
            assert fin_bx.import_payments(conn, since=date(2026, 1, 1), until=fin_bx.START, ids=[677]) == {"deals": 1, "added": 0, "changed": 0}
    late = {**f1091, A3: "", D3: "", A4: "5260000|KZT", D4: "2026-11-16T03:00:00+03:00"}
    monkeypatch.setattr(bx, "read_all", lambda m, p, fresh=False, **k: [deal(1091, stage="UC_BMKDS4", opp=22_160_000, **late)])
    with db.pool.connection() as conn, conn.transaction():
        assert fin_bx.import_payments(conn) == {"deals": 1, "added": 0, "changed": 0}
    assert dm.card(deal(1091, stage="UC_BMKDS4", opp=22_160_000, **late))["received"] == 22_160_000
    # HEAD 22.11 «я подтверждаю»: 075 отмечает ноябрьские оплаты по таблице Алины сверенными; сверенную HEAD сам — не трогает
    sql75 = (Path(__file__).parents[1] / "migrations" / "075_alina_nov_checked.sql").read_text()
    alina = [x for x in client.get("/api/fin/payments/check", headers=hdr(1000)).json() if "по таблице Алины" in x["note"]]
    assert sorted((x["deal_id"], x["op_date"], x["amount"]) for x in alina) == [
        (981, "2026-11-03", 100000), (981, "2026-11-05", 100000), (981, "2026-11-09", 100000), (981, "2026-11-10", 100000),
        (981, "2026-11-12", 50000), (1091, "2026-11-16", 5260000), (1693, "2026-11-12", 150000)]
    own = next(x["id"] for x in alina if x["deal_id"] == 1693)
    assert client.post(f"/api/fin/ledger/{own}/check", headers=hdr(1000)).json() == {"ok": True}
    q_log = "SELECT count(*) AS n FROM audit_log WHERE action='client_payment_check' AND person_id IS NULL"
    with db.pool.connection() as conn:
        was = conn.execute("SELECT checked_at, checked_by FROM fin_ledger WHERE id=%s", (own,)).fetchone()
        conn.execute(sql75)
        assert conn.execute(q_log).fetchone()["n"] == 6   # 981 ×5 и 1091; 833 и 1273 в этой базе нет
        assert conn.execute("SELECT checked_at, checked_by FROM fin_ledger WHERE id=%s", (own,)).fetchone() == was
        snap = conn.execute("SELECT id, status, checked_at FROM fin_ledger ORDER BY id").fetchall()
        conn.execute(sql75)   # повторно — ничего
        assert conn.execute("SELECT id, status, checked_at FROM fin_ledger ORDER BY id").fetchall() == snap
        assert conn.execute(q_log).fetchone()["n"] == 6
    assert [x for x in client.get("/api/fin/payments/check", headers=hdr(1000)).json() if "по таблице Алины" in x["note"]] == []
    c = dm.card(deal(1091, stage="UC_BMKDS4", opp=22_160_000, **late))
    assert (c["received"], c["on_check"]) == (22_160_000, 0)
    c = dm.card(deal(981, stage="UC_BMKDS4", opp=5_650_000, **{A1: "5645000|KZT", D1: "2026-08-01T03:00:00+03:00"}))
    assert (c["received"], c["debt"], c["on_check"]) == (5_125_000, 525_000, 0)
