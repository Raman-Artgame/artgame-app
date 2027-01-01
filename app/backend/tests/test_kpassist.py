"""Помощник КП: правки словами (HEAD 04.12) — в КП только то, что написал человек."""
import json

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
    st = {**STATE, "items": [{"n": i} for i in range(1, kpassist.MAX_ITEMS + 1)]}
    good, bad = kpassist.check([{"op": "add_item", "name": "Ещё", "qty": None, "price": None},
                                {"op": "remove_item", "n": 1}, {"op": "remove_item", "n": 3}, {"op": "remove_item", "n": 99}],
                               "убери 1 и 3 позицию, добавь ещё", st)
    assert [g["n"] for g in good if g["op"] == "remove_item"] == [3, 1]   # с конца — номера не съезжают
    assert not any(g["op"] == "add_item" for g in good) and "40 позиций" in bad[0]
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


# Смета HEAD 14.12 (скрин): 7 позиций в шт., итог с НДС 7 147 920 = 6 162 000 + 16 %, условия текстом.
SMETA = """подробная смета с краской, оборудованием сумма с ндс 7 147 920:
Фасадная краска 9л (Parad / Marshal) 65 шт цена 25 000 сумма 1625000
аэрозольная краска Loop (Италия) 180 шт 4000 тг сумма -
Грунтовка Remolux 20 шт 4000 тг сумма -
Художественные расходники (кисти, валики, кюветы, пленка)  1 шт 85 000 тг
Пластиковые трафареты 1 шт 377 000 тг
Транспортные расходы 1 шт 125 000
оплата работы художникам 1 шт 3 150 000 тг

Работы выполняются "ПОД КЛЮЧ" с полной организацией и реализацией проекта на объекте. На выполненные работы предоставляется гарантия 3 год в соответствии с условиями договора.
Для начала работ необходим авансовый платеж. 50%"""
NOTE = ('Работы выполняются "ПОД КЛЮЧ" с полной организацией и реализацией проекта на объекте. На выполненные работы '
        'предоставляется гарантия 3 год в соответствии с условиями договора.\nДля начала работ необходим авансовый платеж. 50%')


def _op(op, **kw):   # правка, как её отдаёт ИИ по схеме: все поля, пустое — "" / 0 / -1
    base = {"op": op, "field": "", "value": "", "n": 0, "name": "", "sub": "", "qty": "", "unit": "", "price": "", "sum": "",
            "variant": 0, "page": "", "count": -1}
    return {**base, **kw}


def test_schema_has_no_nulls():
    """400 на смете (14.12): в схеме ответа больше нет null и enum с null."""
    txt = json.dumps(kpassist.SCHEMA)
    assert "null" not in txt and "None" not in txt


def test_smeta_head():
    rows = [("Фасадная краска 9л (Parad / Marshal)", "65", "25000", "1625000"), ("аэрозольная краска Loop (Италия)", "180", "4000", ""),
            ("Грунтовка Remolux", "20", "4000", ""), ("Художественные расходники (кисти, валики, кюветы, пленка)", "1", "85000", ""),
            ("Пластиковые трафареты", "1", "377000", ""), ("Транспортные расходы", "1", "125000", ""),
            ("оплата работы художникам", "1", "3150000", "")]
    ops = [_op("mode", value="own"), *[_op("add_item", name=n, qty=q, unit="шт.", price=p, sum=s) for n, q, p, s in rows],
           _op("clear_items"), _op("set", field="vatmode", value="top"), _op("set", field="advance", value="50"),
           _op("set", field="warranty", value="36"), _op("set", field="note", value=NOTE)]
    good, bad = kpassist.check(ops, SMETA, STATE)
    assert good[0] == {"op": "clear_items"}                                # старая позиция КП уходит первой
    items = [g for g in good if g["op"] == "add_item"]
    assert len(items) == 7 and items[0] == {"op": "add_item", "name": rows[0][0], "qty": "65", "unit": "шт.", "price": "25000", "variant": 0}
    assert sum(float(i["qty"]) * float(i["price"]) for i in items) == 6162000      # × 1,16 = 7 147 920 — итог HEAD
    sets = {g["field"]: g["value"] for g in good if g["op"] == "set"}
    assert sets == {"vatmode": "top", "advance": "50", "warranty": "36", "note": NOTE}   # «3 год» → 36 мес.
    assert not bad, bad


def test_smeta_wrong_sum_is_reported():
    good, bad = kpassist.check([_op("add_item", name="Фасадная краска", qty="65", unit="шт.", price="25000", sum="1625")],
                               "Фасадная краска 65 шт по 25000 сумма 1625", {**STATE, "items": []})
    assert good[0]["price"] == "25000" and "1 625 000" in bad[0]
    # гарантия 5 лет, а ИИ написал 36 — не вписываем
    good, bad = kpassist.check([_op("set", field="warranty", value="36")], "гарантия 5 лет", STATE)
    assert not good and bad
