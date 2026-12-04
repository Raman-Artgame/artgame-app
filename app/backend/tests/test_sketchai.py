"""HEAD 03.12 «да давай»: ИИ-черновики эскизов по брифу — идеи Claude, картинки модели, пилот двух моделей вслепую."""
import base64
import io
import json
import re
from pathlib import Path
from types import SimpleNamespace

from PIL import Image

from artgame import ai, db, drive, sketchai
from artgame.config import settings
from conftest import hdr
from test_cabinets import dz  # noqa: F401


def jpeg(w=40, h=30) -> bytes:
    b = io.BytesIO()
    Image.new("RGB", (w, h), (200, 100, 50)).save(b, "JPEG")
    return b.getvalue()


class FakeClaude:
    def __init__(self):
        self.calls = []
        self.messages = self

    def create(self, **kw):
        self.calls.append(kw)
        if "Базовая часть" in kw["messages"][0]["content"][-1]["text"]:   # промпт для ChatGPT
            out = {"title": "Кофейня линией", "prompt": "Прикладываю фото стены. Нарисуй тонкой линией чашки, акцент #c4643f."}
            return SimpleNamespace(stop_reason="end_turn", content=[SimpleNamespace(type="text", text=json.dumps(out))])
        n = int(re.search(r"Дай (\d+)", kw["messages"][0]["content"][-1]["text"])[1])
        out = {"concepts": [{"title": f"Идея {i}", "idea": f"Суть {i}", "prompt": f"Edit the first image: mural {i}"} for i in range(n)]}
        return SimpleNamespace(stop_reason="end_turn", content=[SimpleNamespace(type="text", text=json.dumps(out))])


def setup(monkeypatch, claude, images=("openai",)):
    monkeypatch.setattr(sketchai, "RUN", lambda fn, *a: fn(*a))
    monkeypatch.setattr(ai, "client", lambda timeout=60: claude)
    monkeypatch.setattr(settings, "anthropic_key", "k")
    monkeypatch.setattr(settings, "openai_key", "o" if "openai" in images else "")
    monkeypatch.setattr(settings, "google_ai_key", "g" if "google" in images else "")
    monkeypatch.setattr(drive, "save_photo", lambda *a, **k: "drv-ai")
    monkeypatch.setattr(sketchai, "_download", lambda drive_id: jpeg(3000, 2000))
    sent = []

    def post(url, **kw):
        sent.append((url, kw))
        if "openai" in url:
            return SimpleNamespace(status_code=200, text="", json=lambda: {"data": [{"b64_json": base64.b64encode(jpeg()).decode()}]})
        return SimpleNamespace(status_code=200, text="", json=lambda: {"candidates": [{"content": {"parts": [
            {"inlineData": {"mimeType": "image/png", "data": base64.b64encode(jpeg()).decode()}}]}}]})
    monkeypatch.setattr(sketchai.httpx, "post", post)
    return sent


def test_refs_in_sync_with_briefdata():
    src = (Path(__file__).resolve().parents[2] / "frontend" / "src" / "briefdata.js").read_text(encoding="utf-8")
    cards = re.findall(r"C\('((?:[^'\\]|\\.)*)', '(?:[^'\\]|\\.)*', '(?:[^'\\]|\\.)*', '(?:[^'\\]|\\.)*', '([a-z0-9-]+)'\)", src)
    assert cards and {n for n, _ in cards} == set(sketchai.REFS["likes"])
    for name in sketchai.REFS["pals"]:
        assert f"['{name}'," in src


def test_task_sketches(client, dz, monkeypatch):  # noqa: F811
    ids, _ = dz
    claude = FakeClaude()
    sent = setup(monkeypatch, claude)
    t = client.post("/api/bx/deals/1601/design-tasks", json={"title": "Кофейня", "note": "Стена у бара", "deadline": "2026-12-20"}, headers=hdr(1000)).json()
    with db.pool.connection() as c:
        c.execute("UPDATE design_tasks SET client_brief=%s WHERE id=%s",
                  (json.dumps({"cat": ["Кафе и рестораны"], "likes": ["Меловая доска"], "pal": ["Терракота"], "skip": ["Текста"]}), t["id"]))
    client.post("/api/design/deal/1601/object", headers=hdr(7000))
    with db.pool.connection() as c:
        c.execute("""INSERT INTO files (client_uid, object_id, kind, name, mime, size, status, uploaded_by, drive_id, note)
                     VALUES (gen_random_uuid(), 1601, 'brief', 'wall.jpg', 'image/jpeg', 10, 'ready', %s, 'drv-wall', 'от клиента')""", (ids[7000],))
        # опыт студии: прошлая сделка-кофейня, клиент утвердил эскиз, дизайнер взял ИИ-идею «Беру»
        c.execute("INSERT INTO objects (id, title) VALUES (1500, 'Кофейня прошлая') ON CONFLICT DO NOTHING")
        old = c.execute("""INSERT INTO design_tasks (deal_id, deal_title, title, created_by, deadline, client_brief)
                           VALUES (1500, 'Кофейня прошлая', 'Стена', %s, '2026-11-01', %s) RETURNING id""",
                        (ids[7000], json.dumps({"cat": ["Кафе и рестораны"]}))).fetchone()["id"]
        c.execute("""INSERT INTO files (client_uid, object_id, kind, name, mime, size, status, uploaded_by, drive_id, approved_at)
                     VALUES (gen_random_uuid(), 1500, 'design', 'ok.jpg', 'image/jpeg', 10, 'ready', %s, 'drv-ok', now())""", (ids[7000],))
        c.execute("""INSERT INTO design_ai_drafts (task_id, deal_id, batch, title, idea, status, mark, created_by)
                     VALUES (%s, 1500, gen_random_uuid(), 'Кофейные зёрна', 'Крупные зёрна по стене', 'done', 'pick', %s)""", (old, ids[7000]))

    # художник не видит, дизайнер видит: ключи есть, фото стены есть
    assert client.get(f"/api/design/tasks/{t['id']}/ai-sketches", headers=hdr(2000)).status_code == 403
    g = client.get(f"/api/design/tasks/{t['id']}/ai-sketches", headers=hdr(7100)).json()
    assert g["on"] and g["images"] and g["wall"] and g["items"] == []

    r = client.post(f"/api/design/tasks/{t['id']}/ai-sketches", json={}, headers=hdr(7100)).json()
    assert [x["status"] for x in r["items"]] == ["done"] * 3 and all(x["thumb"] for x in r["items"]) and "provider" not in r["items"][0]
    # Claude получил фото стены, пример из колоды, утверждённый эскиз прошлой кофейни, бриф с палитрой и «чего не надо»
    msg = claude.calls[0]["messages"][0]["content"]
    assert sum(1 for x in msg if x["type"] == "image") == 3
    assert "Кофейные зёрна: Крупные зёрна" in msg[-1]["text"] and r["items"][0]["learned"] == 2
    assert r["quota"] == {"pics": 3, "pics_max": 3, "fixes": 0, "fixes_max": 2, "finals": 0, "finals_max": 1, "asked": None, "ask_note": ""}
    # +2 правки словами сверх квоты (HEAD 03.12 «да»): третья правка уже упирается в квоту картинок
    first = r["items"][0]["id"]
    for _ in range(2):
        r = client.post(f"/api/design/tasks/{t['id']}/ai-sketches", json={"from_id": first, "ask": "теплее"}, headers=hdr(7100)).json()
    assert r["quota"]["fixes"] == 2 and r["quota"]["pics"] == 3
    assert "Терракота #c4643f" in msg[-1]["text"] and "Чего НЕ надо: Текста" in msg[-1]["text"] and "Меловая доска (" in msg[-1]["text"]
    assert claude.calls[0]["model"] == "claude-sonnet-5-5"
    url, kw = sent[0]
    assert url.endswith("/images/edits") and kw["data"]["model"] == "gpt-image-2" and len(kw["files"]) == 2   # утверждённый — только Claude
    with db.pool.connection() as c:
        assert c.execute("SELECT count(*) AS n FROM files WHERE kind='ai' AND object_id=1601").fetchone()["n"] == 5

    # квота на задание кончилась: дизайнер просит ещё, разрешает только HEAD лично
    first = r["items"][0]["id"]
    assert "3 из 3" in client.post(f"/api/design/tasks/{t['id']}/ai-sketches", json={"from_id": first, "ask": "больше синего"}, headers=hdr(7100)).json()["detail"]
    r = client.post(f"/api/design/tasks/{t['id']}/ai-more", json={"note": "клиент хочет синее"}, headers=hdr(7100)).json()
    assert r["quota"]["asked"] and not r["grant"]
    assert client.post(f"/api/design/tasks/{t['id']}/ai-more", json={"grant": True}, headers=hdr(7100)).status_code == 403
    assert client.post(f"/api/design/tasks/{t['id']}/ai-more", json={"grant": True}, headers=hdr(7000)).status_code == 403   # Главный — нет
    assert client.get("/api/design/ai-asks", headers=hdr(7000)).status_code == 403
    a = client.get("/api/design/ai-asks", headers=hdr(1000)).json()["items"]
    assert a[0]["task_id"] == t["id"] and a[0]["note"] == "клиент хочет синее" and a[0]["pics"] == 3
    r = client.post(f"/api/design/tasks/{t['id']}/ai-more", json={"grant": True}, headers=hdr(1000)).json()
    assert r["quota"]["pics_max"] == 6 and r["quota"]["finals_max"] == 2 and not r["quota"]["asked"]
    assert client.get("/api/design/ai-asks", headers=hdr(1000)).json()["items"] == []

    # «Поправить словами» — один черновик, рисуется поверх прежнего; HEAD видит модель
    assert client.post(f"/api/design/tasks/{t['id']}/ai-sketches", json={"ask": "больше синего"}, headers=hdr(7100)).status_code == 400
    r = client.post(f"/api/design/tasks/{t['id']}/ai-sketches", json={"from_id": first, "ask": "больше синего"}, headers=hdr(1000)).json()
    assert len(r["items"]) == 6 and r["items"][-1]["ask"] == "больше синего" and r["items"][-1]["provider"] == "openai"
    assert "больше синего" in claude.calls[-1]["messages"][0]["content"][-1]["text"]
    # отметка «беру»
    r = client.post(f"/api/design/ai-sketches/{first}/mark", json={"mark": "pick"}, headers=hdr(7100)).json()
    assert r["items"][0]["mark"] == "pick"

    # свой запрос с картинкой дизайнера: Claude получает его картинку, модель рисует поверх неё
    r = client.post(f"/api/design/tasks/{t['id']}/ai-sketches", json={"mode": "own", "ask": "барс в горах, акварель",
                    "image": "data:image/jpeg;base64," + base64.b64encode(jpeg(500, 400)).decode()}, headers=hdr(7100)).json()
    own = r["items"][-1]
    assert own["mode"] == "own" and own["status"] == "done" and own["quality"] == "low"
    assert "барс в горах" in claude.calls[-1]["messages"][0]["content"][-1]["text"] and len(sent[-1][1]["files"]) == 1
    # «Чистовик» — без Claude, high
    n = len(claude.calls)
    r = client.post(f"/api/design/tasks/{t['id']}/ai-sketches", json={"mode": "final", "from_id": own["id"]}, headers=hdr(1000)).json()
    fin = r["items"][-1]
    assert fin["mode"] == "final" and fin["quality"] == "high" and len(claude.calls) == n and sent[-1][1]["data"]["quality"] == "high"
    assert fin["cost"] == 0.211 and r["spent"] > 0.2
    # «Ещё 3 похожих» — рисуется сколько осталось в квоте (6 − 5 = 1)
    r = client.post(f"/api/design/tasks/{t['id']}/ai-sketches", json={"from_id": first}, headers=hdr(7100)).json()
    assert r["quota"]["pics"] == 6 and r["items"][-1]["mode"] == "more" and r["items"][-2]["mode"] == "final"
    # библиотека по отраслям: утверждённый эскиз сверху, ИИ-вариации кофейни ниже
    lib = client.get("/api/design/ai-library", headers=hdr(7100)).json()
    kafe = next(c for c in lib["cats"] if c["cat"] == "Кафе и рестораны")
    assert kafe["approved"] == 1 and kafe["ai"] == 9
    items = client.get("/api/design/ai-library", params={"cat": "Кафе и рестораны"}, headers=hdr(7100)).json()["items"]
    assert items[0]["src"] == "approved" and items[0]["thumb"] and {x["src"] for x in items[1:]} == {"ai"}
    assert client.get("/api/design/ai-library", headers=hdr(2000)).status_code == 403
    # счётчик HEAD: кто сколько картинок и на сколько $; дизайнеру-помощнику — нельзя
    assert client.get("/api/design/ai-usage", headers=hdr(7100)).status_code == 403
    u = client.get("/api/design/ai-usage", headers=hdr(1000)).json()
    assert sum(x["pics"] for x in u["rows"]) == 9 and sum(x["finals"] for x in u["rows"]) == 1 and u["cap"] == 40
    # потолок в месяц (ai.sketch.month_usd) — дальше не рисуем
    monkeypatch.setattr(sketchai, "_val", lambda k, d: 0.1 if k == "ai.sketch.month_usd" else d)
    assert client.post(f"/api/design/tasks/{t['id']}/ai-sketches", json={}, headers=hdr(7100)).status_code == 400
    assert client.get(f"/api/design/tasks/{t['id']}/ai-sketches", headers=hdr(7100)).json()["full"]


def test_ideas_only_without_image_key(client, dz, monkeypatch):  # noqa: F811
    setup(monkeypatch, FakeClaude(), images=())
    t = client.post("/api/bx/deals/1601/design-tasks", json={"title": "Школа", "deadline": "2026-12-20"}, headers=hdr(1000)).json()
    r = client.post(f"/api/design/tasks/{t['id']}/ai-sketches", json={}, headers=hdr(7000)).json()
    assert not r["images"] and [x["status"] for x in r["items"]] == ["idea"] * 3 and not r["items"][0].get("thumb")
    monkeypatch.setattr(settings, "anthropic_key", "")
    assert client.post(f"/api/design/tasks/{t['id']}/ai-sketches", json={}, headers=hdr(7000)).status_code == 503


def test_pilot_blind(client, dz, monkeypatch):  # noqa: F811
    ids, _ = dz
    sent = setup(monkeypatch, FakeClaude(), images=("openai", "google"))
    client.post("/api/design/deal/1601/object", headers=hdr(7000))
    with db.pool.connection() as c:
        for kind, name in (("photo", "do.jpg"), ("design", "eskiz.jpg")):
            c.execute("""INSERT INTO files (client_uid, object_id, kind, name, mime, size, status, uploaded_by, drive_id)
                         VALUES (gen_random_uuid(), 1601, %s, %s, 'image/jpeg', 10, 'ready', %s, 'drv')""", (kind, name, ids[7000]))
        assert sketchai.pick_deals(c, 10) == [1601]
    res = sketchai.pilot([1601])
    assert res["drafts"] == 6 and {u.split("/")[2] for u, _ in sent} == {"api.openai.com", "generativelanguage.googleapis.com"}
    g = client.get("/api/design/ai-pilot", headers=hdr(7100)).json()
    d = g["deals"][0]
    assert d["deal_id"] == 1601 and d["final"] and len(d["items"]) == 6 and "provider" not in d["items"][0] and "score" not in g
    for x in d["items"][:2]:
        client.post(f"/api/design/ai-pilot/{x['id']}/vote", json={"vote": 1}, headers=hdr(7100))
    h = client.get("/api/design/ai-pilot", headers=hdr(1000)).json()
    assert sum(s["up"] for s in h["score"]) == 2 and {x["provider"] for x in h["deals"][0]["items"]} == {"openai", "google"}
    with db.pool.connection() as c:
        assert sketchai.pick_deals(c, 10) == []


def test_both_models(client, dz, monkeypatch):  # noqa: F811
    """HEAD 03.12 «и гпт и гугл»: каждая идея — в двух исполнениях, чистовик — OpenAI high; HEAD видит, чьи берут."""
    claude = FakeClaude()
    sent = setup(monkeypatch, claude, images=("openai", "google"))
    t = client.post("/api/bx/deals/1601/design-tasks", json={"title": "Кофейня", "deadline": "2026-12-20"}, headers=hdr(1000)).json()
    r = client.post(f"/api/design/tasks/{t['id']}/ai-sketches", json={}, headers=hdr(7100)).json()
    assert len(claude.calls) == 1 and "Дай 3 " in claude.calls[0]["messages"][0]["content"][-1]["text"]
    assert len(r["items"]) == 6 and [x["title"] for x in r["items"]] == ["Идея 0", "Идея 0", "Идея 1", "Идея 1", "Идея 2", "Идея 2"]
    assert {u.split("/")[2] for u, _ in sent} == {"api.openai.com", "generativelanguage.googleapis.com"} and "provider" not in r["items"][0]
    assert r["quota"]["pics"] == 6 and r["quota"]["pics_max"] == 6
    g = r["items"][1]["id"]   # черновик Google
    with db.pool.connection() as c:
        assert c.execute("SELECT provider FROM design_ai_drafts WHERE id=%s", (g,)).fetchone()["provider"] == "google"
    client.post(f"/api/design/ai-sketches/{g}/mark", json={"mark": "pick"}, headers=hdr(7100))
    r = client.post(f"/api/design/tasks/{t['id']}/ai-sketches", json={"mode": "final", "from_id": g}, headers=hdr(1000)).json()
    assert r["items"][-1]["provider"] == "openai" and r["items"][-1]["quality"] == "high" and "openai" in sent[-1][0]
    m = {x["provider"]: x for x in client.get("/api/design/ai-usage", headers=hdr(1000)).json()["models"]}
    assert m["google"]["picked"] == 1 and m["openai"]["picked"] == 0 and m["openai"]["pics"] == 3
    assert "models" not in client.get("/api/design/ai-usage", headers=hdr(7000)).json()


def test_gpt_prompts(client, dz, monkeypatch):  # noqa: F811
    """HEAD 03.12: промпты для ChatGPT — библиотека стилей и промпт по брифу от Claude, квоту картинок не тратит."""
    claude = FakeClaude()
    setup(monkeypatch, claude)
    lib = client.get("/api/design/gpt-prompts", headers=hdr(7100)).json()
    assert len(lib["styles"]) >= 15 and len(lib["tasks"]) >= 8 and lib["base"]
    # каждая карточка брифа — ровно в одном стиле, ни одной лишней
    cards = [c for st in lib["styles"] for c in st["cards"]]
    assert sorted(cards) == sorted(sketchai.REFS["likes"]) and len(cards) == len(set(cards))
    assert client.get("/api/design/gpt-prompts", headers=hdr(2000)).status_code == 403
    t = client.post("/api/bx/deals/1601/design-tasks", json={"title": "Кофейня", "deadline": "2026-12-20"}, headers=hdr(1000)).json()
    with db.pool.connection() as c:
        c.execute("UPDATE design_tasks SET client_brief=%s WHERE id=%s",
                  (json.dumps({"cat": ["Кафе и рестораны"], "likes": ["Линия с одним акцентом", "Птицы линией", "Меловая доска"], "pal": ["Терракота"]}), t["id"]))
    g = client.get(f"/api/design/tasks/{t['id']}/ai-sketches", headers=hdr(7100)).json()
    assert g["fit"][:2] == ["line", "chalk"] and g["gpt"] is None
    assert client.post(f"/api/design/tasks/{t['id']}/gpt-prompt", json={"style": "nope"}, headers=hdr(7100)).status_code == 400
    r = client.post(f"/api/design/tasks/{t['id']}/gpt-prompt", json={"style": "line", "task": "text", "ask": "место под логотип справа"}, headers=hdr(7100)).json()
    assert r["gpt"]["prompt"].startswith("Прикладываю фото стены") and r["items"] == [] and r["quota"]["pics"] == 0
    msg = claude.calls[-1]["messages"][0]["content"][-1]["text"]
    assert "Тонкая линия" in msg and "Оставить место под текст" in msg and "место под логотип справа" in msg and "Терракота #c4643f" in msg
    # картинки ИИ отдают свой промпт — дизайнер копирует и продолжает в ChatGPT
    r = client.post(f"/api/design/tasks/{t['id']}/ai-sketches", json={}, headers=hdr(7100)).json()
    assert r["items"][0]["prompt"].startswith("Edit the first image") and r["gpt"]


def test_material_roles(client, dz, monkeypatch):  # noqa: F811
    """HEAD 04.12: «с одной картинки нужно просто взять логотип и работать на второй стенке»; «нельзя удалить эти фотографии»."""
    ids, _ = dz
    claude = FakeClaude()
    sent = setup(monkeypatch, claude)
    got = []
    monkeypatch.setattr(sketchai, "_download", lambda drive_id: got.append(drive_id) or jpeg(300, 200))
    t = client.post("/api/bx/deals/1601/design-tasks", json={"title": "Ресепшен", "note": "Логотип крупно на стену", "deadline": "2026-12-20"},
                    headers=hdr(1000)).json()
    client.post("/api/design/deal/1601/object", headers=hdr(7000))
    with db.pool.connection() as c:
        f = {}
        for name in ("wall", "logo"):   # логотип загружен последним — без метки ИИ взял бы его за стену
            f[name] = c.execute("""INSERT INTO files (client_uid, object_id, kind, name, mime, size, status, uploaded_by, drive_id, created_at)
                                   VALUES (gen_random_uuid(), 1601, 'brief', %s, 'image/jpeg', 10, 'ready', %s, %s, now() + %s * interval '1 second')
                                   RETURNING id""", (name + ".jpg", ids[7000], "drv-" + name, 1 if name == "logo" else 0)).fetchone()["id"]
    assert client.post(f"/api/design/files/{f['logo']}/role", json={"role": "logo"}, headers=hdr(2000)).status_code == 403   # художник
    assert client.post(f"/api/design/files/{f['logo']}/role", json={"role": "boss"}, headers=hdr(7100)).status_code == 400
    assert client.post(f"/api/design/files/{f['logo']}/role", json={"role": "logo"}, headers=hdr(7100)).json()["role"] == "logo"
    assert client.post(f"/api/design/files/{f['wall']}/role", json={"role": "wall"}, headers=hdr(1000)).json()["ok"]
    r = client.post(f"/api/design/tasks/{t['id']}/ai-sketches", json={}, headers=hdr(7100)).json()
    assert [x["status"] for x in r["items"]] == ["done"] * 3
    assert got[:2] == ["drv-wall", "drv-logo"]                             # стена — отмеченная, логотип — отдельно
    msg = claude.calls[0]["messages"][0]["content"]
    assert any(x["type"] == "text" and x["text"] == "Картинка 2 — Логотип клиента:" for x in msg)
    assert "Логотип клиента" in claude.calls[0]["system"] and "Логотипы не выдумывай" in claude.calls[0]["system"]
    assert len(sent[0][1]["files"]) == 2                                   # модели картинок: стена + логотип
    # «Убрать»: из материалов и из ИИ, файл в архиве
    assert client.post(f"/api/design/files/{f['logo']}/archive", headers=hdr(2000)).status_code == 403
    assert client.post(f"/api/design/files/{f['logo']}/archive", headers=hdr(7100)).json()["ok"]
    names = [x["name"] for x in client.get("/api/objects/1601/files?kind=brief", headers=hdr(7100)).json()]
    assert names == ["wall.jpg"]
    with db.pool.connection() as c:
        assert c.execute("SELECT status FROM files WHERE id=%s", (f["logo"],)).fetchone()["status"] == "archived"
        assert sketchai.brief_extras(c, 1601) == []
