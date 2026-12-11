"""Помощник КП: правки словами (HEAD 04.12) — в КП только то, что написал человек."""
from artgame import db, kpassist, places
from artgame.config import settings
from conftest import hdr
from test_places import placed  # noqa: F401 — фикстура места

STATE = {"mode": "own", "fields": {"client": "ТОО Кофейня Юг", "days": "", "concept": ""},
         "items": [{"n": 1, "name": "Картина 100 × 150 см", "qty": "2", "unit": "шт.", "price": "240000"}],
         "pages": {"sketch": True, "about": True}, "photos": 0}


def test_numbers_from_text():
    n = kpassist.numbers("Роспись колонн 4 шт по 50 тыс, срок 10 дней, ещё 240 000 и 1,5 м")
    assert {4, 50, 50000, 10, 240000, 1.5} <= n


def test_check_keeps_only_what_person_said():
    ops = [
        {"op": "add_item", "name": "Роспись колонн", "sub": None, "qty": "4", "unit": "шт.", "price": "50000", "variant": 0},
        {"op": "set", "field": "days", "value": "10"},
        {"op": "set", "field": "warranty", "value": "12"},                       # гарантии в тексте нет — выдумка
        {"op": "set", "field": "desc", "value": "Космическая тема с планетами"},  # описания в тексте нет — выдумка
        {"op": "set", "field": "tech", "value": "Кисть, аэрограф"},               # техники в тексте нет
        {"op": "hide_page", "page": "about"},
        {"op": "photos", "count": 2},
        {"op": "edit_item", "n": 1, "price": "999999"},                          # цены нет в тексте
    ]
    good, bad = kpassist.check(ops, "добавь роспись колонн 4 шт по 50 тыс, срок 10 дней, убери лист о нас, ещё 2 фото", STATE)
    assert {"op": "add_item", "name": "Роспись колонн", "qty": "4", "unit": "шт.", "price": "50000", "variant": 0} in good
    assert {"op": "set", "field": "days", "value": "10"} in good
    assert {"op": "hide_page", "page": "about"} in good and {"op": "photos", "count": 2} in good
    assert not any(g.get("field") in ("warranty", "desc", "tech") for g in good)
    assert not any(g["op"] == "edit_item" for g in good)
    assert len(bad) == 4, bad


def test_check_limits_and_order():
    st = {**STATE, "items": [{"n": i} for i in range(1, 5)]}
    good, bad = kpassist.check([{"op": "add_item", "name": "Ещё", "qty": None, "price": None},
                                {"op": "remove_item", "n": 1}, {"op": "remove_item", "n": 3}, {"op": "remove_item", "n": 9}],
                               "убери 1 и 3 позицию, добавь ещё", st)
    assert [g["n"] for g in good if g["op"] == "remove_item"] == [3, 1]   # с конца — номера не съезжают
    assert not any(g["op"] == "add_item" for g in good) and "4 позиции" in bad[0]
    # переименовать то, что уже есть в КП, — можно (слова уже в КП)
    good, bad = kpassist.check([{"op": "set", "field": "client", "value": "Кофейня Юг"}], "убери ТОО из заказчика", STATE)
    assert good == [{"op": "set", "field": "client", "value": "Кофейня Юг"}] and not bad


def test_endpoint(placed, monkeypatch):  # noqa: F811
    placed.post("/api/register", json={"full_name": "HEAD"}, headers=hdr(1000))
    with db.pool.connection() as conn:
        pid = conn.execute("SELECT id FROM people WHERE tg_id=1000").fetchone()["id"]
    base = f"/api/p/mop/{places.token(pid, 'mop')}/_kp/assist"
    monkeypatch.setattr(settings, "anthropic_key", "")
    assert placed.post(base, json={"text": "срок 10 дней", "state": STATE}).status_code == 503
    monkeypatch.setattr(settings, "anthropic_key", "k")
    seen = {}

    def ask(text, state):
        seen["text"] = text
        return {"reply": "Поставил срок 10 дней.", "ops": [{"op": "set", "field": "days", "value": "10"},
                                                            {"op": "set", "field": "advance", "value": "70"}],
                "_usd": 0.012, "_model": "claude-haiku-5-5"}
    monkeypatch.setattr(kpassist, "ask", ask)
    r = placed.post(base, json={"text": "срок 10 дней", "state": STATE}).json()
    assert r["ops"] == [{"op": "set", "field": "days", "value": "10"}] and r["rejected"] and r["reply"]
    with db.pool.connection() as conn:
        a = conn.execute("SELECT data FROM audit_log WHERE action='kp_assist'").fetchone()["data"]
    assert a["usd"] == 0.012 and a["ops"] == ["set"]
    assert placed.post(base.replace("/mop/", "/art/"), json={"text": "срок 10 дней"}).status_code in (403, 404)
    monkeypatch.setattr(kpassist, "_limit", lambda: 1)
    assert placed.post(base, json={"text": "срок 10 дней", "state": STATE}).status_code == 429
