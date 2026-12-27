"""Проверка фото-отчётов смен (HEAD 03.12.2026: «Давай хорошо делаем про фото отчётам»).

Что проверяем (список утверждён HEAD 03.12):
1. Фото настоящие: есть «до» и «после», не чёрный кадр, не размытое, не скриншот.
2. Повторы: это же фото уже было в другой смене (своей или чужой) — по отпечатку картинки, без Claude.
3. Тот же объект: «после» снято там же, где «до», и похоже на прошлые фото объекта.
4. Работа видна: между «до» и «после» есть разница, и она совпадает с «что сделал» и зоной.
5. Объём: м² в смене не расходятся с фото сильно.

Ничего не блокирует: у смены в «Ждут оценки» куратор и HEAD видят ⚠ с причиной; смены с ⚠ не попадают в
«Утвердить все 4–5★». Запускает таймер уведомлений (notify, раз в 15 мин) через 10 минут после «Закончить» —
чтобы доп. фото успели догрузиться. Модель — ai.model("photo") (Haiku; ключ ai.model.photo в «Значениях»).
"""
import base64
import hashlib
import io
import json
import sys

from psycopg.types.json import Jsonb

from . import db
from .config import settings

DELAY_MIN = 10          # минут после «Закончить»: доп. фото догружаются из офлайн-очереди
MAX_AGE_DAYS = 30       # старые смены не гоняем
PER_RUN = 20            # смен за один проход таймера
HASH_BACKFILL = 40      # фото старых смен за проход — отпечатки для поиска повторов
NEAR = 5                # из 64 бит: отпечатки ближе — «та же картинка» (пересжатие, скриншот, обрезка краёв)
AREA_X, AREA_MIN = 2, 3   # м² в смене больше, чем видно на фото, в 2 раза и минимум на 3 м² — пометка
MAX_SIDE = 1024         # фото для Claude — до 1024 px по длинной стороне (дешевле, видно достаточно)
OWN_MAX = 8             # своих фото смены в одну проверку: «до», «после» и до шести доп. (HEAD 04.12: доп. фото до 10)

ROLE_RU = {"before": "«до»", "after": "«после»", "extra": "доп. фото"}
ZONE_RU = {"mural": "роспись стены", "print": "настенная печать", "design": "дизайн"}

SCHEMA = {
    "type": "object",
    "properties": {
        "photos_ok": {"type": "boolean", "description": "все фото смены — настоящие снимки объекта: не чёрные, не размытые до нечитаемости, не скриншоты экрана"},
        "photos_issue": {"type": "string", "description": "если photos_ok=false — какое фото и что с ним, коротко; иначе пусто"},
        "same_place": {"type": "string", "enum": ["yes", "no", "unclear"], "description": "«до», «после» и доп. фото сняты на одном объекте; и похоже на фото с прошлой смены объекта, если оно дано"},
        "place_note": {"type": "string", "description": "если same_place=no — что не сходится, коротко; иначе пусто"},
        "work_visible": {"type": "string", "enum": ["yes", "no", "unclear"], "description": "видна сделанная за смену работа: разница между «до» и «после» или работа на доп. фото"},
        "work_note": {"type": "string", "description": "если work_visible=no — почему, коротко; иначе пусто"},
        "matches_report": {"type": "string", "enum": ["yes", "no", "unclear"], "description": "видимая работа совпадает с «что сделал» и с видом работы (роспись или печать)"},
        "report_note": {"type": "string", "description": "если matches_report=no — что не совпадает, коротко; иначе пусто"},
        "area_seen_m2": {"type": "number", "description": "примерно сколько м² новой работы видно на фото; 0 — оценить нельзя"},
    },
    "required": ["photos_ok", "photos_issue", "same_place", "place_note", "work_visible", "work_note", "matches_report", "report_note", "area_seen_m2"],
    "additionalProperties": False,
}

SYSTEM = ("Ты помогаешь куратору студии росписи стен ARTGAME проверять фото-отчёты смен художников и печатников. "
          "Тебе дают фото смены, подписанные по стенам («Стена 1 — до», «Стена 1 — после», «Стена 2 — до»…), доп. фото, иногда фото "
          "с прошлой смены на этом объекте, и что человек написал о смене.\n"
          "ГЛАВНОЕ. Роспись и печать полностью меняют стену: «до» — голая, серая, загрунтованная или с эскизом стена, «после» — та же стена "
          "с ярким рисунком. Поэтому рисунок, цвет и картинку на стене для «тот же ли зал» НЕ сравнивай: разный рисунок на «до» и «после» — "
          "это и есть работа. Место узнавай по тому, что роспись не меняет: окна и их число, двери, колонны, балки и фермы потолка, светильники, "
          "радиаторы, вентиляция, розетки, пол, лестницы, леса и стремянки, мебель. Мешки, мусор, плёнка, люди могут убраться или появиться.\n"
          "Сравнивай «до» и «после» только одной и той же стены. Разные стены одной смены — это разные стены одного помещения или здания, "
          "они и должны отличаться. Доп. фото — детали, процесс, другие ракурсы того же объекта. Фото с прошлой смены — тот же объект, но "
          "может быть другая стена или другая комната. Ракурс, расстояние, свет, зум и часть стены в кадре — не проблема.\n"
          "same_place=no ставь только если уверен: у пары «до»/«после» одной стены не совпадает НИЧЕГО из неизменного (другие окна, другой "
          "потолок, улица вместо помещения), и в place_note назови, что именно не совпадает. Хоть что-то совпадает или не видно — unclear. "
          "work_visible=no — только если «до» и «после» по сути один и тот же кадр без изменений. Работа за смену бывает небольшой "
          "(детали, подготовка, грунт, перенос эскиза, исправления). Сомневаешься в любом пункте — unclear, а не no. "
          "Пояснения — по-русски, до 100 знаков, без оценок человека.")

STRICT_SYSTEM = SYSTEM + ("\nТебя зовут вторым мнением: первая проверка нашла проблему. Посмотри внимательно и сам, "
                          "ложные предупреждения обижают художников. Ставь no, только если проблема видна однозначно.")


# ---------- картинки ----------

def load_bytes(drive_id: str) -> bytes:
    """Фото с Диска целиком (фото смен сжаты на телефоне — сотни КБ). Тесты подменяют."""
    from . import drive
    return b"".join(drive.Drive().stream(drive_id))


def dhash(img) -> int:
    """Отпечаток картинки 64 бита: пересжатие и уменьшение его почти не меняют. Знаковое — под bigint."""
    g = img.convert("L").resize((9, 8))
    px = list(g.getdata())
    v = 0
    for r in range(8):
        for c in range(8):
            v = (v << 1) | (px[r * 9 + c] > px[r * 9 + c + 1])
    return v - (1 << 64) if v >= 1 << 63 else v


def _open(data: bytes):
    from PIL import Image, ImageOps
    img = Image.open(io.BytesIO(data))
    img = ImageOps.exif_transpose(img)
    return img.convert("RGB")


def _small_jpeg(img) -> str:
    im = img.copy()
    im.thumbnail((MAX_SIDE, MAX_SIDE))
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=80)
    return base64.b64encode(buf.getvalue()).decode()


class BadImage(Exception):
    """Файл фото не открывается как картинка."""


def _hash(conn, file_id: int, cache: dict, need_img: bool = False) -> dict | None:
    """Отпечаток фото (из базы или посчитать). need_img — картинка нужна Claude: cache[file_id], второй раз с Диска не качаем."""
    h = conn.execute("SELECT sha, dhash FROM photo_hashes WHERE file_id=%s", (file_id,)).fetchone()
    if h and (file_id in cache or not need_img):
        return h
    f = conn.execute("SELECT drive_id FROM files WHERE id=%s", (file_id,)).fetchone()
    if not f or not f["drive_id"]:
        return None
    data = load_bytes(f["drive_id"])   # Диск недоступен — ошибка наверх, проверка повторится
    try:
        img = _open(data)
    except Exception as ex:  # noqa: BLE001 — сам файл битый
        raise BadImage(str(ex)) from ex
    cache[file_id] = img
    if h:
        return h
    h = {"sha": hashlib.sha256(data).hexdigest(), "dhash": dhash(img)}
    conn.execute("INSERT INTO photo_hashes (file_id, sha, dhash) VALUES (%s,%s,%s) ON CONFLICT DO NOTHING", (file_id, h["sha"], h["dhash"]))
    return h


# ---------- какие фото у смены ----------

PHOTOS_SQL = """SELECT x.shift_id, x.file_id, x.role, x.wall FROM (
                  SELECT id AS shift_id, photo_before AS file_id, 'before' AS role, 1::smallint AS wall, 0 AS n FROM shifts WHERE photo_before IS NOT NULL
                  UNION ALL SELECT id, photo_after, 'after', 1::smallint, 1 FROM shifts WHERE photo_after IS NOT NULL
                  UNION ALL SELECT shift_id, file_id, coalesce(tag, 'extra'), wall, 2 + id FROM shift_photos) x"""   # ещё стены (HEAD 03.12): свои «до»/«после»


def shift_photos(conn, shift_id: int) -> list[dict]:
    return conn.execute(f"{PHOTOS_SQL} WHERE x.shift_id=%s ORDER BY x.n", (shift_id,)).fetchall()


def _dups(conn, s: dict, own: list[dict], hashes: dict) -> list[dict]:
    """Повторы: то же фото (файл или картинка) уже было в другой, более ранней смене — помечаем того, кто повторил, не оригинал. Вчерашнее «после» = сегодняшнее «до» на том же
    объекте — это нормально (стену снимают с того же места), такое не считаем."""
    out, seen = [], set()
    for ph in own:
        h = hashes.get(ph["file_id"])
        if not h:
            continue
        rows = conn.execute(
            f"""SELECT hh.file_id, hh.sha = %s AS exact, x.role, s.id AS sid, s.object_id, s.started_at, s.person_id, pe.full_name, o.title
                FROM photo_hashes hh JOIN ({PHOTOS_SQL}) x ON x.file_id = hh.file_id
                JOIN shifts s ON s.id = x.shift_id JOIN people pe ON pe.id = s.person_id JOIN objects o ON o.id = s.object_id
                WHERE s.id < %s AND s.status <> 'cancelled'
                  AND (hh.sha = %s OR bit_count((hh.dhash # %s)::bit(64)) <= %s)
                ORDER BY hh.sha = %s DESC, s.started_at LIMIT 5""",
            (h["sha"], s["id"], h["sha"], h["dhash"], NEAR, h["sha"])).fetchall()
        for r in rows:
            if r["object_id"] == s["object_id"] and "before" in (ph["role"], r["role"]) and ph["role"] != r["role"]:
                continue   # «после» одной смены ≈ «до» другой на том же объекте — так и должно быть
            if r["sid"] in seen:
                continue
            seen.add(r["sid"])
            who = "своей смены" if r["person_id"] == s["person_id"] else f"смены {r['full_name']}"
            day = r["started_at"].astimezone(_tz()).strftime("%d.%m")
            where = "" if r["object_id"] == s["object_id"] else f", {r['title']}"
            out.append({"code": "dup", "text": f"Фото {ROLE_RU[ph['role']]} {'совпадает' if r['exact'] else 'почти совпадает'} "
                                               f"с фото {who} {day}{where}"})
    # внутри смены: «до» и «после» — один и тот же файл
    b = next((hashes.get(p["file_id"]) for p in own if p["role"] == "before"), None)
    a = next((hashes.get(p["file_id"]) for p in own if p["role"] == "after"), None)
    if a and b and a["sha"] == b["sha"]:
        out.append({"code": "dup", "text": "«До» и «после» — одно и то же фото"})
    return out


def _tz():
    from zoneinfo import ZoneInfo
    return ZoneInfo("Asia/Almaty")


def _ref_photo(conn, s: dict) -> int | None:
    """Фото с прошлой смены этого объекта (не этого человека не обязательно) — для «тот же объект»."""
    r = conn.execute("""SELECT photo_after FROM shifts WHERE object_id=%s AND id<>%s AND photo_after IS NOT NULL
                          AND status IN ('submitted','approved') AND started_at < %s ORDER BY started_at DESC LIMIT 1""",
                     (s["object_id"], s["id"], s["started_at"])).fetchone()
    return r["photo_after"] if r else None


# ---------- Claude ----------

def _ask(s: dict, obj_title: str, imgs: list[tuple[str, object]], strict: bool = False) -> dict:
    from . import ai
    parts = []
    for label, img in imgs:
        parts.append({"type": "text", "text": label})
        parts.append({"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": _small_jpeg(img)}})
    stages = ", ".join(f"{k} {v.get('pct')}%" for k, v in (s.get("parts") or {}).items() if isinstance(v, dict) and v.get("pct"))
    about = [f"Объект: {obj_title}", f"Вид работы: {ZONE_RU.get(s['zone_code'], s['zone_code'])}",
             f"План на смену (писал утром): {s['plan'].strip()}" if s.get("plan") else "",
             f"Что сделал (пишет человек): {(s.get('work_done') or '').strip() or '—'}",
             f"Сделано, м² (пишет человек): {float(s['area_m2']):g}" if s.get("area_m2") else "Сделано, м²: не указано",
             f"Этапы смены: {stages}" if stages else "", "Смена внесена задним числом." if s.get("backfill") else ""]
    parts.append({"type": "text", "text": "\n".join(x for x in about if x) + "\nПроверь фото-отчёт этой смены."})
    r = ai.client(timeout=90).messages.create(
        model=ai.model("photo_strict" if strict else "photo"), max_tokens=3000 if strict else 1500,
        output_config={"effort": "medium" if strict else "low", "format": {"type": "json_schema", "schema": SCHEMA}},
        system=STRICT_SYSTEM if strict else SYSTEM, messages=[{"role": "user", "content": parts}])
    if r.stop_reason == "refusal":
        raise RuntimeError("refusal")
    return json.loads(next((b.text for b in r.content if b.type == "text"), "{}"))


def _flags_from(ans: dict, s: dict, has_before: bool) -> list[dict]:
    out = []
    if ans.get("photos_ok") is False:
        out.append({"code": "photo", "text": ans.get("photos_issue") or "Фото не похоже на снимок объекта"})
    if ans.get("same_place") == "no":
        out.append({"code": "place", "text": ans.get("place_note") or "Фото сняты в разных местах"})
    if ans.get("work_visible") == "no":
        out.append({"code": "work", "text": ans.get("work_note") or ("Между «до» и «после» нет разницы" if has_before else "Работы на фото не видно")})
    elif ans.get("matches_report") == "no":
        out.append({"code": "report", "text": ans.get("report_note") or "На фото не то, что написано в «что сделал»"})
    seen = float(ans.get("area_seen_m2") or 0)
    said = float(s.get("area_m2") or 0)
    if said and seen > 0 and ans.get("work_visible") != "no" and said >= seen * AREA_X and said - seen >= AREA_MIN:
        out.append({"code": "area", "text": f"Указано {said:g} м², на фото видно около {seen:g} м²"})
    for f in out:
        f["text"] = str(f["text"]).strip()[:160]
    return out


def _suspicious(ans: dict) -> bool:
    return ans.get("photos_ok") is False or "no" in (ans.get("same_place"), ans.get("work_visible"), ans.get("matches_report"))


def _for_claude(own: list[dict], cache: dict) -> list[dict]:
    """Фото для Claude: по стенам парами «до» → «после», потом доп. фото; не больше OWN_MAX. Пары стен — в первую очередь."""
    ok = [p for p in own if p["file_id"] in cache]
    walls = sorted({p["wall"] for p in ok if p.get("wall")})
    pairs = [p for w in walls for r in ("before", "after") for p in ok if p.get("wall") == w and p["role"] == r]
    rest = [p for p in ok if not p.get("wall")]
    return (pairs + rest)[:OWN_MAX]


def _label(p: dict, own: list[dict]) -> str:
    """Подпись фото для Claude: «Стена 2 — «до»» или «Доп. фото «после»»."""
    if p.get("wall"):
        many = len({x["wall"] for x in own if x.get("wall")}) > 1
        return f"{'Стена ' + str(p['wall']) if many else 'Стена'} — {ROLE_RU[p['role']]} этой смены:"
    return {"before": "Доп. фото «до» этой смены (детали, подготовка):", "after": "Доп. фото «после» этой смены (детали, процесс):"}.get(
        p["role"], "Доп. фото этой смены:")


# ---------- проход ----------

def check(conn, s: dict) -> dict:
    """Проверить одну смену: повторы (всегда) + Claude (если есть ключ). Возвращает {status, flags, model}."""
    own = shift_photos(conn, s["id"])
    if not own:
        return {"status": "warn", "flags": [{"code": "none", "text": "В смене нет ни одного фото"}], "model": None}
    flags = []
    if not any(p["role"] == "before" for p in own) and not s.get("backfill"):
        flags.append({"code": "photo", "text": "Нет фото «до»"})
    if not any(p["role"] in ("after", "extra") for p in own):
        flags.append({"code": "photo", "text": "Нет фото «после»"})
    cache, hashes = {}, {}
    for p in own:
        try:
            hashes[p["file_id"]] = _hash(conn, p["file_id"], cache, need_img=bool(settings.anthropic_key))
        except BadImage as ex:   # битый файл: Claude ниже тоже его не увидит
            print(f"photocheck {s['id']}: file {p['file_id']}: {ex}", file=sys.stderr)
            flags.append({"code": "photo", "text": f"Фото {ROLE_RU[p['role']]} не открывается"})
    flags += _dups(conn, s, own, hashes)
    from . import shiftvideo   # HEAD 03.12: видео «до/после» обязательно с этой смены
    flags += shiftvideo.flags(conn, s)
    model = None
    if settings.anthropic_key:
        from . import ai
        imgs = [(_label(p, own), cache[p["file_id"]]) for p in _for_claude(own, cache)]
        ref = _ref_photo(conn, s)
        if ref and imgs:
            try:
                if ref not in cache:
                    f = conn.execute("SELECT drive_id FROM files WHERE id=%s", (ref,)).fetchone()
                    cache[ref] = _open(load_bytes(f["drive_id"]))
                imgs.append(("Для сравнения места — фото «после» с прошлой смены на этом объекте (не этой смены):", cache[ref]))
            except Exception as ex:  # noqa: BLE001 — без сравнения с прошлым
                print(f"photocheck {s['id']}: ref {ref}: {ex}", file=sys.stderr)
        if imgs:
            title = (conn.execute("SELECT title FROM objects WHERE id=%s", (s["object_id"],)).fetchone() or {}).get("title") or ""
            model = ai.model("photo")
            ans = _ask(s, title, imgs)
            if _suspicious(ans):   # HEAD 05.12 «каждый раз ошибается»: нашла проблему — второе мнение сильнее, верим ему
                model = ai.model("photo_strict")
                ans = _ask(s, title, imgs, strict=True)
            flags += _flags_from(ans, s, any(p["role"] == "before" for p in own))
    return {"status": "warn" if flags else "ok", "flags": flags, "model": model}


DUE_SQL = """(c.shift_id IS NULL OR c.status='redo' OR (c.status='error' AND c.tries < 3)
              OR (c.status='running' AND c.started_at < now() - interval '15 minutes'))"""


def run(limit: int = PER_RUN) -> dict:
    """Проход таймера: свежие смены на объектах без проверки (или с новыми фото) + отпечатки старых фото."""
    done = {"ok": 0, "warn": 0, "error": 0, "hashed": backfill_hashes()}   # сначала отпечатки старых — повтор старого фото виден сразу
    with db.pool.connection() as conn:
        due = conn.execute(
            f"""SELECT s.id FROM shifts s LEFT JOIN shift_photo_checks c ON c.shift_id = s.id
                WHERE s.status = 'submitted' AND s.kind = 'work' AND s.object_id <> 0
                  AND coalesce(s.submitted_at, s.created_at) < now() - make_interval(mins => %s)
                  AND coalesce(s.submitted_at, s.created_at) > now() - make_interval(days => %s)
                  AND {DUE_SQL}
                ORDER BY coalesce(s.submitted_at, s.created_at) LIMIT %s""", (DELAY_MIN, MAX_AGE_DAYS, limit)).fetchall()
    for d in due:
        with db.pool.connection() as conn:
            claimed = conn.execute(
                f"""INSERT INTO shift_photo_checks (shift_id) VALUES (%s)
                    ON CONFLICT (shift_id) DO UPDATE SET status='running', started_at=now()
                    WHERE {DUE_SQL.replace('c.', 'shift_photo_checks.')} RETURNING shift_id""", (d["id"],)).fetchone()
            conn.commit()
            if not claimed:
                continue
            s = conn.execute("SELECT * FROM shifts WHERE id=%s", (d["id"],)).fetchone()
            try:
                r = check(conn, s)
                conn.execute("""UPDATE shift_photo_checks SET status=%s, flags=%s, model=%s, checked_at=now(), tries=tries+1
                                WHERE shift_id=%s""", (r["status"], Jsonb(r["flags"]), r["model"], s["id"]))
                conn.commit()
                done[r["status"]] += 1
            except Exception as ex:  # noqa: BLE001 — Диск или Claude недоступны: повторим в следующий проход (до 3 раз)
                conn.rollback()
                print(f"photocheck {s['id']}: {ex}", file=sys.stderr)
                conn.execute("UPDATE shift_photo_checks SET status='error', tries=tries+1, checked_at=now() WHERE shift_id=%s", (s["id"],))
                conn.commit()
                done["error"] += 1
    return done


def backfill_hashes(limit: int = HASH_BACKFILL) -> int:
    """Отпечатки фото уже сданных смен (за 45 дней) — чтобы повтор старого фото ловился с первого дня."""
    n = 0
    with db.pool.connection() as conn:
        rows = conn.execute(
            f"""SELECT DISTINCT x.file_id FROM ({PHOTOS_SQL}) x JOIN shifts s ON s.id = x.shift_id
                LEFT JOIN photo_hashes h ON h.file_id = x.file_id
                WHERE h.file_id IS NULL AND s.kind = 'work' AND s.object_id <> 0 AND s.status <> 'cancelled'
                  AND s.started_at > now() - interval '45 days' LIMIT %s""", (limit,)).fetchall()
        for r in rows:
            try:
                _hash(conn, r["file_id"], {})
                conn.commit()
                n += 1
            except Exception as ex:  # noqa: BLE001
                conn.rollback()
                print(f"photocheck hash {r['file_id']}: {ex}", file=sys.stderr)
    return n


def redo(conn, shift_id: int) -> None:
    """К смене догрузили фото — проверить заново (в следующий проход таймера)."""
    conn.execute("UPDATE shift_photo_checks SET status='redo' WHERE shift_id=%s AND status <> 'running'", (shift_id,))


def attach(conn, rows: list[dict]) -> None:
    """В «Ждут оценки»: x["photo_check"] = {status: ok|warn, flags: [текст]}; ещё не проверено — None."""
    ids = [r["id"] for r in rows]
    by = {}
    if ids:
        for c in conn.execute("SELECT shift_id, status, flags FROM shift_photo_checks WHERE shift_id = ANY(%s) AND status IN ('ok','warn')",
                              (ids,)).fetchall():
            by[c["shift_id"]] = {"status": c["status"], "flags": [f["text"] for f in c["flags"] or []],
                                 "codes": [f.get("code") for f in c["flags"] or []]}
    for r in rows:
        r["photo_check"] = by.get(r["id"])
