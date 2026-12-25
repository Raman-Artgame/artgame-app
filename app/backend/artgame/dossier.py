"""Одно досье на человека (HEAD 28.11 «4. Ну это то да обязательно»).

Человек может быть в трёх местах сразу: строка «Базы» (иногда на двух листах), анкета кандидата (иногда не одна) и
аккаунт в приложении. Досье склеивает их по телефону и по уже сделанным связям (talent.person_id / candidate_id,
candidates.person_id) и показывает одной карточкой: кто это сейчас, что о нём пишут, пробная, смены и проекты,
оценки кураторов, отклики на «Нужны люди» и историю по датам. Только чтение, видит только HEAD.
"""
from fastapi import APIRouter, Depends, HTTPException

from . import db, hr_sheets
from .work import active

router = APIRouter(prefix="/api/hr/dossier")

VERDICT = {"take": "брать", "maybe": "под вопросом", "no": "не брать"}
STAGE = {"new": "Новый", "talk": "Связались", "interview": "Собеседование", "trial": "Пробная смена", "guest": "Гостевая неделя",
         "hired": "Принят", "reserve": "Резерв", "rejected": "Отказ"}
DIR = {"art": "Художники", "print": "Печать", "mop": "Продажи", "design": "Дизайн", "video": "Видео"}
OFFER = {"yes": "согласился", "no": "отказался", "sent": "не ответил", "late": "не ответил вовремя", "nobot": "нет в боте",
         "base": "из базы — звонил HEAD"}


def _iso(v):
    return v.isoformat() if v else None


def resolve(conn, talent: int | None = None, cand: int | None = None, person: int | None = None) -> dict:
    """Все id одного человека: телефоны, строки базы, анкеты, аккаунты. Две волны — связи через телефон и через ссылки."""
    T, C, P, PH = {talent} - {None}, {cand} - {None}, {person} - {None}, set()
    for _ in range(2):
        for r in conn.execute("SELECT id, phone, person_id, candidate_id FROM talent WHERE kind='person' AND (id = ANY(%s) OR (phone<>'' AND phone = ANY(%s))"
                              " OR person_id = ANY(%s) OR candidate_id = ANY(%s))", (list(T), list(PH), list(P), list(C))).fetchall():
            T.add(r["id"])
            r["phone"] and PH.add(r["phone"])
            r["person_id"] and P.add(r["person_id"])
            r["candidate_id"] and C.add(r["candidate_id"])
        for r in conn.execute("SELECT id, phone, person_id FROM candidates WHERE id = ANY(%s) OR phone = ANY(%s) OR person_id = ANY(%s)",
                              (list(C), list(PH), list(P))).fetchall():
            C.add(r["id"])
            hr_sheets.phone(r["phone"]) and PH.add(hr_sheets.phone(r["phone"]))
            r["person_id"] and P.add(r["person_id"])
        for r in conn.execute("SELECT id, phone FROM people WHERE id = ANY(%s) OR (phone IS NOT NULL AND phone<>'')", (list(P),)).fetchall():
            ph = hr_sheets.phone(r["phone"])
            if r["id"] in P or (ph and ph in PH):
                P.add(r["id"])
                ph and PH.add(ph)
    # чего нет в базе (неверный id из ссылки) — выкинуть
    T = {r["id"] for r in conn.execute("SELECT id FROM talent WHERE id = ANY(%s) AND kind='person'", (list(T),)).fetchall()}
    C = {r["id"] for r in conn.execute("SELECT id FROM candidates WHERE id = ANY(%s)", (list(C),)).fetchall()}
    P = {r["id"] for r in conn.execute("SELECT id FROM people WHERE id = ANY(%s)", (list(P),)).fetchall()}
    return {"talent": sorted(T), "cand": sorted(C), "person": sorted(P), "phones": sorted(PH)}


def build(conn, ids: dict) -> dict:
    from . import talent as tl
    base = [tl._row(r) for r in conn.execute(f"SELECT * FROM {tl.SRC} t WHERE id = ANY(%s) ORDER BY id", (ids["talent"],)).fetchall()]
    cands = conn.execute("SELECT * FROM candidates WHERE id = ANY(%s) ORDER BY created_at", (ids["cand"],)).fetchall()
    people = conn.execute("""SELECT p.*, r.title AS role_title FROM people p LEFT JOIN roles r ON r.code=p.role_code
                             WHERE p.id = ANY(%s) ORDER BY (p.status='active') DESC, p.id""", (ids["person"],)).fetchall()
    pid = [p["id"] for p in people]
    ev: list[dict] = []

    # смены и проекты — только по аккаунтам этого человека
    sh = conn.execute("""SELECT count(*) FILTER (WHERE status='approved') AS ok, count(*) FILTER (WHERE status='rejected') AS rejected,
                                count(*) FILTER (WHERE status='submitted') AS wait,
                                coalesce(sum(extract(epoch FROM ended_at-started_at)/3600) FILTER (WHERE status='approved'), 0) AS hours,
                                min(started_at) FILTER (WHERE status IN ('approved','submitted')) AS first,
                                max(started_at) FILTER (WHERE status IN ('approved','submitted')) AS last,
                                count(*) FILTER (WHERE status='approved' AND started_at > now() - interval '60 days') AS d60,
                                round(avg(cur_stars), 1) AS stars, count(cur_stars) AS stars_n
                         FROM shifts WHERE person_id = ANY(%s)""", (pid,)).fetchone()
    projects = conn.execute("""SELECT s.object_id AS id, o.title, count(*) AS shifts, min(s.started_at) AS first, max(s.started_at) AS last,
                                      round(avg(s.cur_stars), 1) AS stars
                               FROM shifts s JOIN objects o ON o.id=s.object_id
                               WHERE s.person_id = ANY(%s) AND s.status IN ('approved','submitted')
                               GROUP BY s.object_id, o.title ORDER BY max(s.started_at) DESC LIMIT 12""", (pid,)).fetchall()
    notes = conn.execute("""SELECT s.cur_stars AS stars, s.cur_note AS note, s.cur_at AS at, s.object_id, o.title, c.full_name AS by
                            FROM shifts s LEFT JOIN objects o ON o.id=s.object_id LEFT JOIN people c ON c.id=s.cur_by
                            WHERE s.person_id = ANY(%s) AND s.cur_stars IS NOT NULL
                            ORDER BY s.cur_at DESC NULLS LAST LIMIT 6""", (pid,)).fetchall()
    rated = conn.execute("""SELECT r.stars, r.comment AS note, r.at, r.object_id, o.title, b.full_name AS by
                            FROM talent_ratings r LEFT JOIN objects o ON o.id=r.object_id LEFT JOIN people b ON b.id=r.by_id
                            WHERE r.talent_id = ANY(%s) ORDER BY r.at DESC LIMIT 6""", (ids["talent"],)).fetchall()
    offers = conn.execute("""SELECT f.status, f.sent_at, f.answered_at, q.object_id, o.title FROM staff_offers f
                             JOIN staff_requests q ON q.id=f.request_id LEFT JOIN objects o ON o.id=q.object_id
                             WHERE f.person_id = ANY(%s) OR f.talent_id = ANY(%s) ORDER BY f.sent_at DESC""", (pid, ids["talent"])).fetchall()

    for c in cands:
        d = DIR.get(c["dir"], c["dir"])
        ev.append({"at": _iso(c["created_at"]), "kind": "form", "text": f"Анкета · {d}" + (f" · пришёл: {c['source']}" if c["source"] else "")})
        if c["meet_on"]:
            ev.append({"at": c["meet_on"].isoformat(), "kind": "meet", "text": "Собеседование"})
        if c["trial_on"]:
            t = "Пробная смена"
            if c["trial_reviewed_at"]:
                t += f" · {'★' * (c['trial_stars'] or 0)} {VERDICT.get(c['trial_verdict'], '')}".rstrip()
            ev.append({"at": c["trial_on"].isoformat(), "kind": "trial", "text": t,
                       "note": (c["trial_review"] or {}).get("comment") if c["trial_reviewed_at"] else None})
        if c["guest_reviewed_at"]:
            ev.append({"at": _iso(c["guest_reviewed_at"]), "kind": "guest", "text": f"Гостевая неделя · {VERDICT.get(c['guest_verdict'], '')}",
                       "note": c["guest_comment"]})
        if c["hired_at"]:
            ev.append({"at": _iso(c["hired_at"]), "kind": "hired", "text": "Принят в команду"})
        elif c["stage"] in ("reserve", "rejected"):
            ev.append({"at": _iso(c["stage_at"]), "kind": "no" if c["stage"] == "rejected" else "reserve",
                       "text": STAGE[c["stage"]] + (" · отказался сам" if c["self_refused"] else ""), "note": c["reason"]})
    for p in people:
        ev.append({"at": _iso(p["created_at"]), "kind": "app", "text": f"Вошёл в приложение · {p['role_title'] or 'без роли'}"})
    if sh["first"]:
        ev.append({"at": _iso(sh["first"]), "kind": "shift", "text": "Первая смена"})
    if sh["last"] and sh["last"] != sh["first"]:
        ev.append({"at": _iso(sh["last"]), "kind": "shift", "text": "Последняя смена"})
    for r in rated:
        ev.append({"at": _iso(r["at"]), "kind": "rate", "text": f"Оценка {'★' * r['stars']}" + (f" · {r['title']}" if r["title"] else ""),
                   "note": r["note"], "by": r["by"]})
    for f in offers:
        ev.append({"at": _iso(f["answered_at"] or f["sent_at"]), "kind": "offer" if f["status"] == "yes" else "offerno",
                   "text": f"«Нужны люди»{' · ' + f['title'] if f['title'] else ''}: {OFFER.get(f['status'], f['status'])}"})
    for r in conn.execute("SELECT head_status, head_status_note, head_status_at FROM talent WHERE id = ANY(%s) AND head_status_at IS NOT NULL",
                          (ids["talent"],)).fetchall():
        ev.append({"at": _iso(r["head_status_at"]), "kind": "no" if r["head_status"] == "fired" else "head",
                   "text": f"HEAD: {tl.HEAD_ST.get(r['head_status'], r['head_status'])}", "note": r["head_status_note"]})
    ev = sorted([e for e in ev if e["at"]], key=lambda e: e["at"], reverse=True)

    # кто это сейчас: аккаунт в приложении главнее, дальше решение HEAD, анкета, статус в базе
    acc = next((p for p in people if p["status"] == "active"), people[0] if people else None)
    last_c = cands[-1] if cands else None
    fired = next((b for b in base if b.get("head_status") == "fired"), None)
    if fired:
        now = {"label": "Уволен", "tone": "no", "note": fired.get("why")}
    elif acc and acc["status"] == "active":
        now = {"label": acc["role_title"] or "В приложении", "tone": "ok",
               "note": "гостевая неделя" if acc.get("guest_until") else ("в команде сейчас" if sh["d60"] else "смен за 60 дней нет")}
    elif last_c and last_c["stage"] not in ("hired",):
        now = {"label": f"Кандидат · {STAGE[last_c['stage']]}", "tone": "no" if last_c["stage"] == "rejected" else "go", "note": DIR.get(last_c["dir"])}
    elif base:
        now = {"label": base[0]["status"] or "В базе", "tone": "mid", "note": base[0]["dir"]}
    else:
        now = {"label": "—", "tone": "mid", "note": None}

    # фото: из анкеты
    photos = []
    if cands:
        from .hr import _thumb_url
        photos = [_thumb_url(f["id"]) for f in conn.execute(
            "SELECT id FROM candidate_files WHERE cand_id = ANY(%s) AND kind='photo' AND drive_id<>'' ORDER BY id LIMIT 6", (ids["cand"],)).fetchall()]
    # селфи из приложения (HEAD 08.12) — первым
    from .team import layers as team_layers, photo_url
    selfie = acc and photo_url(acc["id"], acc.get("photo_at"))
    if selfie:
        photos = [selfie, *photos]
    name = (acc and acc["full_name"]) or (last_c and last_c["full_name"]) or (base and base[0]["name"]) or "—"
    city = (last_c and last_c["city"]) or next((b["city"] for b in base if b.get("city")), None)
    stars_all = [*(n["stars"] for n in notes), *(r["stars"] for r in rated)]
    return {
        "name": name, "phone": ids["phones"][0] if ids["phones"] else "", "phones": ids["phones"], "city": city, "photos": photos, "now": now,
        "app": acc and {"id": acc["id"], "role": acc["role_title"], "status": acc["status"], "since": _iso(acc["created_at"]),
                        "nick": acc.get("tg_username"), "guest_until": _iso(acc.get("guest_until"))},
        "accounts": len(people),
        "base": [{"id": b["id"], "dir": b["dir"], "status": b["status"], "sheet_status": b.get("sheet_status"), "comment": b.get("comment"),
                  "portfolio": b.get("portfolio"), "age": b.get("age"), "last_contact": b.get("last_contact"), "rating": b.get("rating"),
                  "rating_src": b.get("rating_src"), "reliable": b.get("reliable"), "worked": b.get("worked"), "worked_note": b.get("worked_note"),
                  "why": b.get("why"), "reliable_src": b.get("reliable_src"), "reliable_why": b.get("reliable_why")} for b in base],
        "cands": [{"id": c["id"], "dir": DIR.get(c["dir"], c["dir"]), "stage": STAGE.get(c["stage"], c["stage"]), "at": _iso(c["created_at"]),
                   "stars": c["stars"], "note": c["note"], "trial_stars": c["trial_stars"], "trial_verdict": VERDICT.get(c["trial_verdict"])}
                  for c in reversed(cands)],
        "work": {"shifts": sh["ok"], "wait": sh["wait"], "rejected": sh["rejected"], "hours": round(float(sh["hours"] or 0)),
                 "first": _iso(sh["first"]), "last": _iso(sh["last"]), "d60": sh["d60"],
                 "stars": float(sh["stars"]) if sh["stars"] is not None else None, "stars_n": sh["stars_n"]},
        "projects": [{"id": x["id"], "title": x["title"], "shifts": x["shifts"], "first": _iso(x["first"]), "last": _iso(x["last"]),
                      "stars": float(x["stars"]) if x["stars"] is not None else None} for x in projects],
        "reviews": sorted([{"stars": n["stars"], "note": n["note"], "at": _iso(n["at"]), "title": n["title"], "by": n["by"],
                            "src": "смена"} for n in notes] + [{"stars": r["stars"], "note": r["note"], "at": _iso(r["at"]), "title": r["title"],
                                                                "by": r["by"], "src": "после проекта"} for r in rated],
                          key=lambda x: x["at"] or "", reverse=True)[:8],
        "stars": round(sum(stars_all) / len(stars_all), 1) if stars_all else None, "stars_n": len(stars_all),
        "offers": {"yes": sum(f["status"] == "yes" for f in offers), "no": sum(f["status"] == "no" for f in offers),
                   "silent": sum(f["status"] in ("sent", "late") for f in offers)},
        "events": ev[:40],
        "reliable": _reliable(conn, ids, base),
        "wheel": wheel(conn, ids),
        "layers": team_layers(conn, ids["person"], ids["cand"]),   # кураторы и сам (HEAD 08.12)
        "selfie": selfie or None,
        "person": acc and {"id": acc["id"], "first_name": acc.get("first_name"), "last_name": acc.get("last_name"), "nickname": acc.get("nickname"),
                           "role_code": acc.get("role_code"), "since": _iso(acc["created_at"]), "city": acc.get("city")},
    }


def wheel(conn, ids: dict) -> dict | None:
    """Карта человека (HEAD 01.12): средние по колесу баланса из всех оценок — пробная, дальше гостевая неделя и проекты."""
    from .hrtrial import WHEEL
    rows = conn.execute("SELECT marks FROM wheel_marks WHERE source<>'self' AND (cand_id = ANY(%s) OR person_id = ANY(%s))", (ids["cand"], ids["person"])).fetchall()
    if not rows:
        return None
    axes = []
    for k, t, _ in WHEEL:
        v = [r["marks"][k] for r in rows if isinstance(r["marks"].get(k), int)]
        axes.append([t, round(sum(v) / len(v), 1) if v else None])
    got = [a for a in axes if a[1] is not None]
    top = sorted(got, key=lambda a: -a[1])
    return {"axes": axes, "n": len(rows), "avg": round(sum(a[1] for a in got) / len(got), 1) if got else None,
            "best": [a[0] for a in top[:3] if a[1] >= 8], "weak": [a[0] for a in top[::-1][:3] if a[1] <= 6], "max": 10}


def _reliable(conn, ids: dict, base: list[dict]) -> dict:
    """Надёжность по фактам — живой пересчёт; ручное решение HEAD показываем поверх (HEAD 28.11 «5. Обязательно»)."""
    from . import reliability
    fs = reliability.facts(conn, ids)
    v, why = reliability.verdict(fs)
    head = next((b for b in base if b.get("reliable_src") == "head"), None)
    return {"value": head["reliable"] if head else v, "by_head": bool(head), "facts_value": v, "why": why,
            "facts": sorted(fs, key=lambda f: (f["sign"], f["at"] or ""))}


@router.get("")
def dossier(talent: int | None = None, cand: int | None = None, person: int | None = None, p: dict = Depends(active)):
    head = p["role_code"] == "head"
    if not head:
        # HEAD 09.12: руководитель среднего звена открывает карточку сотрудника — работа, проекты, отзывы, колесо.
        # Без базы кандидатов, заметок HEAD, анкет и журнала решений.
        from .team import need_lead
        need_lead(p)
        if not person or talent or cand:
            raise HTTPException(403, "Досье целиком — только у HEAD")
    if not (talent or cand or person):
        raise HTTPException(400, "Кого открыть?")
    with db.pool.connection() as conn:
        ids = resolve(conn, talent, cand, person)
        if not (ids["talent"] or ids["cand"] or ids["person"]):
            raise HTTPException(404, "Такого человека нет")
        d = build(conn, ids)
    if not head:
        d = {**d, "base": [], "cands": [], "offers": {}, "events": [], "accounts": 1,
             "reliable": {"value": (d.get("reliable") or {}).get("value"), "why": (d.get("reliable") or {}).get("why"), "facts": []}}
    return d
