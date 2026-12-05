"""Надёжность по фактам (HEAD 28.11 «5. Обязательно»).

Комментарий в базе — это чьи-то слова. Здесь — что человек сделал: пришёл ли на пробную, вышел ли после «да» на
«Нужны люди», сколько раз переносил, сколько смен отклонено, что пишут кураторы («опоздал», «ушёл раньше»).
Итог: risk — есть срыв (не пришёл / согласился и не вышел / уволен) или два минуса; ok — минусов нет и есть плюсы
(смены без срывов, хорошие оценки, «стабильно» в комментарии); иначе — «мало фактов». Ручное решение HEAD главнее.
"""
import re
from datetime import date

LATE = re.compile(r"опозд\w*|ушел\s+раньше|ушла\s+раньше|ушёл\s+раньше|не\s+вышел|не\s+вышла|не\s+приш\w*|пропал\w*|сорвал\w*", re.I)


def _d(v) -> str:
    return v.strftime("%d.%m") if v else ""


def facts(conn, ids: dict) -> list[dict]:
    """[{sign: -1|1, strong: bool, text, at}] по всем аккаунтам, анкетам и строкам базы человека."""
    from . import talent as tl
    pid, cid, tid = ids["person"], ids["cand"], ids["talent"]
    out: list[dict] = []
    add = lambda sign, text, at=None, strong=False: out.append({"sign": sign, "strong": strong, "text": text, "at": at and at.isoformat()})
    for c in conn.execute("SELECT trial_on, trial_review, trial_moves, trial_verdict, trial_reviewed_at FROM candidates WHERE id = ANY(%s)", (cid,)).fetchall():
        rv = c["trial_review"] or {}
        if rv.get("noshow"):
            add(-1, f"не пришёл на пробную {_d(c['trial_on'])}", c["trial_on"], True)
        elif c["trial_reviewed_at"]:
            add(1, f"пришёл на пробную {_d(c['trial_on'])}", c["trial_on"])
        if (c["trial_moves"] or 0) >= 2:
            add(-1, f"переносил пробную {c['trial_moves']} раза", c["trial_on"])
    # «Нужны люди»: сказал «да» — вышел ли на этот объект в эти дни
    for f in conn.execute("""SELECT f.status, q.object_id, q.date_from, q.date_to, f.person_id,
                                    EXISTS (SELECT 1 FROM shifts s WHERE s.person_id = f.person_id AND s.object_id = q.object_id
                                            AND s.status IN ('approved','submitted')
                                            AND (s.started_at AT TIME ZONE 'Asia/Almaty')::date BETWEEN q.date_from AND q.date_to + 1) AS came
                             FROM staff_offers f JOIN staff_requests q ON q.id=f.request_id
                             WHERE f.person_id = ANY(%s) OR f.talent_id = ANY(%s)""", (pid, tid)).fetchall():
        if f["status"] == "yes" and f["person_id"] and f["date_to"] < date.today():
            if f["came"]:
                add(1, f"сказал «да» и вышел на № {f['object_id']}", f["date_from"])
            else:
                add(-1, f"сказал «да» и не вышел на № {f['object_id']} ({_d(f['date_from'])})", f["date_from"], True)
    silent = conn.execute("""SELECT count(*) AS n FROM staff_offers WHERE (person_id = ANY(%s) OR talent_id = ANY(%s))
                             AND status IN ('sent','late') AND sent_at < now() - interval '1 day'""", (pid, tid)).fetchone()["n"]
    if silent >= 3:
        add(-1, f"не ответил на «Нужны люди» {silent} раз")
    sh = conn.execute("""SELECT count(*) FILTER (WHERE status='approved') AS ok, count(*) FILTER (WHERE status='rejected') AS bad,
                                avg(cur_stars) AS stars, count(cur_stars) AS n FROM shifts WHERE person_id = ANY(%s)""", (pid,)).fetchone()
    if sh["bad"] >= 2:
        add(-1, f"отклонено смен: {sh['bad']}")
    if sh["n"] >= 3 and sh["stars"] < 3:
        add(-1, f"средняя оценка кураторов {float(sh['stars']):.1f}")
    notes = conn.execute("""SELECT cur_note AS note, cur_at AS at FROM shifts WHERE person_id = ANY(%s) AND cur_note IS NOT NULL
                            UNION ALL SELECT comment, at FROM talent_ratings WHERE talent_id = ANY(%s) AND comment IS NOT NULL
                            ORDER BY at DESC""", (pid, tid)).fetchall()
    for n in notes:
        m = LATE.search(n["note"] or "")
        if m:
            add(-1, f"куратор: «{m.group(0).lower()}» {_d(n['at'])}", n["at"])
    if sh["ok"] >= 5:
        add(1, f"{sh['ok']} смен вышел")
    if sh["n"] >= 3 and sh["stars"] >= 4.5:
        add(1, f"средняя оценка кураторов {float(sh['stars']):.1f}")
    for r in conn.execute("SELECT comment, head_status, head_status_note FROM talent WHERE id = ANY(%s)", (tid,)).fetchall():
        if r["head_status"] == "fired":
            add(-1, "уволен" + (f": {r['head_status_note']}" if r["head_status_note"] else ""), None, True)
        rel = tl.reliability(r["comment"])
        if rel == "risk":
            w = next(w for w in tl.RISK if w in (r["comment"] or "").lower())
            add(-1, f"в базе: «{w}»")
        elif rel == "ok":
            w = next(w for w in tl.OK if w in (r["comment"] or "").lower())
            add(1, f"в базе: «{w}»")
    # одинаковые формулировки (две строки базы с одним комментарием) — один раз
    seen, uniq = set(), []
    for x in out:
        if x["text"] not in seen:
            seen.add(x["text"])
            uniq.append(x)
    return uniq


def verdict(fs: list[dict]) -> tuple[str | None, str | None]:
    neg = [f for f in fs if f["sign"] < 0]
    pos = [f for f in fs if f["sign"] > 0]
    if any(f["strong"] for f in neg) or len(neg) >= 2:
        v = "risk"
    elif neg and not pos:
        v = "risk"
    elif not neg and pos:
        v = "ok"
    elif pos and neg:
        v = None   # и плюсы, и минус — решает HEAD
    else:
        return None, None
    why = "; ".join(f["text"] for f in (neg or pos)[:3]) if v else "; ".join(f["text"] for f in fs[:3])
    return v, why


def apply(conn, only: list[int] | None = None) -> int:
    """Пересчитать надёжность строк Базы (кроме ручного решения HEAD). Только для людей."""
    from .dossier import resolve
    q = "SELECT id, comment, person_id, candidate_id FROM talent WHERE kind='person' AND coalesce(reliable_src,'') <> 'head'"
    rows = conn.execute(q + (" AND id = ANY(%s)" if only else ""), ((only,) if only else ())).fetchall()
    active = {r["talent_id"] for r in conn.execute("SELECT DISTINCT talent_id FROM staff_offers WHERE talent_id IS NOT NULL").fetchall()}
    n = 0
    for r in rows:
        if r["person_id"] or r["candidate_id"] or r["id"] in active:
            fs = facts(conn, resolve(conn, talent=r["id"]))
            src = "facts" if any(not f["text"].startswith("в базе") for f in fs) else "comment"
        else:
            fs = facts(conn, {"person": [], "cand": [], "talent": [r["id"]]})
            src = "comment"
        v, why = verdict(fs)
        conn.execute("UPDATE talent SET reliable=%s, reliable_src=%s, reliable_why=%s WHERE id=%s",
                     (v, src if v else None, why, r["id"]))
        n += 1
    return n
