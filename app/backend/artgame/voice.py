"""Голосовые клиентов → текст (HEAD 03.12.2026: «допиливай голосовые»).

Бесплатно, на нашем сервере: faster-whisper (модель small, int8, CPU, 2 потока), язык — авто (русский/казахский).
Модель — из «Значений» (voice.model), по умолчанию small; качается один раз с huggingface в <окружение>/whisper.
Расшифровка кешируется в voice_texts по ключу («bx-file:<id>» — файл чата Битрикса, «call:<id>» — запись звонка),
неудача тоже кешируется и повторяется не чаще раза в RETRY_H часов.

Звать только из oneshot-служб (artgame-salesbot@, artgame-scriptlearn@ …), не из artgame-api: у API лимит памяти
512 МБ, модель занимает ~500 МБ. API только читает готовое (known()).
Если faster_whisper не установлен (requirements-voice.txt) — text() бросает VoiceOff, cached() возвращает None,
бот по-старому просит клиента написать текстом.
"""
import os
import tempfile
import time
from pathlib import Path

from . import constants, db
from .config import settings

DEFAULT_MODEL = "small"
MAX_BYTES = 8 * 1024 * 1024      # ~8 минут голосового opus; больше — не расшифровываем, слушает МОП
MAX_PER_RUN = 6                  # за один прогон бота (таймер раз в 2 минуты)
RETRY_H = 2
DIR = Path(os.environ.get("ARTGAME_WHISPER_DIR") or Path(__file__).resolve().parents[2] / "whisper")


class VoiceOff(RuntimeError):
    pass


_model = None
_model_name = None
_used = 0       # расшифровок в этом процессе (лимит на прогон)
ERRORS: list = []   # ошибки этого прогона — бот раз в день шлёт HEAD (на сервер без кнопки не заглянуть)
_wanted = 0         # голосовых хотели расшифровать в этом прогоне


def _name() -> str:
    try:
        with db.pool.connection() as conn:
            v = str(constants.latest(conn).get("voice.model") or "").strip()
    except Exception:  # noqa: BLE001 — база недоступна: по умолчанию
        v = ""
    return v if v in ("tiny", "base", "small", "medium", "large-v3", "turbo") else DEFAULT_MODEL


def _load():
    global _model, _model_name
    name = _name()
    if _model is not None and _model_name == name:
        return _model
    try:
        from faster_whisper import WhisperModel
    except ImportError as ex:
        raise VoiceOff("faster-whisper не установлен") from ex
    DIR.mkdir(parents=True, exist_ok=True)
    os.environ.setdefault("HF_HOME", str(DIR / "hf"))   # у пользователя службы может не быть домашней папки
    _model = WhisperModel(name, device="cpu", compute_type="int8", cpu_threads=2, download_root=str(DIR))
    _model_name = name
    return _model


def text(data: bytes, suffix: str = ".ogg") -> str:
    """Сырой движок: байты аудио → текст. Без кеша и лимитов."""
    m = _load()
    with tempfile.NamedTemporaryFile(suffix=suffix) as f:
        f.write(data)
        f.flush()
        audio = decode(f.name)
    segs, _info = m.transcribe(audio, beam_size=1, vad_filter=True, condition_on_previous_text=False)
    return " ".join(s.text.strip() for s in segs).strip()


def decode(path: str, sr: int = 16000):
    """Аудио → float32 16 кГц моно. Свой декодер: faster-whisper зовёт av.open(metadata_errors=…), которого нет
    в новых PyAV (03.12 на test: «open() got an unexpected keyword argument 'metadata_errors'»)."""
    import av
    import numpy as np
    res = av.audio.resampler.AudioResampler(format="s16", layout="mono", rate=sr)
    parts = []
    with av.open(path, mode="r") as c:
        for frame in c.decode(audio=0):
            frame.pts = None
            parts += [x.to_ndarray().reshape(-1) for x in res.resample(frame)]
        parts += [x.to_ndarray().reshape(-1) for x in res.resample(None)]
    if not parts:
        return np.zeros(0, dtype=np.float32)
    return np.concatenate(parts).astype(np.float32) / 32768.0


def _ready() -> bool:
    import importlib.util
    return importlib.util.find_spec("faster_whisper") is not None


ENGINE = text     # тесты подменяют
READY = _ready    # движок установлен — иначе файл даже не качаем


def known(conn, keys: list[str]) -> dict:
    """Готовые расшифровки по ключам (только чтение — можно из API)."""
    if not keys:
        return {}
    rows = conn.execute("SELECT key, text FROM voice_texts WHERE key = ANY(%s) AND text <> ''", (list(keys),)).fetchall()
    return {r["key"]: r["text"] for r in rows}


def cached(conn, key: str, fetch, suffix: str = ".ogg") -> str | None:
    """Расшифровка из кеша или сейчас. fetch() → bytes. None — нет движка, лимит прогона или ошибка."""
    global _used
    r = conn.execute("SELECT text, error, updated_at > now() - make_interval(hours => %s) AS recent FROM voice_texts WHERE key=%s",
                     (RETRY_H, key)).fetchone()
    if r and r["text"]:
        return r["text"]
    if r and r["recent"] and "metadata_errors" not in (r["error"] or ""):   # сбой старого декодера — сразу заново
        return None
    global _wanted
    _wanted += 1
    if _used >= MAX_PER_RUN or not READY():
        return None
    t0 = time.time()
    out, err = "", None
    try:
        data = fetch()
        if not data:
            raise RuntimeError("пустой файл")
        if len(data) > MAX_BYTES:
            raise RuntimeError(f"длинное ({len(data) // 1024} КБ)")
        _used += 1
        out = ENGINE(data, suffix) or ""
        if not out:
            err = "тишина или не разобрал"
    except VoiceOff:
        return None
    except Exception as ex:  # noqa: BLE001
        err = str(ex)[:300]
    conn.execute("""INSERT INTO voice_texts (key, text, error, seconds) VALUES (%s,%s,%s,%s)
                    ON CONFLICT (key) DO UPDATE SET text=EXCLUDED.text, error=EXCLUDED.error, seconds=EXCLUDED.seconds,
                    tries=voice_texts.tries + 1, updated_at=now()""", (key, out, err, round(time.time() - t0, 1)))
    if err:
        print("voice", key, err)
        ERRORS.append(f"{key}: {err}")
    return out or None


def problem() -> str | None:
    """Почему голосовые этого прогона не расшифровались (для HEAD), None — всё хорошо или голосовых не было."""
    if not _wanted:
        return None
    if not READY():
        return "на сервере не установлен faster-whisper (requirements-voice.txt) — голосовые не расшифровываются"
    if ERRORS:
        return "не расшифровалось: " + ERRORS[-1][:300]
    return None


# ---------- файлы чатов Битрикса ----------

def bx_download(file_id: int, url: str = "") -> bytes:
    """Файл из чата открытой линии: disk.file.get тем же вебхуком → DOWNLOAD_URL; нет прав — ссылка из истории."""
    import httpx
    links, dx = [], ""
    if settings.bitrix_webhook:
        try:
            r = httpx.post(settings.bitrix_webhook.rstrip("/") + "/disk.file.get", json={"id": file_id}, timeout=30)
            j = r.json()
            if isinstance(j, dict) and isinstance(j.get("result"), dict) and j["result"].get("DOWNLOAD_URL"):
                links.append(j["result"]["DOWNLOAD_URL"])
            elif isinstance(j, dict) and j.get("error"):
                dx = f"disk.file.get: {j.get('error_description') or j.get('error')}"[:160]
        except Exception as ex:  # noqa: BLE001
            dx = f"disk.file.get: {ex}"[:160]
    if url:
        links.append(url)
    last = "нет ссылки на файл"
    for link in links:
        r = httpx.get(link, timeout=60, follow_redirects=True)
        if r.status_code == 200 and "text/html" not in (r.headers.get("content-type") or "") and r.content:
            return r.content
        last = f"файл не скачался: {r.status_code} {(r.headers.get('content-type') or '')[:30]}"
    raise RuntimeError(f"{dx}; {last}" if dx else last)


DOWNLOAD = bx_download   # тесты подменяют

MARK = "(голосовое) "


def fill(conn, msgs: list, audio: dict, live: bool = False) -> int:
    """Голосовые клиента в переписке → текст с пометкой «(голосовое)». audio: {file_id: {"url", "ext"}} из parse.
    live=False — только готовое из кеша (API, разбор недели); live=True — расшифровать (бот, oneshot)."""
    want = [(m, i) for m in msgs if m.get("who") == "client" for i in (m.get("audio") or [])]
    if not want:
        return 0
    ready = known(conn, [f"bx-file:{i}" for _, i in want])
    n = 0
    for m, i in want:
        key = f"bx-file:{i}"
        t = ready.get(key)
        if t is None and live:
            a = audio.get(i) or {}
            t = cached(conn, key, lambda i=i, a=a: DOWNLOAD(i, a.get("url") or ""), "." + (a.get("ext") or "ogg"))
        if not t:
            continue
        m["text"] = ((m.get("text") or "") + " " + MARK + t).strip()
        m["files"] = [k for k in m.get("files") or [] if k != "audio"]
        m["voice"] = True
        n += 1
    return n


def main():
    """Проверка после выкладки (deploy.sh печатает в лог Actions): движок, модель, последние расшифровки и ошибки."""
    print("voice: faster-whisper", "есть" if READY() else "НЕ УСТАНОВЛЕН", "| модель:",
          ", ".join(sorted(x.name for x in DIR.iterdir())) if DIR.exists() else "ещё не скачана")
    try:
        db.open_pool()
        with db.pool.connection() as conn:
            for r in conn.execute("SELECT key, left(text, 40) AS t, left(error, 160) AS e, tries, updated_at FROM voice_texts "
                                  "ORDER BY updated_at DESC LIMIT 5").fetchall():
                print("voice:", r["key"], r["updated_at"].strftime("%d.%m %H:%M"), "ок «" + r["t"] + "…»" if r["t"] else "ошибка: " + (r["e"] or ""))
    except Exception as ex:  # noqa: BLE001
        print("voice: база:", str(ex)[:120])


if __name__ == "__main__":
    main()
