"""Каталоги референсов у МОП (HEAD 30.11.2026).

Файлы — PDF на общем Диске («07 КАТАЛОГИ РЕФЕРЕНСОВ»), доступ по ссылке «читатель»: открыть и скачать можно, изменить и удалить — нет.
Приложение хранит только список (sales_catalogs) и отдаёт ссылки. Видят МОП, VIP МОП, дизайнеры (HEAD 30.11) и HEAD; добавляет и прячет — HEAD.
status: ready — готов (у всех); rework — на переделке (видят дизайнеры и HEAD с замечанием, МОП — нет). «Готов» ставит HEAD.
"""
import re
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from . import db, drive
from .work import active

router = APIRouter(prefix="/api")
SEE = {"mop", "mop_vip", "head", "lead_designer", "designer_asst"}
DESIGN = {"lead_designer", "designer_asst"}
ID_RE = re.compile(r"(?:/d/|[?&]id=)([A-Za-z0-9_-]{20,})|^([A-Za-z0-9_-]{20,})$")


def links(file_id: str) -> dict:
    return {"view": f"https://drive.google.com/file/d/{file_id}/view",
            "download": f"https://drive.google.com/uc?export=download&id={file_id}"}


def _row(r: dict) -> dict:
    return {**{k: r[k] for k in ("id", "title", "theme", "works", "hidden", "sort", "status", "note")},
            "prices_on": r["prices_on"].isoformat() if r["prices_on"] else None, **links(r["file_id"])}


def _need(p: dict):
    if p["role_code"] not in SEE:
        raise HTTPException(403, "Каталоги — у МОП, дизайнеров и HEAD")


@router.get("/catalogs")
def catalogs(p: dict = Depends(active)):
    _need(p)
    head, dz = p["role_code"] == "head", p["role_code"] in DESIGN
    with db.pool.connection() as conn:
        rows = conn.execute("""SELECT * FROM sales_catalogs WHERE %s OR (NOT hidden AND (status = 'ready' OR %s))
                               ORDER BY sort, id""", (head, dz)).fetchall()
    return {"rows": [_row(r) for r in rows], "is_head": head, "is_design": dz}


@router.get("/catalogs/{cid}/pdf")
def catalog_pdf(cid: int, p: dict = Depends(active)):
    """PDF каталога через сервер — для планшета без сети (HEAD 04.12): «Скачать для работы без сети» кладёт его в копию
    планшета (sw.js), открывается он в приложении. Видит тот же круг, что и список."""
    _need(p)
    head, dz = p["role_code"] == "head", p["role_code"] in DESIGN
    with db.pool.connection() as conn:
        r = conn.execute("SELECT * FROM sales_catalogs WHERE id=%s AND (%s OR (NOT hidden AND (status = 'ready' OR %s)))",
                         (cid, head, dz)).fetchone()
    if not r:
        raise HTTPException(404, "Нет такого каталога")
    name = f"ARTGAME {r['title']}.pdf"
    return StreamingResponse(drive.Drive().stream(r["file_id"]), media_type="application/pdf",
                             headers={"Content-Disposition": f"inline; filename*=UTF-8''{quote(name)}",
                                      "Cache-Control": "private, max-age=86400"})


class CatIn(BaseModel):
    title: str = Field(min_length=2, max_length=120)
    theme: str = Field(default="", max_length=80)
    link: str = Field(min_length=20, max_length=500)   # ссылка на PDF в Диске или ID файла
    works: int | None = Field(default=None, ge=0, le=10000)


def file_id_of(link: str) -> str:
    m = ID_RE.search(link.strip())
    if not m:
        raise HTTPException(400, "Нужна ссылка на файл в Google Диске (…/file/d/…/view)")
    return m.group(1) or m.group(2)


@router.post("/catalogs")
def catalog_add(b: CatIn, p: dict = Depends(active)):
    if p["role_code"] != "head":
        raise HTTPException(403, "Каталог добавляет HEAD")
    fid = file_id_of(b.link)
    with db.pool.connection() as conn, conn.transaction():
        if conn.execute("SELECT 1 FROM sales_catalogs WHERE file_id=%s", (fid,)).fetchone():
            raise HTTPException(409, "Этот файл уже в списке")
        r = conn.execute("""INSERT INTO sales_catalogs (title, theme, file_id, works, sort, created_by)
                            VALUES (%s, %s, %s, %s, (SELECT coalesce(max(sort), 0) + 1 FROM sales_catalogs), %s) RETURNING *""",
                         (b.title.strip(), b.theme.strip(), fid, b.works, p["id"])).fetchone()
        db.audit(conn, p["id"], "catalog_sales_add", "sales_catalogs", r["id"], {**b.model_dump(), "file_id": fid})
    return _row(r)


class HideIn(BaseModel):
    hidden: bool


@router.post("/catalogs/{cid}/hide")
def catalog_hide(cid: int, b: HideIn, p: dict = Depends(active)):
    """Спрятать от МОП (ничего не удаляется — файл на Диске остаётся, строка тоже)."""
    if p["role_code"] != "head":
        raise HTTPException(403, "Прячет HEAD")
    with db.pool.connection() as conn, conn.transaction():
        r = conn.execute("UPDATE sales_catalogs SET hidden=%s WHERE id=%s RETURNING *", (b.hidden, cid)).fetchone()
        if not r:
            raise HTTPException(404, "Нет такого каталога")
        db.audit(conn, p["id"], "catalog_sales_hide" if b.hidden else "catalog_sales_show", "sales_catalogs", cid)
    return _row(r)


@router.post("/catalogs/{cid}/ready")
def catalog_ready(cid: int, p: dict = Depends(active)):
    """HEAD принял переделанный каталог — он появляется у МОП."""
    if p["role_code"] != "head":
        raise HTTPException(403, "Готовым каталог отмечает HEAD")
    with db.pool.connection() as conn, conn.transaction():
        r = conn.execute("UPDATE sales_catalogs SET status='ready' WHERE id=%s RETURNING *", (cid,)).fetchone()
        if not r:
            raise HTTPException(404, "Нет такого каталога")
        db.audit(conn, p["id"], "catalog_sales_ready", "sales_catalogs", cid)
    return _row(r)
