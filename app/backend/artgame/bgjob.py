"""Долгие ИИ-кнопки в фоне (HEAD 07.12: «нажал, вышел — и всё заново», потом «502»).

Кнопка не ждёт ответа модели: сервер запускает работу в отдельном потоке и сразу отвечает «идёт». Состояние лежит в
mkt_settings (`job:<имя>`) — его видит любой из двух процессов сервера, экран спрашивает готовность и показывает
результат, даже если человек уходил. Повторное нажатие, пока идёт, новую работу не запускает.
"""
import json
import threading
from datetime import datetime, timedelta, timezone

from . import db

SYNC = False                      # тесты: работа сразу, в том же потоке
STALE = timedelta(minutes=10)     # «идёт» дольше 10 минут — процесс перезапускали, можно запускать снова


def get(name: str) -> dict | None:
    with db.pool.connection() as conn:
        r = conn.execute("SELECT value FROM mkt_settings WHERE key=%s", ("job:" + name,)).fetchone()
    return json.loads(r["value"]) if r else None


def _put(name: str, val: dict):
    with db.pool.connection() as conn:
        conn.execute("INSERT INTO mkt_settings (key, value) VALUES (%s,%s) ON CONFLICT (key) DO UPDATE SET value=EXCLUDED.value",
                     ("job:" + name, json.dumps(val, ensure_ascii=False, default=str)))


def running(j: dict | None) -> bool:
    return bool(j and j.get("status") == "running"
                and datetime.now(timezone.utc) - datetime.fromisoformat(j["at"]) < STALE)


def start(name: str, fn, *args, sync: bool | None = None) -> dict:
    """Запустить fn(*args) в фоне. Уже идёт — вернуть текущее состояние. Результат fn (dict) ляжет в result.
    sync=True — сразу в этом потоке (тесты)."""
    with db.pool.connection() as conn, conn.transaction():
        conn.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", ("job:" + name,))
        r = conn.execute("SELECT value FROM mkt_settings WHERE key=%s", ("job:" + name,)).fetchone()
        cur = json.loads(r["value"]) if r else None
        if running(cur):
            return cur
        now = {"status": "running", "at": datetime.now(timezone.utc).isoformat()}
        conn.execute("INSERT INTO mkt_settings (key, value) VALUES (%s,%s) ON CONFLICT (key) DO UPDATE SET value=EXCLUDED.value",
                     ("job:" + name, json.dumps(now)))

    def work():
        try:
            res = fn(*args)
            _put(name, {"status": "done", "at": now["at"], "done_at": datetime.now(timezone.utc).isoformat(), "result": res})
        except Exception as e:  # noqa: BLE001
            detail = getattr(e, "detail", None)
            _put(name, {"status": "error", "at": now["at"], "error": str(detail) if detail else f"не получилось ({type(e).__name__}), нажми ещё раз"})
    if SYNC if sync is None else sync:
        work()
        return get(name)
    threading.Thread(target=work, daemon=True).start()
    return now


def interrupted():
    """При старте сервера: работы, что числились «идёт», оборвал перезапуск (выкладка) — честно говорим «нажми ещё раз»."""
    with db.pool.connection() as conn:
        conn.execute("""UPDATE mkt_settings SET value = jsonb_set(jsonb_set(value::jsonb, '{status}', '"error"'),
                        '{error}', '"Сервер обновлялся, работа прервалась. Нажми ещё раз."')::text
                        WHERE key LIKE 'job:%%' AND value::jsonb->>'status' = 'running'""")
