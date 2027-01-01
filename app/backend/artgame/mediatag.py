"""Автометки фото и видео в «Медиа» (HEAD 03.12.2026: «Да, на Haiku»).

Haiku (ai.model.mediatag) смотрит превью файла (фото — само фото, видео — кадр с Диска) и ставит:
  • этап: до / процесс / после / готово (без объекта) — для рубрики «до/после» и таймлапсов;
  • тип кадра: общий план, деталь крупно, люди в кадре, эскиз, картина, команда, экран/документ;
  • годится ли в публикацию по Книге бренда (не засвет, не размыто, не завален горизонт, нет мусора и лиц клиентов);
  • столп контента и рубрики «Медиа» из списка (file_tags с auto=true; ручные метки ИИ не трогает и не снимает);
  • одну строку описания — по ней работает поиск.
Город, объект и категория проекта берутся из папки проекта и сделки в Битриксе — ИИ их не угадывает, только видит как подсказку.
Таймер artgame-mediatag@ каждый час: до PER_RUN файлов, сначала новые. Архив (10–15 тыс.) размечается за 1–2 дня,
дальше — только новые после ночной подтяжки. Стоимость: около 0,0002 $ за файл.
"""
import base64
import io
import json
import sys

from psycopg.types.json import Jsonb

from . import db, mktbudget

PER_RUN = 300
MAX_SIDE = 768

SCHEMA = {
    "type": "object",
    "properties": {
        "stage": {"type": "string", "enum": ["до", "процесс", "после", "готово", "не понять"]},
        "shot": {"type": "string", "enum": ["общий план", "деталь крупно", "люди в кадре", "эскиз", "картина", "команда",
                                             "экран или документ", "другое"]},
        "ok": {"type": "boolean"},
        "issue": {"type": "string"},
        "pillar": {"type": "string", "enum": ["Работы", "Экспертность", "Закулисье", "Продажа", "Вовлечение"]},
        "rubrics": {"type": "array", "items": {"type": "integer"}},
        "desc": {"type": "string"},
        "project": {"type": "boolean"},
        "nice": {"type": "integer"},
    },
    "required": ["stage", "shot", "ok", "issue", "pillar", "rubrics", "desc", "project", "nice"],
    "additionalProperties": False,
}
SYSTEM = """Ты размечаешь медиатеку ARTGAME — команды художников: ручная роспись стен, настенная печать, картины.
По одному кадру определи: stage (до — голая стена до работ; процесс — идёт работа; после — готовая стена на объекте;
готово — работа без объекта: картина, эскиз, студийный кадр), shot (тип кадра), ok (годится в публикацию: резко, не засвечено,
горизонт ровный, в кадре нет мусора, вёдер, документов, экранов с перепиской, лиц детей), issue (если ok=false — что не так,
коротко; иначе пусто), pillar (столп контента), rubrics (id рубрик из списка, которые точно подходят; можно пусто),
desc (одна строка по-русски, до 120 знаков: что на кадре — сюжет, техника, помещение, цвета; без оценок и восклицаний),
project (true — кадр про сам объект и работу: стена, роспись, процесс, команда за работой, помещение; false — скриншот,
чек, накладная, документ, переписка, такси, карта, селфи и всё, что не про объект; HEAD 03.12: «в проектах только
фотографии проекта»), nice (1–5: насколько кадр годится на обложку проекта — 5 эффектная готовая стена, ровно, светло;
3 обычный рабочий кадр; 1 леса, мусор, темно, смазано или не про объект)."""


def _jpeg(data: bytes) -> str | None:
    try:
        from PIL import Image, ImageOps
        im = ImageOps.exif_transpose(Image.open(io.BytesIO(data))).convert("RGB")
        im.thumbnail((MAX_SIDE, MAX_SIDE))
        buf = io.BytesIO()
        im.save(buf, "JPEG", quality=80)
        return base64.b64encode(buf.getvalue()).decode()
    except Exception:  # noqa: BLE001 — не картинка
        return None


def thumb(f: dict) -> bytes | None:
    """Превью с Диска (кэш сервера). Тесты подменяют."""
    from . import files
    return files._thumb_cached(f["drive_id"], f.get("mime"), f.get("size"))


def ask(img_b64: str, hint: str, rub: list[dict]) -> dict:
    from . import ai
    lst = "; ".join(f"{r['id']} — {r['title']}" for r in rub)
    r = ai.client(timeout=60).messages.create(
        model=ai.model("mediatag"), max_tokens=800,
        output_config={"effort": "low", "format": {"type": "json_schema", "schema": SCHEMA}},
        system=[{"type": "text", "text": SYSTEM + "\nРубрики: " + lst, "cache_control": {"type": "ephemeral"}}],
        messages=[{"role": "user", "content": [
            {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": img_b64}},
            {"type": "text", "text": hint}]}])
    if r.stop_reason == "refusal":
        raise RuntimeError("refusal")
    out = json.loads(next((b.text for b in r.content if b.type == "text"), "{}"))
    out["_usd"], out["_model"] = mktbudget.cost(r.model, r.usage), r.model
    return out


THUMB, ASK = thumb, ask      # тесты подменяют


def run(limit: int = PER_RUN) -> dict:
    done, skip, err = 0, 0, []
    with db.pool.connection() as conn:
        rub = conn.execute("SELECT id, title FROM mkt_rubrics ORDER BY sort, id").fetchall()
        ok_ids = {r["id"] for r in rub}
        rows = conn.execute("""SELECT f.id, f.drive_id, f.mime, f.size, f.name, f.kind, f.media_type, f.src_folder,
                                      o.title AS object_title, o.city
                               FROM files f LEFT JOIN objects o ON o.id=f.object_id
                               WHERE (f.ai_tagged_at IS NULL   -- + старые метки картинок без «объект/красота» (HEAD 03.12) — переметить один раз
                                      OR (f.mime LIKE 'image/%%' AND f.ai_tags IS NOT NULL AND NOT f.ai_tags ? 'project' AND NOT f.ai_tags ? 'none'))
                                 AND f.status='ready' AND f.drive_id IS NOT NULL
                                 AND (f.kind IN ('media','src','pub')
                                      OR (f.kind='photo' AND f.mime LIKE 'image/%%' AND ((o.closed_at IS NULL AND o.status='active') OR o.done_on >= current_date - 60)))
                               ORDER BY f.ai_tagged_at IS NOT NULL, f.kind='photo', f.created_at DESC, f.id DESC LIMIT %s""", (limit,)).fetchall()
    for n, f in enumerate(rows):
        if n % 20 == 0:
            with db.pool.connection() as conn:
                if not mktbudget.can(conn, "mediatag"):     # общий бюджет ИИ маркетинга на месяц кончился (HEAD 03.12)
                    err.append("бюджет ИИ маркетинга на месяц исчерпан")
                    break
        try:
            data = THUMB(f)
            img = _jpeg(data) if data else None
            if not img:      # кадра ещё нет (видео только загрузили) — попробуем в следующий час, но не бесконечно
                skip += 1
                with db.pool.connection() as conn:
                    conn.execute("""UPDATE files SET ai_tagged_at = CASE WHEN created_at < now() - interval '2 days' THEN now() END,
                                    ai_tags = CASE WHEN created_at < now() - interval '2 days' THEN '{"none": true}'::jsonb END
                                    WHERE id=%s""", (f["id"],))
                continue
            hint = "\n".join(x for x in (
                f"Файл: {f['name']}", f"Тип: {f.get('media_type') or 'фото'}",
                f"Объект: {f['object_title']}, {f['city'] or ''}" if f["kind"] in ("media", "photo") and f["object_title"] else "",
                f"Папка: {f['src_folder']}" if f.get("src_folder") else "") if x)
            a = ASK(img, hint, rub)
            tags = {k: a.get(k) for k in ("stage", "shot", "ok", "issue", "pillar", "desc", "project", "nice")}
            with db.pool.connection() as conn:
                conn.execute("UPDATE files SET ai_tags=%s, ai_tagged_at=now() WHERE id=%s", (Jsonb(tags), f["id"]))
                if tags.get("stage") in ("до", "процесс", "брак"):   # HEAD 14.12: в «Продакшн» только готовое — подбор Claude уходит в отчёты
                    from .media import BY_HUMAN   # HEAD 29.12: загруженное человеком и выбор куратора ИИ не снимает — решает HEAD
                    kept = conn.execute(f"""UPDATE files f SET review='rejected', reviewed_at=now(), review_note='Оставить в отчётах'
                                           WHERE id=%s AND kind IN ('media','photo') AND review='pending' AND NOT {BY_HUMAN} RETURNING object_id""", (f["id"],)).fetchone()
                    if kept and kept["object_id"]:
                        from . import prodladder
                        prodladder.recheck(conn, kept["object_id"])
                mktbudget.record(conn, "mediatag", a.get("_usd", 0), None, a.get("_model"))
                for rid in {x for x in a.get("rubrics") or [] if x in ok_ids}:
                    conn.execute("""INSERT INTO file_tags (file_id, rubric_id, auto) VALUES (%s,%s,true)
                                    ON CONFLICT DO NOTHING""", (f["id"], rid))
            done += 1
        except Exception as e:  # noqa: BLE001 — один файл не ломает проход
            err.append(f"{f['id']}: {type(e).__name__}")
            if len(err) >= 10:          # ключ кончился или сеть легла — не жжём проход
                break
    left = 0
    with db.pool.connection() as conn:
        left = conn.execute("""SELECT count(*) AS n FROM files WHERE ai_tagged_at IS NULL AND status='ready'
                               AND kind IN ('media','src','pub') AND drive_id IS NOT NULL""").fetchone()["n"]
        conn.execute("""INSERT INTO mkt_settings (key, value) VALUES ('media_tags', %s)
                        ON CONFLICT (key) DO UPDATE SET value=EXCLUDED.value""",
                     (json.dumps({"done": done, "skip": skip, "errors": err[:5], "left": left}, ensure_ascii=False),))
    return {"done": done, "skip": skip, "errors": err, "left": left}


if __name__ == "__main__":     # таймер artgame-mediatag@: каждый час
    db.open_pool()
    print(json.dumps(run(int(sys.argv[1]) if len(sys.argv) > 1 else PER_RUN), ensure_ascii=False))
    from . import mktbeauty          # HEAD 07.12: следом арт-директор оценивает новые кадры для Threads
    print(json.dumps(mktbeauty.run(), ensure_ascii=False))
