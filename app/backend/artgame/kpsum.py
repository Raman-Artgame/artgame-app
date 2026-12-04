"""Сумма КП — в сделку Битрикса сама (HEAD 04.12.2026: «почему сумма автоматически не пишется в карточку сделки?»).

Повод: сделка 1223 «Орловские бани» — файл КП положили в сделку руками в Битриксе 17.11, сумма осталась 0; так же 535
и 1717 (уже в работе). Приложение писало сумму только из расчёта и при скачивании КП в приложении, а «Клиент согласовал
КП» сумму закреплял лишь у себя.

Теперь:
- «Клиент согласовал КП» пишет сумму в сделку (kpagree.agree), любая запись суммы ставит IS_MANUAL_OPPORTUNITY=Y —
  чтобы Битрикс не пересчитал её по пустым товарам (bxw.write).
- Здесь: открытые сделки с файлом в поле «КП» и суммой 0 — Claude читает последний файл КП (doccheck.read) и кладёт
  итог HEAD на Пульт (kp_sum_asks). САМ В СДЕЛКУ НЕ ПИШЕТ (HEAD 04.12: «по старым там могли быть другие суммы давай это
  утвердим»): HEAD жмёт «Записать», вписывает свою сумму или «Не записывать». Согласованное в приложении КП главнее
  файла — тоже только предложение. Таймер artgame-kpsum@ раз в час.
"""
import httpx
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from . import bx, bxw, db, doccheck
from .deps import require_head
from .config import settings

ROBOT = {"id": None, "role_code": "head", "full_name": "Claude (сумма из файла КП)"}
F_KP = bxw.F_KP
router = APIRouter(prefix="/api")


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


def propose(deal_id: int) -> dict:
    """Предложение суммы для HEAD: из согласованного КП или из последнего файла КП. В Битрикс не пишет."""
    from .kpagree import get as kp_agreed
    d = bx._deal(ROBOT, deal_id, fresh=True)
    if bx._money(d.get("OPPORTUNITY")):
        return {"asked": False, "why": "сумма в сделке уже есть"}
    files = _kp_files(deal_id)
    fid = int(files[-1].get("id") or 0) if files else None
    with db.pool.connection() as conn:
        old = conn.execute("SELECT * FROM kp_sum_asks WHERE deal_id=%s", (deal_id,)).fetchone()
    if old and (old["status"] != "new" or old["file_id"] == fid):
        return {"asked": False, "why": "уже на Пульте" if old["status"] == "new" else "HEAD уже решил"}
    a = kp_agreed(deal_id)
    if a and a["total"]:
        total, source, note = float(a["total"]), "agreed", "согласованное в приложении КП"
    else:
        if not files:
            return {"asked": False, "why": "в поле «КП» нет файла"}
        if not settings.anthropic_key:
            return {"asked": False, "why": "нет ключа Claude — файл не прочитать"}
        data = DOWNLOAD(files[-1])
        facts, src, note = doccheck.read(data, _mime(data))
        total, source = float((facts or {}).get("total") or 0), "file"
        if total <= 0:
            return {"asked": False, "why": "итог в файле КП не нашёлся" + (f" ({note})" if note else "")}
        note = "файл КП" + (f" № {facts['doc_no']}" if (facts or {}).get("doc_no") else "")
    with db.pool.connection() as conn:
        conn.execute("""INSERT INTO kp_sum_asks (deal_id, title, stage, total, source, file_id, note)
                        VALUES (%s,%s,%s,%s,%s,%s,%s)
                        ON CONFLICT (deal_id) DO UPDATE SET title=EXCLUDED.title, stage=EXCLUDED.stage, total=EXCLUDED.total,
                          source=EXCLUDED.source, file_id=EXCLUDED.file_id, note=EXCLUDED.note, status='new', created_at=now()""",
                     (deal_id, d.get("TITLE") or "", d.get("STAGE_ID") or "", total, source, fid, note))
        db.audit(conn, None, "kp_sum_ask", "deal", deal_id, {"total": total, "source": source})
    return {"asked": True, "total": total}


def asks(conn) -> list[dict]:
    """Для Пульта HEAD."""
    rows = conn.execute("SELECT deal_id, title, stage, total, source, note, created_at FROM kp_sum_asks WHERE status='new' ORDER BY deal_id").fetchall()
    return [{**r, "total": float(r["total"] or 0), "in_work": r["stage"] in bx.WORK_STAGES} for r in rows]


class Decide(BaseModel):
    action: str = Field(pattern="^(write|skip)$")
    total: float | None = Field(None, gt=0, le=1e10)


@router.post("/head/kp-sum/{deal_id}")
def decide(deal_id: int, body: Decide, p: dict = Depends(require_head)):
    """HEAD: «Записать» (сумму из КП или свою) или «Не записывать». Запись — только здесь."""
    with db.pool.connection() as conn:
        a = conn.execute("SELECT * FROM kp_sum_asks WHERE deal_id=%s AND status='new'", (deal_id,)).fetchone()
    if not a:
        raise HTTPException(404, "уже решено")
    out = {"bx": "skip"}
    if body.action == "write":
        if not bxw.enabled():
            raise HTTPException(409, "запись в Битрикс выключена")
        total = float(body.total or a["total"])
        if bx._money(bx._deal(p, deal_id, fresh=True).get("OPPORTUNITY")):
            raise HTTPException(409, "в сделке уже есть сумма — откройте сделку")
        src, in_ = ("согласованному КП", "согласованном КП") if a["source"] == "agreed" else ("файлу КП", "файле КП")
        own = body.total and round(body.total) != round(float(a["total"]))
        out = bxw.write(p, deal_id, "сумма из КП (утвердил HEAD)", {"OPPORTUNITY": int(round(total))},
                        f"сумма сделки {bxw._fmt(total)} — утвердил HEAD" + (f" (в {in_} было {bxw._fmt(float(a['total']))})" if own else f" по {src}"))
        if out["bx"] != "ok":
            raise HTTPException(502, out.get("error") or "Битрикс не принял")
    with db.pool.connection() as conn:
        conn.execute("UPDATE kp_sum_asks SET status=%s, written=%s, decided_by=%s, decided_at=now() WHERE deal_id=%s",
                     ("written" if body.action == "write" else "skipped", (body.total or a["total"]) if body.action == "write" else None, p["id"], deal_id))
        db.audit(conn, p["id"], "kp_sum_" + body.action, "deal", deal_id, {"total": body.total or float(a["total"])})
    return {"ok": True, "bx": out["bx"]}


def candidates() -> list[int]:
    """Открытые сделки «Продаж РК» с суммой 0 и файлом КП."""
    rows = bx.read_all("crm.deal.list", {"filter": {"CATEGORY_ID": [0], "STAGE_SEMANTIC_ID": "P", "OPPORTUNITY": 0},
                                         "select": ["ID", "OPPORTUNITY", F_KP]}, fresh=True)
    return [int(r["ID"]) for r in rows if r.get(F_KP) and not bx._money(r.get("OPPORTUNITY"))]


def main():
    db.open_pool()   # только читает и кладёт предложения на Пульт — работает и при выключенной записи в Битрикс
    for deal_id in candidates():
        try:
            print("kpsum", deal_id, propose(deal_id))
        except Exception as ex:  # noqa: BLE001 — одна сделка не должна останавливать остальные
            print("kpsum", deal_id, "ошибка:", str(ex)[:200])


if __name__ == "__main__":
    main()
