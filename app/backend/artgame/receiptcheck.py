"""Проверка чеков расходов (HEAD 05.12.2026: «бот, который будет проверять все чеки и суммы, что ребята написали,
и то, что не является чеком, помечать»; «такси — много катаются, нужен лимит»).

По образцу проверки фото смен (photocheck): ничего не блокирует и не отклоняет сам — у траты в «Проверке» и в расшифровке
«К выплате в понедельник» ⚠ с причиной, решает HEAD.

Что проверяем:
1. Это чек: квитанция, чек магазина, скрин оплаты такси/доставки, квитанция Kaspi. Скрин переписки, фото товара, фото без суммы — ⚠.
2. Сумма на чеке = сумма, которую вписал человек.
3. Дата на чеке — тот же день, что и трата (±2 дня; на скрине такси часто только время — тогда не сверяем).
4. Вид чека подходит к статье: такси/доставка ↔ чек такси или доставки, материалы ↔ чек магазина.
5. Тот же чек уже был в другой трате (тот же файл или та же картинка с той же суммой) — без Claude.
6. Такси (свои деньги): за день больше лимита taxi.day_max из «Значений» и такси в день без смены — без Claude.
   HEAD 05.12: лимит «продумаем на днях» — пока ключа taxi.day_max в «Значениях» нет, п. 6 выключен.

Claude: ai.model("receipt") — Haiku; нашла проблему — второе мнение ai.model("receipt_strict") (Sonnet), верим ему
(как фото смен после «каждый раз ошибается», HEAD 05.12). Запускает таймер уведомлений (notify, раз в 15 мин).
"""
import base64
import hashlib
import io
import json
import sys
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from psycopg.types.json import Jsonb

from . import constants, db
from .config import settings

TZ = ZoneInfo("Asia/Almaty")
MAX_AGE_DAYS = 30       # старые траты не гоняем
PER_RUN = 30            # трат за один проход таймера
NEAR = 4                # из 64 бит: та же картинка (пересжатие, скриншот того же чека)
DAY_SLACK = 2           # дата чека может отличаться от даты траты на столько дней (внесли на следующий день)
MAX_SIDE = 1600         # чек — мелкий текст: побольше, чем фото смен
LIMIT_KEY = "taxi.day_max"   # лимит такси за свои деньги в день на человека, ₸ (HEAD 05.12); нет ключа — лимита нет
TAXI = "transport"
SHIFT_ZONES = ("mural", "print")   # у кого есть смены: художники, саппорты, печать — для «такси без смены»

# статья траты → какие виды чека ей подходят; статьи не из списка не сверяем
FIT = {"transport": {"taxi", "delivery"},
       "paint": {"shop"}, "brushes": {"shop"}, "varnish": {"shop"}, "tape": {"shop"}, "primer": {"shop"},
       "solvent": {"shop"}, "ink": {"shop"}, "purchase": {"shop"}, "lodging": {"lodging"}}
KIND_RU = {"taxi": "чек такси", "delivery": "чек доставки", "shop": "чек магазина", "fuel": "чек заправки",
           "lodging": "чек проживания", "transfer": "перевод", "other": "чек"}

SCHEMA = {
    "type": "object",
    "properties": {
        "is_receipt": {"type": "string", "enum": ["yes", "no", "unclear"],
                       "description": "yes — документ об оплате: кассовый или товарный чек, квитанция, скрин оплаченной поездки такси или доставки, "
                                      "квитанция Kaspi/банка об оплате или переводе. no — не чек: переписка, фото товара, фото места, баланс карты, корзина без оплаты"},
        "what": {"type": "string", "description": "что на картинке, 2–6 слов (например «чек Яндекс Go», «переписка в WhatsApp»)"},
        "amount": {"type": "number", "description": "итоговая оплаченная сумма в тенге; 0 — не видно или не чек"},
        "date": {"type": "string", "description": "дата оплаты YYYY-MM-DD, если видна на чеке; иначе пусто"},
        "kind": {"type": "string", "enum": ["taxi", "delivery", "shop", "fuel", "lodging", "transfer", "other"],
                 "description": "вид чека: такси, доставка/курьер/грузовое такси, магазин (товары, материалы), заправка, проживание, перевод, другое"},
    },
    "required": ["is_receipt", "what", "amount", "date", "kind"],
    "additionalProperties": False,
}

SYSTEM = ("Ты помогаешь бухгалтеру студии росписи стен ARTGAME (Казахстан) проверять чеки расходов сотрудников. "
          "Тебе дают картинку или PDF, который сотрудник приложил к трате, и что он вписал. Прочитай с чека итоговую сумму "
          "(«Итого», «К оплате», стоимость поездки — не скидку, не баланс, не чаевые отдельно), дату и вид покупки. "
          "Тенге пишут «₸», «тг», «KZT». Скрин приложения такси или доставки с ценой поездки — это чек. Квитанция Kaspi о переводе "
          "или оплате — тоже чек (kind=transfer, если не видно, за что). Скрин переписки, фото товара, фото без суммы — не чек. "
          "Не уверен — unclear и сумма 0. Дату пиши только если она напечатана на чеке; только время — пусто.")

STRICT_SYSTEM = SYSTEM + ("\nТебя зовут вторым мнением: первая проверка нашла расхождение. Прочитай чек внимательно сам. "
                          "Ложные предупреждения обижают сотрудников: is_receipt=no — только если это явно не документ об оплате.")


def _today() -> date:
    return datetime.now(TZ).date()


def _day(e: dict) -> date:
    return e["created_at"].astimezone(TZ).date()


def _money(x: float) -> str:
    return f"{x:,.0f}".replace(",", " ") + " ₸"


# ---------- файл чека ----------

def load_bytes(drive_id: str) -> bytes:
    """Чек с Диска целиком. Тесты подменяют."""
    from . import drive
    return b"".join(drive.Drive().stream(drive_id))


def _image(data: bytes):
    from PIL import Image, ImageOps
    img = Image.open(io.BytesIO(data))
    return ImageOps.exif_transpose(img).convert("RGB")


def _jpeg_b64(img) -> str:
    im = img.copy()
    im.thumbnail((MAX_SIDE, MAX_SIDE))
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=85)
    return base64.b64encode(buf.getvalue()).decode()


def _prints(data: bytes, mime: str) -> tuple[str, int | None, object]:
    """sha файла, отпечаток картинки (PDF — нет) и сама картинка для Claude."""
    sha = hashlib.sha256(data).hexdigest()
    if not (mime or "").startswith("image/"):
        return sha, None, None
    from .photocheck import dhash
    try:
        img = _image(data)
    except Exception:  # noqa: BLE001 — битый файл: Claude не покажем, флаг ниже
        return sha, None, None
    return sha, dhash(img), img


# ---------- без Claude ----------

def _dups(conn, e: dict, sha: str, dh: int | None) -> list[dict]:
    """Тот же чек в другой, более ранней трате: тот же файл — всегда; та же картинка — только при той же сумме
    (скрины одного приложения такси похожи друг на друга). Помечаем того, кто внёс позже."""
    rows = conn.execute(
        """SELECT c.expense_id, x.created_at, x.amount, pe.full_name, x.person_id, c.sha = %s AS exact
           FROM expense_receipt_checks c JOIN expenses x ON x.id = c.expense_id JOIN people pe ON pe.id = x.person_id
           WHERE c.expense_id < %s AND x.status <> 'cancelled' AND x.receipt_file_id IS DISTINCT FROM %s
             AND (c.sha = %s OR (%s::bigint IS NOT NULL AND c.dhash IS NOT NULL AND x.amount = %s
                                 AND bit_count((c.dhash # %s::bigint)::bit(64)) <= %s))
           ORDER BY c.sha = %s DESC, c.expense_id LIMIT 3""",
        (sha, e["id"], e["receipt_file_id"], sha, dh, e["amount"], dh, NEAR, sha)).fetchall()
    out = []
    for r in rows:
        who = "своей траты" if r["person_id"] == e["person_id"] else f"траты {r['full_name']}"
        out.append({"code": "dup", "text": f"Этот чек уже был: {'тот же файл' if r['exact'] else 'та же картинка'} у {who} "
                                           f"{r['created_at'].astimezone(TZ):%d.%m} на {_money(float(r['amount']))}"})
    return out


def taxi_day(conn, person_id: int, day: date, skip: int | None = None) -> float:
    """Такси за свои деньги за день у человека: живые траты (на проверке и принятые)."""
    t0 = datetime(day.year, day.month, day.day, tzinfo=TZ)
    return float(conn.execute(
        """SELECT coalesce(sum(amount), 0) AS s FROM expenses WHERE person_id=%s AND category=%s AND paid_by='own'
             AND status IN ('submitted','approved') AND created_at >= %s AND created_at < %s AND id IS DISTINCT FROM %s""",
        (person_id, TAXI, t0, t0 + timedelta(days=1), skip)).fetchone()["s"])


def day_limit(conn) -> float:
    return float(constants.latest(conn).get(LIMIT_KEY) or 0)


def _taxi(conn, e: dict) -> list[dict]:
    if e["category"] != TAXI or e["paid_by"] != "own":
        return []
    limit = day_limit(conn)
    if not limit:   # HEAD 05.12: лимит такси — «продумаем на днях»; пока ключа нет, правила такси спят
        return []
    out, day = [], _day(e)
    total = taxi_day(conn, e["person_id"], day)
    if total > limit:
        out.append({"code": "limit", "text": f"Такси за {day:%d.%m}: {_money(total)} при лимите {_money(limit)} в день — нужно «да» HEAD"})
    if e["zone_code"] in SHIFT_ZONES:
        t0 = datetime(day.year, day.month, day.day, tzinfo=TZ)
        had = conn.execute("""SELECT 1 FROM shifts WHERE person_id=%s AND status <> 'cancelled'
                                AND started_at < %s AND coalesce(ended_at, started_at) >= %s LIMIT 1""",
                           (e["person_id"], t0 + timedelta(days=1), t0)).fetchone()
        if not had:
            out.append({"code": "noshift", "text": f"Такси {day:%d.%m}, а смены в этот день нет"})
    return out


# ---------- Claude ----------

def _ask(e: dict, cat_title: str, part: dict, strict: bool = False) -> dict:
    from . import ai
    about = (f"Сотрудник вписал: {_money(float(e['amount']))}, статья «{cat_title}», дата траты {_day(e):%Y-%m-%d}"
             + (" (внесена задним числом)" if e.get("backfill") else "") + f". Комментарий: {(e.get('note') or '—').strip()}\n"
             "Прочитай чек.")
    r = ai.client(timeout=90).messages.create(
        model=ai.model("receipt_strict" if strict else "receipt"), max_tokens=2000 if strict else 800,
        output_config={"effort": "medium" if strict else "low", "format": {"type": "json_schema", "schema": SCHEMA}},
        system=STRICT_SYSTEM if strict else SYSTEM,
        messages=[{"role": "user", "content": [part, {"type": "text", "text": about}]}])
    if r.stop_reason == "refusal":
        raise RuntimeError("refusal")
    return json.loads(next((b.text for b in r.content if b.type == "text"), "{}"))


def _flags_from(ans: dict, e: dict, cat_title: str) -> list[dict]:
    out = []
    if ans.get("is_receipt") == "no":
        return [{"code": "notreceipt", "text": f"Не чек: {(ans.get('what') or 'не документ об оплате').strip()[:80]}"}]
    said, seen = float(e["amount"]), float(ans.get("amount") or 0)
    if seen > 0 and abs(seen - said) > max(10.0, said * 0.02):
        out.append({"code": "amount", "text": f"На чеке {_money(seen)}, вписано {_money(said)}"})
    try:
        d = date.fromisoformat((ans.get("date") or "").strip()[:10])
    except ValueError:
        d = None
    if d and abs((d - _day(e)).days) > DAY_SLACK:
        out.append({"code": "date", "text": f"Дата на чеке {d:%d.%m.%Y}, трата за {_day(e):%d.%m.%Y}"})
    fit = FIT.get(e["category"])
    kind = ans.get("kind")
    if fit and ans.get("is_receipt") == "yes" and kind in KIND_RU and kind not in ("transfer", "other") and kind not in fit:
        out.append({"code": "category", "text": f"На фото {KIND_RU[kind]}, а статья «{cat_title}»"})
    return out


def _part(img, data: bytes, mime: str) -> dict | None:
    if img is not None:
        return {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": _jpeg_b64(img)}}
    if mime == "application/pdf":
        return {"type": "document", "source": {"type": "base64", "media_type": "application/pdf", "data": base64.b64encode(data).decode()}}
    return None


# ---------- проход ----------

def check(conn, e: dict) -> dict:
    """Проверить одну трату. Возвращает {status, flags, model, seen, sha, dhash}."""
    flags, model, seen, sha, dh = [], None, None, None, None
    f = conn.execute("SELECT drive_id, mime FROM files WHERE id=%s", (e["receipt_file_id"],)).fetchone() if e["receipt_file_id"] else None
    if not f or not f["drive_id"]:
        flags.append({"code": "none", "text": "Нет чека"})
    else:
        data = load_bytes(f["drive_id"])   # Диск недоступен — ошибка наверх, проверка повторится
        sha, dh, img = _prints(data, f["mime"])
        flags += _dups(conn, e, sha, dh)
        part = _part(img, data, f["mime"])
        if part is None:
            flags.append({"code": "notreceipt", "text": "Файл чека не открывается"})
        elif settings.anthropic_key:
            from . import ai
            cat = (conn.execute("SELECT title FROM expense_categories WHERE code=%s", (e["category"],)).fetchone() or {}).get("title") or e["category"]
            model = ai.model("receipt")
            ans = _ask(e, cat, part)
            got = _flags_from(ans, e, cat)
            if got:   # нашла проблему — второе мнение сильнее, верим ему
                model = ai.model("receipt_strict")
                ans = _ask(e, cat, part, strict=True)
                got = _flags_from(ans, e, cat)
            flags += got
            seen = {k: ans.get(k) for k in ("is_receipt", "what", "amount", "date", "kind")}
    flags += _taxi(conn, e)
    for x in flags:
        x["text"] = str(x["text"]).strip()[:160]
    return {"status": "warn" if flags else "ok", "flags": flags, "model": model, "seen": seen, "sha": sha, "dhash": dh}


DUE_SQL = """(c.expense_id IS NULL OR c.status='redo' OR (c.status='error' AND c.tries < 3)
              OR (c.status='running' AND c.started_at < now() - interval '15 minutes'))"""


def run(limit: int = PER_RUN) -> dict:
    """Проход таймера: свежие траты на проверке или к выплате, ещё не проверенные (или с новым чеком)."""
    done = {"ok": 0, "warn": 0, "error": 0}
    with db.pool.connection() as conn:
        due = conn.execute(
            f"""SELECT e.id FROM expenses e LEFT JOIN expense_receipt_checks c ON c.expense_id = e.id
                WHERE (e.status = 'submitted' OR (e.status = 'approved' AND e.paid_by = 'own' AND e.payout_status = 'to_pay'))
                  AND e.created_at > now() - make_interval(days => %s)
                  AND (e.checked_by IS NULL OR e.checked_by <> e.person_id)   -- трата HEAD (сама принята) — не гоняем
                  AND {DUE_SQL}
                ORDER BY e.id LIMIT %s   -- по порядку: оригинал чека раньше повтора""", (MAX_AGE_DAYS, limit)).fetchall()
    for d in due:
        with db.pool.connection() as conn:
            claimed = conn.execute(
                f"""INSERT INTO expense_receipt_checks (expense_id) VALUES (%s)
                    ON CONFLICT (expense_id) DO UPDATE SET status='running', started_at=now()
                    WHERE {DUE_SQL.replace('c.', 'expense_receipt_checks.')} RETURNING expense_id""", (d["id"],)).fetchone()
            conn.commit()
            if not claimed:
                continue
            e = conn.execute("SELECT * FROM expenses WHERE id=%s", (d["id"],)).fetchone()
            try:
                r = check(conn, e)
                conn.execute("""UPDATE expense_receipt_checks SET status=%s, flags=%s, model=%s, seen=%s, sha=%s, dhash=%s,
                                  checked_at=now(), tries=tries+1 WHERE expense_id=%s""",
                             (r["status"], Jsonb(r["flags"]), r["model"], Jsonb(r["seen"]) if r["seen"] else None, r["sha"], r["dhash"], e["id"]))
                conn.commit()
                done[r["status"]] += 1
            except Exception as ex:  # noqa: BLE001 — Диск или Claude недоступны: повторим в следующий проход (до 3 раз)
                conn.rollback()
                print(f"receiptcheck {e['id']}: {ex}", file=sys.stderr)
                conn.execute("UPDATE expense_receipt_checks SET status='error', tries=tries+1, checked_at=now() WHERE expense_id=%s", (e["id"],))
                conn.commit()
                done["error"] += 1
    return done


def redo(conn, expense_id: int) -> None:
    """К трате приложили новый чек — проверить заново (в следующий проход таймера)."""
    conn.execute("UPDATE expense_receipt_checks SET status='redo' WHERE expense_id=%s AND status <> 'running'", (expense_id,))


def attach(conn, rows: list[dict]) -> None:
    """x["receipt_check"] = {status: ok|warn, flags: [текст]}. Ещё не проверено — лимит такси и «без смены» сразу (без Claude),
    чтобы HEAD не утвердил сверх лимита, пока таймер не дошёл; иначе None."""
    ids = [r["id"] for r in rows]
    by = {}
    if ids:
        for c in conn.execute("SELECT expense_id, status, flags FROM expense_receipt_checks WHERE expense_id = ANY(%s) AND status IN ('ok','warn')",
                              (ids,)).fetchall():
            by[c["expense_id"]] = {"status": c["status"], "flags": [f["text"] for f in c["flags"] or []]}
    for r in rows:
        r["receipt_check"] = by.get(r["id"])
        if r["receipt_check"] is None and r.get("category") == TAXI and r.get("created_at"):
            now = [f["text"] for f in _taxi(conn, r)]
            r["receipt_check"] = {"status": "warn", "flags": now, "early": True} if now else None


def taxi_left(conn, person_id: int, day: date | None = None) -> dict | None:
    """Для формы траты: лимит такси на день и сколько уже потрачено (нет лимита — None)."""
    limit = day_limit(conn)
    if not limit:
        return None
    spent = taxi_day(conn, person_id, day or _today())
    return {"limit": limit, "spent": spent, "left": max(0.0, limit - spent)}

