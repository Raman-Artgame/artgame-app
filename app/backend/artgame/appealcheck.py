"""Бот проверяет обращения на правку (HEAD 27.12: «в правки так же нужно бота закинуть, чтобы проверял»).

Ничего не утверждает и не отклоняет: у обращения видно, что сходится (✓) и что нет (⚠), решает HEAD.

Сразу, без Claude (считается при открытии «Проверки», поэтому всегда свежее):
- смена: длиннее обычной, пересекается с другой своей сменой, такая смена в этот день уже есть; кто ещё был на объекте и
  когда закончил; есть ли следы самого человека на объекте (расход в этот день, смены рядом по датам);
- расход: такая же сумма в этот день уже внесена; такси — была ли в этот день смена.
Таймером (notify, раз в 15 мин), с Claude — та же проверка, что у обычных трат и смен (receiptcheck, photocheck):
- чек: это чек, сумма, дата, вид, тот же чек уже был;
- фото поздней смены: настоящие, не повтор, видна работа из «что сделал».
"""
import sys
from datetime import datetime, timedelta

from psycopg.types.json import Jsonb

from . import db, photocheck, receiptcheck
from .config import settings
from .quickreview import _h, long_hours
from .receiptcheck import TAXI, TZ, _money

PER_RUN = 20
GAP_H = 2          # закончил позже остальных на объекте (или начал раньше) больше чем на столько часов — пометка
NEAR_DAYS = 3      # свои смены на объекте рядом по датам — признак, что человек там работал
NEW_ID = 2 ** 62   # обращение — ещё не смена: повторы фото ищем среди всех смен
LIVE = "('submitted','approved')"


def _hm(t: datetime) -> str:
    return t.astimezone(TZ).strftime("%H:%M")


def _span(conn, a: dict) -> tuple[datetime, datetime] | None:
    """Время смены, каким оно станет после ✓."""
    d = a["data"] or {}
    if a["kind"] == "shift_late":
        t, hours, day = d.get("start_time"), d.get("hours"), a["day"]
    else:
        s = conn.execute("SELECT started_at, ended_at FROM shifts WHERE id=%s", (a["target_id"],)).fetchone()
        if not s or not s["ended_at"]:
            return None
        t = d.get("start_time") or _hm(s["started_at"])
        hours = d.get("hours") or (s["ended_at"] - s["started_at"]).total_seconds() / 3600
        day = s["started_at"].astimezone(TZ).date()
    if not t or not hours:
        return None
    h, m = (int(x) for x in t.split(":"))
    start = datetime(day.year, day.month, day.day, h, m, tzinfo=TZ)
    return start, start + timedelta(hours=float(hours))


# ---------- правила без Claude ----------

def _shift(conn, a: dict, long_h: float) -> tuple[list[str], list[str]]:
    flags, facts, d, old = [], [], a["data"] or {}, a["old"] or {}
    moved = "object_id" in d and d["object_id"] != old.get("object_id")
    timed = a["kind"] == "shift_late" or any(k in d and d[k] != old.get(k) for k in ("start_time", "hours"))
    if not timed and not moved:
        return [], ["Часы и объект не меняются"]
    span = _span(conn, a)
    if not span:
        return ["Не понял время смены"], []
    start, end = span
    skip = a["target_id"] if a["kind"] == "shift_fix" else 0
    obj = d.get("object_id") or a["object_id"]
    hours = (end - start).total_seconds() / 3600
    if timed and hours > long_h:
        flags.append(f"{_h(hours)} ч подряд: с {_hm(start)} до {_hm(end)}" + (" следующего дня" if end.astimezone(TZ).date() > start.date() else ""))
    t0 = start.replace(hour=0, minute=0)
    t1 = t0 + timedelta(days=1)
    # свои смены: пересечение или вторая смена в этот день
    own = conn.execute(f"""SELECT s.started_at, s.ended_at, s.object_id, o.title FROM shifts s JOIN objects o ON o.id=s.object_id
                           WHERE s.person_id=%s AND s.id<>%s AND s.status IN ('open','submitted','approved') AND s.kind<>'road'
                             AND s.started_at < %s AND coalesce(s.ended_at, now()) > %s ORDER BY s.started_at""",
                       (a["person_id"], skip, max(end, t1), t0)).fetchall()
    clash = False
    for s in own:
        e = s["ended_at"] or datetime.now(TZ)
        when = f"{s['started_at'].astimezone(TZ):%d.%m} {_hm(s['started_at'])}–{_hm(e) if s['ended_at'] else 'идёт'}, {s['title'] or 'без объекта'}"
        if s["started_at"] < end and e > start:
            clash = True
            flags.append(f"Пересекается со своей сменой {when}")
        elif s["started_at"].astimezone(TZ).date() == start.date():
            (flags if s["object_id"] == obj else facts).append(f"В этот день уже есть смена {when}")
    twin = conn.execute("""SELECT id FROM appeals WHERE person_id=%s AND kind='shift_late' AND status='submitted' AND id<>%s AND day=%s ORDER BY id LIMIT 1""",
                        (a["person_id"], a["id"], start.date())).fetchone() if a["kind"] == "shift_late" else None
    if twin:
        flags.append("За этот день подано ещё одно обращение «Не внёс смену»")
    if timed and not clash:
        facts.append("Со своими сменами не пересекается")
    if not obj:
        return flags, facts   # мастерская: объекта нет
    # кто ещё был на объекте
    rest = conn.execute(f"""SELECT pe.full_name, min(s.started_at) AS a, max(s.ended_at) AS b FROM shifts s JOIN people pe ON pe.id=s.person_id
                            WHERE s.object_id=%s AND s.person_id<>%s AND s.status IN {LIVE} AND s.kind='work' AND s.ended_at IS NOT NULL
                              AND s.started_at < %s AND s.ended_at > %s GROUP BY pe.full_name ORDER BY max(s.ended_at) DESC""",
                        (obj, a["person_id"], t1, t0)).fetchall()
    trace = False
    if rest:
        facts.append("На объекте в этот день были: " + ", ".join(f"{r['full_name']} {_hm(r['a'])}–{_hm(r['b'])}" for r in rest[:3])
                     + (f" и ещё {len(rest) - 3}" if len(rest) > 3 else ""))
        last, first = max(r["b"] for r in rest), min(r["a"] for r in rest)
        if timed and end - last > timedelta(hours=GAP_H):
            flags.append(f"Остальные закончили не позже {_hm(last)}, здесь — до {_hm(end)}")
        if timed and first - start > timedelta(hours=GAP_H):
            flags.append(f"Остальные начали не раньше {_hm(first)}, здесь — с {_hm(start)}")
    # следы самого человека
    exp = conn.execute(f"""SELECT coalesce(c.title, x.category) AS t, x.amount FROM expenses x LEFT JOIN expense_categories c ON c.code=x.category
                           WHERE x.person_id=%s AND x.object_id=%s AND x.status IN {LIVE} AND x.created_at >= %s AND x.created_at < %s
                           ORDER BY x.id LIMIT 1""", (a["person_id"], obj, t0, t1)).fetchone()
    if exp:
        trace = True
        facts.append(f"В этот день есть свой расход на этот объект: {exp['t']}, {_money(float(exp['amount']))}")
    near = conn.execute(f"""SELECT DISTINCT (started_at AT TIME ZONE 'Asia/Almaty')::date AS d FROM shifts WHERE person_id=%s AND object_id=%s AND id<>%s
                              AND status IN {LIVE} AND started_at >= %s AND started_at < %s ORDER BY 1""",
                        (a["person_id"], obj, skip, t0 - timedelta(days=NEAR_DAYS), t1 + timedelta(days=NEAR_DAYS))).fetchall()
    near = [r["d"] for r in near if r["d"] != start.date()]
    if near:
        trace = True
        facts.append("На этом же объекте есть смены рядом: " + ", ".join(f"{d:%d.%m}" for d in near))
    if not trace and not rest:
        flags.append("Не вижу следов на объекте: в этот день там никого нет, своих смен рядом и расходов тоже")
    return flags, facts


def _money_rules(conn, a: dict) -> tuple[list[str], list[str]]:
    flags, facts, d = [], [], a["data"] or {}
    fix = a["kind"] == "expense_fix"
    if fix and "amount" not in d:
        return [], ["Сумма не меняется"]
    t0 = datetime(a["day"].year, a["day"].month, a["day"].day, tzinfo=TZ)
    t1 = t0 + timedelta(days=1)
    same = conn.execute(f"""SELECT x.status, coalesce(c.title, x.category) AS t FROM expenses x LEFT JOIN expense_categories c ON c.code=x.category
                            WHERE x.person_id=%s AND x.amount=%s AND x.id<>%s AND x.status IN {LIVE} AND x.created_at >= %s AND x.created_at < %s
                            ORDER BY x.id LIMIT 1""", (a["person_id"], d.get("amount"), a["target_id"] or 0, t0, t1)).fetchone()
    if same:
        flags.append(f"Такая же сумма за этот день уже внесена: {same['t']}, {'принята' if same['status'] == 'approved' else 'на проверке'}")
    if not fix and conn.execute("""SELECT 1 FROM appeals WHERE person_id=%s AND kind='expense_late' AND status='submitted' AND id<>%s AND day=%s
                                     AND (data->>'amount')::numeric = %s""", (a["person_id"], a["id"], a["day"], d.get("amount"))).fetchone():
        flags.append("Такое же обращение подано дважды: тот же день и сумма")
    if not _receipt_id(conn, a):
        flags.append("Чека нет")
    if d.get("category") == TAXI and a["zone_code"] in receiptcheck.SHIFT_ZONES:
        s = conn.execute("""SELECT s.object_id, o.title FROM shifts s JOIN objects o ON o.id=s.object_id WHERE s.person_id=%s
                              AND s.status IN ('open','submitted','approved') AND s.started_at < %s AND coalesce(s.ended_at, s.started_at) >= %s
                            ORDER BY s.object_id = %s DESC LIMIT 1""", (a["person_id"], t1, t0, a["object_id"])).fetchone()
        if not s:
            flags.append(f"Такси за {a['day']:%d.%m}, а смены в этот день нет")
        elif s["object_id"] == a["object_id"]:
            facts.append("В этот день была смена на этом объекте")
        else:
            flags.append(f"Такси на этот объект, а смена в этот день на другом: {s['title'] or 'без объекта'}")
    return flags, facts


# ---------- чек и фото: Claude ----------

def _receipt_id(conn, a: dict) -> int | None:
    if a["kind"] == "expense_late":
        return (a["data"] or {}).get("receipt_file_id")
    r = conn.execute("SELECT receipt_file_id FROM expenses WHERE id=%s", (a["target_id"],)).fetchone()
    return r["receipt_file_id"] if r else None


def _photo_ids(a: dict) -> list[int]:
    d = a["data"] or {}
    return [i for i in [d.get("photo_id"), *(d.get("photo_ids") or [])] if i]


def needs_read(conn, a: dict) -> bool:
    """Есть ли что прочитать таймеру: чек (новый расход или новая сумма) или фото поздней смены на объекте."""
    if a["kind"] == "expense_late" or (a["kind"] == "expense_fix" and "amount" in (a["data"] or {})):
        return bool(_receipt_id(conn, a))
    return a["kind"] == "shift_late" and bool(a["object_id"]) and bool(_photo_ids(a))


def _receipt_dups(conn, a: dict, amount: float, fid: int, sha: str, dh: int | None) -> list[dict]:
    """Тот же чек в любой трате или в более раннем обращении: тот же файл — всегда, та же картинка — при той же сумме."""
    same = "(c.sha = %(sha)s OR (%(dh)s::bigint IS NOT NULL AND c.dhash IS NOT NULL AND {amt} = %(amt)s AND bit_count((c.dhash # %(dh)s::bigint)::bit(64)) <= %(near)s))"
    v = {"sha": sha, "dh": dh, "amt": amount, "near": receiptcheck.NEAR, "me": a["id"], "fid": fid, "skip": a["target_id"] or 0}
    r = conn.execute(f"""SELECT x.person_id, pe.full_name, x.created_at AT TIME ZONE 'Asia/Almaty' AS day, x.amount FROM expense_receipt_checks c
                         JOIN expenses x ON x.id=c.expense_id JOIN people pe ON pe.id=x.person_id
                         WHERE x.id<>%(skip)s AND x.status NOT IN ('cancelled','rejected') AND x.receipt_file_id IS DISTINCT FROM %(fid)s
                           AND {same.format(amt='x.amount')} ORDER BY x.id LIMIT 1""", v).fetchone()
    r = r or conn.execute(f"""SELECT x.person_id, pe.full_name, x.day, (x.data->>'amount')::numeric AS amount FROM appeal_checks c
                              JOIN appeals x ON x.id=c.appeal_id JOIN people pe ON pe.id=x.person_id
                              WHERE x.id < %(me)s AND x.kind='expense_late' AND x.status NOT IN ('cancelled','rejected')
                                AND {same.format(amt="(x.data->>'amount')::numeric")} ORDER BY x.id LIMIT 1""", v).fetchone()
    if not r:
        return []
    who = "у себя же" if r["person_id"] == a["person_id"] else f"у {r['full_name']}"
    return [{"code": "dup", "text": f"Этот чек уже был {who}: {r['day']:%d.%m}, {_money(float(r['amount']))}"}]


def _read_receipt(conn, a: dict) -> dict:
    d, fid = a["data"] or {}, _receipt_id(conn, a)
    cat = d.get("category") or conn.execute("SELECT category FROM expenses WHERE id=%s", (a["target_id"],)).fetchone()["category"]
    e = {"amount": d["amount"], "category": cat, "note": d.get("note"), "backfill": True,
         "created_at": datetime(a["day"].year, a["day"].month, a["day"].day, 12, tzinfo=TZ)}
    f = conn.execute("SELECT drive_id, mime FROM files WHERE id=%s", (fid,)).fetchone()
    if not f or not f["drive_id"]:
        return {"flags": [{"code": "none", "text": "Чек не найден на Диске"}], "facts": []}
    data = receiptcheck.load_bytes(f["drive_id"])   # Диск недоступен — ошибка наверх, проверка повторится
    sha, dh, img = receiptcheck._prints(data, f["mime"])
    flags, facts, model = _receipt_dups(conn, a, float(d["amount"]), fid, sha, dh), [], None
    part = receiptcheck._part(img, data, f["mime"])
    if part is None:
        flags.append({"code": "notreceipt", "text": "Файл чека не открывается"})
    elif settings.anthropic_key:
        from . import ai
        title = (conn.execute("SELECT title FROM expense_categories WHERE code=%s", (cat,)).fetchone() or {}).get("title") or cat
        model = ai.model("receipt")
        ans = receiptcheck._ask(e, title, part)
        got = receiptcheck._flags_from(ans, e, title)
        if got:   # нашла проблему — второе мнение сильнее, верим ему
            model = ai.model("receipt_strict")
            ans = receiptcheck._ask(e, title, part, strict=True)
            got = receiptcheck._flags_from(ans, e, title)
        flags += got
        codes = {x["code"] for x in got}
        seen = float(ans.get("amount") or 0)
        if not got and ans.get("is_receipt") != "yes":
            flags.append({"code": "unclear", "text": "Чек не читается, посмотри сам"})
        elif "notreceipt" not in codes:
            if not seen:
                flags.append({"code": "unclear", "text": "Сумма на чеке не читается, посмотри сам"})
            elif "amount" not in codes:
                facts.append(f"Сумма на чеке сходится: {_money(seen)}")
            if (ans.get("date") or "").strip() and "date" not in codes:
                facts.append("Дата на чеке сходится")
            elif "date" not in codes:
                facts.append("Даты на чеке не видно")
    return {"flags": flags, "facts": facts, "model": model, "sha": sha, "dhash": dh}


def _read_photos(conn, a: dict) -> dict:
    d = a["data"] or {}
    start = _span(conn, a)[0]
    s = {"id": NEW_ID, "person_id": a["person_id"], "object_id": a["object_id"], "zone_code": a["zone_code"], "started_at": start,
         "work_done": d.get("work_done"), "area_m2": d.get("area_m2"), "backfill": True}
    own = [{"file_id": i, "role": "extra", "wall": None} for i in _photo_ids(a)]
    flags, facts, model, cache, hashes = [], [], None, {}, {}
    for p in own:
        try:
            hashes[p["file_id"]] = photocheck._hash(conn, p["file_id"], cache, need_img=bool(settings.anthropic_key))
        except photocheck.BadImage:
            flags.append({"code": "photo", "text": "Фото не открывается"})
    flags += photocheck._dups(conn, s, own, hashes)
    imgs = [(photocheck._label(p, own), cache[p["file_id"]]) for p in photocheck._for_claude(own, cache)]
    if settings.anthropic_key and imgs:
        from . import ai
        title = (conn.execute("SELECT title FROM objects WHERE id=%s", (a["object_id"],)).fetchone() or {}).get("title") or ""
        model = ai.model("photo")
        ans = photocheck._ask(s, title, imgs)
        if photocheck._suspicious(ans):
            model = ai.model("photo_strict")
            ans = photocheck._ask(s, title, imgs, strict=True)
        got = photocheck._flags_from(ans, s, False)
        flags += got
        if not got and ans.get("work_visible") == "yes" and ans.get("matches_report") == "yes":
            facts.append("На фото видна работа из описания")
    return {"flags": flags, "facts": facts, "model": model}


# ---------- проход таймера ----------

DUE_SQL = "(c.appeal_id IS NULL OR (c.status='error' AND c.tries < 3) OR (c.status='running' AND c.started_at < now() - interval '15 minutes'))"


def run(limit: int = PER_RUN) -> dict:
    done = {"ok": 0, "warn": 0, "error": 0}
    with db.pool.connection() as conn:
        due = [a for a in conn.execute(f"""SELECT a.* FROM appeals a LEFT JOIN appeal_checks c ON c.appeal_id=a.id
                                           WHERE a.status='submitted' AND {DUE_SQL} ORDER BY a.id""").fetchall() if needs_read(conn, a)][:limit]
    for a in due:
        with db.pool.connection() as conn:
            claimed = conn.execute(f"""INSERT INTO appeal_checks (appeal_id) VALUES (%s)
                                       ON CONFLICT (appeal_id) DO UPDATE SET status='running', started_at=now()
                                       WHERE {DUE_SQL.replace('c.', 'appeal_checks.')} RETURNING appeal_id""", (a["id"],)).fetchone()
            conn.commit()
            if not claimed:
                continue
            try:
                r = _read_photos(conn, a) if a["kind"] == "shift_late" else _read_receipt(conn, a)
                for x in r["flags"]:
                    x["text"] = str(x["text"]).strip()[:160]
                st = "warn" if r["flags"] else "ok"
                conn.execute("""UPDATE appeal_checks SET status=%s, flags=%s, facts=%s, model=%s, sha=%s, dhash=%s, checked_at=now(), tries=tries+1
                                WHERE appeal_id=%s""", (st, Jsonb(r["flags"]), Jsonb(r["facts"]), r.get("model"), r.get("sha"), r.get("dhash"), a["id"]))
                conn.commit()
                done[st] += 1
            except Exception as ex:  # noqa: BLE001 — Диск или Claude недоступны: повторим в следующий проход (до 3 раз)
                conn.rollback()
                print(f"appealcheck {a['id']}: {ex}", file=sys.stderr)
                conn.execute("UPDATE appeal_checks SET status='error', tries=tries+1, checked_at=now() WHERE appeal_id=%s", (a["id"],))
                conn.commit()
                done["error"] += 1
    return done


# ---------- в «Проверку» ----------

def attach(conn, rows: list[dict]) -> None:
    """a["bot"] = {status: ok|warn|wait, flags: [⚠], facts: [✓]}. wait — чек или фото ещё читаем (или прочитать не вышло)."""
    if not rows:
        return
    by = {c["appeal_id"]: c for c in conn.execute("SELECT * FROM appeal_checks WHERE appeal_id = ANY(%s)", ([a["id"] for a in rows],)).fetchall()}
    long_h = long_hours(conn)
    for a in rows:
        shift = a["kind"].startswith("shift")
        flags, facts = _shift(conn, a, long_h) if shift else _money_rules(conn, a)
        c, wait = by.get(a["id"]), None
        if c and c["status"] in ("ok", "warn"):
            flags += [f["text"] for f in c["flags"]]
            facts += c["facts"]
        elif needs_read(conn, a):
            what = "Фото" if shift else "Чек"
            wait = f"{what} прочитать не вышло, посмотри сам" if c and c["status"] == "error" and c["tries"] >= 3 else f"{what} ещё читаю, до 15 минут"
        if a["kind"] == "shift_late" and a["object_id"] and not _photo_ids(a):
            flags.append("Фото нет: работу проверить не по чему")
        a["bot"] = {"status": "warn" if flags else "wait" if wait else "ok", "flags": flags, "facts": facts, "wait": wait}
