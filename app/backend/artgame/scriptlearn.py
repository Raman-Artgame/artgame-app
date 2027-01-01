"""Скрипты продаж учатся сами раз в неделю (HEAD 03.12.2026: «чтобы автоматически наши скрипты редактировались
в соответствии с ситуациями и новые ситуации добавлялись»; на карточке выбрал «Claude меняет сам»).

Воскресенье ночью (artgame-scriptlearn@.timer): переписки открытых линий за 7 дней (клиент, МОП, бот) + текущий свод
скриптов → Claude (ai.model("learn"), по умолчанию Sonnet) предлагает до MAX_CHANGES правок: улучшить реплику
или добавить новую ситуацию. Правки сразу вступают в силу (script_overrides — как «Принять» HEAD), старый текст
остаётся в script_proposals.was (ничего не удаляем), HEAD получает сводку в Telegram.
Защита: цифры (цены, сроки, проценты) в реплике менять нельзя, новые ситуации — без цен; иначе правка пропускается.
"""
import json
import re
from datetime import datetime, timedelta, timezone

from psycopg.types.json import Jsonb  # noqa: F401 — единый стиль модулей с базой

from . import ai, bx, chats, db, scriptprop, voice
from .config import settings

DAYS = 7
MAX_DIALOGS = 80
MAX_CHANGES = 8
NEW_PREFIX = "Н"

SYSTEM = """Ты — руководитель отдела продаж студии росписи ARTGAME (Казахстан). Раз в неделю ты улучшаешь скрипты
переписки с клиентами (WhatsApp, Instagram) по реальным диалогам недели: что клиенты спрашивали, как ответили
менеджер (МОП) и бот-ассистент, где клиент замолчал или ушёл, где ответ сработал.

Предложи до {n} правок, только если они явно помогут продавать:
- code = код существующей реплики — улучшить её текст (то же назначение, короче, точнее, ближе к удачным ответам МОП);
- code = "" — новая ситуация, которой нет в скриптах, но она встречалась на этой неделе (title — когда применять).
Правила:
- Цифры (цены, ставки, сроки, проценты, минимальный заказ) НЕ меняй и не добавляй: в правке существующей реплики
  все числа должны остаться как были; в новой ситуации чисел нет.
- Пиши как МОП: коротко, на «вы», без смайликов, один вопрос в сообщении, [Имя] — где нужно имя клиента.
- Не дублируй существующие реплики. Нечего улучшать — верни пустой список.
- В why — одной-двумя фразами, что было на неделе (без имён и телефонов клиентов)."""

SCHEMA = {"type": "object", "additionalProperties": False, "required": ["changes"],
          "properties": {"changes": {"type": "array", "items": {
              "type": "object", "additionalProperties": False, "required": ["code", "title", "now", "why"],
              "properties": {"code": {"type": "string"}, "title": {"type": "string"},
                             "now": {"type": "string"}, "why": {"type": "string"}}}}}}


def _nums(s: str) -> list[str]:
    return sorted(re.sub(r"[\s ]", "", x) for x in re.findall(r"\d[\d\s ]*\d|\d", s or ""))


def check(ch: dict, items: dict) -> str | None:
    """Почему правку нельзя принять (None — можно)."""
    now = (ch.get("now") or "").strip()
    if len(now) < 5:
        return "пустой текст"
    code = (ch.get("code") or "").strip()
    if code:
        it = items.get(code)
        if not it:
            return "нет такой реплики"
        if now == (it.get("ru") or "").strip():
            return "текст не изменился"
        if _nums(now) != _nums(it.get("ru") or ""):
            return "меняет цифры"
        return None
    if not (ch.get("title") or "").strip():
        return "нет названия ситуации"
    if any(len(x) >= 3 for x in _nums(now)):
        return "новая ситуация с ценами"
    return None


def collect(conn, since: datetime) -> list[str]:
    """Переписки недели: «Клиент/Менеджер/Ассистент: текст», по диалогу на элемент."""
    from . import salesbot
    acts = bx.read_all("crm.activity.list", {"filter": {"PROVIDER_ID": "IMOPENLINES_SESSION",
                                                        ">=LAST_UPDATED": since.isoformat(timespec="seconds")},
                                             "order": {"LAST_UPDATED": "DESC"},
                                             "select": ["ID", "OWNER_TYPE_ID", "ASSOCIATED_ENTITY_ID"]}, fresh=True)
    sids = []
    for a in acts:
        sid = str(a.get("ASSOCIATED_ENTITY_ID") or "")
        if sid.isdigit() and sid not in sids and str(a.get("OWNER_TYPE_ID")) in chats.ENTITY:
            sids.append(sid)
    sids = sids[:MAX_DIALOGS]
    out = []
    for i in range(0, len(sids), 40):
        res, err = bx.read_many("imopenlines.session.history.get", {f"s{s}": {"SESSION_ID": s} for s in sids[i:i + 40]}, fresh=True)
        if err:
            print("scriptlearn history:", err[:200])
        for s in sids[i:i + 40]:
            j = res.get(f"s{s}")
            hist = (j or {}).get("result") if isinstance(j, dict) else None
            if not isinstance(hist, dict):
                continue
            p = salesbot.parse(hist)
            mine = conn.execute("SELECT text FROM salesbot_msgs WHERE session_id=%s AND sent", (int(s),)).fetchall()
            salesbot.tag_bot(p["msgs"], [r["text"] for r in mine])
            voice.fill(conn, p["msgs"], p["audio"])   # голосовые недели — уже расшифрованные ботом
            if not any(m["who"] == "client" for m in p["msgs"]):
                continue
            t = salesbot.transcript({**p, "name": ""}, limit=40)
            t = re.sub(r"(?:\+7|8)[\s(-]*\d{3}[\s)-]*\d{3}[\s-]*\d{2}[\s-]*\d{2}", "[телефон]", t)
            out.append(t[:3000])
    return out


def ask(scripts: str, dialogs: list[str]) -> list[dict]:
    body = "\n\n".join(f"### Диалог {i}\n{d}" for i, d in enumerate(dialogs, 1))[:150_000]
    r = ai.client(timeout=300).messages.create(
        model=ai.model("learn"), max_tokens=16000,
        output_config={"effort": "medium", "format": {"type": "json_schema", "schema": SCHEMA}},
        system=SYSTEM.replace("{n}", str(MAX_CHANGES)),
        messages=[{"role": "user", "content": f"ТЕКУЩИЕ СКРИПТЫ:\n{scripts}\n\nДИАЛОГИ НЕДЕЛИ:\n{body}"}],
    )
    if r.stop_reason == "refusal":
        raise RuntimeError("ИИ отказался")
    return (json.loads(next((b.text for b in r.content if b.type == "text"), "{}")) or {}).get("changes") or []


def _next_code(conn) -> str:
    n = [int(r["code"][len(NEW_PREFIX):]) for r in conn.execute(
        "SELECT code FROM script_overrides WHERE code LIKE %s", (NEW_PREFIX + "%",)).fetchall() if r["code"][len(NEW_PREFIX):].isdigit()]
    return f"{NEW_PREFIX}{max(n, default=0) + 1}"


def run(now: datetime | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    if not settings.anthropic_key:
        return {"skip": "нет ключа Claude"}
    with db.pool.connection() as conn:
        data = scriptprop.scripts_for(conn)
        if not data:
            return {"skip": "скрипты не загружены"}
        items = {it.get("c"): it for it in scriptprop._items(data)}
        head = conn.execute("SELECT id, tg_id FROM people WHERE status='active' AND role_code='head' ORDER BY id LIMIT 1").fetchone()
        if not head:
            return {"skip": "нет HEAD"}
        dialogs = collect(conn, now - timedelta(days=DAYS))
    if len(dialogs) < 5:
        return {"skip": f"мало диалогов ({len(dialogs)})"}
    scripts = "\n".join(f"[{c}] {it.get('s') or ''}: {it.get('ru') or ''}" for c, it in items.items())
    changes = ask(scripts, dialogs)[:MAX_CHANGES]
    done, skipped = [], []
    with db.pool.connection() as conn, conn.transaction():
        for ch in changes:
            why = check(ch, items)
            if why:
                skipped.append(f"{ch.get('code') or ch.get('title')}: {why}")
                continue
            code = (ch.get("code") or "").strip() or _next_code(conn)
            title = (ch.get("title") or "").strip() if not ch.get("code") else (items[code].get("s") or "")
            was = (items.get(code) or {}).get("ru") or ""
            pid = conn.execute("""INSERT INTO script_proposals (person_id, code, was, proposed, why, status, answer, decided_at)
                                  VALUES (%s,%s,%s,%s,%s,'accepted',%s,now()) RETURNING id""",
                               (head["id"], code, was, ch["now"].strip(), ("Claude, неделя до " + now.astimezone().strftime("%d.%m") +
                                                                          ": " + (ch.get("why") or "").strip())[:2000],
                                "Принято автоматически (HEAD 03.12: «Claude меняет сам»)")).fetchone()["id"]
            conn.execute("""INSERT INTO script_overrides (code, ru, title, proposal_id, updated_by) VALUES (%s,%s,%s,%s,NULL)
                            ON CONFLICT (code) DO UPDATE SET ru=EXCLUDED.ru, title=coalesce(EXCLUDED.title, script_overrides.title),
                            proposal_id=EXCLUDED.proposal_id, updated_by=NULL, updated_at=now()""",
                         (code, ch["now"].strip(), title or None, pid))
            done.append({"code": code, "title": title, "new": not ch.get("code")})
    if done and head["tg_id"]:
        from . import notify
        lines = [f"• {d['code']} {'(новая) ' if d['new'] else ''}{d['title']}" for d in done]
        try:
            notify.SEND(head["tg_id"], f"🧠 Скрипты продаж обновлены по итогам недели ({len(dialogs)} диалогов):\n" +
                        "\n".join(lines) + "\n\nБыло / Стало / Почему — в «Ещё → Скрипты». Неудачную правку — откатим, напишите.")
        except Exception as ex:  # noqa: BLE001
            print("scriptlearn tg:", ex)
    return {"dialogs": len(dialogs), "done": done, "skipped": skipped}


def main():
    db.open_pool()
    print(json.dumps(run(), ensure_ascii=False, default=str))


if __name__ == "__main__":
    main()
