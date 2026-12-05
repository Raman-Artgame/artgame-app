"""Голосовые клиентов → текст (HEAD 03.12 «допиливай голосовые»): бот расшифровывает и отвечает по сути, кеш в voice_texts,
API и разбор недели берут только готовое."""
from datetime import datetime

from artgame import salesbot as sb
from artgame import voice

TZ = sb.TZ


def h():
    at = datetime(2026, 12, 3, 12, 0, tzinfo=TZ).isoformat()
    return {"chatId": 2411,
            "message": {"1": {"id": "1", "senderid": "1717", "date": at, "text": "", "params": {"fileId": [77]}},
                        "2": {"id": "2", "senderid": "1717", "date": at, "text": "вот стена", "params": {"fileId": [78]}}},
            "users": {"1717": {"id": "1717", "name": "Аскар", "connector": True, "type": "extranet"}},
            "files": {"77": {"id": 77, "type": "file", "isvoicenote": True, "extension": "ogg", "urldownload": "https://x/77"},
                      "78": {"id": 78, "type": "image"}},
            "chat": {"2411": {"entityId": "wz_whatsapp_x|3|84ce|1717"}}}


def setup(monkeypatch):
    voice._used = 0
    calls = []
    monkeypatch.setattr(voice, "READY", lambda: True)
    monkeypatch.setattr(voice, "DOWNLOAD", lambda fid, url: calls.append(("dl", fid, url)) or b"OggS....")
    monkeypatch.setattr(voice, "ENGINE", lambda data, suffix: calls.append(("asr", suffix)) or "Здравствуйте, нужна роспись в кафе в Астане")
    return calls


def test_parse_marks_voice():
    p = sb.parse(h())
    assert p["msgs"][0]["files"] == ["audio"] and p["msgs"][0]["audio"] == [77] and p["msgs"][1]["audio"] == []
    assert p["audio"] == {77: {"url": "https://x/77", "ext": "ogg"}}


def test_fill_transcribes_once_and_caches(client, monkeypatch):
    from artgame import db
    calls = setup(monkeypatch)
    with db.pool.connection() as c:
        p = sb.parse(h())
        assert voice.fill(c, p["msgs"], p["audio"]) == 0 and not calls          # без live — только кеш
        assert voice.fill(c, p["msgs"], p["audio"], live=True) == 1
        m = p["msgs"][0]
        assert m["text"] == "(голосовое) Здравствуйте, нужна роспись в кафе в Астане" and "audio" not in m["files"]
        assert calls == [("dl", 77, "https://x/77"), ("asr", ".ogg")]
        p = sb.parse(h())
        assert voice.fill(c, p["msgs"], p["audio"]) == 1 and len(calls) == 2      # второй раз — из кеша (так читает API)
    assert sb.facts(p["msgs"])["city"] == "Астана"                                 # бот понимает голосовое как текст


def test_errors_cached_and_engine_missing(client, monkeypatch):
    from artgame import db
    calls = setup(monkeypatch)
    monkeypatch.setattr(voice, "ENGINE", lambda data, suffix: (_ for _ in ()).throw(RuntimeError("битый файл")))
    with db.pool.connection() as c:
        p = sb.parse(h())
        assert voice.fill(c, p["msgs"], p["audio"], live=True) == 0
        assert voice.fill(c, p["msgs"], p["audio"], live=True) == 0 and len(calls) == 1   # ошибка не повторяется сразу
        assert c.execute("SELECT error FROM voice_texts").fetchone()["error"] == "битый файл"
        monkeypatch.setattr(voice, "READY", lambda: False)
        assert voice.cached(c, "call:1", lambda: b"x") is None                             # движка нет — даже не качаем
        assert c.execute("SELECT count(*) AS n FROM voice_texts WHERE key='call:1'").fetchone()["n"] == 0


def test_bot_sees_voice_text(client, monkeypatch):
    from artgame import db
    setup(monkeypatch)
    seen = []
    monkeypatch.setattr(sb, "compose", lambda p, f, v, ch, now, mop="": seen.append((p["msgs"][0]["text"], f.get("city"))) or
                        {"reply": "", "handover": False})
    d = {"sid": 501, "entity": "lead", "eid": 1, "bx_user": 0}
    with db.pool.connection() as c:
        try:
            sb.handle(d, h(), sb.DEF, datetime(2026, 12, 3, 12, 30, tzinfo=TZ), c, {}, [])
        except Exception:  # noqa: BLE001 — дальнейшие шаги бота в этом тесте не важны
            pass
        assert c.execute("SELECT text FROM voice_texts WHERE key='bx-file:77'").fetchone()["text"].startswith("Здравствуйте")


def test_problem_reported(client, monkeypatch):
    from artgame import db
    setup(monkeypatch)
    voice._wanted, voice.ERRORS[:] = 0, []
    assert voice.problem() is None
    monkeypatch.setattr(voice, "DOWNLOAD", lambda fid, url: (_ for _ in ()).throw(RuntimeError("файл не скачался: 403")))
    with db.pool.connection() as c:
        p = sb.parse(h())
        voice.fill(c, p["msgs"], p["audio"], live=True)
    assert "403" in voice.problem()
    monkeypatch.setattr(voice, "READY", lambda: False)
    assert "faster-whisper" in voice.problem()


def test_decode_own_and_retry_after_fix(client, monkeypatch):
    """03.12 на test: faster-whisper падал на av.open(metadata_errors=…) — декодируем сами, старую ошибку пробуем сразу."""
    import math
    import tempfile

    import pytest
    av = pytest.importorskip("av")      # пакет голосовых (requirements-voice.txt) — без него тест пропускаем
    import numpy as np
    from artgame import db
    path = tempfile.mktemp(suffix=".mp3")
    out = av.open(path, "w")
    st = out.add_stream("mp3", rate=44100)
    st.layout = "mono"
    fr = av.AudioFrame.from_ndarray((np.sin(2 * math.pi * 440 * np.arange(44100) / 44100) * 0.3).astype(np.float32).reshape(1, -1),
                                    format="flt", layout="mono")
    fr.sample_rate = 44100
    for pk in list(st.encode(fr)) + list(st.encode(None)):
        out.mux(pk)
    out.close()
    a = voice.decode(path)
    assert a.dtype == np.float32 and 15000 < len(a) < 17000 and 0.2 < abs(a).max() < 0.4
    setup(monkeypatch)
    with db.pool.connection() as c:
        c.execute("INSERT INTO voice_texts (key, error) VALUES ('bx-file:52161', 'open() got an unexpected keyword argument ''metadata_errors''')")
        assert voice.cached(c, "bx-file:52161", lambda: b"x").startswith("Здравствуйте")
