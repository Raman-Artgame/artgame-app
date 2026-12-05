"""Старый шаблон «от 10 000 за м²» в скриптах МОП — ориентир из «Значений» (разбор переписок 04.12, «запускаем всё» HEAD)."""
from artgame import bx, scriptprop


def test_old_floor_replaced(monkeypatch):
    monkeypatch.setattr(bx, "_vals", lambda: {"mural.easy.a": 12000})
    data = {"scr": {"p1": [["Цена", [{"c": "P1", "ru": "Роспись от 10 000 ₸ за м², в среднем 12–20 тыс/м²"},
                                       {"c": "P2", "ru": "для проектов от 100 м² — от 10 тыс. за м²"},
                                       {"c": "P3", "ru": "Минимальный заказ — по калькулятору"}]]]}}
    out = scriptprop.fix_prices(data)
    it = {x["c"]: x for x in out["scr"]["p1"][0][1]}
    assert it["P1"]["ru"] == "Роспись от 12 000 ₸ за м², в среднем 12–20 тыс/м²" and it["P1"]["upd"]
    assert it["P2"]["ru"] == "для проектов от 100 м² — от 12 000 ₸ за м²"
    assert it["P3"]["ru"] == "Минимальный заказ — по калькулятору" and "upd" not in it["P3"]
