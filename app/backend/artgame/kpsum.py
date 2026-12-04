"""Сумма КП — в сделку Битрикса сама (HEAD 04.12.2026: «почему сумма автоматически не пишется в карточку сделки?»).

Повод: сделка 1223 «Орловские бани» — файл КП положили в сделку руками в Битриксе 17.11, сумма осталась 0; так же 535
и 1717 (уже в работе). Приложение писало сумму только из расчёта и при скачивании КП в приложении, а «Клиент согласовал
КП» сумму закреплял лишь у себя.

Теперь:
- «Клиент согласовал КП» пишет сумму в сделку (kpagree.agree), любая запись суммы ставит IS_MANUAL_OPPORTUNITY=Y —
  чтобы Битрикс не пересчитал её по пустым товарам (bxw.write).
- Здесь: открытые сделки с файлом в поле «КП» и суммой 0 — Claude читает последний файл КП (doccheck.read) и ставит
  итог в сумму сделки, с отметкой в ленте. Только когда итог прочитан уверенно (больше 0) и сумма в сделке всё ещё 0;
  согласованное в приложении КП главнее файла. Таймер artgame-kpsum@ раз в час.
"""
import httpx

from . import bx, bxw, db, doccheck
from .config import settings

ROBOT = {"id": None, "role_code": "head", "full_name": "Claude (сумма из файла КП)"}
F_KP = bxw.F_KP


def _kp_files(deal_id: int) -> list[dict]:
    """Файлы поля «КП» с адресом для вебхука (crm.item.get отдаёт urlMachine — ссылку с правами вебхука)."""
    j = bxw.CALL("crm.item.get", {"entityTypeId": 2, "id": deal_id, "useOriginalUfNames": "Y"})
    item = ((j or {}).get("result") or {}).get("item") or {}
    files = next((v for k, v in item.items() if F_KP.lower() in k.lower().replace("_", "") or k == F_KP), None) or []
    files = files if isinstance(files, list) else [files]
    return sorted([f for f in files if isinstance(f, dict) and (f.get("urlMachine") or f.get("url"))], key=lambda f: int(f.get("id") or 0))


def _mime(data: bytes) -> str:
    if data[:4] == b"%PDF":
        return "application/pdf"
    if data[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if data[:2] == b"PK":
        return "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    return "application/octet-stream"


def download(f: dict) -> bytes:
    r = httpx.get(f.get("urlMachine") or f["url"], timeout=60, follow_redirects=True)
    if r.status_code != 200 or "text/html" in (r.headers.get("content-type") or "") or not r.content:
        raise RuntimeError(f"файл КП не скачался: {r.status_code}")
    return r.content


DOWNLOAD = download   # тесты подменяют


def fill_one(deal_id: int, p: dict | None = None) -> dict:
    """Сумма сделки из файла КП, если в сделке 0. {saved, total|why}."""
    from .kpagree import get as kp_agreed
    who = p or ROBOT
    d = bx._deal(who, deal_id, fresh=True)
    if bx._money(d.get("OPPORTUNITY")):
        return {"saved": False, "why": "сумма в сделке уже есть"}
    a = kp_agreed(deal_id)
    if a and a["total"]:
        out = bxw.write(who, deal_id, "сумма из согласованного КП", {"OPPORTUNITY": int(round(a["total"]))},
                        f"сумма сделки из согласованного КП — {bxw._fmt(a['total'])}")
        return {"saved": out["bx"] == "ok", "total": a["total"], **({"why": out.get("error")} if out["bx"] != "ok" else {})}
    files = _kp_files(deal_id)
    if not files:
        return {"saved": False, "why": "в поле «КП» нет файла"}
    if not settings.anthropic_key:
        return {"saved": False, "why": "нет ключа Claude — файл не прочитать"}
    data = DOWNLOAD(files[-1])
    facts, source, note = doccheck.read(data, _mime(data))
    total = float((facts or {}).get("total") or 0)
    if total <= 0:
        return {"saved": False, "why": "итог в файле КП не нашёлся" + (f" ({note})" if note else "")}
    out = bxw.write(who, deal_id, "сумма из файла КП", {"OPPORTUNITY": int(round(total))},
                    f"сумма сделки из файла КП — {bxw._fmt(total)} (было 0; КП положили в сделку без суммы)")
    with db.pool.connection() as conn:
        db.audit(conn, who["id"], "kp_sum", "deal", deal_id, {"total": total, "source": source, "bx": out["bx"]})
    return {"saved": out["bx"] == "ok", "total": total, **({"why": out.get("error")} if out["bx"] != "ok" else {})}


def candidates() -> list[int]:
    """Открытые сделки «Продаж РК» с суммой 0 и файлом КП."""
    rows = bx.read_all("crm.deal.list", {"filter": {"CATEGORY_ID": [0], "STAGE_SEMANTIC_ID": "P", "OPPORTUNITY": 0},
                                         "select": ["ID", "OPPORTUNITY", F_KP]}, fresh=True)
    return [int(r["ID"]) for r in rows if r.get(F_KP) and not bx._money(r.get("OPPORTUNITY"))]


def main():
    if not bxw.enabled():
        print("kpsum: запись в Битрикс выключена")
        return
    db.open_pool()
    for deal_id in candidates():
        try:
            print("kpsum", deal_id, fill_one(deal_id))
        except Exception as ex:  # noqa: BLE001 — одна сделка не должна останавливать остальные
            print("kpsum", deal_id, "ошибка:", str(ex)[:200])


if __name__ == "__main__":
    main()
