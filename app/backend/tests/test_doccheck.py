"""Реквизиты сами и проверка КП/договора перед отправкой (HEAD 03.12.2026)."""
import base64
import io
import zipfile
from datetime import date

from psycopg.types.json import Jsonb

from artgame import bx, bxw, db, doccheck, requisites
from artgame.config import settings
from conftest import hdr
from test_bx import DEALS, bxc, fake  # noqa: F401
from test_mopcrm import Crm


def test_bin_checksum_and_kind():
    assert requisites.bin_ok("000740001307") and requisites.bin_ok("860904350504")
    assert not requisites.bin_ok("000740001308") and not requisites.bin_ok("123") and not requisites.bin_ok("")
    assert requisites.kind_of_bin("000740001307") == "ТОО" and requisites.kind_of_bin("860904350504") == "ИП"


def test_lookup_and_enrich(monkeypatch):
    requisites._cache.clear()
    reg = {"000740001307": {"name": "ТОО \"Ромашка\"", "fio": "СИДОРОВ СИДОР", "katoAddress": "г.Астана, ул. Достык, 5", "okedCode": "90030",
                            "okedName": "Художественное творчество", "ip": False}}
    monkeypatch.setattr(requisites, "_registry", lambda b: reg.get(b, {}))
    r = requisites.lookup("0007 4000 1307")
    assert r["check"] == "ok" and r["company"] == 'ТОО "Ромашка"' and r["signer"] == "СИДОРОВ СИДОР" and r["kind"] == "ТОО"
    assert requisites.lookup("000740001308")["check"] == "bad"     # опечатка — реестр даже не спрашиваем
    # дозаполняет пустое, введённое не трогает, расхождение названия — предупреждение
    c = requisites.enrich({"bin": "000740001307", "company": "ТОО «Лютик»", "signer": ""})
    assert c["company"] == "ТОО «Лютик»" and c["signer"] == "СИДОРОВ СИДОР" and c["address"].startswith("г.Астана")
    assert c["bin_check"] == "ok" and any("Ромашка" in w for w in c["warnings"])
    assert requisites.enrich({"bin": "941240000193"})["bin_check"] == "notfound"
    monkeypatch.setattr(requisites, "_registry", lambda b: None)
    requisites._cache.clear()
    assert requisites.lookup("941240000193")["check"] == "offline"


def _docx(text: str) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        body = "".join(f"<w:p><w:r><w:t>{ln}</w:t></w:r></w:p>" for ln in text.split("\n"))
        z.writestr("word/document.xml", f'<w:document xmlns:w="x"><w:body>{body}</w:body></w:document>')
    return buf.getvalue()


def test_compare_rules():
    exp = {"deal": 1601, "kind": "dogovor", "myco": "1103", "vat": 16.0, "total": 589250.0, "total_why": "согласованное КП",
           "client_bin": "000740001307", "client_name": "ТОО «Ромашка»", "artamonov_until": None}
    good = {"executor": "ИП Яковлев А.", "total": 589250, "total_words_value": 589250, "vat_rate": 16, "vat_amount": 81275.86,
            "says_no_vat": False, "client_bin": "000740001307", "doc_no": "1601", "notes": ""}
    assert all(x["ok"] for x in doccheck.compare(exp, good))
    bad = {**good, "executor": "ИП Артамонов", "total": 600000, "total_words_value": 590000, "vat_amount": 0, "says_no_vat": True,
           "client_bin": "000740001308", "doc_no": "77"}
    t = " | ".join(x["text"] for x in doccheck.compare(exp, bad) if not x["ok"])
    for want in ("ИП Артамонов", "Итог 600 000 ₸, а должен быть 589 250 ₸", "прописью", "без НДС", "контрольная цифра", "№ договора 77"):
        assert want in t, (want, t)
    # ИП Артамонов: НДС быть не должно, и только до даты счёта
    art = {**exp, "myco": "2069", "vat": 0.0, "artamonov_until": date(2026, 12, 31)}
    ok_art = {**good, "executor": "ИП Артамонов", "vat_rate": 0, "vat_amount": 0, "says_no_vat": True}
    assert all(x["ok"] for x in doccheck.compare(art, ok_art, today=date(2026, 12, 3)))
    late = [x["text"] for x in doccheck.compare(art, ok_art, today=date(2027, 1, 2)) if not x["ok"]]
    assert late and "до 31.12.2026" in late[0]
    assert any("НДС нет" in x["text"] for x in doccheck.compare(art, good, today=date(2026, 12, 3)) if not x["ok"])
    # правила без Claude находят итог, НДС и исполнителя в docx
    f = doccheck._rules(requisites.office_text(_docx("Исполнитель: ИП Яковлев А.\nИтого к оплате: 589 250 тенге\nв том числе НДС 16%: 81 275,86")))
    assert f["executor"].startswith("ИП Яковлев") and f["total"] == 589250 and f["vat_amount"] == 81275.86 and f["vat_rate"] == 16


def test_doccheck_api_and_place(bxc, monkeypatch, tmp_path):
    c, ids = bxc
    # DEALS общий для модулей: test_bx меняет сумму и ИП сделки 1601 — ставим свои значения, monkeypatch вернёт как было
    for k, v in {"OPPORTUNITY": "589250.00", "MYCOMPANY_ID": "", "COMPANY_ID": "77", "ASSIGNED_BY_ID": "4565"}.items():
        monkeypatch.setitem(DEALS["1601"], k, v)
    bx._cache.clear()
    c.post(f"/api/people/{ids[6000]}", json={"bitrix_user_id": 4565}, headers=hdr(1000))
    with db.pool.connection() as conn:
        conn.execute("INSERT INTO constants_versions (checksum, values) VALUES ('dc', %s)", (Jsonb({"vat": {"value": "16", "status": "Утверждено"}}),))
    monkeypatch.setattr(settings, "anthropic_key", "")
    data = "data:application/vnd.openxmlformats-officedocument.wordprocessingml.document;base64," + base64.b64encode(
        _docx("Договор № 1601\nИсполнитель: ИП Яковлев А.\nИтого к оплате: 589 250 тенге\nв том числе НДС 16%: 81 275,86")).decode()
    r = c.post("/api/bx/deals/1601/doccheck", json={"name": "ARTGAME_Dogovor_1601.docx", "data": data, "kind": "dogovor"}, headers=hdr(6000)).json()
    assert r["ok"] is True and r["source"] == "rules", r
    # НДС посчитан не от той суммы — нельзя отправлять
    data2 = data.split(",")[0] + "," + base64.b64encode(_docx("ИП Яковлев\nИтого: 589 250\nв т.ч. НДС 16%: 94 280")).decode()
    r = c.post("/api/bx/deals/1601/doccheck", json={"name": "КП 1601.docx", "data": data2, "kind": "kp"}, headers=hdr(6000)).json()
    assert r["ok"] is False and any("НДС 94 280 ₸" in b for b in r["bad"])
    assert c.post("/api/bx/deals/1651/doccheck", json={"name": "x.docx", "data": data}, headers=hdr(6000)).status_code == 403   # чужая
    last = c.get("/api/bx/deals/1601/doccheck", headers=hdr(6000)).json()["checks"]
    assert {x["kind"]: x["ok"] for x in last} == {"dogovor": True, "kp": False}
    # PDF без ключа — честно «не проверено»
    pdf = "data:application/pdf;base64," + base64.b64encode(b"%PDF-1.4 x").decode()
    r = c.post("/api/bx/deals/1601/doccheck", json={"name": "КП 1601.pdf", "data": pdf}, headers=hdr(6000)).json()
    assert r["ok"] is None and "ключа" in r["note"]
    # с ключом: документ читает Claude (подменён), сверка та же; страница МОП зовёт doc_check после скачивания
    from artgame import places
    monkeypatch.setattr(places, "DL_DIR", tmp_path)
    (tmp_path / "abc123.bin").write_bytes(b"%PDF-1.4 x")
    monkeypatch.setattr(settings, "anthropic_key", "k")
    monkeypatch.setattr(doccheck, "_ai", lambda content: {"doc_type": "kp", "doc_no": "", "executor": "ИП Яковлев", "executor_bin": "",
                                                           "client": "", "client_bin": "", "total": 500000, "total_words_value": 0,
                                                           "vat_rate": 16, "vat_amount": 68965.52, "says_no_vat": False, "advance_pct": 0, "notes": ""})
    from artgame.deps import load_person
    with db.pool.connection() as conn:
        p = load_person(conn, 6000)
    r = doccheck.from_page(p, 1601, "КП 1601 Ромашка.pdf", "abc123", {"total": 500000})
    assert r["ok"] is True and r["source"] == "ai" and r["kind"] == "kp", r


def test_parse_and_save_address(bxc, monkeypatch):
    c, ids = bxc
    c.post(f"/api/people/{ids[6000]}", json={"bitrix_user_id": 4565}, headers=hdr(1000))
    monkeypatch.setattr(settings, "anthropic_key", "")
    requisites._cache.clear()
    monkeypatch.setattr(requisites, "_registry", lambda b: {"name": "ТОО \"Ромашка\"", "fio": "СИДОРОВ С.С.", "katoAddress": "г.Астана, ул. Достык, 5", "ip": False})
    text = "ТОО «Ромашка»\nБИН 000740001307\nИИК KZ12 3456 7890 1234 5678\nБИК CASPKZKA\nТел +7 701 000 00 00"
    r = c.post("/api/bx/deals/1601/client/parse", json={"text": text}, headers=hdr(6000)).json()
    cl = r["client"]
    assert r["source"] == "rules" and cl["bin"] == "000740001307" and cl["iik"] == "KZ123456789012345678" and cl["bik"] == "CASPKZKA"
    assert cl["signer"] == "СИДОРОВ С.С." and cl["address"] == "г.Астана, ул. Достык, 5" and cl["bin_check"] == "ok"
    assert c.get("/api/requisites/bin/000740001307", headers=hdr(6000)).json()["company"] == 'ТОО "Ромашка"'
    # «Сохранить» пишет юр. адрес в реквизит компании (crm.address, тип 6) и предупреждает об опечатке в БИН
    monkeypatch.setattr(settings, "bitrix_webhook", "https://x/rest/1/k/")
    crm = Crm()
    monkeypatch.setattr(bxw, "CALL", crm)
    keep = dict(DEALS["1651"])
    DEALS["1651"].update(ASSIGNED_BY_ID="4565", CONTACT_ID="2223", COMPANY_ID="0")
    try:
        body = {"type": "ТОО", "company": "ТОО «Ромашка»", "bin": "000740001308", "address": "г.Астана, ул. Достык, 5"}
        r = c.post("/api/bx/deals/1651/client", json=body, headers=hdr(6000)).json()
        assert "юр. адрес" in r["done"] and r["warnings"] and "контрольная цифра" in r["warnings"][0]
        a = next(p for m, p in crm.calls if m == "crm.address.add")["fields"]
        assert a == {"TYPE_ID": 6, "ENTITY_TYPE_ID": 8, "ENTITY_ID": 702, "ADDRESS_1": "г.Астана, ул. Достык, 5"}
        # HEAD 03.12 «Само, если БИН верный»: чужой БИН у клиента сделки не перетираем; с опечаткой — не пишем
        assert requisites.auto_save(1651, {"bin": "000740001307"})["why"].startswith("у клиента сделки уже другой")
        assert requisites.auto_save(1651, {"bin": "000740001309"})["why"] == "БИН/ИИН с опечаткой"
        # свободная сделка: реестр подтвердил — компания, реквизиты, директор и адрес из реестра, без МОП
        DEALS["1651"].update(COMPANY_ID="0")
        crm.calls.clear()
        r = requisites.auto_save(1651, {"bin": "000740001307", "iik": "KZ123456789012345678", "bik": "CASPKZKA"})
        assert r["saved"] and "новая компания" in r["done"], r
        req = [x for x in crm.req.values() if x.get("RQ_BIN") == "000740001307"][-1]
        assert req["RQ_CEO_NAME"] == "СИДОРОВ С.С." and req["RQ_COMPANY_NAME"] == 'ТОО "Ромашка"'
        assert any(m == "crm.timeline.comment.add" and "реестра" in p["fields"]["COMMENT"] for m, p in crm.calls)
    finally:
        DEALS["1651"].clear()
        DEALS["1651"].update(keep)
        bx._cache.clear()
