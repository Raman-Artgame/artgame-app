"""Кабинет таргетолога (HEAD 07.12: «креативы вообще не очень, нужно прям нормально продумать»; «да, как предлагаешь»).

Реклама запускается в Ads Manager по доступу таргетолога — полный конструктор рекламы в приложении не делаем.
Приложение отвечает за две вещи:
  1. ДО запуска: рекламная публикация (вид «Реклама») с брифом — аудитория, бюджет в день ($), дней, цель — идёт
     на обычное утверждение (HEAD или Алина). Перед этим ИИ-арт-директор разбирает креатив по Книге бренда и правилам
     рекламы: оценка 1–10, что сильное, что мешает, что поменять. Разбор видят и автор, и тот, кто утверждает.
  2. ПОСЛЕ запуска: таргетолог связывает утверждённый креатив с объявлениями Meta (ночной сбор, mkt_meta_ad_day).
     Объявление, которое тратит деньги и ни с чем утверждённым не связано, — «без утверждения»: подсвечивается HEAD.
Разбор — из котла ИИ маркетинга (~0,01 $ за креатив), в фоне (bgjob): экран не ждёт модель.
"""
import json
from datetime import date, datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException
from psycopg.types.json import Jsonb
from pydantic import BaseModel, Field

from . import ads, bgjob, db, mktbudget
from .work import active

router = APIRouter(prefix="/api")
AD_SEE_DAYS = 3          # объявление с расходом за последние 3 дня — «работает сейчас»

SCHEMA = {
    "type": "object",
    "properties": {
        "score": {"type": "integer"},
        "verdict": {"type": "string", "enum": ["запускать", "поправить", "не запускать"]},
        "strong": {"type": "string"},
        "issues": {"type": "array", "items": {"type": "string"}},
        "fix": {"type": "string"},
    },
    "required": ["score", "verdict", "strong", "issues", "fix"],
    "additionalProperties": False,
}


def _brand() -> str:
    from .brand_book import BOOK
    keep = ("who", "voice", "face", "frame", "slop")
    return "\n".join(f"— {c['title']}: {c['lead']} " + " ".join(c["rules"]) for c in BOOK if c["key"] in keep)


SYSTEM = """Ты арт-директор и медиабайер ARTGAME — студии ручной росписи стен в Казахстане. До запуска рекламы в Instagram/Facebook
ты разбираешь креатив таргетолога. Задача рекламы — переписка в WhatsApp/Direct от владельцев кафе, офисов, школ, квартир.
Будь строгим и конкретным, как опытный коллега: хороших креативов мало.

Правила бренда (Книга бренда ARTGAME):
{brand}

Правила рекламного креатива:
- Первая секунда / первый кадр цепляет: готовая стена «вау», контраст «до → после» или руки художника крупно. Логотип и текст-плашка первым кадром — плохо.
- Видно мастерство: настоящая готовая работа на объекте, ровный свет, без мусора. Эскиз, мокап, нейрокартинка вместо работы — нельзя.
- Один понятный оффер и один призыв: написать в WhatsApp/Direct. Цены и скидки — только если они есть в тексте брифа, ничего не выдумывай.
- Текста на картинке минимум, читается с телефона. Подпись короткая: что, где, сколько дней, призыв.
- Аудитория и бюджет разумны: узкая аудитория с маленьким бюджетом не обучится; бюджет в день меньше 5 $ — долго без данных.
- Цифры о компании — только из Книги бренда.

score — 1–10: 9–10 можно запускать как есть; 7–8 запускать после мелкой правки; 4–6 переделать главное; 1–3 не запускать.
verdict — «запускать» (8+), «поправить» (5–7), «не запускать» (≤4).
strong — одна фраза: что в креативе сильное.
issues — до 5 коротких пунктов: что мешает (по делу, без общих слов).
fix — 1–3 предложения: что конкретно поменять первым (кадр, первая секунда, текст, оффер, аудитория, бюджет)."""


def ask(images: list[str], text: str) -> dict:
    from . import ai
    content = [{"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": b}} for b in images[:4]]
    content.append({"type": "text", "text": text})
    r = ai.client(timeout=120).messages.create(
        model=ai.model("mktbeauty"), max_tokens=1200,
        output_config={"effort": "medium", "format": {"type": "json_schema", "schema": SCHEMA}},
        system=[{"type": "text", "text": SYSTEM.format(brand=_brand()), "cache_control": {"type": "ephemeral"}}],
        messages=[{"role": "user", "content": content}])
    if r.stop_reason == "refusal":
        raise RuntimeError("refusal")
    out = json.loads(next((b.text for b in r.content if b.type == "text"), "{}"))
    out["_usd"], out["_model"] = mktbudget.cost(r.model, r.usage), r.model
    return out


ASK = ask        # тесты подменяют


def _brief_text(r: dict) -> str:
    b = r.get("ad_brief") or {}
    parts = [f"Название: {r['title']}", f"Текст объявления: {r.get('caption') or '— нет —'}",
             f"Аудитория: {b.get('audience') or '— не указана —'}", f"Бюджет в день: {b.get('budget_day') or '—'} $",
             f"Дней: {b.get('days') or '—'}", f"Цель: {b.get('goal') or '—'}"]
    return "Разбери рекламный креатив.\n" + "\n".join(parts)


def review(post_id: int, by: int | None = None) -> dict:
    """ИИ-разбор креатива: кадры (до 4, превью с Диска) + текст + бриф. Пишется в mkt_posts.ad_review."""
    from .mediatag import THUMB, _jpeg
    with db.pool.connection() as conn:
        mktbudget.need(conn, "ad_review")
        r = conn.execute("SELECT * FROM mkt_posts WHERE id=%s AND kind='ad'", (post_id,)).fetchone()
        if not r:
            raise HTTPException(404, "нет такой рекламы")
        fs = conn.execute("SELECT id, drive_id, mime, size FROM files WHERE id = ANY(%s) AND drive_id IS NOT NULL", (list(r["file_ids"] or []),)).fetchall()
    imgs = []
    for f in fs[:4]:
        try:
            data = THUMB(f)
            j = _jpeg(data) if data else None
            if j:
                imgs.append(j)
        except Exception:  # noqa: BLE001 — превью не открылось: разбираем по остальному
            continue
    if not imgs and not (r["caption"] or "").strip():
        raise HTTPException(400, "добавь креатив (фото или видео) или текст — разбирать нечего")
    a = ASK(imgs, _brief_text(r) + ("" if imgs else "\n(Кадров нет — оцени только текст и бриф.)"))
    rev = {"score": max(1, min(10, int(a.get("score") or 1))), "verdict": a.get("verdict"), "strong": (a.get("strong") or "")[:300],
           "issues": [str(x)[:200] for x in (a.get("issues") or [])][:5], "fix": (a.get("fix") or "")[:600],
           "frames": len(imgs), "at": datetime.now(timezone.utc).isoformat()}
    with db.pool.connection() as conn:
        conn.execute("UPDATE mkt_posts SET ad_review=%s WHERE id=%s", (Jsonb(rev), post_id))
        mktbudget.record(conn, "ad_review", a.get("_usd", 0), by, a.get("_model"))
    return rev


def review_bg(post_id: int, by: int | None) -> dict:
    return bgjob.start(f"adrev:{post_id}", review, post_id, by)


@router.post("/mkt/posts/{post_id}/ad_review")
def ad_review(post_id: int, p: dict = Depends(active)):
    """«Разобрать креатив» — в фоне; результат приходит в публикацию (ad_review)."""
    ads._see(p)
    with db.pool.connection() as conn:
        if not conn.execute("SELECT 1 FROM mkt_posts WHERE id=%s AND kind='ad'", (post_id,)).fetchone():
            raise HTTPException(404, "нет такой рекламы")
    return review_bg(post_id, p["id"])


@router.get("/mkt/posts/{post_id}/ad_review")
def ad_review_state(post_id: int, p: dict = Depends(active)):
    ads._see(p)
    with db.pool.connection() as conn:
        r = conn.execute("SELECT ad_review FROM mkt_posts WHERE id=%s AND kind='ad'", (post_id,)).fetchone()
    if not r:
        raise HTTPException(404)
    j = bgjob.get(f"adrev:{post_id}")
    return {"review": r["ad_review"], "running": bgjob.running(j), "error": j.get("error") if j and j.get("status") == "error" else None}


# ---------- после запуска: связать с объявлениями Meta ----------
def live_ads(conn, today: date | None = None) -> list[dict]:
    """Объявления Meta с расходом за последние AD_SEE_DAYS дней и креатив, с которым связаны (утверждённый или нет)."""
    today = today or date.today()
    rows = conn.execute("""SELECT d.ad_id, max(d.ad_name) AS ad_name, max(d.campaign_name) AS campaign_name, max(d.adset_name) AS adset_name,
                                  sum(coalesce(d.spend_src, d.spend))::float AS spend, max(coalesce(d.currency_src, d.currency)) AS currency, max(d.day) AS last_day
                           FROM mkt_meta_ad_day d WHERE d.day >= %s GROUP BY d.ad_id HAVING sum(d.spend) > 0
                           ORDER BY sum(d.spend) DESC""", (today - timedelta(days=AD_SEE_DAYS),)).fetchall()
    linked = {}
    for x in conn.execute("""SELECT id, title, status, ad_ids FROM mkt_posts WHERE kind='ad' AND status<>'cancelled' AND cardinality(ad_ids) > 0""").fetchall():
        for a in x["ad_ids"]:
            linked[a] = x
    out = []
    for r in rows:
        c = linked.get(r["ad_id"])
        out.append({**r, "last_day": str(r["last_day"]), "post_id": c["id"] if c else None, "post_title": c["title"] if c else None,
                    "approved": bool(c and c["status"] in ("approved", "published"))})
    return out


@router.get("/mkt/ads/live")
def ads_live(p: dict = Depends(active)):
    """Что крутится в Meta сейчас и что из этого без утверждения (HEAD 07.12: «несогласованная кампания подсвечивается»)."""
    ads._see(p)
    with db.pool.connection() as conn:
        items = live_ads(conn)
        creatives = conn.execute("""SELECT id, title, status, plan_date, ad_ids FROM mkt_posts WHERE kind='ad' AND status IN ('approved','published')
                                    ORDER BY plan_date DESC NULLS LAST, id DESC LIMIT 40""").fetchall()
    return {"items": items, "unapproved": sum(1 for x in items if not x["approved"]), "creatives": creatives,
            "can_link": p["role_code"] == "head" or p.get("mkt_job") in ads.EDIT_JOBS}


class LinkIn(BaseModel):
    ad_ids: list[str] = Field(default_factory=list, max_length=50)


@router.post("/mkt/posts/{post_id}/ad_link")
def ad_link(post_id: int, b: LinkIn, p: dict = Depends(active)):
    """Таргетолог связывает утверждённый креатив с объявлениями Meta, которые запустил по нему."""
    ads._edit(p)
    ids = sorted({x.strip() for x in b.ad_ids if x.strip()})
    with db.pool.connection() as conn, conn.transaction():
        r = conn.execute("SELECT status FROM mkt_posts WHERE id=%s AND kind='ad' FOR UPDATE", (post_id,)).fetchone()
        if not r:
            raise HTTPException(404, "нет такой рекламы")
        if r["status"] not in ("approved", "published"):
            raise HTTPException(409, "связать можно только утверждённый креатив")
        conn.execute("UPDATE mkt_posts SET ad_ids = array(SELECT x FROM unnest(ad_ids) x WHERE NOT (x = ANY(%s))) WHERE kind='ad' AND id<>%s AND ad_ids && %s",
                     (ids, post_id, ids))     # одно объявление — один креатив
        conn.execute("UPDATE mkt_posts SET ad_ids=%s, updated_at=now() WHERE id=%s", (ids, post_id))
        db.audit(conn, p["id"], "mkt_ad_link", "mkt_posts", post_id, {"ad_ids": ids})
    return {"ok": True, "ad_ids": ids}


def unapproved_count() -> int:
    """Для пульта HEAD: сколько объявлений тратит деньги без утверждённого креатива."""
    with db.pool.connection() as conn:
        return sum(1 for x in live_ads(conn) if not x["approved"])


@router.get("/mkt/creatives")
def creatives(p: dict = Depends(active)):
    """Креативы таргета одним списком во вкладке «Реклама» (HEAD 24.12: «для таргета отдельную историю»).
    Это те же публикации вида «Реклама» (kind='ad') — второго учёта нет: статус утверждения, бриф, разбор ИИ и связь с
    объявлениями Meta остаются как были. По связанным объявлениям — расход, переписки и цена переписки за всё время."""
    ads._see(p)
    from .marketing import SQL, _out
    with db.pool.connection() as conn:
        rows = conn.execute(SQL + " WHERE m.kind='ad' AND m.status<>'cancelled' ORDER BY (m.status='pending') DESC, m.id DESC LIMIT 60").fetchall()
        items = []
        for r in rows:
            x = _out(conn, r)
            st = conn.execute("""SELECT sum(coalesce(spend_src, spend))::float AS spend, max(coalesce(currency_src, currency)) AS currency,
                                        sum(messages + leads)::int AS msgs, min(day) AS first_day, max(day) AS last_day
                                 FROM mkt_meta_ad_day WHERE ad_id = ANY(%s)""", (x["ad_ids"],)).fetchone() if x["ad_ids"] else None
            x["stats"] = ({**st, "cpl": round(st["spend"] / st["msgs"], 2) if st["msgs"] else None,
                           "first_day": str(st["first_day"]), "last_day": str(st["last_day"])} if st and st["spend"] is not None else None)
            items.append(x)
    return {"items": items, "can_new": p["role_code"] == "head" or p.get("mkt_job") in (None, "lead", "smm", "target")}


# Памятка «используем / не используем» у креативов (HEAD 24.12: «напоминания с бренд книги… нам прислали нейрослоп»).
# Только строки самой Книги бренда (brand_book.BOOK), своих правил нет: ищем их по началу текста — правка книги видна здесь сама.
MEMO = [   # (раздел, [используем], [не используем]); HEAD 24.12: главное в макетах — картинка, шрифты и композиция
    ("Картинка", [("who", "rule", "В кадре и в тексте сначала художники"), ("slop", "ok", "Ретушь, ресайз")],
     [("slop", "no", "ИИ-картинка, выданная за реальный объект"), ("zones", "red", "Чужие работы и ИИ под видом наших"),
      ("slop", "rule", "ИИ-фон для рекламы идёт только после"), ("slop", "no", "Золото, 3D-капли"), ("slop", "no", "Пластиковые лица")]),
    ("Шрифты", [("face", "p", "Compacta для заголовков")], []),
    ("Композиция", [("frame", "steps", "Один главный акцент"), ("frame", "steps", "Текст обложки в центре"),
                    ("frame", "steps", "Стикеры не закрывают работу"), ("frame", "ok", "Заголовок, рубрика, одна звезда"),
                    ("frame", "p", "Чистое: каталоги"), ("frame", "p", "Уличное: обложки рилс")],
     [("frame", "p", "Самая частая ошибка"), ("frame", "no", "Шесть стикеров"), ("slop", "no", "Карусель «5 причин выбрать нас»")]),
    ("Цвет и логотип", [("face", "p", "Чёрный, белый и малиновый есть в любом макете"), ("face", "rule", "Логотип только белый или чёрный"),
                        ("face", "rule", "Тени только жёсткие")],
     [("face", "no", "Радуга, фиолет"), ("face", "no", "Малиновый, повёрнутый")]),
    ("Текст", [("voice", "rule", "В каждом тексте есть хотя бы один факт"), ("who", "p", "10+ лет в профессии"), ("voice", "ok", "Художники, ручная роспись")],
     [("slop", "no", "В современном мире"), ("voice", "no", "Робо-печать, наклейка"), ("zones", "red", "Цены и сметы конкретных проектов"),
      ("zones", "red", "Музыка без лицензии в рекламе")]),
]


def brand_memo() -> dict:
    from .brand_book import BOOK
    by = {c["key"]: c for c in BOOK}

    def find(key, kind, start):
        c = by.get(key) or {}
        if kind == "rule":
            pool = c.get("rules", [])
        elif kind in ("red", "green", "yellow"):
            pool = [x for b in c.get("blocks", []) if b["t"] == "zone" and b["c"] == kind for x in b["x"]]
        elif kind == "steps":
            pool = [x for b in c.get("blocks", []) if b["t"] == "steps" for x in b["x"]]
        else:
            pool = [b["x"] for b in c.get("blocks", []) if b["t"] == kind and isinstance(b["x"], str)]
        return next((x for x in pool if x.startswith(start)), None)
    pick = lambda ms: [x for x in (find(*m) for m in ms) if x]  # noqa: E731
    return {"sections": [{"title": t, "use": pick(u), "avoid": pick(a)} for t, u, a in MEMO], "src": "Книга бренда ARTGAME"}


@router.get("/mkt/brand_memo")
def brand_memo_api(p: dict = Depends(active)):
    from .marketing import _mkt
    _mkt(p)
    return brand_memo()
