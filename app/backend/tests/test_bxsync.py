"""HEAD 30.11: «всё, что в приложении заполняем, так же было и в битрикс» — куратор ГИП, люди на объекте и «Работы сданы»
уходят в сделку; старые проекты HEAD дозаписывает кнопкой; блок «Проект» в карточке сделки."""
from artgame import bx, bxsync, bxw, db
from conftest import hdr
from test_production import VALS, Copying, team  # noqa: F401

F_CUR, F_ART = bxsync.F_CURATOR, bxsync.F_ARTISTS


def _bx(monkeypatch, deal: dict):
    calls = []

    def call(m, prm):
        calls.append((m, prm))
        if m == "crm.deal.get":
            return {"result": dict(deal)}
        if m == "crm.deal.update":
            deal.update(prm["fields"])
        return {"result": True}
    monkeypatch.setattr(bxw, "enabled", lambda: True)
    monkeypatch.setattr(bxw, "CALL", call)
    return calls


def test_diff_keeps_bitrix_unless_removed():
    w = {"curator": None, "artists": [], "end_fact": None}
    d = {F_CUR: "77", F_ART: ["5", "6"]}
    assert bxsync.diff(w, d) == {}                                   # пусто в приложении — Битрикс не трогаем
    assert bxsync.diff(w, d, clear=("curator",)) == {F_CUR: ""}      # ГИП сняли в приложении — снимаем и в сделке
    assert bxsync.diff(w, d, clear=("artists",)) == {F_ART: ""}
    w = {"curator": 77, "artists": [6, 5], "end_fact": "2026-11-20"}
    assert bxsync.diff({**w, "artists": [5, 6]}, d) == {bxsync.F_END_FACT: "2026-11-20"}


def test_gip_and_crew_go_to_bitrix(client, team, monkeypatch):  # noqa: F811
    with db.pool.connection() as c:
        c.execute("UPDATE people SET bitrix_user_id=%s WHERE id=%s", (301, team[3000]))
        c.execute("UPDATE people SET bitrix_user_id=%s WHERE id=%s", (305, team[5000]))
    deal = {"ID": "731", F_CUR: "", F_ART: []}
    calls = _bx(monkeypatch, deal)
    r = client.post("/api/objects/731/gip", json={"person_id": team[3000]}, headers=hdr(1000)).json()
    assert r["bx"] == "ok" and deal[F_CUR] == 301
    note = [p["fields"]["COMMENT"] for m, p in calls if m == "crm.timeline.comment.add"][-1]
    assert "куратор ГИП — P3000" in note
    # та же команда ещё раз — в Битрикс ничего не пишем
    n = len(calls)
    assert client.post("/api/objects/731/gip", json={"person_id": team[3000]}, headers=hdr(1000)).json()["bx"] == "same"
    assert not [m for m, _ in calls[n:] if m == "crm.deal.update"]
    # ГИП ставит человека на объект — он в «Художниках» сделки; убрал — убран
    client.post("/api/objects/731/crew", json={"person_id": team[5000]}, headers=hdr(3000))
    assert deal[F_ART] == [305]
    client.post("/api/objects/731/crew", json={"person_id": team[5000], "on": False}, headers=hdr(3000))
    assert deal[F_ART] == ""
    with db.pool.connection() as c:
        log = c.execute("SELECT count(*) AS n FROM audit_log WHERE action='bx_team_sync' AND entity_id='731'").fetchone()["n"]
    assert log == 3


def test_head_backfill_list_and_apply(client, team, monkeypatch):  # noqa: F811
    with db.pool.connection() as c:
        c.execute("UPDATE people SET bitrix_user_id=%s WHERE id=%s", (301, team[3000]))
        c.execute("UPDATE objects SET gip_person_id=%s, done_on='2026-11-25' WHERE id=731", (team[3000],))
        c.execute("DELETE FROM object_crew WHERE object_id=731")   # саппорт из фикстуры здесь не нужен
        c.execute("INSERT INTO object_crew (object_id, person_id) VALUES (731, %s)", (team[5000],))   # без Битрикса — только в списке
    deal = {"ID": "731", "TITLE": "731 Кафе", F_CUR: "", F_ART: [], bxw.F_END_FACT: ""}
    _bx(monkeypatch, deal)
    monkeypatch.setattr(bx, "read_all", lambda m, prm, fresh=False: [dict(deal)])
    monkeypatch.setattr(bx, "users", lambda: [{"id": 301, "name": "Главный Художник"}])
    assert client.get("/api/head/bx-sync", headers=hdr(3000)).status_code == 403
    x = client.get("/api/head/bx-sync", headers=hdr(1000)).json()
    assert x["todo"] == 1
    row = x["rows"][0]
    assert {c["field"]: c["will"] for c in row["changes"]} == {"Куратор ГИП": "P3000", "Окончание факт": "2026-11-25"}
    assert row["no_bx"] == ["P5000"]
    r = client.post("/api/head/bx-sync", json={"ids": [731]}, headers=hdr(1000)).json()
    assert r["ok"] == 1 and deal[F_CUR] == 301 and deal[bxw.F_END_FACT] == "2026-11-25"
    assert client.get("/api/head/bx-sync", headers=hdr(1000)).json()["todo"] == 0
    # блок «Проект» в карточке сделки: куратор, люди, сдача, продакшн
    monkeypatch.setattr(bx, "_deal", lambda p, i, fresh=False: {**deal, bxw.F_START: "2026-11-10", bxw.F_END: "2026-11-30"})
    pj = client.get("/api/bx/deals/731/project", headers=hdr(1000)).json()
    assert pj["exists"] and pj["gip"] == "P3000" and [c["name"] for c in pj["crew"]] == ["P5000"]
    assert (pj["start"], pj["end"], pj["done_on"]) == ("2026-11-10", "2026-11-30", "2026-11-25") and not pj["prod"]["has"]


def test_backfill_once_after_head_yes(team, monkeypatch):  # noqa: F811
    """HEAD 30.11 «Дозаписывай все»: таймер один раз дописывает старые проекты, второй раз — ничего; HEAD получает итог."""
    with db.pool.connection() as c:
        c.execute("UPDATE people SET bitrix_user_id=%s WHERE id=%s", (301, team[3000]))
        c.execute("UPDATE objects SET gip_person_id=%s WHERE id=731", (team[3000],))
    deal = {"ID": "731", "TITLE": "731 Кафе", F_CUR: "", F_ART: [], bxw.F_END_FACT: ""}
    _bx(monkeypatch, deal)
    monkeypatch.setattr(bx, "read_all", lambda m, prm, fresh=False: [dict(deal)])
    monkeypatch.setattr(bx, "users", lambda: [])
    sent = []
    r = bxsync.backfill_once(lambda tg, t, *a: sent.append((tg, t)))
    assert r["ok"] == 1 and deal[F_CUR] == 301
    assert sent and "Дозаписал в Битрикс старые проекты: 1" in sent[-1][1]
    assert bxsync.backfill_once(lambda tg, t, *a: sent.append((tg, t))) is None and len(sent) == 1
