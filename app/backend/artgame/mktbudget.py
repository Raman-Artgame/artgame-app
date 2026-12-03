"""Общий бюджет ИИ маркетинга (HEAD 03.12.2026: «нужно, чтобы 15 $ в месяц был общий лимит»).

Один котёл на всё: генератор сценариев, агент трендов, автометки «Медиа». Каждый вызов Claude пишет фактическую цену
по токенам из ответа (mkt_ai_use.cost_usd). Перед вызовом проверяем: потрачено за месяц + оценка вызова ≤ бюджет.
Кончился — кнопки пишут «бюджет на месяц исчерпан», агент и метки ждут следующего месяца. Месяц — по Астане.
Бюджет — ключ ai.budget.marketing в «Значениях» ($), без ключа — 15 $.
"""
from fastapi import HTTPException

from . import constants

BUDGET = 15.0
# цены Anthropic, $ за 1 млн токенов: вход, выход (чтение кэша — 1/10 входа, запись — 1,25 входа)
PRICES = {"claude-opus-5-5": (4.0, 20.0), "claude-sonnet-5-5": (2.0, 10.0), "claude-haiku-5-5": (0.10, 0.50)}
EST = {"scenario": 0.10, "trend": 1.00, "mediatag": 0.002, "story": 0.005}   # сколько оставить «на вызов», чтобы не перескочить лимит


def cost(model: str, usage) -> float:
    pin, pout = PRICES.get(model, PRICES["claude-opus-5-5"])     # неизвестная модель — считаем по дорогой
    g = lambda k: getattr(usage, k, 0) or 0  # noqa: E731
    return (g("input_tokens") * pin + g("output_tokens") * pout + g("cache_read_input_tokens") * pin * 0.1
            + g("cache_creation_input_tokens") * pin * 1.25) / 1e6


def budget(conn) -> float:
    v = constants.latest(conn).get("ai.budget.marketing")
    try:
        return float(v) if v else BUDGET
    except (TypeError, ValueError):
        return BUDGET


def spent(conn) -> float:
    return float(conn.execute("""SELECT coalesce(sum(cost_usd), 0) AS s FROM mkt_ai_use
                                 WHERE at >= date_trunc('month', now() AT TIME ZONE 'Asia/Almaty') AT TIME ZONE 'Asia/Almaty'""").fetchone()["s"])


def state(conn) -> dict:
    b, s = budget(conn), spent(conn)
    return {"budget": b, "spent": round(s, 2), "left": round(max(b - s, 0), 2)}


def can(conn, kind: str) -> bool:
    return spent(conn) + EST.get(kind, 0.1) <= budget(conn)


def need(conn, kind: str):
    if not can(conn, kind):
        b = budget(conn)
        raise HTTPException(429, f"Бюджет ИИ маркетинга на месяц ({b:g} $) исчерпан. С 1-го числа снова можно, или HEAD поднимет лимит.")


def record(conn, kind: str, usd: float, person_id: int | None = None, model: str | None = None):
    conn.execute("INSERT INTO mkt_ai_use (person_id, kind, model, cost_usd) VALUES (%s,%s,%s,%s)",
                 (person_id, kind, model, round(usd or 0, 5)))
