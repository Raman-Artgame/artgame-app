"""Рубрика «Отдел продаж» на Пульте HEAD (HEAD 28.11: «краткая информация, какая ситуация в отделе продаж — с фактами»).

Одна свёрнутая карточка после «Ждёт вашего решения»: провалы · ждут ответа · не заполнено. Внутри — «Где провал»,
«Ждут ответа», «Не заполнено», «По менеджерам», «Потерянные». Только факты: очередь «Сегодня» (bx._today — звонки,
WhatsApp, заявки, обещания вернуться), поля сделок из Битрикса, сроки дизайна и проигранные сделки месяца.

Причина потери: бот разбора переписки предлагает (ARTGAME_HINTS_DIR/LOST-REVIEW-ГГГГММДД.json —
[{deal_id, cause: mop|design|price|client, quote, note}]), HEAD подтверждает или меняет (таблица sales_lost).
По вине МОП — красная метка и предложенное действие; что делать с МОП (санкции), решает HEAD — приложение не назначает."""
import json
import os
import re
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from . import bx, db
from .deps import require_head
from .fill import STAGE_STEP

router = APIRouter(prefix="/api")
CAUSE = {"mop": "по вине МОП", "design": "дизайн", "price": "цена", "client": "клиент"}
LOST_NAME = re.compile(r"^LOST-REVIEW-\d{8}\.json$")


def _hours(iso) -> float:
    try:
        t = datetime.fromisoformat(str(iso))
        return (datetime.now(timezone.utc) - (t if t.tzinfo else t.replace(tzinfo=timezone.utc))).total_seconds() / 3600
    except (TypeError, ValueError):
        return 0.0


def _ago(h: float) -> str:
    return f"{int(h)} ч" if h < 48 else f"{int(h // 24)} дн."


def _clean(t: str, i: int) -> str:
    return re.sub(rf"^№?\s*{i}\s*·?\s*", "", t or "").strip()


def missing(d: dict, kp_days: float) -> list[str]:
    """Чего нет в сделке на её стадии — только по полям списка (без чтения каждой карточки). Новая сделка моложе
    kp_days дней не «пустая»: МОП ещё собирает данные."""
    if d["category"] != 0:
        return []
    code = d["stage"].split(":")[-1]
    upto = STAGE_STEP.get(code, 0)
    if code == "UC_VCP4VO" or (code == "NEW" and bx._days(d["created"]) < kp_days):
        return []
    out = [lab for ok, lab in ((d.get("object"), "объект"), (d.get("city"), "город"), (d.get("area"), "площадь"),
                               (d.get("kind"), "категория")) if not ok]
    if upto >= 2:
        out += [lab for ok, lab in ((d.get("sum"), "сумма"), (d.get("price") in ("calc", "fact"), "расчёт"), (d.get("has_kp"), "КП")) if not ok]
    if upto >= 5:
        out += [lab for ok, lab in ((d.get("paid"), "оплата"), (d.get("start"), "старт работ"), (d.get("end"), "срок сдачи")) if not ok]
    return out


def _bot_lost() -> dict:
    """Самый свежий файл бота с причинами потерь: {deal_id: {cause, quote, note}}. Нет файла — пусто."""
    from .mophints import _dir
    try:
        names = sorted((n for n in os.listdir(_dir()) if LOST_NAME.match(n)), reverse=True)
        raw = json.load(open(os.path.join(_dir(), names[0]), encoding="utf-8")) if names else []
    except FileNotFoundError:
        raw = []                       # папки подсказок ещё нет — робот не ставили
    except (OSError, ValueError) as e:
        print(f"salesdesk lost file: {type(e).__name__}")
        raw = []
    out = {}
    for r in raw if isinstance(raw, list) else []:
        try:
            if isinstance(r, dict) and r.get("cause") in CAUSE:
                out[int(r["deal_id"])] = {"cause": r["cause"], "quote": str(r.get("quote") or "")[:300], "note": str(r.get("note") or "")[:300]}
        except (TypeError, ValueError, KeyError):
            continue
    return out


def _lost(ym: str) -> list[dict]:
    y, m = map(int, ym.split("-"))
    return lost_between(f"{y}-{m:02d}-01", f"{y + 1}-01-01" if m == 12 else f"{y}-{m + 1:02d}-01")


def lost_between(t0: str, t1: str) -> list[dict]:
    from .weekly import F_LOST, F_REASON
    rows = bx.read_all("crm.deal.list", {"filter": {"CATEGORY_ID": [0], "STAGE_SEMANTIC_ID": "F", ">=MOVED_TIME": t0, "<MOVED_TIME": t1},
                                         "select": ["ID", "TITLE", "MOVED_TIME", "OPPORTUNITY", "ASSIGNED_BY_ID", F_LOST, F_REASON]})
    return [{"id": int(d["ID"]), "title": _clean(str(d.get("TITLE") or "").split("·", 1)[-1], int(d["ID"])),
             "amount": round(bx._money(d.get(F_LOST)) or bx._money(d.get("OPPORTUNITY"))),
             "mop_id": int(d.get("ASSIGNED_BY_ID") or 0), "reason": (d.get(F_REASON) or "").strip(),
             "day": str(d.get("MOVED_TIME") or "")[:10]} for d in rows if not bx.is_test(d)]


def build(p: dict, ym: str | None = None) -> dict:
    vals = bx._vals()
    fail_h = float(vals.get("head.sales.fail_hours") or 24)    # «провал»: клиент ждёт дольше суток
    kp_d = float(vals.get("mop.today.kp_days") or 2)
    warns = []
    try:
        deals = bx.my_deals(p)["deals"]
    except Exception as e:  # noqa: BLE001 — рубрика не роняет Пульт
        deals, _ = [], warns.append(f"сделки: {type(e).__name__}")
    by_deal = {d["id"]: d for d in deals}
    try:
        q = bx.today(p)
        warns += [q["warn"]] if q.get("warn") else []
        queue = [x for b in ("hot", "today", "later") for x in q["queue"][b]]
    except Exception as e:  # noqa: BLE001
        queue, _ = [], warns.append(f"очередь: {type(e).__name__}")
    try:
        from .leads import my_leads
        lead_mgr = {x["id"]: x.get("manager") or "" for x in my_leads(p)["leads"]}
    except Exception:  # noqa: BLE001
        lead_mgr = {}

    def mgr(ent, i):
        return (by_deal.get(i) or {}).get("manager", "") if ent == "deal" else lead_mgr.get(i, "")

    def row(x, text, side="", tag="продажи"):
        return {"entity": x["entity"], "id": x["id"], "text": text, "side": side, "tag": tag, "mop": mgr(x["entity"], x["id"]),
                "title": _clean(x.get("title") or x.get("name") or "", x["id"])}
    fails, wait, today_ = [], [], datetime.now().date().isoformat()
    for x in queue:
        if x["entity"] == "task":
            continue
        act, why = x.get("action") or "", x.get("why") or ""
        h = _hours(x["since"]) if x.get("since") else 0.0
        if act == "chat" or why.startswith(("новая заявка без", "новый лид без", "пропущенный звонок")):
            what = "клиент ждёт ответа в WhatsApp" if act == "chat" else "пропущенный звонок" if why.startswith("пропущ") else "заявка без ответа"
            r = row(x, f"{what} · {_ago(h)}" if h else what)
            (fails if h >= fail_h else wait).append(r)
        elif x.get("due") and x["due"] < today_:
            fails.append(row(x, f"обещал вернуться {x['due'][8:10]}.{x['due'][5:7]} — не вернулся", why.split(":", 1)[-1].strip() if ":" in why else ""))
        elif why.startswith("КП без ответа"):
            wait.append(row(x, why))
    try:
        from .designtasks import late
        with db.pool.connection() as conn:
            for t in late(conn):
                d = by_deal.get(t["id"]) or {}
                fails.append({"entity": "deal", "id": t["id"], "text": "эскиз просрочен", "side": t["title"], "tag": "дизайн",
                              "mop": d.get("manager", ""), "title": _clean(d.get("title", ""), t["id"])})
    except Exception as e:  # noqa: BLE001
        warns.append(f"дизайн: {type(e).__name__}")
    empty = [{"entity": "deal", "id": d["id"], "title": _clean(d["title"], d["id"]), "mop": d.get("manager", ""),
              "text": "нет: " + ", ".join(m), "side": d.get("stage_name", "")} for d in deals for m in [missing(d, kp_d)] if m]
    # потерянные за месяц
    ym = ym or datetime.now().strftime("%Y-%m")
    try:
        lost = _lost(ym)
    except Exception as e:  # noqa: BLE001
        lost, _ = [], warns.append(f"проигранные: {type(e).__name__}")
    names = {}
    try:
        names = {u["id"]: u["name"] for u in bx.users()}
    except Exception:  # noqa: BLE001
        pass
    bot = _bot_lost()
    with db.pool.connection() as conn:
        mine = {r["deal_id"]: r for r in conn.execute("SELECT deal_id, cause, quote, note FROM sales_lost WHERE deal_id = ANY(%s)",
                                                       ([x["id"] for x in lost],)).fetchall()}
    for x in lost:
        x["mop"] = names.get(x.pop("mop_id"), "")
        h, b = mine.get(x["id"]), bot.get(x["id"])
        src = h or b
        x.update(cause=src["cause"] if src else None, by="head" if h else "bot" if b else None,
                 quote=(src or {}).get("quote") or "", note=(src or {}).get("note") or "")
        if x["cause"] == "mop":
            x["action"] = f"разбор с МОП ({x['mop'].split()[0] if x['mop'] else 'кто вёл'}): что пошло не так и можно ли вернуть клиента"
    lost.sort(key=lambda x: (x["cause"] != "mop", -x["amount"]))
    causes = {k: sum(1 for x in lost if x["cause"] == k) for k in CAUSE}
    # по менеджерам
    per: dict = {}
    for key, lst in (("fail", fails), ("wait", wait), ("empty", empty)):
        for r in lst:
            if r["mop"]:
                per.setdefault(r["mop"], {"name": r["mop"], "fail": 0, "wait": 0, "empty": 0, "lost_mop": 0})[key] += 1
    for x in lost:
        if x["cause"] == "mop" and x["mop"]:
            per.setdefault(x["mop"], {"name": x["mop"], "fail": 0, "wait": 0, "empty": 0, "lost_mop": 0})["lost_mop"] += 1
    return {"fail": fails, "wait": wait, "empty": empty, "mops": sorted(per.values(), key=lambda m: -(m["fail"] * 3 + m["wait"] + m["empty"])),
            "lost": lost, "causes": causes, "cause_names": CAUSE, "month": ym, "fail_hours": fail_h, "warn": "; ".join(warns)}


@router.get("/head/sales")
def api_sales(ym: str | None = None, p: dict = Depends(require_head)):
    return build(p, ym)


class LostIn(BaseModel):
    cause: str
    note: str | None = None


@router.post("/head/sales/lost/{deal_id}")
def set_lost(deal_id: int, b: LostIn, p: dict = Depends(require_head)):
    """HEAD подтверждает или меняет причину потери. Цитата — от бота, если была."""
    if b.cause not in CAUSE:
        raise HTTPException(400, "причина: mop, design, price или client")
    quote = (_bot_lost().get(deal_id) or {}).get("quote") or None
    with db.pool.connection() as conn, conn.transaction():
        conn.execute("""INSERT INTO sales_lost (deal_id, cause, quote, note, set_by) VALUES (%s,%s,%s,%s,%s)
                        ON CONFLICT (deal_id) DO UPDATE SET cause=EXCLUDED.cause, note=coalesce(EXCLUDED.note, sales_lost.note),
                        quote=coalesce(sales_lost.quote, EXCLUDED.quote), set_by=EXCLUDED.set_by, set_at=now()""",
                     (deal_id, b.cause, quote, (b.note or "").strip()[:300] or None, p["id"]))
        db.audit(conn, p["id"], "sales_lost_cause", "deal", deal_id, {"cause": b.cause})
    return {"ok": True}
