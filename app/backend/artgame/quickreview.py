"""Быстрая проверка смен (HEAD 27.12: «давай пачкой, чтобы мог утверждать»).

HEAD сам оценивает смены кураторов, сотрудников оценивает куратор ГИП. Чтобы не листать всё по одной, смены делим:
«пачкой» — к фото вопросов нет, утверждаются вместе с одной оценкой; «посмотреть» — по одной на экран, причина сверху.
Смены, которые ещё ждут оценки куратора, сюда не попадают.
"""
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from . import constants, db
from .work import active, review_list

router = APIRouter(prefix="/api")

LONG_KEY = "shift.review.long_h"   # «Значения»: смена дольше — смотреть по одной; нет ключа — LONG_H
LONG_H = 12.0
SOFT = ("video", "video_wait", "video_wide")     # нет видео — пометка на плитке, но не повод убирать из пачки (HEAD 27.12)


def _h(n: float) -> str:
    return f"{round(n, 1):g}".replace(".", ",")


def split(x: dict, long_h: float) -> dict | None:
    """Смена у HEAD → {pack, why: почему по одной, notes: мелкие пометки}. Ждёт куратора или обещанное видео — None."""
    if x["stage"] == "wait" or x.get("video_hold"):
        return None
    why, notes = [], []
    pc = x.get("photo_check")
    if pc:
        for code, text in zip(pc["codes"], pc["flags"]):
            if code not in SOFT:
                why.append(f"Фото: {text}")
        if "video" in pc["codes"]:
            notes.append("нет видео")
        elif "video_wide" in pc["codes"]:
            notes.append("видео горизонтальное")
        elif "video_wait" in pc["codes"]:
            notes.append("видео грузится")
    elif x.get("kind") == "work" and x.get("object_id"):
        why.append("Фото ещё не проверены")
    if x.get("started_at") and x.get("ended_at"):
        h = (x["ended_at"] - x["started_at"]).total_seconds() / 3600
        if h > long_h:
            why.append(f"Смена дольше {_h(long_h)} ч: {_h(h)} ч")
    if x.get("cur_stars") and x["cur_stars"] <= 3:
        why.append(f"Куратор поставил {x['cur_stars']}★")
    if x.get("time_edited"):
        notes.append("время поправлено")
    if x.get("backfill"):
        notes.append("задним числом")
    return {"pack": not why, "why": why, "notes": notes}


def long_hours(conn) -> float:
    v = constants.latest(conn).get(LONG_KEY)
    return float(v) if isinstance(v, (int, float)) and v > 0 else LONG_H


def attach(conn, rows: list[dict]) -> None:
    """В «Проверке» HEAD: x["quick"]. Вызывать после photocheck.attach."""
    long_h = long_hours(conn)
    for x in rows:
        x["quick"] = split(x, long_h)


class PackIn(BaseModel):
    ids: list[int] = Field(min_length=1, max_length=500)
    stars: int | None = Field(default=None, ge=3, le=5)   # 1–2★ — только по одной, с комментарием


@router.post("/review/shifts/pack")
def pack(b: PackIn, p: dict = Depends(active)):
    """Утвердить пачку: только смены из «пачкой» и только показанные на экране. Оценка — тем, у кого её ещё нет;
    оценку куратора не трогаем. Изменилось, пока смотрели (новый ⚠, отменили) — смена остаётся на проверке."""
    if p["role_code"] != "head" or p.get("_view_as"):
        raise HTTPException(403, "утверждает HEAD")
    rows = [x for x in review_list(p)["shifts"] if x["id"] in set(b.ids) and (x["quick"] or {}).get("pack")]
    if not b.stars and any(x["need_stars"] for x in rows):
        raise HTTPException(400, "Поставь оценку: в пачке смены Главных или Про")
    with db.pool.connection() as conn, conn.transaction():
        done = conn.execute("""UPDATE shifts SET status='approved', reason=NULL, checked_by=%(me)s, checked_at=now(),
                                 cur_by=CASE WHEN cur_at IS NULL AND %(st)s::int IS NOT NULL THEN %(me)s ELSE cur_by END,
                                 cur_stars=CASE WHEN cur_at IS NULL AND %(st)s::int IS NOT NULL THEN %(st)s::int ELSE cur_stars END,
                                 cur_at=CASE WHEN cur_at IS NULL AND %(st)s::int IS NOT NULL THEN now() ELSE cur_at END
                               WHERE id = ANY(%(ids)s) AND status='submitted' RETURNING id""",
                            {"me": p["id"], "st": b.stars, "ids": [x["id"] for x in rows]}).fetchall()
        for r in done:
            db.audit(conn, p["id"], "shift_approved", "shifts", r["id"], {"bulk": "pack", "stars": b.stars})
    return {"ok": True, "approved": len(done), "left": len(set(b.ids)) - len(done)}
