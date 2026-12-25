"""HEAD 26.11 «кто что заполняет»: «Клиент согласовал КП» закрепляет сумму и нормы; поменять — только после снятия с причиной."""
from artgame import bxw, db
from artgame.config import settings
from conftest import hdr
from test_bx import DEALS, bxc, fake  # noqa: F401


def test_kp_agreed_locks_price(bxc, monkeypatch):
    c, ids = bxc
    c.post(f"/api/people/{ids[6000]}", json={"bitrix_user_id": 4565}, headers=hdr(1000))
    monkeypatch.setattr(settings, "bitrix_webhook", "https://x.bitrix24.kz/rest/1/key/")
    calls = []

    def fake_call(method, params):
        calls.append((method, params))
        if method == "crm.deal.update":
            DEALS["1601"].update({k: v for k, v in params["fields"].items() if not isinstance(v, (dict, list))})
        return {"result": True}
    monkeypatch.setattr(bxw, "CALL", fake_call)
    old = dict(DEALS["1601"])
    try:
        body = {"service": "mural", "area": 60, "level": "medium", "extras": ["height"]}
        # без расчёта и без КП — нельзя
        assert c.post("/api/bx/deals/1601/kp-agreed", headers=hdr(6000)).status_code == 400
        assert c.post("/api/bx/deals/1601/price/save", json=body, headers=hdr(6000)).json()["bx"] == "ok"
        r = c.post("/api/bx/deals/1601/kp-agreed", headers=hdr(6000))
        assert r.status_code == 400 and "КП" in r.json()["detail"]
        DEALS["1601"][bxw.F_KP] = [{"id": 5, "downloadUrl": "https://x/kp.pdf"}]
        a = c.post("/api/bx/deals/1601/kp-agreed", headers=hdr(6000)).json()
        assert a["total"] == 1310000 and a["by"] == "P6000"
        assert "клиент согласовал КП на 1 310 000 ₸" in calls[-1][1]["fields"]["COMMENT"]
        assert float(DEALS["1601"]["OPPORTUNITY"]) == 1310000 and DEALS["1601"].get("IS_MANUAL_OPPORTUNITY") == "Y"   # HEAD 04.12: сумма — в сделку, закреплена
        assert c.post("/api/bx/deals/1601/kp-agreed", headers=hdr(6000)).status_code == 400   # второй раз — нет
        assert c.get("/api/bx/deals/1601/full", headers=hdr(6000)).json()["kp_agreed"]["total"] == 1310000
        # канбан: ✓ факт; ориентир поверх расчёта и согласованной цены не ставится
        row = next(x for x in c.get("/api/bx/deals?fresh=1", headers=hdr(6000)).json()["deals"] if x["id"] == 1601)
        assert row["price"] == "fact" and row["sum"] == 1310000
        assert c.post("/api/bx/deals/1601/fields", json={"estimate": 900000}, headers=hdr(6000)).status_code == 409
        # HEAD 30.11: калькулятор — ориентир; после согласования пересчёт пишет нормы, но сумму сделки не трогает
        r = c.post("/api/bx/deals/1601/price/save", json={**body, "area": 80}, headers=hdr(6000))
        assert r.status_code == 200 and "OPPORTUNITY" not in calls[-1][1]["fields"]
        assert "ориентир; сумма сделки — итог с клиентом 1 310 000 ₸" in calls[-1][1]["fields"]["COMMENT"]
        assert float(DEALS["1601"]["OPPORTUNITY"]) == 1310000
        assert c.post("/api/bx/deals/1601/price/save", json=body, headers=hdr(6000)).status_code == 200
        assert c.post("/api/bx/deals/1601/calc", json={"area": 80}, headers=hdr(6000)).status_code == 409
        # снять: с причиной, остаётся в истории
        assert c.post("/api/bx/deals/1601/kp-agreed/undo", json={"reason": ""}, headers=hdr(6000)).status_code == 422
        assert c.post("/api/bx/deals/1601/kp-agreed/undo", json={"reason": "клиент добавил стену"}, headers=hdr(6000)).json()["ok"]
        assert "снял согласование КП (1 310 000 ₸): клиент добавил стену" in calls[-1][1]["fields"]["COMMENT"]
        assert c.post("/api/bx/deals/1601/price/save", json={**body, "area": 80}, headers=hdr(6000)).json()["bx"] == "ok"
        with db.pool.connection() as conn:
            rows = conn.execute("SELECT undo_reason FROM kp_agreed WHERE deal_id=1601").fetchall()
        assert [x["undo_reason"] for x in rows] == ["клиент добавил стену"]
        assert c.get("/api/bx/deals/1601/full", headers=hdr(6000)).json()["kp_agreed"] is None
        row = next(x for x in c.get("/api/bx/deals?fresh=1", headers=hdr(6000)).json()["deals"] if x["id"] == 1601)
        assert row["price"] == "calc"
        r = c.post("/api/bx/deals/1601/fields", json={"estimate": 900000}, headers=hdr(6000))
        assert r.status_code == 409 and "из расчёта" in r.json()["detail"]
    finally:
        DEALS["1601"].clear()
        DEALS["1601"].update(old)


def test_doc_copy_to_drive(bxc, monkeypatch, tmp_path):
    """Документы из приложения (КП, договор, счёт, АВР): в Битриксе — у сделки, копия — в папку сделки ДОКУМЕНТЫ (HEAD 26.11)."""
    from artgame import drive
    up = []

    class D:
        def upload(self, parent, name, data, mime):
            up.append((parent, name, data, mime))
            return "drv1"
    monkeypatch.setattr(drive, "Drive", D)
    monkeypatch.setattr(drive, "ensure_folders", lambda conn, obj, d=None: {"doc": "DOCS-" + str(obj["id"])})
    f = tmp_path / "x.bin"
    f.write_bytes(b"%PDF")
    bxw.to_drive(1601, f, "КП ARTGAME №1601.pdf")          # объекта ещё нет — папки нет, молча пропускаем
    assert up == []
    with db.pool.connection() as conn:
        conn.execute("INSERT INTO objects (id, title, status) VALUES (1601, 'Кафе', 'early') ON CONFLICT (id) DO NOTHING")
    bxw.to_drive(1601, f, "КП ARTGAME №1601.pdf")
    bxw.to_drive(1601, f, "ARTGAME_Dogovor_1601.docx")
    assert [(p, n, m) for p, n, _, m in up] == [
        ("DOCS-1601", "КП ARTGAME №1601.pdf", "application/pdf"),
        ("DOCS-1601", "ARTGAME_Dogovor_1601.docx", "application/vnd.openxmlformats-officedocument.wordprocessingml.document")]
    monkeypatch.setattr(D, "upload", lambda self, *a: (_ for _ in ()).throw(RuntimeError("Диск не ответил")))
    bxw.to_drive(1601, f, "АВР 1601.xlsx")                  # ошибка Диска — не падаем, пишем в журнал
    with db.pool.connection() as conn:
        acts = [r["action"] for r in conn.execute("SELECT action FROM audit_log WHERE entity_id='1601' AND action LIKE 'doc_to_drive%%' ORDER BY id").fetchall()]
    assert acts == ["doc_to_drive", "doc_to_drive", "doc_to_drive_error"]


def test_agreed_sum_manual(bxc, monkeypatch):
    """HEAD 30.11 (ФОК Атырау): итог с клиентом вписывает МОП; другой, чем калькулятор, — с причиной; калькулятор его не трогает;
    расчёт для замка не обязателен; HEAD видит пометку в паспорте."""
    from artgame import fill
    c, ids = bxc
    c.post(f"/api/people/{ids[6000]}", json={"bitrix_user_id": 4565}, headers=hdr(1000))
    monkeypatch.setattr(settings, "bitrix_webhook", "https://x.bitrix24.kz/rest/1/key/")
    calls = []

    def fake_call(method, params):
        calls.append((method, params))
        if method == "crm.deal.update":
            DEALS["1601"].update({k: v for k, v in params["fields"].items() if not isinstance(v, (dict, list))})
        return {"result": True}
    monkeypatch.setattr(bxw, "CALL", fake_call)
    old = dict(DEALS["1601"])
    try:
        # без расчёта: нужна причина
        r = c.post("/api/bx/deals/1601/sum-manual", json={"total": 9787500}, headers=hdr(6000))
        assert r.status_code == 422 and "причину" in r.json()["detail"]
        body = {"service": "mural", "area": 60, "level": "medium", "extras": ["height"]}
        assert c.post("/api/bx/deals/1601/price/save", json=body, headers=hdr(6000)).json()["bx"] == "ok"
        assert float(DEALS["1601"]["OPPORTUNITY"]) == 1310000
        # совпал с расчётом — без причины
        a = c.post("/api/bx/deals/1601/sum-manual", json={"total": 1310000}, headers=hdr(6000)).json()
        assert a["total"] == 1310000 and not a["manual"]
        # другая сумма — с причиной; старое согласование снимается, в ленте сделки — было/калькулятор/причина
        assert c.post("/api/bx/deals/1601/sum-manual", json={"total": 1450000, "reason": "ок"}, headers=hdr(6000)).status_code == 422
        a = c.post("/api/bx/deals/1601/sum-manual", json={"total": 1450000, "reason": "сумма по договору"}, headers=hdr(6000)).json()
        assert a["total"] == 1450000 and a["manual"] and a["calc_total"] == 1310000 and a["reason"] == "сумма по договору"
        assert float(DEALS["1601"]["OPPORTUNITY"]) == 1450000
        upd = [x for m, x in calls if m == "crm.timeline.comment.add"]
        assert "итог с клиентом 1 450 000 ₸ (было 1 310 000 ₸; калькулятор: 1 310 000 ₸): сумма по договору" in upd[-1]["fields"]["COMMENT"]
        with db.pool.connection() as conn:
            assert conn.execute("SELECT count(*) AS n FROM kp_agreed WHERE deal_id=1601 AND undone_at IS NULL").fetchone()["n"] == 1
        # калькулятор сумму не перезаписывает
        assert c.post("/api/bx/deals/1601/price/save", json=body, headers=hdr(6000)).status_code == 200
        assert float(DEALS["1601"]["OPPORTUNITY"]) == 1450000
        # замок: «Расчёт» засчитан итогом, даже без сохранённого расчёта
        with db.pool.connection() as conn:
            conn.execute("DELETE FROM deal_calc WHERE deal_id=1601")
        st = fill.state(DEALS["1601"], {"kp_agreed": {"total": 1450000, "manual": True}}, None)
        assert next(x for x in st["items"] if x["key"] == "calc")["ok"]
        # не МОП — нельзя
        assert c.post("/api/bx/deals/1601/sum-manual", json={"total": 1, "reason": "проверка"}, headers=hdr(1001)).status_code in (403, 404)
    finally:
        DEALS["1601"].clear()
        DEALS["1601"].update(old)
