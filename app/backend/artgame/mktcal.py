"""Советы по контент-плану месяца (HEAD 03.12: «планирование по неделям и месяцу, что где как, рекомендации — продумать»).

Считаем по тому, что уже стоит в плане: объём по договору (mkt_norms), столпы Книги бренда, пробелы в ленте,
просрочка и то, что выходит скоро, но не утверждено. Без ИИ — правила; цифры объёма — из «Объём по договору» HEAD."""
from datetime import date, timedelta

FEED = ("reels", "post", "carousel", "video")       # лента: сторис и реклама — свой поток
LATE = ("draft", "check", "pending", "approved", "rejected")
GAP = 3                                              # дней подряд без ленты — уже пробел


def _d(x):
    v = x.get("plan_date")
    return date.fromisoformat(v) if isinstance(v, str) else v


def _dm(d: date) -> str:
    return f"{d.day} {('янв', 'фев', 'мар', 'апр', 'мая', 'июн', 'июл', 'авг', 'сен', 'окт', 'ноя', 'дек')[d.month - 1]}"


def gaps(items: list[dict], t0: date, t1: date, today: date) -> list[tuple[date, date]]:
    """Отрезки ≥GAP дней без ленты — только впереди (с сегодняшнего дня)."""
    busy = {_d(x) for x in items if _d(x) and x["kind"] in FEED}
    out, run = [], []
    d = max(t0, today)
    while d < t1:
        if d in busy:
            if len(run) >= GAP:
                out.append((run[0], run[-1]))
            run = []
        else:
            run.append(d)
        d += timedelta(days=1)
    if len(run) >= GAP:
        out.append((run[0], run[-1]))
    return out


def recs(items: list[dict], norms: list[dict], pillars: dict | None, t0: date, t1: date, today: date | None = None) -> list[dict]:
    """[{tone: hot|warn|ok, icon, text}] — самое важное сверху, не больше 6."""
    today = today or date.today()
    out = []
    past = t1 <= today
    late = [x for x in items if _d(x) and _d(x) < today and x["status"] in LATE]
    if late:
        out.append({"tone": "hot", "icon": "⏰", "text": f"Просрочено {len(late)}: дата выхода прошла, а публикация не вышла. Перенеси или отметь «Вышло»."})
    soon = [x for x in items if _d(x) and today <= _d(x) <= today + timedelta(days=2) and x["status"] in ("draft", "check", "pending", "rejected")]
    if soon:
        out.append({"tone": "hot", "icon": "✅", "text": f"В ближайшие 2 дня выходят {len(soon)}, но ещё не утверждены."})
    if not past:
        for a, b in gaps(items, t0, t1, today)[:2]:
            n = (b - a).days + 1
            out.append({"tone": "warn", "icon": "📅", "text": f"Пробел {_dm(a)}–{_dm(b)}: {n} дн. в ленте ничего не выходит. Поставь рилс или пост из «С объектов»."})
    left_weeks = max(1, -(-(t1 - max(t0, today)).days // 7))
    for n in norms:
        if n["kind"] in ("ig_report", "stories") or not n["per_month"]:   # сторис — ежедневный поток во вкладке «Сторис»
            continue
        need = n["per_month"] - n["planned"]
        if need > 0 and not past:
            out.append({"tone": "warn", "icon": "📈", "text": f"{n['title']}: в плане {n['planned']} из {n['per_month']} по договору. "
                        f"Добавь ещё {need}, это примерно {-(-need // left_weeks)} в неделю."})
    if pillars and pillars.get("items"):
        short = [x for x in pillars["items"] if x["short"] > 0]
        if short and not past:
            s = ", ".join(f"«{x['title']}» +{x['short']}" for x in short[:3])
            out.append({"tone": "warn", "icon": "🎯", "text": f"Баланс Книги бренда: не хватает {s}."})
        if pillars.get("none"):
            out.append({"tone": "warn", "icon": "🏷", "text": f"Без рубрики и столпа: {pillars['none']}. Поставь рубрику, иначе баланс не считается."})
    if not out:
        out.append({"tone": "ok", "icon": "👌", "text": "План месяца в порядке: объём по договору набран, пробелов нет, баланс столпов соблюдён."})
    return out[:6]
