"""Продакшн: давим на куратора ГИП, МОП не страдает (HEAD 30.11 «Давай попробуем такую механику»; меняет правило 24.11).

1. Продакшн закрытие сделки не держит: МОП отправляет «На закрытие» по оплате и АВР, HEAD закрывает. Проект ждёт продакшн
   отдельно — objects.prod_due_at ставится, когда отметили «Работы сданы» (или HEAD закрыл сделку без продакшна).
2. Лестница куратору ГИП (и второму) от prod_due_at — часы из «Значений»:
   сразу — напоминание; prod.remind.repeat_h — повтор, у МОП в сделке «ждём продакшн от …»; prod.remind.head_h — сообщение HEAD;
   prod.freeze_h — начисления за смены самого куратора на этом объекте заморожены (finance.compute), пока продакшн не придёт.
   Смены художников не трогаем. Ключа в «Значениях» нет — этот шаг не срабатывает (константы не вшиваем).
3. Загрузить продакшн может любой из бригады объекта: файл ждёт куратора (files.gip_ok=false), куратор жмёт «Подтвердить».
   Загрузка куратора, Про, Главного художника, Мастера печати, Главного дизайнера и HEAD подтверждения не ждёт.
4. Пришёл за prod.bonus.hours — всей бригаде (кураторы, люди на объекте, у кого есть смены) по prod.bonus.caps кэпов:
   пока только запись (prod_bonus), в игру — позже.
"""
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from . import constants as consts
from . import db
from .work import active

router = APIRouter(prefix="/api")

K_REPEAT, K_HEAD, K_FREEZE = "prod.remind.repeat_h", "prod.remind.head_h", "prod.freeze_h"
K_BONUS_H, K_CAPS = "prod.bonus.hours", "prod.bonus.caps"
KEYS = (K_REPEAT, K_HEAD, K_FREEZE, K_BONUS_H, K_CAPS)

from .closing import PROD_WHERE   # HEAD 06.12: «Отчёты» и «Фото объекта» с Диска — не продакшн (сделка 1389)
HAS = f"SELECT 1 FROM files WHERE object_id=%s AND {PROD_WHERE} LIMIT 1"


def _num(v: dict, k: str) -> float | None:
    x = v.get(k)
    return float(x) if isinstance(x, (int, float)) and x > 0 else None


# HEAD 09.12: норма продакшна по размеру проекта — на каждую стену prod.wall.photos фото и prod.wall.videos видео.
# Ключей в «Значениях» нет — как раньше: засчитывается любой файл продакшна.
K_WALL_PH, K_WALL_VI = "prod.wall.photos", "prod.wall.videos"
COUNTS = f"""SELECT count(*) FILTER (WHERE coalesce(media_type, CASE WHEN mime LIKE 'video/%%' THEN 'video' ELSE 'photo' END)='photo') AS photo,
                    count(*) FILTER (WHERE coalesce(media_type, CASE WHEN mime LIKE 'video/%%' THEN 'video' END) IN ('video','reels')) AS video
             FROM files WHERE object_id=%s AND {PROD_WHERE}"""


def walls(conn, oid: int) -> dict:
    """Сколько стен на объекте. Само: самый большой номер стены в отчётах смен (видео и фото «ещё стен») или число утверждённых
    эскизов — что больше, не меньше 1. Поправку (objects.walls) ставит куратор ГИП, МОП или HEAD — она главнее."""
    r = conn.execute("""SELECT o.walls AS manual, pe.full_name AS manual_by,
             greatest((SELECT max(v.wall) FROM shift_videos v JOIN shifts s ON s.id=v.shift_id WHERE s.object_id=o.id AND s.status<>'cancelled'),
                      (SELECT max(sp.wall) FROM shift_photos sp JOIN shifts s ON s.id=sp.shift_id WHERE s.object_id=o.id AND s.status<>'cancelled')) AS shifts,
             (SELECT count(*) FROM files WHERE object_id=o.id AND kind='design' AND approved_at IS NOT NULL AND status='ready') AS sketches
           FROM objects o LEFT JOIN people pe ON pe.id=o.walls_by WHERE o.id=%s""", (oid,)).fetchone()
    if not r:
        return {"n": 1, "auto": 1, "manual": None, "from": ""}
    auto = max(r["shifts"] or 0, r["sketches"] or 0, 1)
    src = ("по отчётам смен" if (r["shifts"] or 0) >= (r["sketches"] or 0) and r["shifts"] else
           "по утверждённым эскизам" if r["sketches"] else "пока не видно — считаем 1")
    return {"n": r["manual"] or auto, "auto": auto, "manual": r["manual"], "by": r["manual_by"] or "", "from": src}


def norm(conn, oid: int, got: dict | None = None) -> dict | None:
    """Норма продакшна объекта: стены × ключи. got — уже посчитанные photo/video (иначе считаем). None — ключей нет."""
    v = consts.latest(conn)
    ph, vi = _num(v, K_WALL_PH), _num(v, K_WALL_VI)
    if not ph and not vi:
        return None
    w = walls(conn, oid)
    got = got if got is not None else conn.execute(COUNTS, (oid,)).fetchone()
    need_ph, need_vi = round(w["n"] * (ph or 0)), round(w["n"] * (vi or 0))
    photo, video = int(got["photo"] or 0), int(got["video"] or 0)
    return {"walls": w["n"], "walls_auto": w["auto"], "walls_manual": w["manual"], "walls_by": w.get("by", ""), "walls_from": w["from"],
            "photo": photo, "video": video, "need_photo": need_ph, "need_video": need_vi,
            "left_photo": max(0, need_ph - photo), "left_video": max(0, need_vi - video),
            "ok": photo >= need_ph and video >= need_vi and (photo + video) > 0}


def has(conn, oid: int) -> bool:
    """Продакшн есть: загружено (не возвращено HEAD), не ждёт подтверждения куратора и — если норма в «Значениях» есть —
    набрана норма по стенам (09.12)."""
    n = norm(conn, oid)
    if n is not None:
        return n["ok"]
    return bool(conn.execute(HAS, (oid,)).fetchone())


def short(n: dict | None) -> str:
    """«ещё 3 фото и 1 видео» — чего не хватает до нормы."""
    if not n:
        return ""
    x = [f"{n['left_photo']} фото" if n["left_photo"] else "", f"{n['left_video']} видео" if n["left_video"] else ""]
    return " и ".join(t for t in x if t)


def team(conn, oid: int) -> list[int]:
    """Вся бригада объекта: кураторы ГИП, люди на объекте, все, у кого здесь смены."""
    return [r["id"] for r in conn.execute(
        """SELECT DISTINCT pe.id FROM people pe WHERE pe.status='active' AND (
             pe.id IN (SELECT gip_person_id FROM objects WHERE id=%(o)s UNION SELECT gip2_person_id FROM objects WHERE id=%(o)s)
             OR pe.id IN (SELECT person_id FROM object_crew WHERE object_id=%(o)s)
             OR pe.id IN (SELECT person_id FROM shifts WHERE object_id=%(o)s AND status IN ('submitted','approved')))
           ORDER BY pe.id""", {"o": oid}).fetchall()]


def start(conn, oid: int, now: datetime | None = None) -> None:
    """С этого момента ждём продакшн. Он уже есть — сразу «пришёл» (и бонус, если ключи в «Значениях» есть)."""
    conn.execute("UPDATE objects SET prod_due_at=coalesce(prod_due_at, %s) WHERE id=%s AND id<>0 AND prod_got_at IS NULL",
                 (now or datetime.now(timezone.utc), oid))
    if has(conn, oid):
        arrived(conn, oid, now)


def arrived(conn, oid: int, now: datetime | None = None) -> int:
    """Продакшн пришёл: лестница стоп, заморозка снята, бонус бригаде — запись. Возвращает, скольким записан бонус."""
    now = now or datetime.now(timezone.utc)
    if not has(conn, oid):   # 06.12: «Отчёты», подборка Claude, возвращённое HEAD или ждущее куратора — ещё не продакшн
        return 0
    o = conn.execute("""UPDATE objects SET prod_got_at=%s, prod_frozen_at=NULL WHERE id=%s AND prod_due_at IS NOT NULL AND prod_got_at IS NULL
                        RETURNING prod_due_at""", (now, oid)).fetchone()
    if not o:
        return 0
    hours = max(0.0, (now - o["prod_due_at"]).total_seconds() / 3600)
    v = consts.latest(conn)
    lim, caps = _num(v, K_BONUS_H), _num(v, K_CAPS)
    n = 0
    if lim and caps and hours <= lim:
        for pid in team(conn, oid):
            n += conn.execute("""INSERT INTO prod_bonus (object_id, person_id, caps, hours) VALUES (%s,%s,%s,%s)
                                 ON CONFLICT DO NOTHING RETURNING 1""", (oid, pid, caps, round(hours, 1))).fetchone() is not None
    db.audit(conn, None, "prod_arrived", "objects", oid, {"hours": round(hours, 1), "bonus": n})
    return n


def stop(conn, oid: int) -> None:
    """06.12: «Работы сданы» сняли (отметили по ошибке) — лестница не идёт и заморозка снята. Закрытую сделку не трогаем:
    после закрытия проект ждёт продакшн и без даты сдачи."""
    if conn.execute("""UPDATE objects SET prod_due_at=NULL, prod_frozen_at=NULL WHERE id=%s AND prod_got_at IS NULL AND closed_at IS NULL
                       AND prod_due_at IS NOT NULL RETURNING id""", (oid,)).fetchone():
        db.audit(conn, None, "prod_stop", "objects", oid, {})


def recheck(conn, oid: int, now: datetime | None = None) -> bool:
    """06.12: HEAD вернул продакшн (или его убрали) и засчитать больше нечего — проект снова ждёт продакшн: лестница с начала,
    бонус бригаде за «быстрый» продакшн отменён. Возвращает True, если лестница пошла снова."""
    if has(conn, oid):
        return False
    if not conn.execute("""UPDATE objects SET prod_got_at=NULL, prod_due_at=%s WHERE id=%s AND prod_got_at IS NOT NULL RETURNING id""",
                        (now or datetime.now(timezone.utc), oid)).fetchone():
        return False
    n = conn.execute("UPDATE prod_bonus SET status='cancelled' WHERE object_id=%s AND status='recorded'", (oid,)).rowcount
    db.audit(conn, None, "prod_again", "objects", oid, {"bonus_cancelled": n})
    return True


def state(conn, oid: int, now: datetime | None = None) -> dict:
    """Для карточек: ждём ли продакшн, сколько часов, от кого, заморожено ли, видно ли МОП плашку."""
    o = conn.execute("""SELECT o.prod_due_at, o.prod_got_at, o.prod_frozen_at, concat_ws(', ', a.full_name, b.full_name) AS gip
                        FROM objects o LEFT JOIN people a ON a.id=o.gip_person_id LEFT JOIN people b ON b.id=o.gip2_person_id
                        WHERE o.id=%s""", (oid,)).fetchone()
    if not o or not o["prod_due_at"] or o["prod_got_at"]:
        return {"waiting": False}
    hours = ((now or datetime.now(timezone.utc)) - o["prod_due_at"]).total_seconds() / 3600
    rep = _num(consts.latest(conn), K_REPEAT)
    wait = conn.execute("""SELECT count(*) AS n FROM files WHERE object_id=%s AND kind='media' AND status='ready' AND gip_ok=false""",
                        (oid,)).fetchone()["n"]
    return {"waiting": True, "hours": round(hours, 1), "gip": o["gip"] or "", "frozen": bool(o["prod_frozen_at"]),
            "late": bool(rep and hours >= rep), "wait_gip": wait, "norm": norm(conn, oid)}


# ---------- лестница (notify, раз в час) ----------

# «Как правильно делать продакшн» (HEAD 30.11) — коротко; полностью — «Как снимать продакшн» в приложении (objects.jsx PROD_TIPS)
TIPS = ("Как снять: уберите мусор и включите весь свет; общий план 3–5 фото, детали 5–10, одно-два с человеком для масштаба; "
        "видео-проход 15–30 сек вертикально, без зума. Оригиналы, не через WhatsApp.")


def _need(n: dict | None) -> str:
    if not n:
        return ""
    return (f" Норма: {n['need_photo']} фото и {n['need_video']} видео ({n['walls']} стен × по {n['need_photo'] // max(n['walls'], 1)} фото и "
            f"{n['need_video'] // max(n['walls'], 1)} видео), есть {n['photo']} и {n['video']} — ещё {short(n)}.")


def _msg(t: str, step: int, h: dict, n: dict | None = None) -> str:
    return _msg0(t, step, h) + _need(n)


def _msg0(t: str, step: int, h: dict) -> str:
    if step == 0:
        return (f"📸 {t}: работы сданы — загрузите продакшн: фото и видео готового объекта («Продакшн» → «Загрузить»). "
                "Загрузить может любой из бригады, ты подтверждаешь." + (f" Успеете за {h['bonus']:g} ч — бонус всей бригаде." if h.get("bonus") else "")
                + "\n" + TIPS)
    if step == 1:
        return f"📸 {t}: продакшна всё ещё нет. МОП видит в сделке «ждём продакшн от тебя»."
    return (f"⏸ {t}: продакшна нет {h['freeze']:g} ч — начисления за твои смены на этом объекте заморожены. "
            "Загрузи фото и видео — заморозка снимется сама.")


def run(send, title, now: datetime | None = None) -> int:
    """Шаги лестницы, которые пора сделать (каждый — один раз, журнал prod_step). send(tg, text), title(obj) — из notify."""
    now = now or datetime.now(timezone.utc)
    done = 0
    with db.pool.connection() as conn:
        v = consts.latest(conn)
        h = {"repeat": _num(v, K_REPEAT), "head": _num(v, K_HEAD), "freeze": _num(v, K_FREEZE), "bonus": _num(v, K_BONUS_H) if _num(v, K_CAPS) else None}
        rows = conn.execute("""SELECT o.id, o.title, o.prod_due_at, o.gip_person_id, o.gip2_person_id FROM objects o
                               WHERE o.prod_due_at IS NOT NULL AND o.prod_got_at IS NULL AND o.id<>0""").fetchall()
        for o in rows:
            if has(conn, o["id"]):
                arrived(conn, o["id"], now)
                conn.commit()
                continue
            age = (now - o["prod_due_at"]).total_seconds() / 3600
            # шаги считаем от текущего prod_due_at: сдачу сняли и отметили снова или продакшн вернули — лестница с начала (06.12)
            past = {int(r["s"]) for r in conn.execute("""SELECT data->>'step' AS s FROM audit_log WHERE action='prod_step' AND entity='objects'
                                                         AND entity_id=%s AND at >= %s""", (str(o["id"]), o["prod_due_at"])).fetchall()}
            due = [s for s, k in ((0, 0), (1, h["repeat"]), (2, h["head"]), (3, h["freeze"])) if (k is not None or s == 0) and age >= (k or 0) and s not in past]
            if not due:
                continue
            gips = conn.execute("SELECT id, tg_id FROM people WHERE id = ANY(%s) AND status='active' AND tg_id IS NOT NULL",
                                ([x for x in (o["gip_person_id"], o["gip2_person_id"]) if x],)).fetchall()
            t = title({"id": o["id"], "title": o["title"]})
            step = max(due)   # пропущенные шаги не досылаем пачкой — только последний
            if not gips and step < 3:
                # HEAD 01.12: куратора ГИП нет (или его нет в боте) — продакшн спросить не с кого: напоминаем МОП сделки и HEAD
                who = conn.execute("""SELECT tg_id FROM people WHERE status='active' AND tg_id IS NOT NULL AND (role_code='head'
                                        OR bitrix_user_id = (SELECT mop_bx_id FROM objects WHERE id=%s))""", (o["id"],)).fetchall()
                try:
                    for x in who:
                        send(x["tg_id"], f"📸 {t}: работы сданы, продакшна нет, а куратора ГИП на объекте нет — спросить не с кого. "
                                         "Назначьте куратора ГИП в карточке сделки или загрузите фото и видео сами («Продакшн» → «Загрузить»).")
                except Exception as ex:  # noqa: BLE001
                    print(f"prod {o['id']}: telegram {ex}")
                for st in due:
                    db.audit(conn, None, "prod_step", "objects", o["id"], {"step": st, "age_h": round(age, 1), "no_gip": True})
                conn.commit()
                done += 1
                continue
            if step == 3:
                conn.execute("UPDATE objects SET prod_frozen_at=%s WHERE id=%s AND prod_frozen_at IS NULL", (now, o["id"]))
            try:
                if step == 2:
                    for x in conn.execute("SELECT tg_id FROM people WHERE status='active' AND role_code='head' AND tg_id IS NOT NULL").fetchall():
                        send(x["tg_id"], f"📸 {t}: продакшна нет {h['head']:g} ч после сдачи. Куратор ГИП: "
                                         + (", ".join(r["full_name"] for r in conn.execute("SELECT full_name FROM people WHERE id = ANY(%s)",
                                                                                         ([g["id"] for g in gips],)).fetchall()) or "не назначен")
                                         + (f". Через {h['freeze'] - h['head']:g} ч заморозим начисления за его смены на объекте." if h["freeze"] else "."))
                nn = norm(conn, o["id"])
                for g in gips:
                    send(g["tg_id"], _msg(t, {0: 0, 1: 1, 2: 1, 3: 3}[step], h, nn))   # на шаге HEAD куратору — повтор
            except Exception as ex:  # noqa: BLE001
                print(f"prod {o['id']}: telegram {ex}")
            for s in due:
                db.audit(conn, None, "prod_step", "objects", o["id"], {"step": s, "age_h": round(age, 1)})
            conn.commit()
            done += 1
    return done


# ---------- куратор подтверждает загрузку бригады ----------

@router.post("/files/{fid}/gip-ok")
def gip_ok(fid: int, p: dict = Depends(active)):
    with db.pool.connection() as conn, conn.transaction():
        f = conn.execute("SELECT id, object_id, gip_ok FROM files WHERE id=%s AND kind='media' AND status='ready'", (fid,)).fetchone()
        if not f:
            raise HTTPException(404, "нет такого файла")
        if p["role_code"] != "head" and not db.is_gip(conn, f["object_id"], p["id"]):
            raise HTTPException(403, "подтверждает куратор ГИП этого объекта или HEAD")
        conn.execute("UPDATE files SET gip_ok=true WHERE id=%s", (fid,))
        db.audit(conn, p["id"], "prod_gip_ok", "files", fid, {"object": f["object_id"]})
        n = arrived(conn, f["object_id"])
    return {"ok": True, "bonus": n}


@router.get("/objects/{oid}/prod-wait")
def prod_wait(oid: int, p: dict = Depends(active)):
    """Файлы бригады, которые ждут куратора, и состояние лестницы — для карточки проекта."""
    with db.pool.connection() as conn:
        rows = conn.execute("""SELECT f.id, f.name, f.mime, f.media_type, pe.full_name AS by FROM files f JOIN people pe ON pe.id=f.uploaded_by
                               WHERE f.object_id=%s AND f.kind='media' AND f.status='ready' AND f.gip_ok=false ORDER BY f.created_at""", (oid,)).fetchall()
        can = p["role_code"] == "head" or db.is_gip(conn, oid, p["id"])
        crew = bool(conn.execute("SELECT 1 FROM object_crew WHERE object_id=%s AND person_id=%s", (oid, p["id"])).fetchone())
        from .closing import _can_done
        return {"files": rows, "can_ok": can and not p.get("_view_as"), "can_upload": crew or can, "state": state(conn, oid),
                "norm": norm(conn, oid), "can_walls": _can_done(conn, p, oid)}


class WallsIn(BaseModel):
    n: int | None = Field(default=None, ge=1, le=99)   # пусто — снова считать самим


@router.post("/objects/{oid}/walls")
def set_walls(oid: int, b: WallsIn, p: dict = Depends(active)):
    """HEAD 09.12 «А кто заполняет количество стен?» — приложение само; поправляют куратор ГИП, МОП и HEAD."""
    from .closing import _can_done
    with db.pool.connection() as conn, conn.transaction():
        if not conn.execute("SELECT 1 FROM objects WHERE id=%s AND id<>0", (oid,)).fetchone():
            raise HTTPException(404, "Нет такого проекта")
        if not _can_done(conn, p, oid):
            raise HTTPException(403, "число стен поправляют куратор ГИП объекта, МОП и HEAD")
        conn.execute("UPDATE objects SET walls=%s, walls_by=%s WHERE id=%s", (b.n, p["id"] if b.n else None, oid))
        db.audit(conn, p["id"], "obj_walls", "objects", oid, {"n": b.n})
        arrived(conn, oid)   # меньше стен — норма могла набраться
        return {"norm": norm(conn, oid)}
