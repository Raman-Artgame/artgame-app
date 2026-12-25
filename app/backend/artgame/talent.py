"""Единая база людей и подрядчиков — раздел «HR → База» (HEAD 28.11 «полноценный отдел HR… резерв с удобным поиском»).

Источник — таблица «БАЗА КАНДИДАТОВ И ПОДРЯДЧИКОВ»: листы направлений (ИМЯ · ТЕЛЕФОН · ГОРОД · СТАТУС · КОММЕНТАРИЙ ·
ПОРТФОЛИО · ВОЗРАСТ · ПОСЛЕДНИЙ КОНТАКТ) и «Подрядчики» (КАТЕГОРИЯ · ГОРОД · НАЗВАНИЕ · ТЕЛЕФОН · ЧТО ДЕЛАЕТ · ЦЕНА ·
РЕЙТИНГ 2ГИС · СТАТУС · КОММЕНТАРИЙ · ССЫЛКА). Перенос — раз в сутки (таймер sync_objects) и по кнопке HEAD; таблица
остаётся (Диск — для выгрузки), в приложении — поиск, рейтинг и связь с командой и кандидатами.

Рейтинг 1–5 (HEAD 28.11 «на основе комментариев… оценочную систему рейтинга»): стартовый — по словам в комментарии
(rating_src='comment', в rating_quote — на чём основан); HEAD правит руками ('head') — перенос его не трогает; после
проектов — средняя оценок кураторов ('curator'). Надёжность — отдельно: «не выходила», «игнорит» → risk; «стабильно» → ok.
"""
import re
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from . import db, hr_sheets
from .deps import current_person, require_head

router = APIRouter(prefix="/api/hr/base")

PEOPLE_SHEETS = ("Художники", "Продажи", "Помощник принтера", "Видеографы", "Дизайнеры")
CONTRACTORS = "Подрядчики"
DIR_OF = {"Художники": "Художники", "Продажи": "Продажи", "Помощник принтера": "Печать", "Видеографы": "Видео",
          "Дизайнеры": "Дизайн", "Подрядчики": "Подрядчики"}

# слова комментария → оценка; более длинные фразы проверяются раньше («очень слабый» раньше «слабый»)
SCALE = [
    (1, ("очень очень плохо", "очень плохо", "очень плохие", "плохие работы", "плохо", "неочень", "не художник", "слабые работы на а3")),
    (2, ("очень слабый", "очень слабая", "слабый", "слабая", "слабые", "косяк", "прокачивать", "медленн", "новичок", "опыта нет")),
    (3, ("средний+", "средний", "средняя", "норм", "нормально", "под вопросом")),
    (4, ("хорош", "аккуратн", "проф ", "проф.", "профессион", "можно звать", "можно позвать", "можно привлекать", "надо звать",
         "большой опыт", "опыт хороший", "хорошее портфолио", "портфолио хорошее", "тест очень хорошо")),
    (5, ("отлично", "отличн", "классн", "супер", "будет толк", "всегда готов")),
]
RISK = ("не выход", "не вышл", "после не выход", "игнор", "не пришл", "не удалось выйти", "пропал", "не отвеча", "уехал",
        "перестал выход", "перестала выход", "слился", "не приход")
OK = ("стабильно", "всегда готов", "выходит стабильно", "надёжн", "надежн")
NO_GO = {"Не приглашать"}


def score(comment: str | None, status: str | None) -> tuple[int | None, str | None]:
    """Оценка по комментарию и фраза, на которой она основана. Нет сигналов — (None, None)."""
    t = " " + (comment or "").lower().replace("ё", "е") + " "
    hits: list[tuple[int, str]] = []
    used = t
    for stars, words in sorted(SCALE, key=lambda x: -max(len(w) for w in x[1])):
        for w in sorted(words, key=len, reverse=True):
            w2 = w.replace("ё", "е")
            if w2 in used:
                hits.append((stars, w))
                used = used.replace(w2, " ")
    if not hits:
        return (1, "статус «Не приглашать»") if status in NO_GO else (None, None)
    avg = sum(s for s, _ in hits) / len(hits)
    r = max(1, min(5, int(avg + 0.5)))
    if status in NO_GO:
        r = min(r, 1 if avg < 2.5 else 2)
    return r, _quote(comment or "", [w for _, w in hits])


def _quote(text: str, words: list[str]) -> str:
    """Короткая цитата вокруг первого найденного слова — HEAD видит, откуда оценка."""
    low = text.lower()
    pos = min((low.find(w) for w in words if low.find(w) >= 0), default=0)
    a = max(0, low.rfind(".", 0, pos) + 1, low.rfind(";", 0, pos) + 1)
    q = text[a:a + 140].strip(" .;")
    return q + ("…" if a + 140 < len(text) else "")


# «Выходил к нам» по словам комментария (HEAD 28.11 «как поймём, кто выходил?»). Сначала вычёркиваем отрицания
# («не выходила», «не пришла», «не удалось выйти»), потом ищем факты выхода. Пробное тестовое задание дома — не выход.
NOT_WORKED = r"не\s+(выход\w*|вышл\w*|вышел|пришл\w*|пришел|приход\w*|приехал\w*|удал\w*\s+выйти|смогл\w*)"
WORKED = (r"был[аи]?\s+суппорт\w*", r"работал[аи]?\s+с\s+(нами|димой)", r"с\s+нами\s+работал\w*", r"с\s+нами\s+несколько\s+дней",
          r"начала?\s+работать\s+с\s+нами", r"теперь\s+сотрудник", r"\bвыходил[аи]?\b", r"\bвыходит\b", r"\bвышел\b", r"\bвышла\b",
          r"\bпришл[аи]\b", r"\bпришел\b", r"стажировал\w*", r"пробн\w*\s+(день|смен\w*)", r"был[аи]?\s+1\s+раз", r"1\s+день,\s+после",
          r"на\s+мечети\s+был[аи]?", r"перестал[аи]?\s+выходить", r"после\s+него\s+много\s+переделывать", r"больше\s+не\s+работаем",
          r"^работал[аи]?\s*[:,]")


def worked(comment: str | None, status: str | None) -> tuple[bool, str | None]:
    """(выходил ли, на чём основано): статус «В команде»/«Работаем» или фраза комментария."""
    t = (comment or "").lower().replace("ё", "е")
    clean = re.sub(NOT_WORKED, " ", t)
    for part in re.split(r"[.;]\s*", clean):
        for w in WORKED:
            if re.search(w, part.strip()):
                return True, _quote(comment or "", [m.group(0) for m in [re.search(w, t)] if m] or [part.strip()[:20]])
    if status in ("В команде", "Работаем"):
        return True, f"статус «{status}»"
    return False, None


def why_not(comment: str | None, status: str | None) -> str | None:
    """Почему «Не актуален» / «Не приглашать»: первая фраза комментария — её видно прямо на карточке."""
    if status not in ("Не актуален", "Не приглашать") or not (comment or "").strip():
        return None
    first = re.split(r"(?<=[^.]{6})[.;]\s", comment.strip(), maxsplit=1)[0].strip(" .;«»")
    return first[:90] + ("…" if len(first) > 90 else "")


def reliability(comment: str | None) -> str | None:
    t = (comment or "").lower()
    if any(w in t for w in RISK):
        return "risk"
    if any(w in t for w in OK):
        return "ok"
    return None


def _rows() -> list[dict]:
    """Все строки базы из таблицы (без пустых)."""
    sheets = [*PEOPLE_SHEETS, CONTRACTORS]
    vals = hr_sheets.batch_get(hr_sheets.BASE_ID, [f"{hr_sheets._q(s)}!A2:J" for s in sheets])
    out = []
    for s, rows in zip(sheets, vals):
        for r in rows:
            r = [str(x).strip() for x in r] + [""] * (10 - len(r))
            if s == CONTRACTORS:
                if not r[2]:
                    continue
                out.append({"kind": "contractor", "sheet": s, "category": r[0], "city": r[1], "name": r[2], "phone": hr_sheets.phone(r[3]),
                            "service": r[4], "price": r[5], "rating_2gis": r[6], "status": r[7], "comment": r[8], "portfolio": r[9]})
            else:
                if not r[0] and not r[1]:
                    continue
                out.append({"kind": "person", "sheet": s, "name": r[0] or "без имени", "phone": hr_sheets.phone(r[1]), "city": r[2],
                            "status": r[3], "comment": r[4], "portfolio": r[5], "age": r[6], "last_contact": r[7]})
    return out


ROWS = _rows   # тесты подменяют

COLS = ("kind", "name", "phone", "city", "status", "comment", "portfolio", "age", "last_contact", "category", "service", "price", "rating_2gis")


def sync(conn) -> dict:
    """Перенос/обновление из таблицы. Ручную оценку HEAD и оценки кураторов не трогает."""
    rows = ROWS()
    n = {"rows": len(rows), "new": 0}
    for r in rows:
        key = r["phone"] or r["name"].lower()
        stars, quote = score(r.get("comment"), r.get("status"))
        rel = reliability(r.get("comment"))
        wk, wnote = worked(r.get("comment"), r.get("status"))
        vals = {k: (r.get(k) or None) if k not in ("name", "phone", "kind") else r.get(k, "") for k in COLS} | {"worked": wk, "worked_note": wnote}
        old = conn.execute("SELECT id, rating_src FROM talent WHERE sheet=%s AND key=%s", (r["sheet"], key)).fetchone()
        if old:
            sets = dict(vals)
            if old["rating_src"] in (None, "comment"):
                sets |= {"rating": stars, "rating_src": "comment" if stars else None, "rating_quote": quote}
            conn.execute(f"UPDATE talent SET {', '.join(k + '=%s' for k in sets)}, seen_at=now(), updated_at=now() WHERE id=%s",
                         (*sets.values(), old["id"]))
        else:
            ins = {**vals, "sheet": r["sheet"], "key": key, "rating": stars, "rating_src": "comment" if stars else None,
                   "rating_quote": quote, "reliable": rel, "reliable_src": "comment" if rel else None}
            conn.execute(f"INSERT INTO talent ({', '.join(ins)}) VALUES ({', '.join(['%s'] * len(ins))})", tuple(ins.values()))
            n["new"] += 1
    # связь с командой и кандидатами по телефону
    for p in conn.execute("SELECT id, phone FROM people WHERE phone IS NOT NULL").fetchall():
        ph = hr_sheets.phone(p["phone"])
        if ph:
            conn.execute("UPDATE talent SET person_id=%s WHERE phone=%s AND person_id IS NULL", (p["id"], ph))
    conn.execute("""UPDATE talent t SET candidate_id=c.id FROM candidates c
                    WHERE t.phone<>'' AND c.phone=t.phone AND t.candidate_id IS NULL""")
    from . import reliability as rely
    rely.apply(conn)   # надёжность по фактам: после связей с командой и кандидатами
    conn.execute("""INSERT INTO talent_sync (id, at, rows, note) VALUES (1, now(), %s, %s)
                    ON CONFLICT (id) DO UPDATE SET at=excluded.at, rows=excluded.rows, note=excluded.note""", (n["rows"], ""))
    return n


def backfill(conn) -> int:
    """«Выходил» по уже перенесённому комментарию — без таблицы (после миграции 110 и для строк, которых перенос ещё не считал)."""
    n = 0
    for r in conn.execute("SELECT id, comment, status FROM talent WHERE worked IS NULL").fetchall():
        wk, note = worked(r["comment"], r["status"])
        conn.execute("UPDATE talent SET worked=%s, worked_note=%s WHERE id=%s", (wk, note, r["id"]))
        n += 1
    return n


def daily(conn) -> dict | None:
    """Из таймера: раз в сутки."""
    backfill(conn)
    last = conn.execute("SELECT at FROM talent_sync WHERE id=1").fetchone()
    if last and last["at"] and last["at"] > datetime.now(timezone.utc) - timedelta(hours=24):
        return None
    return sync(conn)


def _row(r: dict) -> dict:
    r = dict(r)
    for k in ("created_at", "updated_at", "seen_at"):
        r.pop(k, None)
    r["dir"] = DIR_OF.get(r["sheet"], r["sheet"])
    if r.get("person_id"):
        r["worked"], r["worked_note"] = True, r.get("worked_note") or "есть в приложении"
    elif r.get("worked") is None:
        r["worked"], r["worked_note"] = worked(r.get("comment"), r.get("status"))
    r["worked"] = bool(r["worked"])
    if "st" in r:
        r["sheet_status"], r["status"] = r.get("status"), r.pop("st")
    r["why"] = r.get("head_status_note") if r.get("head_status") == "fired" else why_not(r.get("comment"), r.get("sheet_status", r.get("status")))
    if r.get("status") == "Работал раньше" and not r.get("head_status"):
        r["why"] = None
    r.pop("head_status_at", None)
    r["unverified"] = bool((r.get("added_by") or str(r.get("key") or "").startswith("form:")) and not r.get("verified_at"))
    r["by_form"] = str(r.get("key") or "").startswith("form:")
    if r.get("grp") == "app":
        if not r.get("reliable") and not r.get("reliable_why"):
            r["reliable"], r["reliable_why"] = "ok", "сейчас в приложении"   # саппорт в приложении — надёжный (HEAD 28.11)
    if r.get("form_asked_at"):
        r["form_asked_at"] = r["form_asked_at"].isoformat()
    r.pop("verified_at", None)
    return r


def one_row(conn, tid: int) -> dict:
    r = _row(conn.execute(f"SELECT * FROM {SRC} t WHERE id=%s", (tid,)).fetchone())
    _last_contact(conn, [r])
    return r


KIND_T = {"msg": "написали", "project": "позвали на проект", "trial": "позвали на пробную", "co_call": "позвали"}
REPLY_T = {"yes": "согласился", "no": "отказался", "silent": "молчит"}


def _contact_out(c: dict) -> dict:
    return {"id": c["id"], "kind": c["kind"], "kind_t": KIND_T[c["kind"]], "object_id": c["object_id"], "object": c.get("object"),
            "day": c["day"] and c["day"].isoformat(), "note": c["note"], "price": c["price"], "reply": c["reply"],
            "reply_t": REPLY_T.get(c["reply"]), "by": c.get("by"), "at": c["at"].isoformat()}


def _last_contact(conn, rows: list[dict]) -> None:
    """Последняя связь (HEAD 08.12 «чтобы не писать дважды»): кто, когда, зачем, что ответил."""
    ids = [r["id"] for r in rows]
    if not ids:
        return
    last = {c["talent_id"]: c for c in conn.execute("""SELECT DISTINCT ON (c.talent_id) c.*, o.title AS object, b.full_name AS by
                                                       FROM talent_contacts c LEFT JOIN objects o ON o.id=c.object_id LEFT JOIN people b ON b.id=c.by_id
                                                       WHERE c.talent_id = ANY(%s) ORDER BY c.talent_id, c.at DESC""", (ids,)).fetchall()}
    for r in rows:
        c = last.get(r["id"])
        r["contact"] = c and _contact_out(c)


def _photos(conn, rows: list[dict]) -> None:
    """Фото работ из анкеты (если человек заполнял анкету в приложении) — на карточку Базы, до 3."""
    cids = [r["candidate_id"] for r in rows if r.get("candidate_id")]
    if not cids:
        return
    from .hr import _thumb_url
    by: dict = {}
    for f in conn.execute("""SELECT id, cand_id FROM candidate_files WHERE cand_id = ANY(%s) AND kind='photo' AND drive_id<>''
                             ORDER BY id""", (cids,)).fetchall():
        if len(by.setdefault(f["cand_id"], [])) < 3:
            by[f["cand_id"]].append(_thumb_url(f["id"]))
    for r in rows:
        r["photos"] = by.get(r.get("candidate_id"), [])


@router.get("")
def search(q: str = "", kind: str = "person", sheet: str = "", city: str = "", status: str = "", min: int = 0,
           worked: bool = False, risk: bool = True, view: str = "", limit: int = 300, p: dict = Depends(current_person)):
    """Поиск по базе: имя / телефон / слова комментария, направление, город, статус, рейтинг от, «работали с нами».
    Люди — только HEAD; подрядчики — HEAD и кураторы ГИП (HEAD 28.11 «каталог подрядчиков… кураторам виден целиком»)."""
    if kind not in ("person", "contractor"):
        raise HTTPException(400, "kind: person или contractor")
    with db.pool.connection() as conn:
        _can(conn, p, kind, lead_ok=True)
    w, a = ["kind=%s", "grp <> 'staff'"], [kind]
    if q.strip():
        for word in q.lower().split()[:5]:
            w.append("(lower(name) LIKE %s OR phone LIKE %s OR lower(coalesce(comment,'')) LIKE %s OR lower(coalesce(service,'')) LIKE %s"
                     " OR lower(coalesce(category,'')) LIKE %s)")
            like = f"%{word}%"
            a += [like, f"%{re.sub(r'[^0-9]', '', word) or '~'}%", like, like, like]
    if sheet:
        w.append("(sheet=%s OR category=%s)"); a += [sheet, sheet]
    if city:
        w.append("city ILIKE %s"); a.append(city + "%")
    if status:
        w.append("st=%s"); a.append(status)
    if min:
        w.append("rating >= %s"); a.append(min)
    if worked:
        w.append(VIEWS["worked"])
    if not risk:
        w.append("coalesce(reliable,'') <> 'risk'")
    if view in VIEWS:
        w.append(VIEWS[view])
    with db.pool.connection() as conn:
        rows = conn.execute(f"""SELECT * FROM {SRC} t WHERE {' AND '.join(w)}
                                ORDER BY {GRP_ORDER if kind == 'person' else 'NULL::int'}, (st IN ('Не приглашать', 'Уволен')), (st = 'В команде') DESC, rating DESC NULLS LAST, (person_id IS NOT NULL) DESC, name
                                LIMIT %s""", (*a, min_limit(limit))).fetchall()
        facets = conn.execute(f"""SELECT sheet, category, city, st AS status, count(*) AS n FROM {SRC} t WHERE kind=%s AND grp <> 'staff' GROUP BY 1, 2, 3, 4""", (kind,)).fetchall()
        last = conn.execute("SELECT at, rows FROM talent_sync WHERE id=1").fetchone()
        total = conn.execute("SELECT count(*) AS n FROM talent WHERE kind=%s", (kind,)).fetchone()["n"]
        items = [_row(r) for r in rows]
        _photos(conn, items)
        _last_contact(conn, items)
        sm = conn.execute(f"""SELECT count(*) AS total, {', '.join(f"count(*) FILTER (WHERE {v}) AS {k}" for k, v in VIEWS.items())}
                              FROM {SRC} t WHERE kind=%s AND grp <> 'staff'""", (kind,)).fetchone()
        staff = conn.execute(f"SELECT count(*) AS n FROM {SRC} t WHERE kind=%s AND grp='staff'", (kind,)).fetchone()["n"]
    agg = lambda k: sorted({}.fromkeys(x[k] for x in facets if x[k]))  # noqa: E731
    cities: dict = {}
    for x in facets:
        if x["city"]:
            cities[x["city"]] = cities.get(x["city"], 0) + x["n"]
    by_status: dict = {}
    by_sheet: dict = {}
    for x in facets:
        if x["status"]:
            by_status[x["status"]] = by_status.get(x["status"], 0) + x["n"]
        k = x["sheet"] if kind == "person" else x["category"]
        if k:
            by_sheet[k] = by_sheet.get(k, 0) + x["n"]
    items = [for_viewer(p, x) for x in items]
    return {"items": items, "total": sm["total"], "staff_hidden": staff, "summary": dict(sm), "by_status": by_status, "by_sheet": by_sheet, "sheets": agg("sheet") if kind == "person" else agg("category"), "statuses": agg("status"),
            "cities": [c for c, _ in sorted(cities.items(), key=lambda x: -x[1])][:12],
            "synced_at": last and last["at"] and last["at"].isoformat()}


# Статус на экране (HEAD 28.11): решение HEAD главнее таблицы; табличное «В команде» — только если человек сейчас работает:
# активный аккаунт и смена за 60 дней (или аккаунт моложе 60 дней), иначе «Работал раньше».
ACTIVE = """EXISTS (SELECT 1 FROM people pe WHERE pe.id=x.person_id AND pe.status='active'
              AND (pe.created_at > now() - interval '60 days'
                   OR EXISTS (SELECT 1 FROM shifts s WHERE s.person_id=pe.id AND s.started_at > now() - interval '60 days')))"""
ST = f"""CASE WHEN x.head_status='fired' THEN 'Уволен' WHEN x.head_status='past' THEN 'Работал раньше'
              WHEN x.head_status='team' THEN 'В команде'
              WHEN x.status='В команде' AND NOT {ACTIVE} THEN 'Работал раньше' ELSE x.status END"""
# Группы «Базы» (HEAD 28.11): штатных (не саппортов) не показываем; саппорты в приложении — сверху; дальше «Работали с нами» и «Не работали».
GRP = """CASE WHEN EXISTS (SELECT 1 FROM people pe WHERE pe.id=x.person_id AND pe.status='active' AND pe.role_code NOT IN ('support')) THEN 'staff'
              WHEN EXISTS (SELECT 1 FROM people pe WHERE pe.id=x.person_id AND pe.status='active') THEN 'app'
              WHEN x.person_id IS NOT NULL OR coalesce(x.worked, x.status IN ('В команде','Работаем')) OR x.head_status IN ('fired','past') THEN 'worked'
              ELSE 'never' END"""
# «нужна анкета»: нет анкеты из приложения и (нет портфолио или почти нет описания)
NEED = """(x.kind='person' AND x.phone<>'' AND x.person_id IS NULL AND coalesce(x.head_status,'') <> 'fired'
          AND coalesce(x.status,'') NOT IN ('Не приглашать')
          AND NOT EXISTS (SELECT 1 FROM candidates c WHERE c.id=x.candidate_id AND c.submitted_at IS NOT NULL)
          AND (coalesce(x.portfolio,'') !~ '^https?://' OR length(coalesce(x.comment,'')) < 30))"""
SRC = f"(SELECT x.*, {ST} AS st, {GRP} AS grp, {NEED} AS need FROM talent x)"
GRP_ORDER = "CASE grp WHEN 'app' THEN 0 WHEN 'worked' THEN 1 ELSE 2 END"
HEAD_ST = {"fired": "Уволен", "past": "Работал раньше", "team": "В команде"}

# плитки сверху «Базы» — они же фильтры (HEAD 28.11 «сделай красиво»)
VIEWS = {"worked": "(person_id IS NOT NULL OR coalesce(worked, status IN ('В команде','Работаем')) OR st IN ('Уволен','Работал раньше'))",
         "strong": "(rating >= 4 AND coalesce(st,'') NOT IN ('Не приглашать','Уволен'))",
         "call": "(st IN ('Пригласить','Резерв','Работал раньше') AND coalesce(reliable,'') <> 'risk' AND phone <> '')",
         "no": "(st IN ('Не приглашать','Не актуален','Уволен') OR reliable='risk')",
         "unverified": "((added_by IS NOT NULL OR key LIKE 'form:%%') AND verified_at IS NULL)",
         "need": "(need AND form_asked_at IS NULL)", "asked": "(need AND form_asked_at IS NOT NULL)"}


def is_curator(conn, p: dict) -> bool:
    return bool(conn.execute("SELECT 1 FROM objects WHERE %s IN (gip_person_id, gip2_person_id) LIMIT 1", (p["id"],)).fetchone())


# каталог подрядчиков видят, оценивают и пополняют (HEAD 28.11): кураторы ГИП, Главные, Про, МОП; цены и договоры — HEAD
CO_ROLES = {"lead_artist", "artist_pro", "mop", "mop_vip", "print_master"}


def can_co(conn, p: dict) -> bool:
    if p["status"] != "active":
        return False
    roles = {p["role_code"], *(p.get("extra_roles") or [])}
    return p["role_code"] == "head" or bool(roles & CO_ROLES) or is_curator(conn, p)


def _lead(p: dict) -> bool:
    from .team import is_lead, people_only
    return is_lead(p) and not people_only(p)   # Главному дизайнеру «База» закрыта (HEAD 22.12)


# HEAD 09.12: руководители среднего звена ходят по базе людей и зовут на проект — без статусов, оценок HEAD, комментариев и приёма
LEAD_HIDE = ("comment", "rating_quote", "head_status_note", "age", "worked_note")


def for_viewer(p: dict, r: dict) -> dict:
    if p["role_code"] == "head" or r.get("kind") != "person":
        return r
    return {k: v for k, v in r.items() if k not in LEAD_HIDE}


def _can(conn, p: dict, kind: str, lead_ok: bool = False) -> None:
    head = p["role_code"] == "head" and p["status"] == "active"
    if lead_ok and kind == "person" and _lead(p):
        return
    if not head and not (kind == "contractor" and can_co(conn, p)):
        raise HTTPException(403, "База людей — только HEAD; подрядчики — HEAD, кураторы ГИП, Главные, Про и МОП")


def recount(conn, tid: int) -> None:
    """Средняя оценок после проектов → рейтинг ('curator'). Ручную оценку HEAD не трогает."""
    a = conn.execute("SELECT round(avg(stars))::int AS r, round(avg(stars), 1) AS avg, count(*) AS n FROM talent_ratings WHERE talent_id=%s", (tid,)).fetchone()
    if a["n"]:
        conn.execute("""UPDATE talent SET rating=%s, rating_src='curator', rating_quote=%s, updated_at=now()
                        WHERE id=%s AND coalesce(rating_src,'') <> 'head'""", (a["r"], f"оценок команды: {a['n']}, среднее {a['avg']}", tid))


def min_limit(n: int) -> int:
    return max(1, min(int(n or 300), 500))


@router.post("/sync")
def sync_now(p: dict = Depends(require_head)):
    with db.pool.connection() as conn, conn.transaction():
        try:
            n = sync(conn)
        except Exception as e:  # noqa: BLE001
            raise HTTPException(502, f"Таблица не прочиталась: {e.__class__.__name__}")
        db.audit(conn, p["id"], "talent_sync", "talent", None, n)
    return n


class EditIn(BaseModel):
    rating: int | None = Field(default=None, ge=0, le=5)    # 0 — снять
    reliable: str | None = None                             # ok | risk | '' — снять


@router.post("/{tid:int}")
def edit(tid: int, b: EditIn, p: dict = Depends(require_head)):
    """HEAD правит оценку и надёжность руками — перенос из таблицы её больше не перезапишет."""
    with db.pool.connection() as conn, conn.transaction():
        t = conn.execute("SELECT * FROM talent WHERE id=%s FOR UPDATE", (tid,)).fetchone()
        if not t:
            raise HTTPException(404, "Нет такой записи")
        sets = {}
        if b.rating is not None:
            sets |= {"rating": b.rating or None, "rating_src": "head" if b.rating else None, "rating_quote": None}
        if b.reliable is not None:
            if b.reliable not in ("ok", "risk", ""):
                raise HTTPException(400, "Надёжность: ok, risk или пусто")
            sets |= {"reliable": b.reliable or None, "reliable_src": "head" if b.reliable else None,
                     "reliable_why": "решение HEAD" if b.reliable else None}
        if not sets:
            raise HTTPException(400, "Нечего менять")
        conn.execute(f"UPDATE talent SET {', '.join(k + '=%s' for k in sets)}, updated_at=now() WHERE id=%s", (*sets.values(), tid))
        if b.reliable == "":   # «По фактам» — снять ручное решение и пересчитать сразу
            from . import reliability as rely
            rely.apply(conn, [tid])
        db.audit(conn, p["id"], "talent_edit", "talent", tid, {k: str(v) for k, v in sets.items()})
        return one_row(conn, tid)


@router.post("/{tid:int}/asked")
def asked(tid: int, p: dict = Depends(require_head)):
    """HEAD отправил ссылку на анкету (WhatsApp / Telegram со своего номера) — отметить, чтобы не просить второй раз."""
    with db.pool.connection() as conn, conn.transaction():
        if not conn.execute("UPDATE talent SET form_asked_at=now() WHERE id=%s RETURNING id", (tid,)).fetchone():
            raise HTTPException(404, "Нет такой записи")
        db.audit(conn, p["id"], "talent_form_ask", "talent", tid, {})
        return one_row(conn, tid)


class StatusIn(BaseModel):
    status: str = ""                                        # fired | past | team | '' — снова как в таблице
    note: str = Field(default="", max_length=300)


@router.post("/{tid:int}/status")
def set_status(tid: int, b: StatusIn, p: dict = Depends(require_head)):
    """HEAD: «Уволен» (с причиной — не звать), «Работал раньше», «В команде». Главнее таблицы, перенос не трогает."""
    if b.status not in ("", *HEAD_ST):
        raise HTTPException(400, "Статус: fired, past, team или пусто")
    if b.status == "fired" and len(b.note.strip()) < 3:
        raise HTTPException(400, "Напиши причину увольнения — её увидят в Базе")
    with db.pool.connection() as conn, conn.transaction():
        if not conn.execute("SELECT 1 FROM talent WHERE id=%s", (tid,)).fetchone():
            raise HTTPException(404, "Нет такой записи")
        conn.execute("UPDATE talent SET head_status=%s, head_status_note=%s, head_status_at=now(), updated_at=now() WHERE id=%s",
                     (b.status or None, b.note.strip() or None, tid))
        from . import reliability as rely
        rely.apply(conn, [tid])
        db.audit(conn, p["id"], "talent_status", "talent", tid, {"status": b.status, "note": b.note.strip()})
        return one_row(conn, tid)


CATEGORIES = ("Печать", "Резка трафаретов (лазер, ЧПУ)", "Маляры и штукатуры", "Леса, вышки, автовышки", "Краски и материалы",
              "Мебель и столярка", "Металл и сварка", "Свет и электрика", "Доставка и грузчики", "Другое")


@router.get("/co/meta")
def co_meta(p: dict = Depends(current_person)):
    """Можно ли этому сотруднику каталог, список услуг для формы и проекты для оценки."""
    with db.pool.connection() as conn:
        ok = can_co(conn, p)
        cats = [x["category"] for x in conn.execute("""SELECT category, count(*) FROM talent WHERE kind='contractor' AND category IS NOT NULL
                                                       GROUP BY 1 ORDER BY 2 DESC""").fetchall()] if ok else []
        objs = conn.execute("""SELECT o.id, o.title FROM objects o WHERE o.id IN (
                                 SELECT object_id FROM shifts WHERE person_id=%(p)s AND started_at > now() - interval '120 days'
                                 UNION SELECT id FROM objects WHERE %(p)s IN (gip_person_id, gip2_person_id))
                               OR %(head)s ORDER BY o.id DESC LIMIT 40""", {"p": p["id"], "head": p["role_code"] in ("head", "mop", "mop_vip")}).fetchall() if ok else []
    return {"ok": ok, "categories": list(dict.fromkeys([*cats, *CATEGORIES])), "objects": [[o["id"], o["title"]] for o in objs]}


class CoIn(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    category: str = Field(min_length=2, max_length=80)
    city: str = Field(default="", max_length=60)
    phone: str = Field(default="", max_length=40)
    service: str = Field(default="", max_length=200)
    link: str = Field(default="", max_length=300)
    comment: str = Field(default="", max_length=600)


@router.post("/co")
def add_co(b: CoIn, p: dict = Depends(current_person)):
    """Сотрудник добавляет подрядчика сам. Без цены (цены — HEAD). «Не проверен», пока HEAD не подтвердит."""
    ph = hr_sheets.phone(b.phone) if b.phone.strip() else ""
    if b.phone.strip() and not ph:
        raise HTTPException(400, "Телефон не похож на казахстанский: 8 777 123 45 67")
    if not ph and not b.link.strip():
        raise HTTPException(400, "Нужен телефон или ссылка — иначе как связаться")
    with db.pool.connection() as conn, conn.transaction():
        _can(conn, p, "contractor")
        if ph:
            dup = conn.execute("SELECT id, name FROM talent WHERE kind='contractor' AND phone=%s", (ph,)).fetchone()
            if dup:
                raise HTTPException(409, f"Этот телефон уже в каталоге: «{dup['name']}» — поставь ему оценку")
        head = p["role_code"] == "head"
        tid = conn.execute("""INSERT INTO talent (kind, sheet, name, phone, city, status, category, service, portfolio, comment, key, added_by, verified_at)
                              VALUES ('contractor', 'Подрядчики', %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id""",
                           (b.name.strip(), ph, b.city.strip() or None, "Новый" if head else "Не проверен", b.category.strip(), b.service.strip() or None,
                            b.link.strip() or None, (b.comment.strip() + f" — добавил(а) {p['full_name']}").strip(" —") if not head else b.comment.strip() or None,
                            ph or b.name.strip().lower(), p["id"], datetime.now(timezone.utc) if head else None)).fetchone()["id"]
        db.audit(conn, p["id"], "talent_co_add", "talent", tid, {"name": b.name})
        if not head:
            from . import notify
            from .config import settings
            try:
                notify.SEND(settings.head_tg_id, f"{p['full_name']} добавил(а) подрядчика «{b.name.strip()}» ({b.category}). Подтверди: Команда → Подрядчики.")
            except Exception as e:  # noqa: BLE001
                print("co notify:", e)
        return one_row(conn, tid)


# Анкета подрядчика по ссылке (HEAD 08.12 «ссылки для разных категорий»): /?job=co&src=… без входа.
# Попадает в каталог «Не проверен» (key 'form:…' — HEAD может убрать), HEAD — сообщение в Telegram.
CO_HOUR_LIMIT = 20


@router.get("/co/form")
def co_form():
    with db.pool.connection() as conn:
        cats = [x["category"] for x in conn.execute("""SELECT category, count(*) FROM talent WHERE kind='contractor' AND category IS NOT NULL
                                                       GROUP BY 1 ORDER BY 2 DESC LIMIT 12""").fetchall()]
    return {"categories": list(dict.fromkeys([*CATEGORIES[:-1], *cats, "Другое"]))}


class CoApplyIn(CoIn):
    price: str = Field(default="", max_length=200)
    src: str = Field(default="", max_length=40)


@router.post("/co/apply")
def co_apply(b: CoApplyIn):
    ph = hr_sheets.phone(b.phone)
    if not re.fullmatch(r"8\d{10}", ph or ""):
        raise HTTPException(422, "Телефон — 11 цифр, например 8 777 123 45 67")
    with db.pool.connection() as conn, conn.transaction():
        if conn.execute("SELECT count(*) AS n FROM talent WHERE key LIKE 'form:%%' AND created_at > now() - interval '1 hour'").fetchone()["n"] >= CO_HOUR_LIMIT:
            raise HTTPException(429, "Слишком много заявок за час. Попробуйте чуть позже.")
        dup = conn.execute("SELECT id FROM talent WHERE kind='contractor' AND phone=%s", (ph,)).fetchone()
        note = " · ".join(x for x in [b.comment.strip(), f"цены: {b.price.strip()}" if b.price.strip() else "",
                                      f"анкета по ссылке{' (' + b.src.strip() + ')' if b.src.strip() else ''}"] if x)
        if dup:   # уже в каталоге — дописываем, вторую строку не заводим
            conn.execute("""UPDATE talent SET service=coalesce(nullif(%s,''), service), portfolio=coalesce(nullif(%s,''), portfolio),
                            comment=concat_ws(' · ', comment, %s) WHERE id=%s""", (b.service.strip(), b.link.strip(), note, dup["id"]))
            db.audit(conn, None, "talent_co_form_again", "talent", dup["id"], {"name": b.name})
            return {"ok": True}
        tid = conn.execute("""INSERT INTO talent (kind, sheet, name, phone, city, status, category, service, portfolio, comment, key)
                              VALUES ('contractor', 'Подрядчики', %s, %s, %s, 'Не проверен', %s, %s, %s, %s, %s) RETURNING id""",
                           (b.name.strip(), ph, b.city.strip() or None, b.category.strip(), b.service.strip() or None,
                            b.link.strip() or None, note, "form:" + ph)).fetchone()["id"]
        db.audit(conn, None, "talent_co_form", "talent", tid, {"name": b.name, "src": b.src})
    from . import notify
    from .config import settings
    try:
        notify.SEND(settings.head_tg_id, f"Новый подрядчик по анкете: «{b.name.strip()}» ({b.category}). Проверь: Команда → Подрядчики.")
    except Exception as e:  # noqa: BLE001
        print("co form notify:", e)
    return {"ok": True}


@router.post("/co/{tid:int}/verify")
def verify_co(tid: int, ok: bool = True, p: dict = Depends(require_head)):
    """HEAD: подтвердить подрядчика от команды («Новый») или убрать из каталога."""
    with db.pool.connection() as conn, conn.transaction():
        t = conn.execute("SELECT id, added_by FROM talent WHERE id=%s AND kind='contractor'", (tid,)).fetchone()
        if not t:
            raise HTTPException(404, "Нет такого подрядчика")
        if ok:
            conn.execute("UPDATE talent SET verified_at=now(), status=CASE WHEN status='Не проверен' THEN 'Новый' ELSE status END WHERE id=%s", (tid,))
        else:
            conn.execute("DELETE FROM talent WHERE id=%s AND (added_by IS NOT NULL OR key LIKE 'form:%%')", (tid,))
        db.audit(conn, p["id"], "talent_co_verify", "talent", tid, {"ok": ok})
        return one_row(conn, tid) if ok else {"ok": True, "removed": tid}


@router.get("/{tid:int}/reviews")
def reviews(tid: int, p: dict = Depends(current_person)):
    """Кто, когда и по какому проекту оценил."""
    with db.pool.connection() as conn:
        t = conn.execute("SELECT kind FROM talent WHERE id=%s", (tid,)).fetchone()
        if not t:
            raise HTTPException(404, "Нет такой записи")
        _can(conn, p, t["kind"])
        rows = conn.execute("""SELECT r.stars, r.comment, r.at AS created_at, pe.full_name AS who, o.id AS oid, o.title
                               FROM talent_ratings r LEFT JOIN people pe ON pe.id=r.by_id LEFT JOIN objects o ON o.id=r.object_id
                               WHERE r.talent_id=%s ORDER BY r.at DESC, r.id DESC LIMIT 50""", (tid,)).fetchall()
    return {"items": [{"stars": r["stars"], "comment": r["comment"], "who": r["who"], "at": r["created_at"].isoformat(),
                       "object": r["oid"] and (r["title"] if (r["title"] or "").startswith(str(r["oid"])) else f"№ {r['oid']} {r['title']}")} for r in rows]}


class RateIn(BaseModel):
    stars: int = Field(ge=1, le=5)
    comment: str = ""
    object_id: int | None = None


@router.post("/{tid:int}/rate")
def rate(tid: int, b: RateIn, p: dict = Depends(current_person)):
    """Оценка после проекта: куратор ГИП (подрядчику) или HEAD. 1–2 звезды — с комментарием."""
    if b.stars <= 2 and len(b.comment.strip()) < 10:
        raise HTTPException(400, "При 1–2 звёздах напиши, что было не так")
    with db.pool.connection() as conn, conn.transaction():
        t = conn.execute("SELECT kind FROM talent WHERE id=%s", (tid,)).fetchone()
        if not t:
            raise HTTPException(404, "Нет такой записи")
        _can(conn, p, t["kind"])
        conn.execute("DELETE FROM talent_ratings WHERE talent_id=%s AND by_id=%s AND object_id IS NOT DISTINCT FROM %s", (tid, p["id"], b.object_id))
        conn.execute("INSERT INTO talent_ratings (talent_id, stars, comment, object_id, by_id) VALUES (%s,%s,%s,%s,%s)",
                     (tid, b.stars, b.comment.strip() or None, b.object_id, p["id"]))
        recount(conn, tid)
        db.audit(conn, p["id"], "talent_rate", "talent", tid, {"stars": b.stars})
        return one_row(conn, tid)


# ---------- цифры найма (HEAD 28.11 «полноценный отдел HR»: откуда пришли → анкеты → пробная → приняты) ----------

@router.get("/stats")
def stats(days: int = 90, p: dict = Depends(require_head)):
    days = max(7, min(int(days or 90), 730))
    funnel = """count(*) AS forms,
                count(*) FILTER (WHERE stage IN ('interview','trial','guest','hired') OR meet_on IS NOT NULL OR trial_object IS NOT NULL) AS talked,
                count(*) FILTER (WHERE trial_object IS NOT NULL OR trial_on IS NOT NULL OR stage IN ('trial','guest','hired')) AS trial,
                count(*) FILTER (WHERE stage IN ('guest','hired') OR hired_at IS NOT NULL) AS hired"""
    since = "created_at >= now() - %s * interval '1 day' AND submitted_at IS NOT NULL AND coalesce(source, '') <> 'invite'"   # «Пригласить сразу» — не анкета
    with db.pool.connection() as conn:
        tot = conn.execute(f"SELECT {funnel} FROM candidates WHERE {since}", (days,)).fetchone()
        src = conn.execute(f"""SELECT coalesce(nullif(source,''),'—') AS k, {funnel} FROM candidates WHERE {since}
                               GROUP BY 1 ORDER BY forms DESC""", (days,)).fetchall()
        dirs = conn.execute(f"SELECT dir AS k, {funnel} FROM candidates WHERE {since} GROUP BY 1 ORDER BY forms DESC", (days,)).fetchall()
        weeks = conn.execute("""SELECT to_char(date_trunc('week', created_at), 'YYYY-MM-DD') AS w, count(*) AS n FROM candidates
                                WHERE submitted_at IS NOT NULL AND created_at >= now() - interval '8 weeks' GROUP BY 1 ORDER BY 1""").fetchall()
        base = conn.execute("""SELECT count(*) FILTER (WHERE kind='person') AS people, count(*) FILTER (WHERE kind='contractor') AS contractors,
                                      count(*) FILTER (WHERE kind='person' AND rating >= 4) AS strong,
                                      count(*) FILTER (WHERE kind='person' AND reliable='risk') AS risk FROM talent""").fetchone()
    return {"days": days, "total": dict(tot), "sources": [dict(x) for x in src], "dirs": [dict(x) for x in dirs],
            "weeks": [dict(x) for x in weeks], "base": dict(base)}


# ---------- связь с человеком / подрядчиком (HEAD 08.12) ----------
class ContactIn(BaseModel):
    kind: str = Field(pattern="^(msg|project|trial|co_call)$")
    object_id: int | None = None
    day: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    note: str = Field(default="", max_length=500)
    price: str = Field(default="", max_length=120)


@router.post("/{tid:int}/contact")
def contact(tid: int, b: ContactIn, p: dict = Depends(current_person)):
    """Отметка «написали / позвали»: HEAD — по людям; подрядчиков зовут все, кому виден каталог (кураторы, Главные, Про, МОП)."""
    with db.pool.connection() as conn, conn.transaction():
        t = conn.execute("SELECT id, kind FROM talent WHERE id=%s", (tid,)).fetchone()
        if not t:
            raise HTTPException(404, "Нет такой записи")
        _can(conn, p, t["kind"], lead_ok=b.kind in ("msg", "project"))
        if (t["kind"] == "contractor") != (b.kind == "co_call"):
            raise HTTPException(400, "Подрядчика зовут кнопкой «Позвать»")
        if b.kind in ("project", "co_call") and not b.object_id:
            raise HTTPException(400, "Выбери проект")
        conn.execute("""INSERT INTO talent_contacts (talent_id, kind, object_id, day, note, price, by_id)
                        VALUES (%s,%s,%s,%s,%s,%s,%s)""", (tid, b.kind, b.object_id, b.day, b.note.strip() or None, b.price.strip() or None, p["id"]))
        db.audit(conn, p["id"], "talent_contact", "talent", tid, {"kind": b.kind, "object_id": b.object_id})
        return for_viewer(p, one_row(conn, tid))


class ReplyIn(BaseModel):
    reply: str = Field(pattern="^(yes|no|silent)$")
    price: str = Field(default="", max_length=120)


@router.post("/contact/{cid:int}/reply")
def contact_reply(cid: int, b: ReplyIn, p: dict = Depends(current_person)):
    with db.pool.connection() as conn, conn.transaction():
        c = conn.execute("SELECT c.talent_id, t.kind FROM talent_contacts c JOIN talent t ON t.id=c.talent_id WHERE c.id=%s", (cid,)).fetchone()
        if not c:
            raise HTTPException(404, "Нет такой отметки")
        _can(conn, p, c["kind"], lead_ok=True)
        conn.execute("UPDATE talent_contacts SET reply=%s, reply_at=now(), price=coalesce(nullif(%s,''), price) WHERE id=%s", (b.reply, b.price.strip(), cid))
        db.audit(conn, p["id"], "talent_reply", "talent", c["talent_id"], {"reply": b.reply})
        return for_viewer(p, one_row(conn, c["talent_id"]))


@router.get("/{tid:int}/contacts")
def contacts(tid: int, p: dict = Depends(current_person)):
    with db.pool.connection() as conn:
        t = conn.execute("SELECT kind FROM talent WHERE id=%s", (tid,)).fetchone()
        if not t:
            raise HTTPException(404, "Нет такой записи")
        _can(conn, p, t["kind"], lead_ok=True)
        rs = conn.execute("""SELECT c.*, o.title AS object, b.full_name AS by FROM talent_contacts c LEFT JOIN objects o ON o.id=c.object_id
                             LEFT JOIN people b ON b.id=c.by_id WHERE c.talent_id=%s ORDER BY c.at DESC LIMIT 30""", (tid,)).fetchall()
        return {"items": [_contact_out(c) for c in rs]}
