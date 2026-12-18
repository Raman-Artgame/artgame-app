"""Агент трендовых идей для съёмок (HEAD 03.12.2026).

HEAD: «нужно закинуть агента, который будет собирать реально трендовые идеи для съёмок… с референсами или ссылками на
инстаграм… не только по арт истории, а в целом стильное и кайфовое… на нормальных моделях, чтобы шлак не снимали…
изучить наши файлы бренда, чтобы не было больших расхождений… и чтобы всё было интерактивно».

Как работает (раз в неделю, таймер artgame-trends@, и по кнопке «Собрать сейчас»):
  1) Instagram через Meta (токен META_TOKEN, только чтение): топ-посты по хэштегам (ig_hashtag_search → top_media,
     лимит Meta — 30 разных хэштегов за 7 дней) и свежие посты аккаунтов брендов с сильной подачей (business_discovery).
     Посты, которые уже были, второй раз не берём (mkt_trend_posts).
  2) Opus (ai.model.trend_pick; HEAD 03.12: «тренды и сценарии на опусе») отбирает из 40 самых живых постов те, что можно снять у нас и что не шаблон.
  3) Opus (ai.model.trend_idea) с выжимкой Книги бренда пишет идеи-карточки: тренд → как по-нашему → сценарий → рубрика.
  4) Карточки в «Идеях»: 👍 / 👎 с причиной / «В идеи». Лайки и причины 👎 уходят в следующую подборку.
Хэштеги, аккаунты и число идей в неделю HEAD меняет в «⚙ Настройки агента». Стоимость — около 0,5–0,8 $ за подборку.
"""
import json
import threading
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from . import db, meta, mktbudget
from .marketing import IDEA_JOBS, _job, _mkt
from .mktgen import BRAND, as_text
from .work import active

router = APIRouter(prefix="/api")

# по умолчанию: шире арта — интерьер, процесс, креативные рилс, бренды с подачей (HEAD 03.12). HEAD правит в приложении.
DEFAULT = {
    "hashtags": ["muralart", "streetart", "interiordesign", "artprocess", "creativereels",
                 "behindthescenes", "satisfyingart", "walldecor", "designinspiration", "reelsideas"],
    "accounts": ["aesop", "gentlemonster", "jacquemus", "ikea", "nike", "spotify", "dezeen", "designboom",
                 "architecturaldigest", "itsnicethat", "colossal", "hypebeast", "kinfolk", "loewe", "apple"],
    "per_week": 8,
}
POOL = 40          # сколько самых живых постов показываем Haiku
_RUN = threading.Lock()

PICK_SCHEMA = {
    "type": "object",
    "properties": {"picks": {"type": "array", "items": {
        "type": "object",
        "properties": {"n": {"type": "integer"}, "why": {"type": "string"}},
        "required": ["n", "why"], "additionalProperties": False}}},
    "required": ["picks"], "additionalProperties": False,
}
PICK_SYSTEM = """Ты отбираешь референсы для съёмок ARTGAME — команды художников, которые расписывают стены и пишут картины.
Тебе дают список постов Instagram (номер, источник, тип, подпись, лайки, комментарии). Выбери до 15 постов, у которых есть
приём, который можно снять у нас: подача, монтаж, ракурс, звук, сюжет, формат, юмор — не обязательно про искусство,
подходит интерьер, лайфстайл, бренды с сильной подачей. Не бери: рекламу в лоб, мемы без приёма, ИИ-картинки,
то, что нельзя снять на телефон нашей командой, и всё, что противоречит бренду (нейрослоп, кринж, демпинг).
Ответ — JSON: picks: [{n: номер поста, why: одна фраза — какой приём берём}]."""

IDEA_SCHEMA = {
    "type": "object",
    "properties": {"ideas": {"type": "array", "items": {
        "type": "object",
        "properties": {
            "ref": {"type": "integer"}, "title": {"type": "string"}, "trend": {"type": "string"}, "adapt": {"type": "string"},
            "hook": {"type": "string"}, "shots": {"type": "array", "items": {"type": "string"}}, "on_screen": {"type": "string"},
            "sound": {"type": "string"}, "cta": {"type": "string"}, "tips": {"type": "string"},
            "pillar": {"type": "string", "enum": ["Работы", "Экспертность", "Закулисье", "Продажа", "Вовлечение"]},
            "series": {"type": "string"}, "why": {"type": "string"}},
        "required": ["ref", "title", "trend", "adapt", "hook", "shots", "on_screen", "sound", "cta", "tips", "pillar", "series", "why"],
        "additionalProperties": False}}},
    "required": ["ideas"], "additionalProperties": False,
}
IDEA_SYSTEM = """Ты креативный продюсер ARTGAME. Из отобранных референсов Instagram сделай идеи для съёмок нашей командой.
Планка — стильно и «кайфово», уровень брендов с сильной подачей. Берём приём из референса (подачу, ритм, ракурс, звук,
сюжет), а не копируем ролик. Каждая идея проходит тест публикации из Книги бренда ниже; слабую или шаблонную — не пиши.
Идеи разные: по разным референсам, столпам и рубрикам; нужны и простые (снять за час), и смелые.
Правила: никаких цен, скидок и обещаний сроков; не выдумывай факты про объекты (если нужен факт — «[м², дни]»);
фразы нейрослопа запрещены; текст в кадре короткий; казахская рубрика — реплики на казахском с переводом в скобках.
Ответ — JSON: ideas: [{ref: номер референса, title (до 60 знаков), trend (что за приём в референсе, 1 фраза),
adapt (как сделать по-нашему, 1–2 фразы), hook (первые 2–3 с), shots (4–7 кадров «0–3 с: …»), on_screen, sound, cta,
tips (2–3 совета снимающему), pillar (столп), series (название рубрики из списка), why (почему узнаётся как ARTGAME)}].

КНИГА БРЕНДА (выжимка):
""" + BRAND


# ---------- настройки и состояние ----------
def _get(conn, key: str, dflt):
    r = conn.execute("SELECT value FROM mkt_settings WHERE key=%s", (key,)).fetchone()
    try:
        return json.loads(r["value"]) if r else dflt
    except ValueError:
        return dflt


def _put(conn, key: str, val):
    conn.execute("""INSERT INTO mkt_settings (key, value) VALUES (%s, %s)
                    ON CONFLICT (key) DO UPDATE SET value=EXCLUDED.value""", (key, json.dumps(val, ensure_ascii=False)))


def cfg(conn) -> dict:
    c = {**DEFAULT, **(_get(conn, "trend_cfg", {}) or {})}
    c["per_week"] = max(3, min(int(c.get("per_week") or 8), 15))
    return c


# ---------- 1) Instagram ----------
def _post(m: dict, source: str, followers: int | None = None) -> dict | None:
    if not m.get("permalink"):
        return None
    return {"permalink": m["permalink"], "source": source, "caption": (m.get("caption") or "")[:600],
            "media_type": m.get("media_type"), "likes": m.get("like_count"), "comments": m.get("comments_count"),
            "followers": followers, "posted_at": m.get("timestamp")}


FIELDS = "id,caption,media_type,permalink,like_count,comments_count,timestamp"


NO_TAGS = "Поиск по хэштегам Instagram откроется после проверки Meta; пока идеи собираются из аккаунтов"


def collect(conn, c: dict, errors: list) -> list[dict]:
    """Посты из Instagram. Каждый источник отдельно: не ответил один — остальные идут дальше."""
    ig = meta.ig_account()
    if not ig:
        raise meta.MetaError("Meta не нашла Instagram-аккаунт ARTGAME")
    uid, out = ig["id"], []
    tags = _get(conn, "trend_tag_ids", {}) or {}
    bad = []
    for t in c["hashtags"][:30]:
        try:
            if t not in tags:
                d = meta.get("ig_hashtag_search", {"user_id": uid, "q": t})
                tags[t] = (d.get("data") or [{}])[0].get("id")
            if tags[t]:
                for m in meta.get(f"{tags[t]}/top_media", {"user_id": uid, "fields": FIELDS, "limit": 25}).get("data") or []:
                    out.append(_post(m, f"#{t}"))
        except meta.MetaError as e:
            if "Public Content Access" in str(e) or "(#10)" in str(e):    # HEAD 07.12: сырые ошибки Meta — непонятно
                errors.append(NO_TAGS)
                break
            errors.append(f"#{t}: {e}")
    _put(conn, "trend_tag_ids", tags)
    for a in c["accounts"]:
        try:
            q = f"business_discovery.username({a}){{followers_count,media.limit(12){{{FIELDS}}}}}"
            bd = meta.get(uid, {"fields": q}).get("business_discovery") or {}
            for m in (bd.get("media") or {}).get("data") or []:
                out.append(_post(m, f"@{a}", bd.get("followers_count")))
        except meta.MetaError:
            bad.append("@" + a)
    if bad:
        errors.append("Не открылись аккаунты (не бизнес-аккаунт или нет такого): " + ", ".join(bad))
    return [p for p in out if p]


def score(p: dict) -> float:
    eng = (p.get("likes") or 0) + 3 * (p.get("comments") or 0)
    if p.get("followers"):
        return eng / max(p["followers"], 1000) * 100000     # аккаунт: живость относительно подписчиков
    return float(eng)


def fresh(conn, posts: list[dict]) -> list[dict]:
    """Новые посты (без повторов), по живости внутри источника — чтобы большой аккаунт не забил всё."""
    seen = {r["permalink"] for r in conn.execute("SELECT permalink FROM mkt_trend_posts WHERE permalink = ANY(%s)",
                                                    ([p["permalink"] for p in posts],))}
    uniq, by = {}, {}
    for p in posts:
        if p["permalink"] not in seen:
            uniq[p["permalink"]] = p
    for p in uniq.values():
        by.setdefault(p["source"], []).append(p)
    ranked = []
    for lst in by.values():
        lst.sort(key=score, reverse=True)
        ranked += [(i, p) for i, p in enumerate(lst)]
    ranked.sort(key=lambda x: (x[0], -score(x[1])))
    return [p for _, p in ranked[:POOL]]


# ---------- 2–3) Claude ----------
def _call(kind: str, system: str, schema: dict, text: str, max_tokens: int) -> dict:
    from . import ai
    r = ai.client(timeout=240).messages.create(
        model=ai.model(kind), max_tokens=max_tokens,
        output_config={"format": {"type": "json_schema", "schema": schema}},
        system=[{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
        messages=[{"role": "user", "content": text}],
    )
    with db.pool.connection() as conn:       # общий бюджет ИИ маркетинга (HEAD 03.12)
        mktbudget.record(conn, "trend", mktbudget.cost(r.model, r.usage), None, r.model)
    if r.stop_reason == "refusal":
        raise RuntimeError("ИИ отказался")
    return json.loads(next((b.text for b in r.content if b.type == "text"), "{}"))


def pick(posts: list[dict]) -> list[dict]:
    lines = [f"{i}. {p['source']} · {p.get('media_type') or ''} · ♥{p.get('likes') or '—'} 💬{p.get('comments') or '—'}\n"
             f"   {(p.get('caption') or '').replace(chr(10), ' ')[:400]}" for i, p in enumerate(posts)]
    return _call("trend_pick", PICK_SYSTEM, PICK_SCHEMA, "\n".join(lines), 3000).get("picks") or []


def write(conn, refs: list[dict], c: dict) -> list[dict]:
    series = conn.execute("""SELECT s.title, s.about, s.lang, coalesce(pe.full_name, s.person_hint) AS who
                             FROM mkt_series s LEFT JOIN people pe ON pe.id=s.person_id WHERE s.active ORDER BY s.sort""").fetchall()
    liked = [r["title"] for r in conn.execute(
        "SELECT title FROM mkt_trends WHERE status IN ('like','taken') ORDER BY run_at DESC LIMIT 10")]
    nope = [f"{r['title']} — {r['reason']}" if r["reason"] else r["title"] for r in conn.execute(
        "SELECT title, reason FROM mkt_trends WHERE status='nope' ORDER BY run_at DESC LIMIT 10")]
    t = [f"Нужно идей: {c['per_week']}.", "Рубрики (series — пиши название как здесь):"]
    t += [f"- {s['title']} ({'казахский' if s['lang'] == 'kz' else 'русский'}; в кадре: {s['who'] or 'любой'}): {s['about']}" for s in series]
    if liked:
        t.append("HEAD понравилось раньше (держи уровень, не повторяй): " + "; ".join(liked))
    if nope:
        t.append("HEAD забраковал (так не надо): " + "; ".join(nope))
    t.append("Референсы:")
    t += [f"{i}. {r['source']} {r['permalink']}\n   приём: {r.get('why', '')}\n   подпись: {(r.get('caption') or '')[:300]}"
          for i, r in enumerate(refs)]
    return _call("trend_idea", IDEA_SYSTEM, IDEA_SCHEMA, "\n".join(t), 16000).get("ideas") or []


PICK, WRITE, COLLECT = pick, write, collect     # тесты подменяют


def run(by: int | None = None) -> dict:
    """Одна подборка. Возвращает итог; он же лежит в mkt_settings.trend_run для экрана."""
    if not _RUN.acquire(blocking=False):
        return {"ok": False, "errors": ["Подборка уже собирается"]}
    st = {"at": datetime.now(timezone.utc).isoformat(), "running": True, "posts": 0, "ideas": 0, "errors": []}
    try:
        with db.pool.connection() as conn:      # «собирается…» видно на экране сразу, отдельной записью
            _put(conn, "trend_run", st)
        with db.pool.connection() as conn:
            if not mktbudget.can(conn, "trend"):
                raise RuntimeError(f"бюджет ИИ маркетинга на месяц ({mktbudget.budget(conn):g} $) исчерпан — подборка в следующем месяце")
            c = cfg(conn)
            try:
                posts = COLLECT(conn, c, st["errors"])
            except meta.MetaError as e:
                st["errors"].append(str(e))
                posts = []
            pool = fresh(conn, posts)
            st["posts"] = len(pool)
            for p in pool:
                conn.execute("""INSERT INTO mkt_trend_posts (permalink, source, caption, media_type, likes, comments, followers, posted_at)
                                VALUES (%(permalink)s, %(source)s, %(caption)s, %(media_type)s, %(likes)s, %(comments)s, %(followers)s, %(posted_at)s)
                                ON CONFLICT DO NOTHING""", p)
            if pool:
                picks = [(pool[x["n"]], x["why"]) for x in PICK(pool) if 0 <= x.get("n", -1) < len(pool)]
                refs = [{**p, "why": why} for p, why in picks][:15]
                conn.execute("UPDATE mkt_trend_posts SET picked=true WHERE permalink = ANY(%s)", ([r["permalink"] for r in refs],))
                ids = {r["title"]: r["id"] for r in conn.execute("SELECT id, title FROM mkt_series WHERE active")}
                for x in (WRITE(conn, refs, c) if refs else [])[:c["per_week"]]:
                    ref = refs[x["ref"]] if 0 <= x.get("ref", -1) < len(refs) else {}
                    conn.execute("""INSERT INTO mkt_trends (title, trend, adapt, text, pillar, why, series_id, ref_url, ref_source)
                                    VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                                 (x["title"][:120], x.get("trend"), x.get("adapt"), as_text(x), x.get("pillar"), x.get("why"),
                                  ids.get(x.get("series")), ref.get("permalink"), ref.get("source")))
                    st["ideas"] += 1
            elif not st["errors"]:
                st["errors"].append("Новых постов нет — все уже были в прошлых подборках")
    except Exception as e:  # noqa: BLE001 — итог с ошибкой виден на экране, сервер не падает
        st["errors"].append(str(e)[:300] if isinstance(e, RuntimeError) else f"{type(e).__name__}: {e}"[:300])
    finally:
        st["running"] = False
        with db.pool.connection() as conn:
            _put(conn, "trend_run", st)
        _RUN.release()
    st["ok"] = st["ideas"] > 0
    return st


# ---------- экран ----------
@router.get("/mkt/trends")
def trends(p: dict = Depends(active)):
    _mkt(p)
    with db.pool.connection() as conn:
        rows = conn.execute("""SELECT t.*, s.title AS series, pe.full_name AS voter FROM mkt_trends t
                               LEFT JOIN mkt_series s ON s.id=t.series_id LEFT JOIN people pe ON pe.id=t.voted_by
                               WHERE t.status<>'nope' OR t.run_at > now() - interval '14 days'
                               ORDER BY t.run_at DESC, t.id LIMIT 60""").fetchall()
        head = p["role_code"] == "head"
        return {"items": rows, "run": _get(conn, "trend_run", None), "head": head, "budget": mktbudget.state(conn),
                "can_run": head or p.get("mkt_job") == "lead", "cfg": cfg(conn) if head else None}


@router.post("/mkt/trends/run")
def run_now(p: dict = Depends(active)):
    _mkt(p)
    if p["role_code"] != "head" and p.get("mkt_job") != "lead":
        raise HTTPException(403, "собрать подборку — HEAD или руководитель отдела")
    if _RUN.locked():
        return {"ok": True, "started": False}
    threading.Thread(target=run, args=(p["id"],), daemon=True).start()
    return {"ok": True, "started": True}


class Vote(BaseModel):
    v: str = Field(pattern="^(like|nope|new)$")
    reason: str | None = Field(default=None, max_length=300)


@router.post("/mkt/trends/{tid}/vote")
def vote(tid: int, b: Vote, p: dict = Depends(active)):
    _job(p, IDEA_JOBS, "идеи")
    with db.pool.connection() as conn:
        r = conn.execute("""UPDATE mkt_trends SET status=%s, reason=%s, voted_by=%s WHERE id=%s AND status<>'taken'
                            RETURNING id""", (b.v, b.reason if b.v == "nope" else None, p["id"], tid)).fetchone()
    if not r:
        raise HTTPException(404, "карточки нет или она уже в идеях")
    return {"ok": True}


@router.post("/mkt/trends/{tid}/take")
def take(tid: int, p: dict = Depends(active)):
    """«В идеи»: карточка становится обычной идеей (черновик → «На утверждение» → HEAD → «В съёмку»)."""
    _job(p, IDEA_JOBS, "идеи")
    with db.pool.connection() as conn:
        t = conn.execute("SELECT * FROM mkt_trends WHERE id=%s FOR UPDATE", (tid,)).fetchone()
        if not t:
            raise HTTPException(404, "нет такой карточки")
        if t["idea_id"]:
            return {"ok": True, "idea_id": t["idea_id"]}
        who = conn.execute("SELECT person_id FROM mkt_series WHERE id=%s", (t["series_id"],)).fetchone() if t["series_id"] else None
        text = "\n\n".join(x for x in (f"Тренд: {t['trend']}" if t["trend"] else "", f"По-нашему: {t['adapt']}" if t["adapt"] else "",
                                       t["text"] or "", f"Референс: {t['ref_url']}" if t["ref_url"] else "") if x)
        i = conn.execute("""INSERT INTO mkt_ideas (title, text, kind, author_id, series_id, person_id)
                            VALUES (%s,%s,'reels',%s,%s,%s) RETURNING id""",
                         (t["title"], text, p["id"], t["series_id"], who and who["person_id"])).fetchone()["id"]
        conn.execute("UPDATE mkt_trends SET status='taken', idea_id=%s, voted_by=%s WHERE id=%s", (i, p["id"], tid))
    return {"ok": True, "idea_id": i}


class CfgIn(BaseModel):
    hashtags: list[str] = Field(max_length=30)
    accounts: list[str] = Field(max_length=40)
    per_week: int = Field(ge=3, le=15)


@router.post("/mkt/trends/cfg")
def save_cfg(b: CfgIn, p: dict = Depends(active)):
    if p["role_code"] != "head":
        raise HTTPException(403, "настройки агента меняет HEAD")
    clean = lambda xs: list(dict.fromkeys(x.strip().lstrip("#@").lower() for x in xs if x.strip()))  # noqa: E731
    with db.pool.connection() as conn:
        _put(conn, "trend_cfg", {"hashtags": clean(b.hashtags), "accounts": clean(b.accounts), "per_week": b.per_week})
    return {"ok": True}


if __name__ == "__main__":     # таймер artgame-trends@: раз в неделю
    db.open_pool()
    print(json.dumps(run(), ensure_ascii=False))
