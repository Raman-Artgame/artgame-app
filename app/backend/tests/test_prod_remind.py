"""HEAD 30.11 «кто у нас должен следить за продакшн?» — куратор ГИП: напоминание «загрузите фото/видео» после окончания работ
и подсказка на шаге «Сдано» карточки проекта. Правило 24.11 (без продакшна сдачу отмечает только HEAD) остаётся."""
from datetime import datetime

from artgame import db, notify
from conftest import hdr
from test_production import VALS, Copying, team  # noqa: F401


def test_gip_reminded_about_production(client, team, monkeypatch):  # noqa: F811
    sent = []
    monkeypatch.setattr(notify, "SEND", lambda tg, text, *a: sent.append((tg, text)))
    noon = datetime(2026, 11, 30, 12, 0, tzinfo=notify.TZ)
    client.post("/api/objects/731/gip", json={"person_id": team[3000]}, headers=hdr(1000))
    # работы ещё идут — не напоминаем; на шаге «Сдано» уже видно, чего не хватает
    assert notify.prod_remind(noon) == 0
    step = next(s for s in client.get("/api/deals/731/path", headers=hdr(1000)).json()["steps"] if s["key"] == "handed")
    assert "Нет фото/видео" in step["detail"]
    with db.pool.connection() as c:
        c.execute("UPDATE objects SET done_on='2026-11-29' WHERE id=731")
    assert notify.prod_remind(noon) == 1
    assert sent[-1][0] == 3000 and "«Продакшн»" in sent[-1][1] and "куратор ГИП" in sent[-1][1]
    assert notify.prod_remind(noon) == 0                    # не чаще раза в два дня
    assert notify.prod_remind(datetime(2026, 11, 30, 23, 0, tzinfo=notify.TZ)) == 0   # ночью не пишем
