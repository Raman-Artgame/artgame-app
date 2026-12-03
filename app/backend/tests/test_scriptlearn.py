"""Скрипты учатся сами раз в неделю (HEAD 03.12 «Claude меняет сам»): правка реплики и новая ситуация вступают сразу,
старый текст — в script_proposals.was, цифры менять нельзя, HEAD — сводка в Telegram."""
import json

from artgame import notify, places, scriptlearn, scriptprop
from artgame.config import settings

OLD = "Ориентир назову сразу: роспись от 17 000 до 27 000 тг за м², минимальный заказ 120 000 тг."


def setup(client, monkeypatch, tmp_path):
    from artgame import db
    key = "11" * 32
    monkeypatch.setattr(settings, "content_key", key)
    monkeypatch.setattr(settings, "anthropic_key", "k")
    monkeypatch.setattr(places, "ROOT", tmp_path)
    (tmp_path / "mop").mkdir()
    data = {"scr": {"p1": [["Цена", [{"c": "С6", "s": "Ориентир цены", "ru": OLD}, {"c": "С7", "s": "Дорого", "ru": "Понимаю…"}]]],
                    "p2": []}, "algo": {"steps": []}}
    (tmp_path / "mop" / "scripts.json.enc").write_bytes(places.encrypt(json.dumps(data).encode(), "mop/scripts.json", key))
    with db.pool.connection() as c:
        c.execute("INSERT INTO people (tg_id, full_name, role_code, status) VALUES (1000, 'HEAD', 'head', 'active') ON CONFLICT (tg_id) DO NOTHING")
    monkeypatch.setattr(scriptlearn, "collect", lambda conn, since: [f"Клиент: вопрос {i}" for i in range(6)])
    tgs = []
    monkeypatch.setattr(notify, "SEND", lambda tg, text, rows=None: tgs.append(text))
    return tgs


def test_week_changes_apply_and_guard_numbers(client, monkeypatch, tmp_path):
    from artgame import db
    tgs = setup(client, monkeypatch, tmp_path)
    good = OLD.replace("Ориентир назову сразу:", "[Имя], ориентир назову сразу:")
    monkeypatch.setattr(scriptlearn, "ask", lambda scripts, dialogs: [
        {"code": "С6", "title": "", "now": good, "why": "клиенты не понимали"},
        {"code": "С7", "title": "", "now": "Понимаю. Можем сделать за 90 000 тг", "why": "дорого"},       # новая цифра — нельзя
        {"code": "", "title": "Клиент просит эскиз бесплатно", "now": "Эскиз делаем после аванса, покажу примеры работ.", "why": "3 раза"},
        {"code": "", "title": "Скидка", "now": "Сделаем за 150 000", "why": "x"},                         # цена в новой — нельзя
    ])
    r = scriptlearn.run()
    assert [d["code"] for d in r["done"]] == ["С6", "Н1"] and len(r["skipped"]) == 2
    with db.pool.connection() as c:
        data = scriptprop.scripts_for(c)
        rows = c.execute("SELECT code, was, status FROM script_proposals ORDER BY id").fetchall()
    items = {it["c"]: it for it in scriptprop._items(data)}
    assert items["С6"]["ru"] == good and items["С7"]["ru"] == "Понимаю…"
    assert items["Н1"]["s"] == "Клиент просит эскиз бесплатно" and data["scr"]["p2"][-1][0].startswith("Новые ситуации")
    assert rows[0]["was"] == OLD and all(x["status"] == "accepted" for x in rows)    # старый текст сохранён
    assert "С6" in tgs[-1] and "Н1" in tgs[-1]


def test_skip_without_key_or_dialogs(client, monkeypatch, tmp_path):
    setup(client, monkeypatch, tmp_path)
    monkeypatch.setattr(scriptlearn, "collect", lambda conn, since: ["Клиент: привет"])
    assert "мало диалогов" in scriptlearn.run()["skip"]
    monkeypatch.setattr(settings, "anthropic_key", "")
    assert scriptlearn.run() == {"skip": "нет ключа Claude"}
