"""Карточка из звонков и переписки («да» HEAD 03.12): пустые поля пишем сами, заполненное МОП не трогаем."""
from datetime import datetime, timedelta, timezone

from artgame import autofill as af
from artgame import bx, bxw, db
from artgame.config import settings
from conftest import hdr

NOW = datetime.now(timezone.utc)
ISO = lambda m: (NOW - timedelta(minutes=m)).isoformat(timespec="seconds")  # noqa: E731

ENUM = lambda d: {"type": "enumeration", "items": [{"ID": k, "VALUE": v} for k, v in d.items()]}  # noqa: E731
DEAL_FIELDS = {bx.CITY: ENUM({"11": "Казахстан, Астана (Нур-Султан)", "12": "Казахстан, Шымкент"}),
               bx.SERVICE: ENUM({"21": "Роспись стен"}), af.CAT: ENUM({"31": "Образование"}), af.SUB: ENUM({"41": "Школа"}),
               bx.ADDR: {}, bx.AREA: {}, bx.OBJECT: {}, af.F_BUDGET: {}, af.F_WISH_DATE: {}, af.F_WISHES: {}}
LEAD_FIELDS = {af.L_CITY: ENUM({"51": "Астана"}), af.L_SERVICE: ENUM({"61": "Роспись стен"}), af.L_AREA: {}, "ADDRESS": {},
               "NAME": {}, "COMPANY_TITLE": {}}   # новых полей в лиде ещё нет — их не пишем
CALL = {"ID": "21047", "OWNER_TYPE_ID": "2", "OWNER_ID": "1751", "DIRECTION": "2", "START_TIME": ISO(30), "END_TIME": ISO(27),
        "FILES": [{"id": 52059, "url": "x"}], "PROVIDER_ID": "VOXIMPLANT_CALL"}
SHORT = {**CALL, "ID": "21048", "END_TIME": ISO(30)}   # не соединились — не разбираем
CHAT = {"ID": "900", "OWNER_TYPE_ID": "2", "OWNER_ID": "1751", "ASSOCIATED_ENTITY_ID": "8255", "LAST_UPDATED": ISO(5),
        "CREATED": ISO(60), "PROVIDER_ID": "IMOPENLINES_SESSION"}
HIST = {"chatId": 1, "message": {"1": {"id": "1", "senderid": "1717", "date": ISO(60), "text": "Школа 12, ул. Абая 5", "params": []}},
        "users": {"1717": {"id": "1717", "name": "Дана", "connector": True}}}
RAW = {"city": "Астана", "service": "Роспись стен", "address": "ул. Абая 5", "area": 40, "object": "Школа №12",
       "category": "Образование", "subcategory": "Школа", "budget": 1500000, "wish_date": "к 20.12",
       "wishes": "космос в холле, высота 4 м", "name": "Дана", "company": "КГУ Школа 12", "email": "", "bin": "1234", "signer": ""}


def setup(monkeypatch, deal=None, lead=None):
    for k in [k for k in LEAD_FIELDS if k.startswith("UF_CRM_ARTGAME_") and k != af.L_SERVICE and k != af.L_AREA]:
        del LEAD_FIELDS[k]
    deal = deal if deal is not None else {"ID": "1751", "ASSIGNED_BY_ID": "4565", "STAGE_ID": "NEW", bx.AREA: "60", bx.CITY: ""}
    seen = {"calls": 0, "ai": []}

    def read(method, params):
        if method == "crm.activity.list":
            f = params["filter"]
            if f.get("PROVIDER_ID") == "VOXIMPLANT_CALL":
                return {"result": [CALL, SHORT]}
            if f.get("PROVIDER_ID") == "IMOPENLINES_SESSION":
                return {"result": [CHAT]}
            return {"result": [CALL, SHORT, CHAT] if f["OWNER_TYPE_ID"] == 2 else []}
        if method == "imopenlines.session.history.get":
            return {"result": HIST}
        if method == "crm.deal.get":
            return {"result": {**deal, "ID": str(params["id"])}}
        if method == "crm.lead.get":
            return {"result": {**(lead or {}), "ID": str(params["id"])}}
        if method == "crm.deal.fields":
            return {"result": DEAL_FIELDS}
        if method == "crm.lead.fields":
            return {"result": LEAD_FIELDS}
        raise AssertionError(method)

    def transcribe(conn, a):
        seen["calls"] += 1
        return "Менеджер: Здравствуйте. Клиент: Нужна роспись в школе в Астане, сорок квадратов, бюджет полтора миллиона."

    def extract(text, d):
        seen["ai"].append(text)
        return dict(RAW)

    monkeypatch.setattr(bx, "READ", read)
    monkeypatch.setattr(af, "TRANSCRIBE", transcribe)
    monkeypatch.setattr(af, "EXTRACT", extract)
    monkeypatch.setattr(settings, "bitrix_webhook", "https://x.bitrix24.kz/rest/1/key/")
    calls = []
    def call(m, p):
        calls.append((m, p))
        if m == "crm.lead.userfield.add":
            LEAD_FIELDS["UF_CRM_" + p["fields"]["FIELD_NAME"]] = {}
        if m == "crm.deal.update":
            deal.update(p["fields"])   # Битрикс записал — сверка после записи видит новое
        return {"result": True}
    monkeypatch.setattr(bxw, "CALL", call)
    bx._cache.clear()
    return seen, calls


def test_normalize_and_plan():
    d = {"city": {"11": "Астана (Нур-Султан)"}, "service": {"21": "Роспись стен"}, "have": set(DEAL_FIELDS)}
    found = af.normalize({**RAW, "area": "7,5", "budget": 300}, d)
    assert found["city"] == ("11", "Астана (Нур-Султан)") and "budget" not in found   # 300 ₸ — не бюджет
    found = af.normalize(RAW, d)
    assert found["budget"] == (1500000, "1 500 000 ₸") and found["area"] == (40.0, "40 м²")
    fields, written, conflicts = af.plan("deal", {bx.AREA: "60", bx.CITY: "", bx.ADDR: "ул. Абая 5|43.2;76.9"}, found, d["have"])
    assert fields[bx.CITY] == "11" and fields[af.F_BUDGET] == 1500000 and bx.AREA not in fields   # площадь МОП не трогаем
    assert bx.ADDR not in fields and "address" not in conflicts                                   # тот же адрес — не расхождение
    assert conflicts["area"] == {"new": "40 м²", "value": 40.0, "now": "60"}
    _, _, conflicts = af.plan("deal", {bx.ADDR: "Абая, 5", bx.OBJECT: "ЖК Highvill"}, found, d["have"])
    assert "address" not in conflicts and "object" not in conflicts   # то же своими словами и объект — МОП не дёргаем
    # поля, которого нет в Битриксе (новые ещё не созданы), не пишем
    fields, _, _ = af.plan("deal", {}, found, d["have"] - {af.F_BUDGET})
    assert af.F_BUDGET not in fields


def test_run_writes_empty_fields_once(client, monkeypatch):
    seen, calls = setup(monkeypatch)
    monkeypatch.setattr(settings, "autofill_on", True)
    r = af.run()
    assert r["entities"] == 1
    # новые поля есть в сделке, но не в лиде — создаются только в лиде, один раз
    assert r["fields_made"] == ["lead:ARTGAME_BUDGET", "lead:ARTGAME_WISH_DATE", "lead:ARTGAME_CLIENT_WISHES"]
    assert [p["fields"]["FIELD_NAME"] for m, p in calls if m == "crm.lead.userfield.add"] == ["ARTGAME_BUDGET", "ARTGAME_WISH_DATE", "ARTGAME_CLIENT_WISHES"]
    assert not any(m == "crm.deal.userfield.add" for m, p in calls)
    assert seen["calls"] == 1                                    # короткий звонок не расшифровываем
    text = seen["ai"][0]
    assert "[Звонок" in text and "[Переписка" in text and "Абая 5" in text
    upd = next(p for m, p in calls if m == "crm.deal.update")
    f = upd["fields"]
    assert f[bx.CITY] == "11" and f[af.F_BUDGET] == 1500000 and f[af.F_WISH_DATE] == "к 20.12" and bx.AREA not in f
    assert f["TITLE"] == "1751 · ШКОЛА №12 — АСТАНА"
    com = next(p for m, p in calls if m == "crm.timeline.comment.add")["fields"]["COMMENT"]
    assert com.startswith("Claude заполнил из разговоров (звонок") and "бюджет, ₸ — 1 500 000 ₸" in com
    # повторный прогон: всё уже разобрано — Claude не зовём
    calls.clear()
    assert af.run()["entities"] == 0 and not calls and len(seen["ai"]) == 1
    # МОП видит расхождение по площади и решает сам
    client.post("/api/register", json={"full_name": "HEAD"}, headers=hdr(1000))
    pid = client.post("/api/register", json={"full_name": "Ануар"}, headers=hdr(6000)).json()["id"]
    client.post(f"/api/people/{pid}", json={"role_code": "mop", "zones": ["sales"], "bitrix_user_id": 4565}, headers=hdr(1000))
    g = client.get("/api/autofill/deal/1751", headers=hdr(6000)).json()
    assert g["conflicts"] == [{"key": "area", "label": "площадь, м²", "now": "60", "new": "40 м²"}]
    assert g["written"]["budget"] == "1 500 000 ₸" and g["client"]["company"] == "КГУ Школа 12" and "bin" not in g["client"]
    assert client.post("/api/autofill/deal/1751/apply", json={"key": "area", "take": True}, headers=hdr(6000)).json()["ok"]
    assert any(m == "crm.deal.update" and p["fields"] == {bx.AREA: 40.0} for m, p in calls)
    assert client.get("/api/autofill/deal/1751", headers=hdr(6000)).json()["conflicts"] == []
    assert client.post("/api/autofill/deal/1751/apply", json={"key": "area"}, headers=hdr(6000)).status_code == 409


def test_dry_run_and_dismiss(client, monkeypatch):
    seen, calls = setup(monkeypatch)
    monkeypatch.setattr(settings, "autofill_on", False)      # без выключателя — в Битрикс ни слова
    r = af.run()
    assert r["done"]["deal:1751"]["status"] == "dry" and not calls
    client.post("/api/register", json={"full_name": "HEAD"}, headers=hdr(1000))
    pid = client.post("/api/register", json={"full_name": "Анна"}, headers=hdr(6001)).json()["id"]
    client.post(f"/api/people/{pid}", json={"role_code": "mop", "zones": ["sales"], "bitrix_user_id": 15}, headers=hdr(1000))
    assert client.get("/api/autofill/deal/1751", headers=hdr(6001)).status_code == 403   # чужая сделка
    assert client.post("/api/autofill/deal/1751/apply", json={"key": "area", "take": False}, headers=hdr(1000)).json()["ok"]
    assert client.get("/api/autofill/deal/1751", headers=hdr(1000)).json()["conflicts"] == []
    # то же значение в следующем разборе снова не предлагаем
    with db.pool.connection() as conn:
        conn.execute("DELETE FROM autofill_seen")
        af.run()
        c = conn.execute("SELECT conflicts FROM autofill WHERE eid=1751").fetchone()["conflicts"]
    assert c["area"]["dismissed"]


def test_closed_deal_skipped(client, monkeypatch):
    seen, calls = setup(monkeypatch, deal={"ID": "1751", "ASSIGNED_BY_ID": "4565", "STAGE_ID": "WON"})
    monkeypatch.setattr(settings, "autofill_on", True)
    assert af.run()["done"]["deal:1751"] == {"skip": "закрыт"} and not seen["ai"]
    assert not [m for m, p in calls if m != "crm.lead.userfield.add"]   # закрытую сделку не пишем


def test_record_url_telephony_then_disk(monkeypatch):
    seen = []

    def call(m, p):
        seen.append(m)
        if m == "voximplant.statistic.get":
            if p["FILTER"]["CALL_ID"] == "NOREC":
                return {"result": [{"CALL_RECORD_URL": ""}]}
            assert p["FILTER"]["CALL_ID"] == "A848.1"
            return {"result": [{"CALL_RECORD_URL": "https://rec/1.mp3"}]}
        if m == "disk.file.get":
            raise RuntimeError("Access denied!")
    monkeypatch.setattr(bxw, "CALL", call)
    assert af._record_url({"ORIGIN_ID": "VI_A848.1", "FILES": [{"id": 1}]}) == "https://rec/1.mp3"
    try:
        af._record_url({"ORIGIN_ID": "VI_NOREC", "FILES": [{"id": 1}]})
        raise AssertionError("должна быть ошибка")
    except RuntimeError as ex:
        assert "телефония: нет записи" in str(ex) and "диск: Access denied!" in str(ex)


def test_old_call_error_retried(client, monkeypatch):
    """Звонок упал старым способом («Access denied!» с Диска) и уже отмечен разобранным — следующий прогон берёт его снова."""
    from artgame import voice
    seen, calls = setup(monkeypatch)
    monkeypatch.setattr(af, "TRANSCRIBE", af.call_text)
    monkeypatch.setattr(voice, "READY", lambda: True)
    monkeypatch.setattr(voice, "ENGINE", lambda data, suffix: "Клиент: роспись в школе, Астана")
    monkeypatch.setattr(af, "DOWNLOAD", lambda a: b"mp3")
    monkeypatch.setattr(settings, "autofill_on", False)
    with db.pool.connection() as conn:
        conn.execute("INSERT INTO voice_texts (key, text, error) VALUES ('call:21047', '', 'Access denied!')")
        conn.execute("INSERT INTO autofill_seen (key, entity, eid) VALUES ('call:21047', 'deal', 1751)")
        conn.commit()
    r = af.run()
    assert r["entities"] == 1 and "[Звонок" in seen["ai"][0] and "Астана" in seen["ai"][0]
    with db.pool.connection() as conn:
        assert conn.execute("SELECT text FROM voice_texts WHERE key='call:21047'").fetchone()["text"]
    seen["ai"].clear()
    assert af.run()["entities"] == 0 and not seen["ai"]          # текст есть — больше не трогаем


def test_one_reports_call_cache(client, monkeypatch):
    from artgame import voice
    seen, calls = setup(monkeypatch)
    monkeypatch.setattr(af, "TRANSCRIBE", af.call_text)
    monkeypatch.setattr(voice, "READY", lambda: True)
    monkeypatch.setattr(voice, "ENGINE", lambda data, suffix: "Клиент: бюджет полтора миллиона")

    def bad(a):
        raise RuntimeError("телефония: нет записи; диск: Access denied!")
    monkeypatch.setattr(af, "DOWNLOAD", bad)
    monkeypatch.setattr(settings, "autofill_on", False)
    with db.pool.connection() as conn:   # свежая ошибка нового способа — --one всё равно пробует сразу
        conn.execute("INSERT INTO voice_texts (key, text, error) VALUES ('call:21047', '', 'телефония: сбой')")
        conn.commit()
    r = af.one("deal", 1751)
    assert r["calls"] == [{"id": "21047", "sec": 180, "origin": None}] and r["whisper"]
    assert "телефония: нет записи" in r["voice_cache"][0]["error"] and r["voice_cache"][0]["tries"] == 2
    monkeypatch.setattr(af, "FORCE_RETRY", False)


def test_chat_voice_note_transcribed(client, monkeypatch):
    """Голосовое клиента в WhatsApp/Instagram попадает в разбор текстом, а не «[audio]»."""
    from artgame import voice
    seen, calls = setup(monkeypatch)
    hist = {**HIST, "files": {"77": {"id": 77, "isvoicenote": True, "urlDownload": "https://f/77", "extension": "ogg"}},
            "message": {**HIST["message"], "2": {"id": "2", "senderid": "1717", "date": ISO(59), "text": "",
                                                 "params": {"fileId": [77]}}}}
    monkeypatch.setattr(af.bx, "READ", lambda m, p, _r=bx.READ: {"result": hist} if m == "imopenlines.session.history.get" else _r(m, p))
    monkeypatch.setattr(voice, "READY", lambda: True)
    monkeypatch.setattr(voice, "DOWNLOAD", lambda i, url="": b"ogg")
    monkeypatch.setattr(voice, "ENGINE", lambda data, suffix: "к двадцатому декабря успеть")
    monkeypatch.setattr(settings, "autofill_on", False)
    af.run()
    assert "(голосовое) к двадцатому декабря успеть" in seen["ai"][0] and "[audio]" not in seen["ai"][0]


def test_call_without_text_retried_after_2h(client, monkeypatch):
    """Звонок отмечен разобранным, а текста нет (движок не был готов) — через 2 часа берём снова, раньше — нет."""
    seen, calls = setup(monkeypatch)
    monkeypatch.setattr(settings, "autofill_on", False)
    with db.pool.connection() as conn:
        conn.execute("INSERT INTO autofill_seen (key, entity, eid, seen_at) VALUES ('call:21047','deal',1751, now()),"
                     "('chat:8255:" + CHAT["LAST_UPDATED"] + "','deal',1751, now())")
        conn.commit()
    assert af.run()["entities"] == 0
    with db.pool.connection() as conn:
        conn.execute("UPDATE autofill_seen SET seen_at = now() - interval '3 hours' WHERE key='call:21047'")
        conn.commit()
    assert af.run()["entities"] == 1
    with db.pool.connection() as conn:   # повтор отмечен — следующий не раньше чем через 2 часа
        assert conn.execute("SELECT seen_at > now() - interval '1 minute' AS f FROM autofill_seen WHERE key='call:21047'").fetchone()["f"]
