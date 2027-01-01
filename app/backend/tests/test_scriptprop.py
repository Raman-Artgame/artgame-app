"""Предложения по скриптам (HEAD 30.11 «Почему так коряво и почему это в пульте?»): Было / Стало / Почему,
«Принять в скрипт» — правка у всех МОП; старое обращение «Доработка · Скрипт» переносится само; на Пульте — счётчик."""
import json

from artgame import db, places, scriptprop
from artgame.config import settings
from conftest import hdr

OLD = ("[Имя], здравствуйте! Точную сумму посчитаю после замера, но ориентир назову сразу: роспись стоит от 17 000 до 27 000 тг "
       "за м² в зависимости от сложности рисунка, минимальный заказ 120 000 тг. Пришлёте фото стены и размеры? Тогда назову вилку под ваш проект.")
NEW = ("[Имя], здравствуйте! Точную сумму посчитаю после замера, но ориентир назову сразу: роспись стоит от 17 000 до 27 000 тг "
       "за м² в зависимости от сложности рисунка, для крупных объектов меньше. Минимальный заказ 120 000 тг. Подскажите размеры стены и город?")


def setup(client, monkeypatch, tmp_path):
    key = "11" * 32
    monkeypatch.setattr(settings, "content_key", key)
    monkeypatch.setattr(places, "ROOT", tmp_path)
    (tmp_path / "mop").mkdir()
    data = {"scr": {"p1": [["Цена", [{"c": "С6", "s": "Ориентир цены", "ru": OLD}, {"c": "С7", "s": "Дорого", "ru": "Понимаю…"}]]], "p2": []},
            "algo": {"steps": []}}
    (tmp_path / "mop" / "scripts.json.enc").write_bytes(places.encrypt(json.dumps(data).encode(), "mop/scripts.json", key))
    client.post("/api/register", json={"full_name": "HEAD"}, headers=hdr(1000))
    pid = client.post("/api/register", json={"full_name": "Ануар Минкеев"}, headers=hdr(6000)).json()["id"]
    client.post(f"/api/people/{pid}", json={"role_code": "mop", "zones": ["sales"]}, headers=hdr(1000))
    client.post("/api/register", json={"full_name": "Художник"}, headers=hdr(2000))
    return pid


def test_old_feedback_moves_out_of_pulse(client, monkeypatch, tmp_path):
    pid = setup(client, monkeypatch, tmp_path)
    text = (f'Текущий скрипт "{OLD}" Я бы изменил следующим образом "{NEW}" ______ Что поменялось и почему? '
            '- Убрал фразу "Итог зависит от площади и сложности" - Поскольку эта фраза повторяется - Добавил «для крупных объектов меньше»')
    client.post("/api/feedback", json={"kind": "idea", "text": text, "place": "Скрипт"}, headers=hdr(6000))
    client.post("/api/feedback", json={"kind": "bug", "text": "Не грузится смена", "place": "Смена"}, headers=hdr(6000))
    pulse = client.get("/api/head/pulse", headers=hdr(1000)).json()
    assert pulse["script_props"] == 1 and [f["place"] for f in pulse["feedback"]] == ["Смена"]   # в «Обращениях» — только своё
    r = client.get("/api/scripts/proposals", headers=hdr(1000)).json()
    s = r["items"][0]
    assert s["code"] == "С6" and s["was"] == OLD and s["proposed"] == NEW and s["person_id"] == pid
    assert s["why"].startswith("— Убрал фразу") and "\n— Поскольку" in s["why"]
    assert {c["c"] for c in r["codes"]} == {"С6", "С7"}
    mine = client.get("/api/feedback/my", headers=hdr(6000)).json()["items"]
    assert any(f["status"] == "done" and "Перенесено" in (f["answer"] or "") for f in mine)
    # HEAD принимает (поправив «Стало») — у всех МОП новый текст, автору ответ
    sent = []
    monkeypatch.setattr(scriptprop, "_send", lambda tg, t: sent.append(t))
    x = client.post(f"/api/scripts/proposals/{s['id']}", json={"accept": True, "now": NEW + " Спасибо!"}, headers=hdr(1000)).json()
    assert x["status"] == "accepted"
    scr = client.get("/api/bx/scripts", headers=hdr(6000)).json()
    it = scr["scr"]["p1"][0][1][0]
    assert it["ru"] == NEW + " Спасибо!" and it["upd"]
    assert client.post(f"/api/scripts/proposals/{s['id']}", json={"accept": False, "answer": "нет"}, headers=hdr(1000)).status_code == 409
    assert client.get("/api/head/pulse", headers=hdr(1000)).json()["script_props"] == 0


def test_mop_proposes_head_rejects(client, monkeypatch, tmp_path):
    setup(client, monkeypatch, tmp_path)
    assert client.post("/api/scripts/proposals", json={"code": "С7", "now": "Понимаю…"}, headers=hdr(6000)).status_code == 422
    assert client.post("/api/scripts/proposals", json={"code": "С7", "now": "Понимаю вас!"}, headers=hdr(2000)).status_code == 403
    s = client.post("/api/scripts/proposals", json={"code": "С7", "now": "Понимаю вас! Покажу дешевле", "why": "мягче"}, headers=hdr(6000)).json()
    assert s["was"] == "Понимаю…" and s["status"] == "new"
    assert client.post(f"/api/scripts/proposals/{s['id']}", json={"accept": False}, headers=hdr(1000)).status_code == 422   # без ответа
    assert client.post(f"/api/scripts/proposals/{s['id']}", json={"accept": False, "answer": "x"}, headers=hdr(6000)).status_code == 403
    r = client.post(f"/api/scripts/proposals/{s['id']}", json={"accept": False, "answer": "оставим как есть"}, headers=hdr(1000)).json()
    assert r["status"] == "rejected"
    mine = client.get("/api/scripts/proposals", headers=hdr(6000)).json()["items"]
    assert mine[0]["answer"] == "оставим как есть" and not client.get("/api/scripts/proposals", headers=hdr(6000)).json()["codes"]
    with db.pool.connection() as c:
        assert not c.execute("SELECT 1 FROM script_overrides").fetchone()


def test_parse_plain_text():
    x = scriptprop.parse("Предлагаю в С8 спрашивать про сроки раньше цены")
    assert x["was"] == "" and x["now"].startswith("Предлагаю") and x["why"] == ""
