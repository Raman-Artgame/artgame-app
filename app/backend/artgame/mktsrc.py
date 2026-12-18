"""«Откуда заявки»: кодовые слова публикаций (HEAD 03.12.2026: «всё утверждаем»).

У публикации есть кодовое слово для призыва: «Хотите так же? Напишите «ЛОФТ»». Бот продаж каждые 2 минуты читает новые
диалоги Instagram и WhatsApp. Если в первых сообщениях клиента есть слово действующей публикации, заявка засчитывается ей
(mkt_lead_src), а в карточку лида или сделки Битрикса уходит комментарий в ленту «Пришёл с публикации …». Поля Битрикса
не меняем. В «Итогах» заявки по публикациям, рубрикам и столпам считаются сами, без ручного ввода.
Слово: 3–20 букв или цифр, одно на публикацию, одно и то же у двух живых публикаций — нельзя. Действует 90 дней.
"""
import re
from datetime import date, timedelta

from fastapi import APIRouter, Depends

from . import db
from .mktstats import _see
from .work import active

router = APIRouter(prefix="/api")
DAYS = 90
FIRST = 3                     # смотрим первые сообщения клиента: дальше слово может прозвучать случайно
WORD = re.compile(r"^[0-9A-Za-zА-Яа-яЁёӘәҒғҚқҢңӨөҰұҮүҺһІі-]{3,20}$")


def norm(code: str | None) -> str | None:
    c = (code or "").strip().strip("«»\"' ").upper()
    return c if c and WORD.match(c) else None


def active_codes(conn) -> list[dict]:
    return conn.execute("""SELECT id, title, code FROM mkt_posts WHERE code IS NOT NULL AND status<>'cancelled'
                           AND coalesce(published_at::date, plan_date, created_at::date) >= %s""",
                        (date.today() - timedelta(days=DAYS),)).fetchall()


def find(texts: list[str], codes: list[dict]) -> dict | None:
    low = " ".join(texts[:FIRST]).upper().replace("Ё", "Е")
    for c in sorted(codes, key=lambda x: -len(x["code"])):
        w = c["code"].upper().replace("Ё", "Е")
        if re.search(rf"(?<![0-9A-ZА-ЯӘҒҚҢӨҰҮҺІ]){re.escape(w)}(?![0-9A-ZА-ЯӘҒҚҢӨҰҮҺІ])", low):
            return c
    return None


def attribute(conn, d: dict, msgs: list, channel: str, note=None) -> dict | None:
    """Вызывает бот продаж для каждого диалога. Один раз на лид/сделку."""
    if conn.execute("SELECT 1 FROM mkt_lead_src WHERE entity=%s AND entity_id=%s", (d["entity"], d["eid"])).fetchone():
        return None
    texts = [m["text"] for m in msgs if m["who"] == "client" and m.get("text")]
    if not texts:
        return None
    c = find(texts, active_codes(conn))
    if not c:
        return None
    r = conn.execute("""INSERT INTO mkt_lead_src (entity, entity_id, post_id, code, channel, session_id) VALUES (%s,%s,%s,%s,%s,%s)
                        ON CONFLICT DO NOTHING RETURNING post_id""", (d["entity"], d["eid"], c["id"], c["code"], channel, d.get("sid"))).fetchone()
    if r:
        try:
            from . import mktnotify
            mktnotify.on_lead(c["id"], c["code"], channel)
        except Exception as ex:  # noqa: BLE001
            print("mktsrc notify:", str(ex)[:120])
    if r and note:
        note(d["entity"], d["eid"], f"Откуда: публикация «{c['title']}», кодовое слово «{c['code']}» ({channel or 'чат'}). Отметило приложение.")
    return c if r else None


def counts(conn, post_ids: list[int]) -> dict:
    if not post_ids:
        return {}
    return {r["post_id"]: r["n"] for r in conn.execute(
        "SELECT post_id, count(*) AS n FROM mkt_lead_src WHERE post_id = ANY(%s) GROUP BY 1", (post_ids,))}


@router.get("/mkt/leadsrc")
def leadsrc(days: int = 30, p: dict = Depends(active)):
    """Заявки по кодовым словам за период: какие публикации и каналы приводят клиентов."""
    _see(p)
    days = max(7, min(days, 180))
    with db.pool.connection() as conn:
        rows = conn.execute("""SELECT m.id, m.title, m.code, m.kind, rb.title AS rubric, coalesce(m.pillar, rb.pillar) AS pillar,
                                      count(*) AS leads, count(*) FILTER (WHERE s.entity='deal') AS deals,
                                      count(*) FILTER (WHERE s.channel='instagram') AS ig, count(*) FILTER (WHERE s.channel='whatsapp') AS wa,
                                      max(s.at) AS last_at
                               FROM mkt_lead_src s JOIN mkt_posts m ON m.id=s.post_id LEFT JOIN mkt_rubrics rb ON rb.id=m.rubric_id
                               WHERE s.at >= now() - make_interval(days => %s)
                               GROUP BY m.id, rb.title, rb.pillar ORDER BY leads DESC, last_at DESC""", (days,)).fetchall()
        live = len(active_codes(conn))
    return {"items": rows, "total": sum(r["leads"] for r in rows), "codes": live, "days": days}
