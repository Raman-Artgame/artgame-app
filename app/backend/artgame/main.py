"""ARTGAME API. Вход: Telegram initData в заголовке X-Telegram-Init-Data."""
import re
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException
from datetime import date, datetime, timedelta, timezone

from pydantic import BaseModel, Field

from . import constants as consts
from . import ads, adcreative, adrules, shootroom, adreports, meta, mktlib, mktgen, mkttrend, mktconv, mktstory, mktsrc, mktplaces, mktthreads, mktthunt, mkttiktok, mktstats, mediasync, appeals, chatfiles, brand, closing, marketing, dm, projchat, feedback, gip, grow, head, items, tgbot, viewas, weekly, trips, recurring, advances, payday, payslip
from . import measure, shiftvideo, quickreview, vidview, payrules, xtasks, designday, teamkpd, team, game
from . import bxsync, crewlimit, digest, prodladder, replydraft, scriptprop, plan, tabel, requisites, doccheck, kpsum, contracts, kpassist
from . import autofill, bx, bxw, mophints, salesdesk, db, relay, mopcrm, deal_money, design, designobj, designtasks, designbrief, sketchai, dossier, files, hr, hrpipe, hrtrial, onboard, kpagree, projcard, salescat, shiftmove, fill, fin_export, finance, kit, leads, media, places, price, projects, sales_exp, stock, staffing, study, talent, weblogin, work
from .config import settings
from .deps import current_person, is_owner, load_person, require_head, tg_user


@asynccontextmanager
async def lifespan(app: FastAPI):
    # HEAD 16.11 «приложение зависает»: обычные (не async) ручки идут в общий пул из 40 потоков на воркер; галерея из сотни
    # миниатюр (каждая — два запроса к Диску) занимала их все, и остальные запросы приложения ждали. Потоков — 200.
    import anyio.to_thread
    anyio.to_thread.current_default_thread_limiter().total_tokens = 200
    if db.pool is None:
        db.open_pool()
    db.migrate(db.pool)
    from . import bgjob
    bgjob.interrupted()     # выкладка оборвала фоновую ИИ-работу — экран не должен «писать» её 10 минут
    from . import media
    media.run_queue()       # выкладка оборвала отправку в «Продакшн» — продолжаем сами
    yield


app = FastAPI(title="ARTGAME", lifespan=lifespan)


@app.middleware("http")
async def slow_log(request, call_next):
    """Медленные запросы — в журнал сервиса строкой SLOW (путь без подписи, код, секунды), чтобы видеть, что тормозит."""
    import sys
    import time
    t = time.monotonic()
    resp = await call_next(request)
    dt = time.monotonic() - t
    if dt > 3:
        print(f"SLOW {dt:.1f}s {request.method} {request.url.path} {resp.status_code}", file=sys.stderr, flush=True)
    return resp
app.include_router(weekly.router)
app.include_router(vidview.router)   # лёгкая копия тяжёлого видео для просмотра (HEAD 27.12)
app.include_router(quickreview.router)   # быстрая проверка смен пачкой (HEAD 27.12)
app.include_router(advances.router)   # авансы: HEAD сам (16.11) и запрос сотрудника в любой день (13.12)
app.include_router(payday.router)   # зарплата за прошлый месяц до pay.final_day (HEAD 04.12)
app.include_router(payslip.router)   # сводка зарплаты сотрудника по проектам (HEAD 04.12)
app.include_router(projchat.router)   # чат проекта (HEAD 13.11)
app.include_router(chatfiles.router)   # вложения чатов (HEAD 24.11)
app.include_router(sketchai.router)   # ИИ-черновики эскизов по брифу (HEAD 03.12)
app.include_router(relay.router)    # эстафета сделки: «В производство», метка «В работу», полоска пути (HEAD 26.11)
app.include_router(mopcrm.router)
app.include_router(kpassist.router)   # помощник КП: правки словами (HEAD 04.12)
app.include_router(requisites.router)   # реквизиты из файла/фото/текста, проверка БИН по реестру (HEAD 03.12)
app.include_router(contracts.router)   # помощник по договору + утверждение HEAD (04.12)
app.include_router(kpsum.router)       # сумма из файла КП — на Пульт HEAD, пишет только HEAD (04.12)
app.include_router(doccheck.router)     # проверка КП/договора/счёта перед отправкой клиенту (HEAD 03.12)   # МОП: заявка по звонку, клиент и реквизиты, подписанный договор (HEAD 25.11)
app.include_router(recurring.router)   # график постоянных оплат (HEAD 12.11)
app.include_router(trips.router)
app.include_router(marketing.router)   # контент-план маркетинга (HEAD 14.11)
app.include_router(ads.router)         # «Реклама»: площадки, расход, заявки и сделки (HEAD 14.11)
app.include_router(adcreative.router)  # кабинет таргетолога: бриф, разбор креатива, связь с Meta (HEAD 07.12)
app.include_router(shootroom.router)  # съёмка в одном месте: дата ГИП, ТЗ и сценарии HEAD, переписка (HEAD 22.12)
app.include_router(adrules.router)     # кампании и объявления, подсказки «антислив», отчёт неделя/месяц (HEAD 24.11)
app.include_router(adreports.router)    # отчёт таргетолога: файл на Диск + сверка с Meta и Битриксом, «Принято» HEAD (HEAD 26.11)
app.include_router(mktlib.router)      # рубрики и поиск «Медиа», исходники в рубрику, сценарий → съёмка (HEAD 24.11)
app.include_router(mktstats.router)    # «Итоги»: что залетело по рубрикам и форматам, недельный вывод агентства (HEAD 26.11)
app.include_router(mktthunt.router)   # Threads: поиск «ищу художника» и комментарии (HEAD 04.12)
app.include_router(mkttiktok.router)   # TikTok-агент: утверждённые ролики — в черновики TikTok (HEAD 04.12)
app.include_router(mktthreads.router)   # Threads-агент: план недели, публикация по «Утверждаю», комментарии (HEAD 03.12)
app.include_router(mktplaces.router)    # «Площадки»: OLX, 2ГИС, карты, Threads, доступы, час площадок (HEAD 03.12)
app.include_router(mktsrc.router)       # «Откуда заявки»: кодовые слова публикаций (HEAD 03.12)
app.include_router(mktstory.router)     # «✨ Подсказать» в редакторе сторис (HEAD 03.12)
app.include_router(mktgen.router)       # постоянные рубрики «Идей» и генератор сценариев (HEAD 03.12)
app.include_router(mkttrend.router)     # агент трендовых идей: Instagram → Sonnet → карточки 👍/👎 (HEAD 03.12)
app.include_router(mktconv.router)      # конвейер «объект → контент»: сдали проект — набор публикаций (HEAD 03.12)
app.include_router(mediasync.router)   # «Медиа»: подтяжка папок «МЕДИА» сделок с Диска (HEAD 26.11)
app.include_router(meta.router)        # загрузчик Meta: расход кабинета и статистика Instagram (HEAD 24.11)
app.include_router(brand.router)       # «Бренд»: книга бренда и паки с Диска (HEAD 14.11)
app.include_router(media.router)   # до work: там общий /{kind}/{id}/review
app.include_router(appeals.router)   # до work: /appeals/{id}/rate|cancel, а не общий /{kind}/{id}/…
app.include_router(plan.router)   # «План» в «Табеле»: кто где вперёд (HEAD 22.12)
app.include_router(tabel.router)   # табель месяца и выходные на неделю (HEAD 01.12); до work: /tabel/day ≠ /{kind}/{id}
app.include_router(shiftvideo.router)   # видео «до/после» смены (HEAD 03.12)
app.include_router(work.router)
app.include_router(xtasks.router)   # доп. задания от HEAD (05.12)
app.include_router(designday.router)   # КПД дизайна: отчёт дня, сводка HEAD (05.12)
app.include_router(teamkpd.router)   # КПД и загрузка всей команды (05.12)
app.include_router(payrules.router)   # «Как тебе платят» в «Правилах игры» (HEAD 05.12)
app.include_router(grow.router)   # «Мой путь»: отметки и наставник (HEAD 11.11)
app.include_router(files.router)
app.include_router(places.router)
app.include_router(bx.router)
app.include_router(bxw.router)
app.include_router(autofill.router)   # карточка из звонков и переписки (HEAD 03.12)
app.include_router(mophints.router)   # утренние подсказки ботов-аналитиков (26.11)
app.include_router(salesdesk.router)   # рубрика «Отдел продаж» на Пульте (HEAD 28.11)
app.include_router(leads.router)
app.include_router(sales_exp.router)
app.include_router(weblogin.router)
app.include_router(finance.router)
app.include_router(fin_export.router)
app.include_router(deal_money.router)   # итоги оплат сделок по журналу (HEAD 10.11)
app.include_router(stock.router)
app.include_router(price.router)
app.include_router(projects.router)
app.include_router(fill.router)
app.include_router(kit.router)
app.include_router(design.router)
app.include_router(head.router)
app.include_router(items.router)
app.include_router(feedback.router)
app.include_router(dm.router)   # «Диалог с HEAD» (09.11)
from . import party  # noqa: E402
app.include_router(party.router)   # праздник команды: красный баннер с таймером наверху (HEAD 04.12)
from . import hot  # noqa: E402
app.include_router(hot.router)   # «Горит»: клиент ждёт, кнопки «Беру» (HEAD 03.12)
app.include_router(tgbot.router)   # бот: ответ на «Старт» (HEAD 08.11)
app.include_router(gip.router)
app.include_router(designobj.router)   # дизайн в карточке проекта на любой стадии (HEAD 14.11)
app.include_router(kpagree.router)   # «Клиент согласовал КП» закрепляет сумму и нормы (HEAD 26.11)
app.include_router(designtasks.router)   # задачи на дизайн при сделке — доска дизайнера (HEAD 25.11)
app.include_router(hr.router)   # кандидаты: анкета по ссылке, «Команда → Кандидаты» (HEAD 26.11)
app.include_router(hrpipe.router)   # HR «Воронка» и история кандидата (HEAD 03.12)
app.include_router(hrtrial.router)
app.include_router(team.router)   # «Команда»: селфи и колесо баланса у каждого (HEAD 08.12)   # пробный день кандидата: оценка куратора ГИП (HEAD 28.11)
app.include_router(crewlimit.router)   # лимит людей на объекте (HEAD 30.11)
app.include_router(prodladder.router)   # лестница куратору ГИП за продакшн (HEAD 30.11)
app.include_router(bxsync.router)   # ГИП, люди на объекте и сдача — в сделку Битрикса, блок «Проект» (HEAD 30.11)
app.include_router(staffing.router)   # «Нужны люди» из проекта (HEAD 28.11)
app.include_router(talent.router)   # HR → База: люди и подрядчики, рейтинг из комментариев (HEAD 28.11)
app.include_router(study.router)   # учебник и тесты в «Учёбе» (HEAD 28.11)
app.include_router(dossier.router)   # одно досье на человека, HEAD (28.11)
app.include_router(onboard.router)   # знакомство нового сотрудника: правила, ТБ, соглашение (HEAD 26.11)
app.include_router(designbrief.router)   # вопрос дизайнера к МОП, бриф клиента по ссылке (HEAD 26.11)
app.include_router(shiftmove.router)   # перенос смены на другой объект, HEAD (14.11)
app.include_router(projcard.router)   # карточка проекта: контакт на объекте, деньги проекта (HEAD 14.11)
app.include_router(salescat.router)   # каталоги референсов у МОП (HEAD 30.11)
app.include_router(scriptprop.router)   # предложения по скриптам: Было / Стало / Почему, «Принять в скрипт» (HEAD 30.11)
app.include_router(replydraft.router)   # «Ответ клиенту»: готовый ответ по скрипту из «Сегодня», отправка МОП (HEAD 30.11)
app.include_router(game.router)   # игра, этап 1: герой, опыт, магазин вещей — только HEAD и people.game (HEAD 10.12)
app.include_router(measure.router)   # замер на объекте: стены, размеры, фото, поверхность (HEAD 18.12)
app.include_router(digest.router)   # «Сводка недели» HEAD: МОП с рекомендациями и объекты (HEAD 29.12)
app.include_router(closing.router)   # закрытие сделки через HEAD: паспорт, «Закрыть» и «Вернуть» (HEAD 12.11)
viewas.install(app)


@app.exception_handler(Exception)
async def _crash(request, ex: Exception):
    """Непредвиденная ошибка: в журнал службы полный текст, на экран — коротко, чтобы было что прислать."""
    import traceback
    from fastapi.responses import JSONResponse
    traceback.print_exc()
    return JSONResponse({"detail": f"Ошибка сервера ({type(ex).__name__}: {str(ex)[:160]}). Пришлите это сообщение в тред."}, status_code=500)


@app.get("/api/health")
def health():
    with db.pool.connection() as conn:
        conn.execute("SELECT 1")
    return {"ok": True, "env": settings.env_name, "places": places.key_ok()}


NAME_OK = re.compile(r"[A-Za-z0-9\u00C0-\u00D6\u00D8-\u00F6\u00F8-\u024F\u0370-\u03FF\u0400-\u0482\u048A-\u052F\u1E00-\u1EFF\-'’.,()\u00B7]")


def clean_name(x: str | None) -> str:
    """Имя без украшений из Telegram (HEAD 21.12: у Али Нуриден значок ¤ и «столбик» надстрочных знаков наезжали на соседние строки).
    Оставляем только латиницу, кириллицу (с казахскими буквами), греческие, цифры (их дальше ловит проверка анкеты),
    пробел и простую пунктуацию — всё прочее убираем. Тот же список — в миграции 204. Сначала NFC, чтобы «й», «ё» остались целыми."""
    import unicodedata
    x = unicodedata.normalize("NFC", x or "")
    x = "".join(" " if c.isspace() else c if NAME_OK.fullmatch(c) else "" for c in x)
    return re.sub(r"\s+", " ", x).strip()


def tidy_name(x: str | None) -> str | None:
    """«глеб  ФОКИН» → «Глеб Фокин»: лишние пробелы убрать, каждое слово (и часть после дефиса) — с заглавной (HEAD 27.11)."""
    x = clean_name(x)
    return " ".join("-".join(w[:1].upper() + w[1:].lower() for w in part.split("-")) for part in x.split(" ")) or None


def name_issue(p: dict) -> str:
    """Что не так с именем человека — для «Команды» HEAD: пустая строка, если «Имя Фамилия» по форме."""
    import re
    if not (p.get("first_name") and p.get("last_name")):
        return "нет имени или фамилии отдельно"
    if re.search(r"[A-Za-z]", f"{p['first_name']}{p['last_name']}"):
        return "латиницей"
    if p.get("full_name") != f"{p['first_name']} {p['last_name']}":
        return "показывается не как «Имя Фамилия»"
    return ""


NDA_ON_ROLE = True               # e2e (fake_api) выключает, чтобы не проходить соглашение в каждом сценарии
NDA_ROLES = {"marketer"}         # кто при первой роли из «Команды» сначала принимает соглашение о неразглашении и ИС


class RegisterIn(BaseModel):
    full_name: str
    phone: str | None = None


@app.post("/api/register")
def register(body: RegisterIn, user: dict = Depends(tg_user)):
    """Сам по ссылке. Статус pending, пока HEAD не назначит роль. HEAD узнаётся по ARTGAME_HEAD_TG_ID."""
    tg_id = int(user["id"])
    is_head = settings.head_tg_id and tg_id == settings.head_tg_id
    body.full_name = clean_name(body.full_name) or body.full_name.strip()   # без значков и «столбиков» из Telegram (HEAD 21.12)
    with db.pool.connection() as conn:
        existing = load_person(conn, tg_id)
        if existing:
            return existing
        row = conn.execute(
            """INSERT INTO people (tg_id, tg_username, full_name, phone, role_code, status)
               VALUES (%s,%s,%s,%s,%s,%s) RETURNING id""",
            (tg_id, user.get("username"), body.full_name.strip(), body.phone,
             "head" if is_head else None, "active" if is_head else "pending"),
        ).fetchone()
        hired = not is_head and hr.on_register(conn, row["id"], body.phone)   # принятый кандидат — роль сразу (HEAD 26.11)
        if is_head:
            conn.execute("INSERT INTO person_zones (person_id, zone_code) SELECT %s, code FROM zones WHERE code<>'marketing'", (row["id"],))
        db.audit(conn, row["id"], "register", "people", row["id"])
        p = load_person(conn, tg_id)
    if hired and settings.head_tg_id and settings.bot_token:
        try:
            from . import notify
            notify.SEND(settings.head_tg_id, f"Принятый кандидат вошёл в приложение: {body.full_name.strip()}. Роль уже стоит.")
        except Exception as e:  # noqa: BLE001
            print("register notify:", e)
    elif not is_head and settings.head_tg_id and settings.bot_token:
        try:   # HEAD узнаёт о заявке сразу, роль назначает во вкладке «Команда»
            from . import notify
            who = body.full_name.strip() + (f" (@{user['username']})" if user.get("username") else "")
            notify.SEND(settings.head_tg_id, f"Новый человек в приложении: {who}. Назначьте роль во вкладке «Команда».")
        except Exception as e:  # noqa: BLE001
            print("register notify:", e)
    return p


@app.get("/api/me")
def me(p: dict = Depends(current_person)):
    # селфи (HEAD 08.12): ссылка на своё фото и «попросить при входе»
    day_open = False
    if work.no_shift(p):   # HEAD 22.12: «Смены» у дизайнеров нет; вкладка — только закончить день, начатый раньше
        with db.pool.connection() as conn:
            day_open = bool(conn.execute("SELECT 1 FROM shifts WHERE person_id=%s AND status='open' LIMIT 1", (p["id"],)).fetchone())
    return {**p, "day_open": day_open, "photo_url": team.photo_url(p["id"], p.get("photo_at")), "photo_ask": team.photo_ask(p), "photo_must": team.photo_must(), "team_lead": team.is_lead(p), "team_people_only": team.people_only(p),
            "xt_on": p["status"] == "active" and xtasks.has(p), "xt_name": xtasks.NAME,   # раздел «Задачи от HEAD» — кому HEAD включил (22.12)
            "game_on": p["status"] == "active" and game.on(p), "owner": is_owner(p)}   # вкладка «Игра»: только HEAD и кому он открыл (HEAD 10.12)


class ProfileIn(BaseModel):
    """Анкета «Мои данные» (HEAD 09.11): человек заполняет сам; имя в приложении — отсюда, не из Telegram."""
    last_name: str = Field(min_length=2, max_length=60)
    first_name: str = Field(min_length=2, max_length=60)
    middle_name: str | None = Field(default=None, max_length=60)
    birth_date: date
    phone: str = Field(min_length=10, max_length=20)
    city: str = Field(min_length=2, max_length=60)
    emergency_name: str | None = Field(default=None, max_length=80)
    emergency_phone: str | None = Field(default=None, max_length=20)
    clothes_size: str | None = Field(default=None, max_length=10)
    nickname: str | None = Field(default=None, max_length=30)


@app.post("/api/profile")
def profile(body: ProfileIn, p: dict = Depends(current_person)):
    import re
    from datetime import datetime, timezone
    clean = lambda x: re.sub(r"\s+", " ", (x or "").strip()) or None   # noqa: E731
    first, last = tidy_name(body.first_name), tidy_name(body.last_name)
    if not re.fullmatch(r"[^\d@/:]{2,60}", first or "") or not re.fullmatch(r"[^\d@/:]{2,60}", last or ""):
        raise HTTPException(422, "Имя и фамилия — буквами, как в документах")
    today = date.today()
    if not (date(1940, 1, 1) <= body.birth_date <= date(today.year - 14, today.month, min(today.day, 28))):
        raise HTTPException(422, "Проверьте дату рождения")
    phone = re.sub(r"[^\d+]", "", body.phone)
    if len(re.sub(r"\D", "", phone)) < 10:
        raise HTTPException(422, "Телефон — полностью, с кодом")
    data = {"last_name": last, "first_name": first, "middle_name": clean(body.middle_name), "birth_date": body.birth_date,
            "phone": phone, "city": clean(body.city), "emergency_name": clean(body.emergency_name),
            "emergency_phone": clean(body.emergency_phone), "clothes_size": clean(body.clothes_size), "full_name": f"{first} {last}"}
    if "nickname" in body.model_fields_set:   # старая версия страницы поля не шлёт — никнейм, который вписал HEAD, не стираем
        data["nickname"] = clean(body.nickname)
    with db.pool.connection() as conn, conn.transaction():
        conn.execute(f"UPDATE people SET {', '.join(k + '=%s' for k in data)}, profile_at=%s WHERE id=%s",
                     (*data.values(), datetime.now(timezone.utc), p["id"]))
        db.audit(conn, p["id"], "profile", "people", p["id"], {k: v for k, v in data.items() if k in ("full_name", "city")})
        return load_person(conn, p["id"], by="id")


@app.get("/api/people")
def people(_: dict = Depends(require_head)):
    with db.pool.connection() as conn:
        rows = conn.execute(
            """SELECT p.id, p.full_name, p.tg_username, p.role_code, p.status, p.bitrix_user_id, p.city, p.phone, p.birth_date, p.last_name, p.first_name, p.middle_name, p.emergency_name, p.emergency_phone, p.clothes_size, p.profile_at, p.nickname, p.extra_roles, p.reels, p.extra_tasks, p.pays, p.pays_advances, p.can_gip, p.game, p.mkt_job, p.acting_role, p.acting_since, p.acting_promo, p.acting_note, p.print_exam_on, p.hour_rate, (SELECT jsonb_build_object('role', rc.to_role, 'on', rc.from_date) FROM role_changes rc WHERE rc.person_id=p.id AND rc.status='active' AND rc.applied_at IS NULL ORDER BY rc.from_date LIMIT 1) AS role_next, p.guest_until, p.onboard_from, p.photo_at, p.created_at AS since, (SELECT max(c.hired_at) FROM candidates c WHERE c.person_id=p.id) AS hired_at,
                      coalesce(array_agg(z.zone_code ORDER BY z.zone_code) FILTER (WHERE z.zone_code IS NOT NULL), '{}') AS zones
               FROM people p LEFT JOIN person_zones z ON z.person_id = p.id
               GROUP BY p.id ORDER BY p.created_at""").fetchall()
        # метки в «Команде» (HEAD 03.12): гость до …, новичок (принят за 30 дней), не прошёл ознакомление
        from .onboard import pending as onboard_pending
        for r in rows:
            r["onboard_left"] = len(onboard_pending(conn, r)) if r["onboard_from"] else 0
            r["newbie"] = bool(r["hired_at"] and datetime.now(timezone.utc) - r["hired_at"] < timedelta(days=30))
    for r in rows:
        r["name_issue"] = name_issue(r)
        r["photo_url"] = team.photo_url(r["id"], r.get("photo_at"))   # селфи в «Команде» (HEAD 08.12)
    return rows


class AssignIn(BaseModel):
    role_code: str | None = None
    zones: list[str] | None = None
    status: str | None = None   # active | blocked (уход: вход закрыт, история остаётся)
    bitrix_user_id: int | None = None   # пользователь Битрикса (0 — снять связку): по нему МОП видит свои сделки
    city: str | None = None             # город сотрудника: объект в другом городе — командировка (HEAD 08.11)
    mkt_job: str | None = None       # задача в отделе маркетинга (HEAD 14.11): lead/smm/stories/target/video, "" — без задачи
    reels: bool | None = None        # «Оплачиваемые рилс» (HEAD 09.11): «Продакшн» и рилс в оплату любому человеку
    extra_tasks: bool | None = None  # «Доп. задания от HEAD» (HEAD 05.12, пока только Глебу)
    can_gip: bool | None = None      # «Может быть куратором ГИП» (HEAD 05.12): кроме Главного, Про и Мастера печати
    game: bool | None = None         # «Игра (тест)» (HEAD 10.12): открыть вкладку «Игра»; ставит только лично HEAD
    pays_advances: bool | None = None   # «Оплачивает авансы» (HEAD 24.12: Дмитрий Яковлев): одобренный аванс — ему в бот; ставит лично HEAD
    pays: bool | None = None         # «Вносит оплаты клиентов» (HEAD 10.11): вкладка «Оплаты», любая сделка, с чеком
    acting_role: str | None = None   # и.о. (HEAD 09.11): "" — снять; права новой роли, ставка прежняя
    acting_promo: date | None = None  # день повышения (напр. 15.12 — день рождения команды)
    acting_note: str | None = None
    print_exam_on: date | None = None   # оператор печати сдал экзамен — с этого дня ставка pay.print.operator_exam (HEAD 13.11)
    no_print_exam: bool | None = None   # снять отметку экзамена
    hour_rate: float | None = None      # личная ставка в час (HEAD 15.11), 0 — снять: смены снова по ставкам роли из «Значений»
    first_name: str | None = Field(default=None, max_length=60)   # HEAD правит имя сам (27.11): показываем «Имя Фамилия»
    last_name: str | None = Field(default=None, max_length=60)
    nickname: str | None = Field(default=None, max_length=30)      # "" — убрать никнейм
    extra_roles: list[str] | None = None  # вторая роль (HEAD 08.11): напр. оператор печати + саппорт; ставки — по роли смены


@app.post("/api/people/{person_id}")
def assign(person_id: int, body: AssignIn, head: dict = Depends(require_head)):
    with db.pool.connection() as conn, conn.transaction():
        if not conn.execute("SELECT 1 FROM people WHERE id=%s", (person_id,)).fetchone():
            raise HTTPException(404, "no person")
        if body.role_code is not None:
            if not conn.execute("SELECT 1 FROM roles WHERE code=%s", (body.role_code,)).fetchone():
                raise HTTPException(400, "bad role")
            was = conn.execute("SELECT status, role_code FROM people WHERE id=%s", (person_id,)).fetchone()
            conn.execute("UPDATE people SET role_code=%s, status=CASE WHEN status='pending' THEN 'active' ELSE status END, updated_at=now() WHERE id=%s",
                         (body.role_code, person_id))
            if NDA_ON_ROLE and was["status"] == "pending" and not was["role_code"] and body.role_code in NDA_ROLES:
                # HEAD 07.12 «о неразглашении норм идея, добавляй»: маркетолог по общей ссылке — при входе соглашение о неразглашении и ИС
                from .onboard import require
                require(conn, person_id)
            if was["role_code"] != body.role_code:
                from .rolechange import cancel_pending
                cancel_pending(conn, person_id, body.role_code)
            # повышение: роль стала той, что исполнял, — «и.о.» снимается само (запись остаётся в журнале)
            conn.execute("""UPDATE people SET acting_role=NULL, acting_since=NULL, acting_promo=NULL, acting_note=NULL
                            WHERE id=%s AND acting_role=%s""", (person_id, body.role_code))
        if body.first_name is not None or body.last_name is not None:
            import re
            first, last = tidy_name(body.first_name), tidy_name(body.last_name)
            if not re.fullmatch(r"[^\d@/:]{2,60}", first or "") or not re.fullmatch(r"[^\d@/:]{2,60}", last or ""):
                raise HTTPException(422, "Имя и фамилия — буквами, оба поля")
            conn.execute("UPDATE people SET first_name=%s, last_name=%s, full_name=%s, updated_at=now() WHERE id=%s",
                         (first, last, f"{first} {last}", person_id))
        if body.nickname is not None:
            conn.execute("UPDATE people SET nickname=%s, updated_at=now() WHERE id=%s", (" ".join(body.nickname.split()) or None, person_id))
        if body.status is not None:
            if body.status not in ("active", "blocked"):
                raise HTTPException(400, "bad status")
            conn.execute("UPDATE people SET status=%s, updated_at=now() WHERE id=%s", (body.status, person_id))
        if body.bitrix_user_id is not None:
            uid = body.bitrix_user_id or None
            if uid and conn.execute("SELECT 1 FROM people WHERE bitrix_user_id=%s AND id<>%s", (uid, person_id)).fetchone():
                raise HTTPException(409, "этот пользователь Битрикса уже связан с другим человеком")
            conn.execute("UPDATE people SET bitrix_user_id=%s, updated_at=now() WHERE id=%s", (uid, person_id))
        if body.city is not None:
            conn.execute("UPDATE people SET city=%s, updated_at=now() WHERE id=%s", (body.city.strip() or None, person_id))
        if body.extra_roles is not None:
            main = conn.execute("SELECT role_code FROM people WHERE id=%s", (person_id,)).fetchone()["role_code"]
            extra = list(dict.fromkeys(r for r in body.extra_roles if r and r not in ("head", main)))
            if extra and len(conn.execute("SELECT code FROM roles WHERE code = ANY(%s)", (extra,)).fetchall()) != len(extra):
                raise HTTPException(400, "bad role")
            conn.execute("UPDATE people SET extra_roles=%s, updated_at=now() WHERE id=%s", (extra, person_id))
        if body.mkt_job is not None:
            if body.mkt_job not in ("", "lead", "smm", "stories", "target", "video"):
                raise HTTPException(400, "bad mkt_job")
            conn.execute("UPDATE people SET mkt_job=%s, updated_at=now() WHERE id=%s", (body.mkt_job or None, person_id))
        if body.reels is not None:
            conn.execute("UPDATE people SET reels=%s, updated_at=now() WHERE id=%s", (body.reels, person_id))
        if body.extra_tasks is not None:
            conn.execute("UPDATE people SET extra_tasks=%s, updated_at=now() WHERE id=%s", (body.extra_tasks, person_id))
        if body.pays is not None:
            conn.execute("UPDATE people SET pays=%s, updated_at=now() WHERE id=%s", (body.pays, person_id))
        if body.game is not None:
            if not is_owner(head):
                raise HTTPException(403, "игру открывает только HEAD лично")
            conn.execute("UPDATE people SET game=%s, updated_at=now() WHERE id=%s", (body.game, person_id))
            db.audit(conn, head["id"], "game_access", "people", person_id, {"on": body.game})
        if body.pays_advances is not None:
            if not is_owner(head):
                raise HTTPException(403, "оплату авансов назначает только HEAD лично")
            conn.execute("UPDATE people SET pays_advances=%s, updated_at=now() WHERE id=%s", (body.pays_advances, person_id))
            db.audit(conn, head["id"], "pays_advances", "people", person_id, {"on": body.pays_advances})
            if body.pays_advances:   # одобренные, которые до галочки ушли «оплатить» лично HEAD, — плательщику в ближайшие 15 минут (notify)
                conn.execute("UPDATE advance_requests SET payer_notified_at=NULL WHERE status='approved'")
        if body.can_gip is not None:
            conn.execute("UPDATE people SET can_gip=%s, updated_at=now() WHERE id=%s", (body.can_gip, person_id))
        if body.acting_role is not None:
            a = body.acting_role or None
            if a and (a == "head" or not conn.execute("SELECT 1 FROM roles WHERE code=%s", (a,)).fetchone()):
                raise HTTPException(400, "bad role")
            conn.execute("""UPDATE people SET acting_role=%s, acting_since=CASE WHEN %s::text IS NULL THEN NULL
                            WHEN acting_role IS DISTINCT FROM %s THEN current_date ELSE acting_since END,
                            acting_promo=CASE WHEN %s::text IS NULL THEN NULL ELSE acting_promo END, updated_at=now() WHERE id=%s""",
                         (a, a, a, a, person_id))
        if body.acting_promo is not None:
            conn.execute("UPDATE people SET acting_promo=%s, updated_at=now() WHERE id=%s", (body.acting_promo, person_id))
        if body.print_exam_on is not None or body.no_print_exam:
            from .grow import set_exam   # дата экзамена = пункт 1 пути «Оператор → Мастер печати»
            set_exam(conn, person_id, head["id"], None if body.no_print_exam else body.print_exam_on)
        if body.hour_rate is not None:
            if body.hour_rate < 0:
                raise HTTPException(400, "bad rate")
            conn.execute("UPDATE people SET hour_rate=%s, updated_at=now() WHERE id=%s", (body.hour_rate or None, person_id))
        if body.acting_note is not None:
            conn.execute("UPDATE people SET acting_note=%s, updated_at=now() WHERE id=%s", (body.acting_note.strip() or None, person_id))
        if body.zones is not None:
            conn.execute("DELETE FROM person_zones WHERE person_id=%s", (person_id,))
            for z in body.zones:
                conn.execute("INSERT INTO person_zones (person_id, zone_code) VALUES (%s,%s)", (person_id, z))
        db.audit(conn, head["id"], "assign", "people", person_id, body.model_dump(mode="json", exclude_none=True))
        return conn.execute("SELECT id, role_code, status, extra_roles, reels, extra_tasks, pays, pays_advances, can_gip, game, mkt_job, acting_role, acting_since, acting_promo, acting_note, print_exam_on, hour_rate, full_name, first_name, last_name, nickname FROM people WHERE id=%s", (person_id,)).fetchone()


@app.get("/api/constants")
def constants(p: dict = Depends(current_person)):
    """Последний снимок «Значений», только ключи, которые видит роль человека."""
    with db.pool.connection() as conn:
        row = conn.execute("SELECT fetched_at, values FROM constants_versions ORDER BY id DESC LIMIT 1").fetchone()
    if not row:
        return {"values": {}, "fetched_at": None}
    return {"fetched_at": row["fetched_at"], "values": consts.visible(row["values"], p["role_code"])}


@app.post("/api/constants/refresh")
def constants_refresh(head: dict = Depends(require_head)):
    """Кнопка HEAD «обновить константы сейчас»."""
    values = consts.parse_rows(consts.fetch_rows())
    with db.pool.connection() as conn:
        changed = consts.store_if_changed(conn, values)
        db.audit(conn, head["id"], "constants_refresh", data={"changed": changed, "keys": len(values)})
    return {"changed": changed, "keys": len(values)}
