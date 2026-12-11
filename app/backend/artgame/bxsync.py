"""Что заполнено в приложении — то и в сделке Битрикса (HEAD 30.11: «почему куратор ГИП в битриксе не заполняется?
нужно всё, что мы в приложении заполняем, так же было и в битрикс»).

Приложение хранило у себя и не писало в сделку:
- куратор ГИП (objects.gip_person_id) → «Куратор ГИП» (UF_CRM_ARTGAME_PROJECT_CURATOR, один сотрудник). Второй куратор ГИП
  (с 28.11) — в Битриксе поля нет: он идёт в «Художники» и в комментарий ленты;
- люди на объекте (object_crew) → «Художники» (UF_CRM_1753381517, несколько сотрудников);
- «Работы сданы» (objects.done_on) → «Окончание факт» (раньше — только при закрытии сделки HEAD).
Дизайнер, сложность и срок дизайна, МОП, сумма, старт и сдача уже писались (designobj, designtasks, mopcrm, kpagree, relay).

Пишется сразу после изменения в приложении (push). Битрикс не ответил — в приложении всё сохранено, ошибка в журнале.
Старые проекты: HEAD видит список расхождений в «Проектах» и сам жмёт «Дозаписать в Битрикс» — это его «да».
Пустое в приложении поле Битрикса не стирает (кроме снятия человека в приложении — тогда push с clear).
Блок «Проект» в карточке сделки — GET /bx/deals/{id}/project."""
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from . import bx, bxw, db
from .deps import require_head
from .work import active

router = APIRouter(prefix="/api")

F_CURATOR, F_ARTISTS = "UF_CRM_ARTGAME_PROJECT_CURATOR", "UF_CRM_1753381517"
F_END_FACT = bxw.F_END_FACT
LABEL = {F_CURATOR: "Куратор ГИП", F_ARTISTS: "Художники", F_END_FACT: "Окончание факт"}
SELECT = ["ID", "TITLE", "STAGE_ID", F_CURATOR, F_ARTISTS, F_END_FACT]


def _ids(v) -> list[int]:
    items = v if isinstance(v, list) else [v]
    return sorted({int(x) for x in items if str(x or "").strip().isdigit() and int(x)})


def want(conn, oid: int) -> dict | None:
    """Что по объекту знает приложение — в значениях полей Битрикса. None — объекта в приложении нет."""
    o = conn.execute("""SELECT o.id, o.done_on, a.full_name AS g1, a.bitrix_user_id AS g1bx, b.full_name AS g2, b.bitrix_user_id AS g2bx
                        FROM objects o LEFT JOIN people a ON a.id=o.gip_person_id LEFT JOIN people b ON b.id=o.gip2_person_id
                        WHERE o.id=%s""", (oid,)).fetchone()
    if not o:
        return None
    crew = conn.execute("""SELECT pe.full_name, pe.bitrix_user_id FROM object_crew c JOIN people pe ON pe.id=c.person_id
                           WHERE c.object_id=%s AND pe.status='active' ORDER BY pe.full_name""", (oid,)).fetchall()
    team = ([{"full_name": o["g2"], "bitrix_user_id": o["g2bx"]}] if o["g2"] else []) + list(crew)
    nobx = [x for x in ([o["g1"]] if o["g1"] and not o["g1bx"] else []) + [t["full_name"] for t in team if not t["bitrix_user_id"]]]
    return {"curator": int(o["g1bx"]) if o["g1bx"] else None, "curator_name": o["g1"], "gip2": o["g2"],
            "artists": sorted({int(t["bitrix_user_id"]) for t in team if t["bitrix_user_id"]}),
            "artist_names": [t["full_name"] for t in team if t["bitrix_user_id"]],
            "end_fact": o["done_on"].isoformat() if o["done_on"] else None, "no_bx": sorted(set(nobx))}


def diff(w: dict, d: dict, clear: tuple = ()) -> dict:
    """Поля, которые надо записать в сделку d, чтобы она совпала с приложением. clear — что сняли в приложении
    («curator», «artists»): только тогда пустое значение стирает поле в Битриксе."""
    f = {}
    cur = (_ids(d.get(F_CURATOR)) or [None])[0]
    if w["curator"] and w["curator"] != cur:
        f[F_CURATOR] = w["curator"]
    elif "curator" in clear and not w["curator"] and cur:
        f[F_CURATOR] = ""
    if (w["artists"] or "artists" in clear) and w["artists"] != _ids(d.get(F_ARTISTS)):
        f[F_ARTISTS] = w["artists"] or ""
    if w["end_fact"] and str(d.get(F_END_FACT) or "")[:10] != w["end_fact"]:
        f[F_END_FACT] = w["end_fact"]
    return f


def _note(w: dict, f: dict) -> str:
    out = []
    if F_CURATOR in f:
        out.append(f"куратор ГИП — {w['curator_name']}" if w["curator"] else "куратор ГИП снят")
    if w["gip2"] and (F_CURATOR in f or F_ARTISTS in f):
        out.append(f"второй куратор ГИП — {w['gip2']}")
    if F_ARTISTS in f:
        out.append("на объекте: " + (", ".join(w["artist_names"]) or "никого"))
    if F_END_FACT in f:
        out.append(f"работы сданы {w['end_fact'][8:10]}.{w['end_fact'][5:7]}.{w['end_fact'][:4]}")
    return "; ".join(out)


def push(oid: int, by: dict, clear: tuple = ()) -> str:
    """Записать команду и сдачу объекта в сделку. Никогда не роняет запрос: результат — в журнале и в ответе."""
    if not oid or oid <= 0 or not bxw.enabled():
        return "off"
    with db.pool.connection() as conn:
        w = want(conn, oid)
    if not w:
        return "no_object"
    log: dict = {}
    try:
        d = bxw.CALL("crm.deal.get", {"id": oid}).get("result")
        d = d if isinstance(d, dict) else {}
        f = diff(w, d, clear)
        if not f:
            return "same"
        log = {"fields": {k: str(v) for k, v in f.items()}}
        bxw.CALL("crm.deal.update", {"id": oid, "fields": f, "params": {"REGISTER_SONET_EVENT": "N"}})
        bxw.CALL("crm.timeline.comment.add", {"fields": {"ENTITY_ID": oid, "ENTITY_TYPE": "deal",
                                                         "COMMENT": f"{by.get('full_name') or 'Приложение'} (приложение): {_note(w, f)}"}})
        bx._cache.clear()
        log["bx"] = res = "ok"
    except Exception as ex:  # noqa: BLE001 — Битрикс не ответил: в приложении всё сохранено
        log.update(bx="error", error=f"{type(ex).__name__}: {str(ex)[:160]}")
        res = "error"
    with db.pool.connection() as conn:
        db.audit(conn, by.get("id"), "bx_team_sync", "deal", oid, log)
    return res


# ---------- старые проекты: список расхождений для HEAD ----------

def plan() -> list[dict]:
    with db.pool.connection() as conn:
        ids = [r["id"] for r in conn.execute(
            """SELECT o.id FROM objects o WHERE o.id > 0 AND (o.gip_person_id IS NOT NULL OR o.done_on IS NOT NULL
                      OR EXISTS (SELECT 1 FROM object_crew c WHERE c.object_id=o.id)) ORDER BY o.id""").fetchall()]
        wants = {i: want(conn, i) for i in ids}
    if not ids:
        return []
    deals = {}
    for k in range(0, len(ids), 50):
        for d in bx.read_all("crm.deal.list", {"filter": {"ID": ids[k:k + 50]}, "select": SELECT}):
            deals[int(d["ID"])] = d
    names = {u["id"]: u["name"] for u in bx.users()}
    out = []
    for i in ids:
        d, w = deals.get(i), wants[i]
        if not d or not w:
            continue
        f = diff(w, d)
        if not f and not w["no_bx"]:
            continue
        rows = []
        for k, v in f.items():
            was = d.get(k)
            if k == F_END_FACT:
                rows.append({"field": LABEL[k], "was": str(was or "")[:10] or "—", "will": v})
            else:
                will = w["curator_name"] if k == F_CURATOR else ", ".join(w["artist_names"])   # имена — из приложения
                rows.append({"field": LABEL[k], "was": ", ".join(names.get(x, str(x)) for x in _ids(was)) or "—", "will": will or "—"})
        out.append({"deal_id": i, "title": d.get("TITLE") or "", "changes": rows, "no_bx": w["no_bx"]})
    return out


BACKFILL = "bx_backfill_3011"


def backfill_once(send=None) -> dict | None:
    """HEAD 30.11 «Дозаписывай все» (про старые проекты в «Проектах»): один раз дописать в сделки Битрикса куратора ГИП,
    художников и «Окончание факт» по всем проектам, где в Битриксе не так, как в приложении. Это то же, что кнопка
    «Дозаписать в Битрикс», только без нажатия; пустые поля Битрикса не стираем. Второй раз не запускается (журнал)."""
    if not bxw.enabled():
        return None
    with db.pool.connection() as conn:
        if conn.execute("SELECT 1 FROM audit_log WHERE action=%s LIMIT 1", (BACKFILL,)).fetchone():
            return None
        head = conn.execute("""SELECT id, full_name, tg_id FROM people WHERE status='active' AND role_code='head'
                               ORDER BY (tg_id IS NULL), id LIMIT 1""").fetchone()
    if not head:
        return None
    ids = [r["deal_id"] for r in plan() if r["changes"]][:300]
    res = {i: push(i, dict(head)) for i in ids}
    out = {"ok": sum(1 for v in res.values() if v == "ok"), "same": sum(1 for v in res.values() if v == "same"),
           "error": [i for i, v in res.items() if v == "error"]}
    with db.pool.connection() as conn:
        db.audit(conn, head["id"], BACKFILL, "deal", "all", {**out, "ids": ids})
    if send and head["tg_id"]:
        err = f", не записались: {', '.join(map(str, out['error']))} — повторите кнопкой в «Проектах»" if out["error"] else ""
        send(head["tg_id"], f"Дозаписал в Битрикс старые проекты: {out['ok']} сделок (куратор ГИП, художники, окончание факт){err}.")
    return out


@router.get("/head/bx-sync")
def sync_plan(p: dict = Depends(require_head)):
    rows = plan()
    return {"rows": rows, "todo": sum(1 for r in rows if r["changes"])}


class ApplyIn(BaseModel):
    ids: list[int]


@router.post("/head/bx-sync")
def sync_apply(b: ApplyIn, p: dict = Depends(require_head)):
    """HEAD жмёт «Дозаписать в Битрикс» — это и есть его «да» на пакет (по одной сделке, каждая в журнале)."""
    if p.get("_view_as"):
        raise HTTPException(403, "только HEAD")
    if len(b.ids) > 300:
        raise HTTPException(400, "не больше 300 сделок за раз")
    res = {i: push(i, p) for i in b.ids}
    return {"ok": sum(1 for v in res.values() if v == "ok"), "same": sum(1 for v in res.values() if v == "same"),
            "error": [i for i, v in res.items() if v == "error"]}


# ---------- блок «Проект» в карточке сделки ----------

@router.get("/bx/deals/{deal_id}/project")
def deal_project(deal_id: int, p: dict = Depends(active)):
    """HEAD 30.11 «где тут вся информация: ГИП, продакшн… почему карточка урезанная»: команда, сроки, сдача и продакшн проекта."""
    d = bx._deal(p, deal_id)   # чужая сделка — 403
    from .closing import prod_state, PROD_WHERE
    from .designobj import designers
    from .files import sign
    from .gip import crew_of
    with db.pool.connection() as conn:
        o = conn.execute("""SELECT o.id, o.status, o.done_on, o.closed_at, a.full_name AS gip, b.full_name AS gip2
                            FROM objects o LEFT JOIN people a ON a.id=o.gip_person_id LEFT JOIN people b ON b.id=o.gip2_person_id
                            WHERE o.id=%s""", (deal_id,)).fetchone()
        des = designers(conn, deal_id, d.get("UF_CRM_ARTGAME_DESIGNER")) if o else []
        if not o:
            return {"exists": False, "start": str(d.get(bxw.F_START) or "")[:10], "end": str(d.get(bxw.F_END) or "")[:10]}
        crew = crew_of(conn, deal_id)
        pr = prod_state(conn, deal_id)
        # HEAD 06.12 (1389): под «Продакшн» — только продакшн, не «Отчёты» и не «Фото объекта» с Диска
        thumbs = conn.execute(f"""SELECT id FROM files WHERE object_id=%s AND {PROD_WHERE}
                                 AND coalesce(mime, '') LIKE 'image/%%' ORDER BY review='approved' DESC, created_at DESC LIMIT 4""", (deal_id,)).fetchall()
        sh = conn.execute("""SELECT count(*) AS n, max((started_at AT TIME ZONE 'Asia/Almaty')::date) AS last FROM shifts
                             WHERE object_id=%s AND status IN ('submitted','approved')""", (deal_id,)).fetchone()
        from .prodladder import state as prod_wait
        wait = prod_wait(conn, deal_id)   # лестница куратору ГИП (HEAD 30.11): МОП видит «ждём продакшн от …»
    return {"exists": True, "gip": o["gip"], "gip2": o["gip2"], "crew": [{"name": c["full_name"], "role": c["role_title"]} for c in crew],
            "designers": [{"name": x["full_name"], "share": x["share"], "lead": x["lead"]} for x in des],
            "start": str(d.get(bxw.F_START) or "")[:10], "end": str(d.get(bxw.F_END) or "")[:10],
            "done_on": o["done_on"].isoformat() if o["done_on"] else "", "closed": bool(o["closed_at"]),
            "shifts": sh["n"], "last_shift": sh["last"].isoformat() if sh["last"] else "",
            "prod": pr, "thumbs": [sign(t["id"], "thumb") for t in thumbs], "wait": wait}
