"""Помощник по договору и утверждение HEAD (HEAD 04.12: «что бы человек описал и сформировался договор», «договора на
утверждение мне падали на пульт»)."""
import base64
import io

from artgame import bx, bxw, contracts, notify, places
from artgame.config import settings
from conftest import hdr
from contract_sample import sample
from test_bx import DEALS, bxc, fake  # noqa: F401


def test_words_and_rules():
    assert contracts.words(1310000) == "один миллион триста десять тысяч"
    assert contracts.words(21001) == "двадцать одна тысяча один"
    assert contracts.money(589250) == "589 250 (пятьсот восемьдесят девять тысяч двести пятьдесят)"
    t = contracts._rules("500к бартером, остальное 50/50, срок 10 дней, гарантия 12 мес")
    assert (t["barter_amount"], t["advance_pct"], t["days"], t["warranty_months"]) == (500000, 50, 10, 12)
    assert contracts._rules("100% предоплата")["advance_pct"] == 100


def test_gaps_requisites_table_in_order():
    """Договор 1757 (HEAD 06.12 «агент точно нормально работает?»): реквизиты из таблицы шли как «Прил. 1», подписи — как пропуски."""
    import io
    from docx import Document
    d = Document()
    d.add_paragraph("3.3. Исполнитель приступает после аванса.")
    d.add_paragraph("10. АДРЕСА, РЕКВИЗИТЫ И ПОДПИСИ СТОРОН")
    tb = d.add_table(rows=2, cols=2)
    tb.cell(0, 0).text = "ТОО «Аламан», БИН 000740001307"
    tb.cell(0, 1).text = "ИП Артамонов"
    tb.cell(0, 0).add_paragraph("Тел.: +77757652222 e-mail: ____________")
    tb.cell(1, 0).text = "________________ ____________"
    tb.cell(1, 1).text = "________________ / Артамонов /"
    d.add_paragraph("Приложение № 1")
    d.add_paragraph("2. Помещение / зона росписи: ________")
    b = io.BytesIO(); d.save(b)
    g = contracts.gaps(b.getvalue())
    assert [(x["where"], x["what"]) for x in g] == [("Реквизиты", "e-mail"), ("Прил. 1, п. 2", "пусто")], g


def test_build_barter_and_gaps():
    t = contracts._rules("500 000 бартером, остальное 50/50, срок 10 дней")
    t["clauses"] = ["Заказчик обеспечивает парковку для автомобиля Исполнителя"]
    out, done = contracts.build(sample(), t, {"total": 1310000, "vat": 16, "deal": 1601})
    from docx import Document
    txt = "\n".join(p.text for p in Document(io.BytesIO(out)).paragraphs)
    assert "2.1. Срок выполнения Работ — 10 рабочих дней" in txt and "8. Срок выполнения Работ: 10 рабочих дней" in txt
    assert "а) денежная часть — 810 000 (восемьсот десять тысяч) тенге, в том числе НДС 16% — 111 724,14 тенге" in txt
    assert "аванс 50% денежной части — 405 000" in txt
    assert "б) неденежная часть — 500 000 (пятьсот тысяч) тенге, в том числе НДС 16% — 68 965,52 тенге" in txt
    assert "статьёй 370 Гражданского кодекса" in txt and "ВСТРЕЧНОЕ ИСПОЛНЕНИЕ (БАРТЕР)" in txt
    assert "9.5. Заказчик обеспечивает парковку для автомобиля Исполнителя." in txt
    assert "Приложение № 2 (Встречное исполнение) являются неотъемлемыми" in txt
    again, _ = contracts.build(out, dict(t, clauses=[]), {"total": 1310000, "vat": 16, "deal": 1601})   # второй раз — без дублей
    txt2 = "\n".join(p.text for p in Document(io.BytesIO(again)).paragraphs)
    assert txt2.count("б) неденежная часть") == 1 and txt2.count("3.2.4.") == 1 and txt2.count("В том числе: деньгами") == 1
    assert txt2.count("ВСТРЕЧНОЕ ИСПОЛНЕНИЕ") == 1
    g = contracts.gaps(out)
    where = [x["where"] for x in g]
    assert "п. 3.2.3" in where and "Прил. 2, п. 1" in where and "Прил. 1, п. 5" in where
    assert not any(w.startswith(("Заказчик", "Исполнитель")) for w in where)   # подписи — не пробелы
    # без бартера: 30/70, НДС по ставке сделки; у ИП Артамонов — без НДС
    out, _ = contracts.build(sample(), contracts._rules("аванс 30%"), {"total": 1000000, "vat": 0, "deal": 1601})
    txt = "\n".join(p.text for p in Document(io.BytesIO(out)).paragraphs)
    assert "3.2. Оплата: аванс 30% — 300 000 (триста тысяч) тенге, без НДС" in txt and "3.1. Стоимость Работ составляет 1 000 000 (один миллион) тенге, без НДС" in txt


def test_hold_build_send_approve_return(bxc, monkeypatch, tmp_path):
    c, ids = bxc
    c.post(f"/api/people/{ids[6000]}", json={"bitrix_user_id": 4565}, headers=hdr(1000))
    monkeypatch.setattr(settings, "bitrix_webhook", "https://x.bitrix24.kz/rest/1/key/")
    monkeypatch.setattr(settings, "anthropic_key", "")
    monkeypatch.setattr(places, "DL_DIR", tmp_path)
    calls, sent = [], []
    def fake_call(m, p):
        calls.append((m, p))
        if m == "crm.deal.update":
            DEALS["1601"].update({k: v for k, v in p["fields"].items() if not isinstance(v, (dict, list))})
        return {"result": True}
    monkeypatch.setattr(bxw, "CALL", fake_call)
    monkeypatch.setattr(notify, "SEND", lambda tg, text, *a: sent.append((tg, text)))
    monkeypatch.setitem(DEALS, "1601", dict(DEALS["1601"]))   # сделку вернём как была — другие тесты на неё опираются
    for k, v in {"OPPORTUNITY": "1310000.00", "STAGE_ID": "UC_1EXUAC", "ASSIGNED_BY_ID": "4565", "MYCOMPANY_ID": "1103"}.items():
        monkeypatch.setitem(DEALS["1601"], k, v)
    bx._cache.clear()
    mop = {"id": ids[6000], "role_code": "mop", "full_name": "Ануар", "status": "active"}
    # 1) договор скачан на странице — в сделку НЕ ложится, черновик
    (tmp_path / "d1.bin").write_bytes(sample())
    r = bxw.doc_saved(mop, 1601, "ARTGAME_Dogovor_1601.docx", "d1", {"total": 1310000, "adv": 50, "days": 20})
    assert r["hold"] and r["review"]
    assert not any(bxw.F_OTHER in p.get("fields", {}) or "STAGE_ID" in p.get("fields", {}) for m, p in calls if m == "crm.deal.update")
    assert any("черновик, ждёт утверждения HEAD" in p["fields"]["COMMENT"] for m, p in calls if m == "crm.timeline.comment.add")
    # 2) условия словами → новая версия с бартером, пустое — списком
    v = c.post("/api/bx/deals/1601/contract", json={"said": "500 000 бартером, остальное 50/50, срок 10 дней"}, headers=hdr(6000)).json()
    assert v["id"] > r["review"] and v["status"] == "draft" and "бартер 500 000 ₸" in " ".join(v["terms"]["done"])
    assert any(g["where"] == "Прил. 2, п. 1" for g in v["gaps"])
    f = c.get(f"/api/contracts/{v['id']}/file", headers=hdr(6000)).json()
    assert f["name"] == "ARTGAME_Dogovor_1601.docx" and b"word/document.xml" in base64.b64decode(f["data"])
    assert c.get(f"/api/contracts/{v['id']}/file", headers=hdr(6100)).status_code in (403, 404, 409)   # чужая сделка
    # 3) на утверждение → HEAD в бот и на Пульт
    # бот не пропускает непроверенное: пропуски — МОП видит список; отправить можно только с объяснением
    sent.clear()
    r1 = c.post(f"/api/contracts/{v['id']}/send", json={}, headers=hdr(6000)).json()
    assert r1["ok"] is False and any("не заполнено" in x for x in r1["problems"]) and not sent
    assert c.post(f"/api/contracts/{v['id']}/send", json={"reason": "дата"}, headers=hdr(6000)).json()["ok"] is False
    assert c.post(f"/api/contracts/{v['id']}/send", json={"reason": "дату и бартер клиент впишет при подписании"},
                  headers=hdr(6000)).json()["status"] == "sent"
    assert "МОП отправил с замечаниями: «дату и бартер" in sent[-1][1]
    assert sent and sent[-1][0] == 1000 and "Договор на утверждение" in sent[-1][1] and "500 000 бартером" in sent[-1][1]
    from artgame import db
    with db.pool.connection() as conn:   # старая сверка (до 06.12) — Пульт перепроверяет по текущим правилам
        conn.execute("UPDATE contract_reviews SET checks='[{\"ok\": false, \"text\": \"старое\"}]', terms=terms - 'checks_v' WHERE id=%s", (v["id"],))
    pulse = c.get("/api/head/pulse", headers=hdr(1000)).json()
    assert [x["id"] for x in pulse["contracts"]] == [v["id"]] and pulse["contracts"][0]["by"]
    assert "старое" not in str(pulse["contracts"][0]["checks"])
    # МОП утвердить не может
    assert c.post(f"/api/head/contracts/{v['id']}/approve", headers=hdr(6000)).status_code == 403
    # 4) HEAD вернул с комментарием → МОП в бот
    assert c.post(f"/api/head/contracts/{v['id']}/return", json={"comment": "Укажи, что именно бартер"}, headers=hdr(1000)).json()["ok"]
    assert "Укажи, что именно бартер" in sent[-1][1]
    lst = c.get("/api/bx/deals/1601/contract", headers=hdr(6000)).json()["items"]
    assert lst[0]["status"] == "returned" and lst[0]["comment"] == "Укажи, что именно бартер"
    # 5) снова на утверждение → «Утвердить»: файл в поле договора, стадия по договору
    c.post(f"/api/contracts/{v['id']}/send", json={"reason": "дату и бартер клиент впишет при подписании"}, headers=hdr(6000))
    calls.clear()
    a = c.post(f"/api/head/contracts/{v['id']}/approve", headers=hdr(1000)).json()
    assert a.get("ok"), a
    upd = next(p for m, p in calls if m == "crm.deal.update")["fields"]
    assert upd[bxw.F_OTHER][-1]["fileData"][0] == "ARTGAME_Dogovor_1601.docx" and upd["STAGE_ID"] == "FINAL_INVOICE"
    assert "утвердил HEAD" in next(p for m, p in calls if m == "crm.timeline.comment.add")["fields"]["COMMENT"]
    assert "утвердил договор" in sent[-1][1]
    assert c.get("/api/head/pulse", headers=hdr(1000)).json()["contracts"] == []
    # отправлен до проверки ботом, с пропусками и без объяснения — бот сам возвращает МОП (HEAD 07.12)
    from artgame import db
    with db.pool.connection() as conn:
        conn.execute("UPDATE contract_reviews SET status='sent', terms=(terms - 'checks_v') - 'send_note' WHERE id=%s", (v["id"],))
    sent.clear()
    assert c.get("/api/head/pulse", headers=hdr(1000)).json()["contracts"] == []
    lst = c.get("/api/bx/deals/1601/contract", headers=hdr(6000)).json()["items"]
    assert lst[0]["status"] == "returned" and lst[0]["comment"].startswith("Бот вернул на доработку: не заполнено")
    assert sent and "Бот вернул договор" in sent[-1][1]


def test_no_docs_deal_but_artamonov_in_contract():
    from artgame import doccheck
    exp = {"myco": "2071", "vat": 0, "total": 280000, "total_why": "", "client_bin": "", "client_name": "", "kind": "dogovor", "artamonov_until": None}
    items = doccheck.compare(exp, {"executor": "ИП Артамонов", "total": 280000, "doc_type": "dogovor"})
    assert any("исполнитель ИП Артамонов, а в сделке стоит «Без ИП, без документов»" in x["text"] for x in items), items


def test_claude_note_checked_against_text():
    """1757: Claude принял цену за м² за итог — заметка не подтверждается текстом и не показывается."""
    from artgame import doccheck
    t = ("3.1. Стоимость Работ составляет 280 000 (двести восемьдесят тысяч) тенге, без НДС.\n"
         "7. Стоимость Работ: 280 000 (двести восемьдесят тысяч) тенге; стоимость 1 кв. м — 14 000 тенге.")
    assert set(doccheck._costs(t)) == {280000}
    exp = {"myco": "2069", "vat": 0, "total": 280000, "total_why": "", "client_bin": "", "client_name": "", "kind": "dogovor", "artamonov_until": None}
    f = {"executor": "ИП Артамонов", "total": 280000, "says_no_vat": True, "notes": "В п. 3.1 итог 280 000, а в Приложении стоимость 14 000", "_costs": [280000]}
    assert not any("Claude заметил" in x["text"] for x in doccheck.compare(exp, f))
    f["_costs"] = [280000, 14000]   # в тексте и правда другая стоимость — заметка остаётся
    assert any("Claude заметил" in x["text"] for x in doccheck.compare(exp, f))


def test_note_rate_times_area():
    """1757, 07.12: «в п. 7 стоимость 14 000» при 20 м² и итоге 280 000 — это цена за м², не ошибка."""
    from artgame import doccheck
    n = ("Разные итоговые суммы: в п. 3.1 стоимость Работ 280 000 тенге, а в Приложении № 1 (п. 7) стоимость Работ 14 000 тенге. "
         "При площади 20 кв. м и ставке 14 000 тенге за 1 кв. м стоимость составляет 280 000 тенге.")
    assert doccheck._rate_only(n, 280000, [280000, 14000], 20)
    assert not doccheck._rate_only("итог 280 000, а в п. 7 — 300 000", 280000, [], 20)
