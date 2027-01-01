"""Утренние подсказки МОП от ботов-аналитиков переписки (HEAD 26.11, задание сервера MOP-HINTS-01).

Робот на сервере каждое утро кладёт ARTGAME_HINTS_DIR/MOP-HINTS-ГГГГММДД.json — массив
{mop_id (ID в Битриксе), entity: deal|lead, entity_id, hint, reason, steps, prices, last_client_msg_at, date}.
Приложение только читает самый свежий файл; показываются подсказки за сегодня (поле date, иначе дата из имени файла) —
вчерашние не выдаются за сегодняшние. Оценки шагов (steps) и цены из переписки МОП не показываем (HEAD: без дизморали).

МОП — «Дожать сегодня» в «Сегодня» и строка в карточке сделки; HEAD — сводка по менеджерам на Пульте.
28.11 (HEAD «Почему всего по 5?», «где кнопка отправить?»): показываются все подсказки, по важности (поле rank 1–4 от робота,
1 — горит; нет поля — после ранжированных, в порядке файла); HEAD — «Отправить менеджеру» в бот с кнопками на сделки."""
import json
import os
import re
import threading
from datetime import datetime
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from . import bx, db
from .deps import require_head
from .work import active

router = APIRouter(prefix="/api")
TZ = ZoneInfo("Asia/Almaty")
NAME = re.compile(r"^MOP-HINTS-(\d{4})(\d{2})(\d{2})\.json$")
PER_MOP = 5          # сколько показать сразу в Пульте, остальное — «ещё N»
SEND_BUTTONS = 8     # кнопок на сделки в сообщении бота
_cache: dict = {"path": "", "mtime": 0.0, "rows": []}
_lock = threading.Lock()


def _dir() -> str:
    return os.environ.get("ARTGAME_HINTS_DIR", "/var/lib/artgame-app/hints")


def _today() -> str:
    return datetime.now(TZ).date().isoformat()


def _clean(r: dict, day: str) -> dict | None:
    try:
        ent, eid, mop = str(r.get("entity") or ""), int(r.get("entity_id")), int(r.get("mop_id") or 0)
    except (TypeError, ValueError):
        return None
    text = str(r.get("hint") or "").strip()
    if ent not in ("deal", "lead") or not text:
        return None
    try:
        rank = int(r.get("rank"))
    except (TypeError, ValueError):
        rank = 9
    return {"mop_id": mop, "entity": ent, "id": eid, "hint": text[:400], "reason": str(r.get("reason") or "").strip()[:300],
            "at": r.get("last_client_msg_at") or None, "date": str(r.get("date") or day)[:10], "rank": rank if 1 <= rank <= 4 else 9}


def load() -> list:
    """Строки самого свежего файла (кэш по времени изменения). Нет папки или файл битый — пусто, экран не падает."""
    try:
        names = sorted((n for n in os.listdir(_dir()) if NAME.match(n)), reverse=True)
    except OSError:
        return []
    if not names:
        return []
    path = os.path.join(_dir(), names[0])
    try:
        mtime = os.path.getmtime(path)
    except OSError:
        return []
    with _lock:
        if _cache["path"] == path and _cache["mtime"] == mtime:
            return _cache["rows"]
        y, m, d = NAME.match(names[0]).groups()
        try:
            with open(path, encoding="utf-8") as f:
                raw = json.load(f)
        except (OSError, ValueError) as e:
            print(f"mophints: {names[0]}: {type(e).__name__}")
            raw = []
        rows = [x for x in (_clean(r, f"{y}-{m}-{d}") for r in (raw if isinstance(raw, list) else []) if isinstance(r, dict)) if x]
        rows.sort(key=lambda x: x["rank"])   # sort устойчивый: внутри одной важности — порядок робота
        _cache.update(path=path, mtime=mtime, rows=rows)
        return rows


def today_rows() -> list:
    day = _today()
    return [r for r in load() if r["date"] == day]


def for_deal(deal_id: int) -> list:
    return [{"text": r["hint"], "reason": r["reason"], "at": r["at"], "from": "боты-аналитики"}
            for r in today_rows() if r["entity"] == "deal" and r["id"] == deal_id]


def _titles(p: dict) -> dict:
    """Названия сделок и имена лидов — из уже загруженных списков МОП (кэш), без новых запросов на каждую строку."""
    out = {}
    try:
        for d in bx.my_deals(p)["deals"]:
            out[("deal", d["id"])] = (d.get("title") or "", d.get("stage_name") or "")
    except Exception as e:  # noqa: BLE001 — без названий подсказки всё равно показываем
        print(f"mophints titles deals: {type(e).__name__}")
    try:
        from .leads import my_leads
        for x in my_leads(p)["leads"]:
            out[("lead", x["id"])] = (x.get("name") or x.get("title") or "", x.get("status_name") or "")
    except Exception as e:  # noqa: BLE001
        print(f"mophints titles leads: {type(e).__name__}")
    return out


def _items(p: dict, uid: int | None) -> list:
    rows = today_rows()
    if uid is not None:
        rows = [r for r in rows if r["mop_id"] == uid]
    names = _titles(p)
    out = []
    for r in rows:
        t, st = names.get((r["entity"], r["id"]), ("", ""))
        out.append({**r, "title": t, "stage": st})
    return out


@router.get("/bx/hints")
def api_hints(p: dict = Depends(active)):
    uid = bx.need_bx(p)          # МОП — свои, HEAD — все
    items = _items(p, uid)
    out = {"date": _today(), "items": items}
    if uid is None:
        people = {u["id"]: u["name"] for u in bx.users()}
        by: dict = {}
        for it in items:
            by.setdefault(it["mop_id"], []).append(it)
        out["by_mop"] = [{"mop_id": k, "name": people.get(k, f"ID {k}"), "count": len(v),
                          "deals": sum(x["entity"] == "deal" for x in v), "leads": sum(x["entity"] == "lead" for x in v),
                          "first": PER_MOP, "items": v}
                         for k, v in sorted(by.items(), key=lambda kv: -len(kv[1]))]
    return out


def _plain(t: str, eid: int) -> str:
    return re.sub(rf"^№?\s*{eid}\s*·?\s*", "", t or "").strip()


def _esc(t: str) -> str:
    return t.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


class SendIn(BaseModel):
    mop_id: int


@router.post("/bx/hints/send")
def api_send(b: SendIn, p: dict = Depends(require_head)):
    """HEAD: отправить менеджеру его подсказки за сегодня в бот — список и кнопки на сделки (открывают карточку)."""
    from . import notify
    items = [x for x in _items(p, None) if x["mop_id"] == b.mop_id]
    if not items:
        raise HTTPException(404, "на сегодня подсказок этому менеджеру нет")
    with db.pool.connection() as conn:
        pe = conn.execute("""SELECT id, tg_id, full_name FROM people WHERE status='active' AND tg_id IS NOT NULL AND bitrix_user_id=%s
                             ORDER BY role_code IN ('mop', 'mop_vip') DESC, id LIMIT 1""", (b.mop_id,)).fetchone()
        if not pe:
            return {"sent": False, "reason": "менеджера нет в приложении или он не открыл бота — перешлите сами"}
        deals = [x for x in items if x["entity"] == "deal"]
        leads = len(items) - len(deals)
        head = f"🎯 <b>Дожать сегодня: {len(items)}</b>" + (f" ({len(deals)} сделок, {leads} лидов)" if deals and leads else "")
        lines = [head, "Подсказки по утреннему разбору переписки — от HEAD.", ""]
        for x in items:
            name = f"№ {x['id']} {_plain(x['title'], x['id'])}".strip() if x["entity"] == "deal" else (x["title"] or f"Лид {x['id']}")
            lines.append(f"{'🔥 ' if x['rank'] == 1 else '• '}<b>{_esc(name)}</b> — {_esc(x['hint'])}")
        if deals:
            lines += ["", "Сделка открывается кнопкой ниже."]
        text = "\n".join(lines)
        if len(text) > 3900:
            text = text[:3890].rsplit("\n", 1)[0] + "\n…"
        btn = [notify.deal_button(x["id"]) for x in deals[:SEND_BUTTONS]]
        rows = [btn[i:i + 4] for i in range(0, len(btn), 4)] or None
        try:
            notify.SEND(pe["tg_id"], text, rows)
        except Exception as ex:  # noqa: BLE001
            print(f"hints send {pe['id']}: telegram {ex}")
            return {"sent": False, "reason": "Telegram не принял сообщение — попробуйте позже или перешлите сами"}
        db.audit(conn, p["id"], "hints_send", "people", pe["id"], {"mop_id": b.mop_id, "n": len(items)})
    return {"sent": True, "name": pe["full_name"], "n": len(items)}
