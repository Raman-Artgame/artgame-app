"""Бот продаж в WhatsApp и Instagram (HEAD 30.11.2026).

HEAD 30.11: «пусть пишет вне рабочего времени МОП и подсказывает во время рабочего»; «кто написал относительно вакансии —
всё через бота, и в Instagram, и в WhatsApp, эти люди автоматически попадают в лидах в вакансии в столбец».
Правила и тексты — Claude Doc «Ночной бот ARTGAME — тексты и правила» (версия 2 по «Алгоритму ОП 2026», «да» HEAD 30.11).

Как работает (таймер каждые 2 минуты, artgame-salesbot@):
  • читает открытые диалоги линий Ваззапа (3 — WhatsApp, 5 — Instagram) за двое суток — как chats.py;
  • ВНЕ рабочих часов МОП (mop.work_from–mop.work_to, дни mop.work_days): клиент написал последним → бот отвечает по
    скрипту (ИИ по правилам, без ключа — по шагам). Жалоба, скидка, договор, оплата, звонок, >1000 м², VIP → одно
    «передал менеджеру, он ответит утром», дальше молчит. Утром МОП получает расклад;
  • В рабочие часы бот клиенту не пишет, а подсказывает МОП в Telegram: новый диалог → расклад и черновик ответа;
    клиент ждёт bot.mop_nudge_min (10) мин → напоминание с черновиком; mop.reply_min (30) → «горит»;
    bot.head_min (120) → второе напоминание МОП (HEAD 02.12: HEAD бот не пишет);
    bot.day_reply_min (5, HEAD 03.12; 0 = выкл.): НОВЫЙ клиент ждёт столько минут → бот сам ведёт его по скрипту и пишет МОП
    «подхватите» (после случая 02.12: днём заявку из Instagram никто не взял). Если с клиентом писал человек (МОП, дизайнер,
    ГИП) в диалоге или в чате за 7 дней — бот клиенту не пишет (03.12: влез в утверждение эскиза у дизайнера);
    bot.hold_min (60): клиент сотрудника ждёт столько — бот один раз «менеджер ответит сегодня до …», МОП — «ответьте»;
    bot.lead_head_min (120): лид столько без ответа человека — сигнал HEAD (вариант 3 на карточке 03.12);
  • ВАКАНСИИ — в любое время: бот шлёт анкету HR (ссылка по направлению), лид → колонка «Вакансии…»,
    название «Вакансия — Имя — Город — Специализация», в продажи не идёт.
Клиенту пишет через API Ваззапа (ARTGAME_WAZZUP_KEY); без ключа ответы клиенту не уходят — бот шлёт их МОП как черновик.
Цены — только из «Значений» (через price.*_DEF по умолчанию, как калькулятор), итоговую сумму бот не называет.
"""
import json
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import httpx

from . import bx, chats, constants, db, openline, voice
from .config import settings
from .price import FIX_DEF, LEVEL_DEF, PRINT_DEF

TZ = ZoneInfo("Asia/Almaty")
LINES = {"3": "whatsapp", "5": "instagram"}
DAYS = 2
MAX_DIALOGS = 40
FRESH_MIN = 45            # на старые неотвеченные сообщения (до запуска бота) не отвечаем — только подсказка МОП
TYPING_SEC = 60           # клиент часто пишет двумя-тремя сообщениями подряд: ждём минуту тишины
MAX_BOT_MSGS = 10         # сколько раз бот пишет в один диалог за ночь
HISTORY_PAGES, HISTORY_REAL = 4, 20   # история чата: сколько страниц по 50 листаем и сколько живых сообщений хватает
ENGAGED_DAYS = 7          # человек писал клиенту за эти дни — бот клиенту не пишет (HEAD 03.12, эскиз у дизайнера)
WZ_LINK = re.compile(r"app\.wazzup24\.com/[\w-]+/chat/(\w+)/([^/\s\]\[\"<]+)/([0-9a-f-]{36})")
DEF = {"bot.mop_nudge_min": 10, "mop.reply_min": 30, "bot.head_min": 120, "mop.work_from": 10, "mop.work_to": 19,
       "mop.work_days": "1-6", "bot.day_reply_min": 5,
       "bot.hold_min": 60, "bot.lead_head_min": 120}   # HEAD 03.12, вариант 3: новому — через 5 мин, страховка 1 ч, лид 2 ч — HEAD
JOB_URL = {"art": "art", "print": "print", "design": "design", "video": "video", "mop": "mop"}
HANDOVER = re.compile(r"скидк|дешевл\w* можно|договор|счёт|счет на|оплат|рассрочк|наличн|без ндс|жалоб|гаранти|"
                      r"позвон|перезвон|созвон|встрет|встреч|верните|претензи|обман|ужас", re.I)
# Клиент отказался или просто закрыл разговор (Ануар 04.12: клиент «решили не делать пока», а бот через час — «Менеджер
# ответит завтра в 10:00»). На такое бот клиенту не пишет ничего; при отказе МОП — одна заметка «закройте с причиной».
REFUSE = re.compile(r"(?:решил\w*|передумал\w*)\s+не\b|\bне\s+(?:будем|буду|интересно|актуально|заказыва\w*|планиру\w*|потянем)\b|"
                    r"\bуже не\s+(?:нужно|надо)|неактуальн|передумал|отказыва\w*|откажемся|нашли (?:другого|других|исполнител)|"
                    r"уже (?:сделали|заказали)|в другой раз|отложил\w*|откладыва\w*", re.I)
CLOSING = re.compile(r"^(?:(?:спасибо|спс|благодар\w*|большое|вам|хорошо|ок(?:ей)?|okay|ok|понял\w*|ясно|принято|договорились|"
                     r"до свидания|всего доброго|рахмет|ага|угу|[👍🙏👌🤝❤😊🙂👏💪✅🔥🥰😍💯])[\s!.,)👍🙏👌🤝❤😊🙂👏💪✅🔥🥰😍💯\ufe0f\U0001F3FB-\U0001F3FF]*)+$", re.I)


def refused(msgs: list) -> bool:
    """Последние сообщения клиента (после последнего ответа нашей стороны) — отказ."""
    tail = []
    for m in reversed(msgs):
        if m["who"] in ("out", "bot"):
            break
        if m["who"] == "client" and m["text"]:
            tail.append(m["text"])
    return bool(tail) and any(REFUSE.search(x) for x in tail)


def closing(msgs: list) -> bool:
    """Клиент ответил только «спасибо / хорошо / ок» — отвечать нечего."""
    last = next((m for m in reversed(msgs) if m["who"] != "system"), None)
    if not last or last["who"] != "client":
        return False
    # реакция ❤️/👍 на наше сообщение приходит с его цитатой «>>…» — смотрим только слова клиента (25.12, лид 7299)
    own = "\n".join(x for x in last["text"].splitlines() if not x.lstrip().startswith(">")).strip()
    return bool(own and CLOSING.match(own))


# Instagram-сторис (HEAD 18.12: «бот ересь пишет»): Ваззап присылает упоминание нас в чужой сторис как «You mentioned in
# the story» + видео, а ответ на нашу сторис — «Reply to video story\r\n<текст>». Видео бот не видит, это не заявка: партнёры
# (hantso.media), знакомые, сотрудники отмечают нас, а бот отвечал продажей и по 2–3 раза «видео не вижу». Теперь такое
# сообщение — who="story": бот клиенту не пишет, МОП не дёргает, «горит» не загорается. Ответ на сторис с вопросом
# («сколько стоит такое?», «хочу так же») — обычное сообщение клиента.
STORY_MENTION = re.compile(r"^\s*(?:you (?:were )?mentioned(?: you)? in (?:the|their|your|a|his|her) story|mentioned you in (?:their|a|his|her) story|"
                           r"story mention|(?:пользователь )?упомянул\w*(?:\(-а\))? вас в (?:своей )?истори\w*)\s*[.!]?\s*$", re.I)
STORY_REPLY = re.compile(r"^\s*(?:reply to (?:\w+ )?story|replied to your story|ответил\w*(?:\(-а\))? на (?:вашу )?истори\w*|ответ на (?:вашу )?истори\w*)"
                         r"\s*[:\-]?\s*", re.I)
STORY_ASK = re.compile(r"\?|сколько|цен[аыуе]|стоим|прайс|расч[её]т|хочу|хотим|хотел|нужн|надо|можно ли|закаж|заказ|сдела|"
                       r"роспис|расписа|печат|картин|интерес|связат|номер|телефон|адрес|где вы|как с вами|қанша|бағас", re.I)


def story(text: str) -> tuple[bool, str] | None:
    """Сообщение-сторис → (шум, текст): шум — упоминание или ответ на сторис без вопроса. None — обычное сообщение."""
    if STORY_MENTION.match(text or ""):
        return True, "(упомянул нас в сторис)"
    m = STORY_REPLY.match(text or "")
    if not m:
        return None
    rest = text[m.end():].strip()
    return (not STORY_ASK.search(rest)), f"(ответ на сторис) {rest}".strip()


# Соискатель (лид 7401, 29.12: «Вы нанимаете сотрудников?» → «бот не понял ответ»). Здесь — только однозначные фразы; остальное
# решает ИИ (job=true). «Нам нужны художники для кафе», «требуется роспись», «пришлите портфолио работ» — это клиент, не соискатель.
_WHO = r"(?:художни|сотрудни|работни|мастер|люд(?:ей|и)|персонал|дизайнер|менеджер|оператор|помощни|маляр|саппорт|видеограф|монтаж[её]р)"
JOB = re.compile(r"ваканси|ищу (?:работу|подработк)|резюме|подработк|стажиров|пройти практику|трудоустро|"
                 r"(?:нанима|набира)(?:ете|ешь)|(?:вед[её]те|идёт|идет|открыт\w*|есть) (?:ли )?(?:у вас )?набор|"
                 r"(?:ищете|бер[её]те|принимаете)(?: ли)?(?: вы)?(?: к себе)?(?: новых)? " + _WHO + r"|"
                 r"(?:возьм[её]те|бер[её]те|принимаете|возьмите|примите)(?: ли)?(?: \w+){0,2} (?:на работу|в (?:вашу )?команду)|"
                 r"(?:вам|у вас)(?: \w+){0,2} (?:нужны|требуются|не нужны)(?: ли)?(?: \w+)? " + _WHO + r"|"
                 r"(?:нужны|требуются) ли(?: вам| у вас)?(?: \w+)? " + _WHO + r"|"
                 r"(?:хочу|хотел\w*(?: бы)?|хотим|могу|можно|можем)(?: ли)?(?: мы| я)?(?: бы)? (?:у вас |к вам )(?:работать|поработать|устроиться|на работу)|"
                 r"устроиться (?:к вам|на работу)|(?:хочу|хотел\w*(?: бы)?|можно)(?: \w+)? (?:к вам )?в (?:вашу )?команду|"
                 r"есть (?:ли )?(?:у вас )?работа для|"
                 r"жұмыс (?:іздеп|іздейм|керек пе|бар ма)|жумыс (?:издеп|издейм|бар ма)|жұмысқа (?:ал|орналас|тұр)|жумыска (?:ал|орналас|тур)", re.I)


# ---------- значения и время ----------

def vals() -> dict:
    with db.pool.connection() as conn:
        v = constants.latest(conn)
    return {**DEF, **v}


def _days(spec) -> set[int]:
    """«1-6» → пн–сб (isoweekday), «1-5,7» тоже понимаем."""
    out = set()
    for part in str(spec or "1-6").replace(" ", "").split(","):
        if "-" in part:
            a, b = part.split("-", 1)
            if a.isdigit() and b.isdigit():
                out |= set(range(int(a), int(b) + 1))
        elif part.isdigit():
            out.add(int(part))
    return out or set(range(1, 7))


def _hour(v) -> float:
    s = str(v)
    if ":" in s:
        h, m = s.split(":", 1)
        return int(h) + int(m or 0) / 60
    return float(s)


def work_time(v: dict, now: datetime) -> bool:
    now = now.astimezone(TZ)
    h = now.hour + now.minute / 60
    return now.isoweekday() in _days(v.get("mop.work_days")) and _hour(v["mop.work_from"]) <= h < _hour(v["mop.work_to"])


def next_open(v: dict, now: datetime) -> str:
    """Когда менеджер ответит: «сегодня в 10:00» / «завтра в 10:00» / «в понедельник в 10:00»."""
    now = now.astimezone(TZ)
    fh = _hour(v["mop.work_from"])
    hm = f"{int(fh)}:{int(round((fh % 1) * 60)):02d}"
    days = _days(v.get("mop.work_days"))
    for add in range(0, 8):
        d = (now + timedelta(days=add)).date()
        if d.isoweekday() not in days:
            continue
        if add == 0 and now.hour + now.minute / 60 >= fh:
            continue
        word = "сегодня" if add == 0 else "завтра" if add == 1 else \
            ["в понедельник", "во вторник", "в среду", "в четверг", "в пятницу", "в субботу", "в воскресенье"][d.isoweekday() - 1]
        return f"{word} в {hm}"
    return f"утром в {hm}"


# ---------- диалог ----------

def _users(hist: dict) -> dict:
    us = hist.get("users")
    return {str(k): u for k, u in us.items()} if isinstance(us, dict) else \
        {str(u.get("id")): u for u in chats._vals(us) if isinstance(u, dict)}


def parse(hist: dict) -> dict:
    """Сообщения по порядку: who = client | out (МОП или бот) | system; канал Ваззапа из системной ссылки."""
    users = _users(hist)
    msgs, wz, files, audio = [], None, {}, {}
    for f in chats._vals(hist.get("files")):
        if isinstance(f, dict):
            # голосовые Instagram через Ваззап приходят mp3 с type=audio и isvoicenote=false (Ануар 08.12: не расшифровывались)
            files[str(f.get("id"))] = kind = "audio" if f.get("isvoicenote") or f.get("type") == "audio" else (f.get("type") or "file")
            if kind == "audio" and str(f.get("id") or "").isdigit():
                audio[int(f["id"])] = {"url": f.get("urldownload") or f.get("urlDownload") or "",
                                       "ext": str(f.get("extension") or "ogg").lower()[:5]}
    for m in chats._vals(hist.get("message")):
        if not isinstance(m, dict):
            continue
        text = str(m.get("text") or "")
        sid = str(m.get("senderid") or "0")
        if sid == "0":
            who = "system"
            hit = WZ_LINK.search(text)
            if hit and not wz:
                wz = {"chatType": hit.group(1), "chatId": hit.group(2), "channelId": hit.group(3)}
        else:
            u = users.get(sid) or {}
            client = (u.get("connector") or u.get("type") == "extranet") and not chats.is_out(text)
            who = "system" if chats.is_auto(text) else "client" if client else "out"
        params = m.get("params") if isinstance(m.get("params"), dict) else {}
        fids = params.get("fileId") or []
        kinds = [files.get(str(i), "file") for i in fids]
        body = clean(text)
        st_ = story(body) if who == "client" else None
        if st_:
            who, body = ("story" if st_[0] else who), st_[1]
            kinds = [] if st_[0] else kinds   # видео чужой сторис — не фото стены клиента
        msgs.append({"id": int(m["id"]) if str(m.get("id") or "").isdigit() else 0, "at": chats._dt(m.get("date")),
                     "who": who, "text": body, "files": kinds,
                     "comment": who == "client" and text.lstrip().startswith("Комментарий к"),
                     "mid": str((params.get("connectorMid") or [""])[0] or ""),
                     "audio": [int(i) for i in fids if str(i).isdigit() and int(i) in audio]})
    msgs.sort(key=lambda x: (x["at"] or datetime.min.replace(tzinfo=timezone.utc), x["id"]))
    mark = False   # родной Instagram: комментарий — обычное сообщение, а что это комментарий, сказано в системной записи перед ним
    for m in msgs:
        if m["who"] == "system":
            mark = mark or bool(openline.COMMENT.search(m["text"]))
        elif m["who"] == "client":
            m["comment"], mark = m["comment"] or mark, False
    name = next((u.get("name") for u in users.values() if u.get("connector")), "") or ""
    name = "" if name.strip().lower() in ("гость", "guest") else name   # родной Instagram не отдаёт имя: «Здравствуйте, Гость!» не пишем
    return {"msgs": msgs, "wz": wz, "name": name.strip(), "chat_id": int(hist.get("chatId") or 0) or None, "audio": audio}


def _history(chat_id: int) -> list:
    """Вся переписка чата, а не один диалог: Битрикс режет переписку на диалоги, и без этого
    клиент, писавший неделю назад, выглядит новым (HEAD 03.12 «агенты будут понимать контекст?»).
    Пока диалог никто не взял, Битрикс каждые 10 минут пишет «Обращение перенаправлено…» — за ночь это целая страница в 50
    сообщений без единого живого. Поэтому листаем назад, пока не наберём HISTORY_REAL живых (не больше HISTORY_PAGES страниц)."""
    from . import replyctx
    out, last = [], None
    for _ in range(HISTORY_PAGES):
        j = bx.read("im.dialog.messages.get", {"DIALOG_ID": f"chat{chat_id}", "LIMIT": 50, **({"LAST_ID": last} if last else {})}, fresh=True)
        page = replyctx.from_dialog(j["result"]) if isinstance(j, dict) and isinstance(j.get("result"), dict) else []
        out = replyctx.merge(page, out)
        ids = [m["id"] for m in page if m["id"]]
        if len(page) < 50 or not ids or min(ids) == last or sum(m["who"] != "system" for m in out) >= HISTORY_REAL:
            break
        last = min(ids)
    return out


HISTORY = _history  # тесты подменяют


def with_history(p: dict) -> dict:
    """Для ИИ — диалог вместе с прошлыми обращениями клиента. Тайминги бота по-прежнему считаются по текущему диалогу."""
    if not p.get("chat_id") or p.get("_full"):
        return p
    from . import replyctx
    try:
        old = HISTORY(p["chat_id"])
    except Exception as ex:  # noqa: BLE001 — нет истории: отвечаем по текущему диалогу
        print("salesbot history:", str(ex)[:120])
        return p
    msgs = replyctx.merge(old, p["msgs"])
    try:   # прошлые голосовые — только готовые расшифровки
        with db.pool.connection() as conn:
            voice.fill(conn, msgs, p.get("audio") or {})
    except Exception as ex:  # noqa: BLE001
        print("salesbot voice history:", str(ex)[:120])
    return {**p, "msgs": msgs, "_full": True}


def clean(text: str) -> str:
    t = text.split(chats.WZ_SYS)[0]                                     # отказ Ваззапа — наш текст до него
    t = re.sub(r"^[\s\S]*?=== Исходящее сообщение[^\n]*?===\s*", "", t)   # «…, автор: Битрикс24 (Имя) ===» и цитата «>>…» перед ним
    t = t.replace(chats.OUT_MARK, "").strip(" =\n")
    t = re.sub(r"\[/?(?:b|i|u|s|br|url[^\]]*|user[^\]]*)\]", "", t, flags=re.I)
    return t.strip()


def _norm(s: str) -> str:
    return re.sub(r"\W+", "", (s or "").lower())[:60]


def tag_bot(msgs: list, bot_texts: list[str]) -> None:
    """Наши сообщения приходят в Битрикс исходящими от Ваззапа — узнаём их по тексту и помечаем who=bot."""
    key = lambda x: _norm(x) or (x or "").strip()   # ответ смайликами под комментарием — сравниваем как есть
    mine = {key(re.sub(r"^\[коммент [^\]]*\] ", "", t)) for t in bot_texts if t}
    for m in msgs:
        if m["who"] == "out" and key(m["text"]) in mine:
            m["who"] = "bot"


def repeat(text: str, sent: list[str]) -> bool:
    """Бот уже писал в этот диалог то же по смыслу (HEAD 18.12: «видео не вижу» по 2–3 раза) — второй раз не шлём."""
    from difflib import SequenceMatcher
    a = re.sub(r"\W+", " ", (text or "").lower()).strip()
    return bool(a) and any(SequenceMatcher(None, a, re.sub(r"\W+", " ", (x or "").lower()).strip()).ratio() >= 0.6 for x in sent)


def waiting_since(msgs: list) -> datetime | None:
    w = None
    for m in reversed(msgs):
        if m["who"] in ("system", "story"):   # сторис-упоминание — не вопрос, ответа не ждёт
            continue
        if m["who"] != "client":
            break
        w = m["at"] or w
    return w


# ---------- что сказал клиент (правила; ИИ — ниже) ----------

SERVICES = [("роспис", "mural"), ("рисун", "mural"), ("печат", "print"), ("принт", "print"), ("картин", "picture"),
            ("покрас", "paint"), ("покраск", "paint"), ("фикс", "fix"), ("каталог", "fix"), ("дизайн", "design")]
CITY = [("астан", "Астана"), ("нур-султан", "Астана"), ("шымкент", "Шымкент"), ("алмат", "Алматы"), ("караганд", "Караганда"),
        ("кокшет", "Кокшетау"), ("павлодар", "Павлодар"), ("актоб", "Актобе"), ("атырау", "Атырау"), ("тараз", "Тараз"),
        ("туркестан", "Туркестан"), ("костана", "Костанай"), ("усть-камен", "Усть-Каменогорск"), ("семей", "Семей"),
        ("актау", "Актау"), ("кызылорд", "Кызылорда"), ("петропавл", "Петропавловск"), ("уральск", "Уральск"),
        ("талдыкорг", "Талдыкорган"), ("бурабай", "Бурабай"), ("щучинск", "Щучинск")]


def facts(msgs: list) -> dict:
    texts = [m["text"] for m in msgs if m["who"] == "client"]
    low = " \n".join(texts).lower()
    f: dict = {"photos": sum(1 for m in msgs if m["who"] == "client" for k in m["files"] if k == "image")}
    f["city"] = next((c for k, c in CITY if k in low), "")
    if not f["city"]:   # «В каком городе?» → «Кентау»: короткий ответ на вопрос о городе и есть город
        for i, m in enumerate(msgs):
            if m["who"] in ("bot", "out") and "в каком городе" in m["text"].lower():
                nxt = next((x for x in msgs[i + 1:] if x["who"] == "client" and x["text"]), None)
                if nxt and len(nxt["text"].split()) <= 3 and not re.search(r"\d|\?", nxt["text"]):
                    f["city"] = nxt["text"].strip(" .!").title()
    f["service"] = next((s for k, s in SERVICES if k in low), "")
    m = re.search(r"(\d+(?:[.,]\d+)?)\s*(?:м2|м²|кв\.?\s*м|квадрат|метр\w* квадрат)", low) or \
        re.search(r"(\d+(?:[.,]\d+)?)\s*(?:на|x|х|×|\*)\s*(\d+(?:[.,]\d+)?)\s*(?:м\b|метр)", low)
    if m:
        f["area"] = round(float(m.group(1).replace(",", ".")) * (float(m.group(2).replace(",", ".")) if m.lastindex == 2 else 1), 1)
    m = re.search(r"(?:к|до)\s+(\d{1,2}[./]\d{1,2}|\d{1,2}\s+\w+бр\w*|нов\w+ год\w*|концу \w+|\w+ недел\w*)", low)
    if m or re.search(r"срочн|как можно скорее|завтра|на этой неделе", low):
        f["deadline"] = m.group(0) if m else "срочно"
    m = re.search(r"бюджет\D{0,20}(\d[\d\s]{2,})|(\d[\d\s]{2,})\s*(?:тг|тенге|₸|тыс)", low)
    if m:
        f["budget"] = (m.group(1) or m.group(2)).strip()
    m = re.search(r"(?:\+7|8)[\s(-]*7\d{2}[\s)-]*\d{3}[\s-]*\d{2}[\s-]*\d{2}", " ".join(texts))
    if m:
        f["phone"] = m.group(0)
    if re.search(r"потол", low):
        f["ceiling"] = True
    if re.search(r"(?:высот\w*|на высоте)\s*\D{0,10}(\d+)", low) or re.search(r"фасад|улиц", low):
        f["height"] = True
    f["job"] = bool(JOB.search(low))
    f["handover"] = bool(HANDOVER.search(texts[-1] if texts else ""))
    return {k: x for k, x in f.items() if x not in ("", None, False) or k == "photos"}


def job_kind(low: str) -> str:
    if re.search(r"печат|принт|оператор", low):
        return "print"
    if re.search(r"дизайн", low):
        return "design"
    if re.search(r"видео|монтаж|съёмк|съемк|smm|рилс", low):
        return "video"
    if re.search(r"продаж|менеджер|моп", low):
        return "mop"
    return "art"


JOB_TITLE = {"art": "Художник", "print": "Печать", "design": "Дизайнер", "video": "Видео", "mop": "Продажи"}


JOB_SENT = re.compile(r"[?&]job=\w+")   # анкета в переписке уже есть (бот или МОП)


def job_text(link: str) -> str:
    return ("Здравствуйте! Спасибо за интерес к работе в ARTGAME. Заполните, пожалуйста, анкету — 5–7 минут, с фото "
            f"ваших работ: {link} Мы посмотрим и ответим в течение 2 дней.")


def job_link(kind: str, channel: str, lead: int | None = None) -> str:
    """Ссылка-анкета соискателю; &lead= — номер лида, чтобы HR видел, кто из позванных анкету не заполнил (HEAD 03.12)."""
    base = settings.public_origin.rstrip("/") + "/"
    return f"{base}?job={JOB_URL.get(kind, 'art')}&src={'instagram' if channel == 'instagram' else 'wa'}" + (f"&lead={lead}" if lead else "")


# ---------- цены (Алгоритм ОП 3.3) ----------

def _k(n: float) -> str:
    return f"{n / 1000:g}".replace(".", ",")


def _money(n: float) -> str:
    return f"{int(round(n)):,}".replace(",", " ") + " ₸"


def price_phrase(f: dict, v: dict) -> str:
    """Фраза ориентира из алгоритма. Цифры — из «Значений», по умолчанию — как в калькуляторе."""
    g = lambda k, d: float(v.get(k) or d)   # noqa: E731
    lo, hi = g("mural.easy.a", LEVEL_DEF["easy"][0]), g("mural.hard.a", LEVEL_DEF["hard"][0])
    mn = g("min_order", 120000)
    s = f.get("service")
    if s == "print":
        pts = [(g(f"print.calc.p{i}.m2", PRINT_DEF[i - 1][0]), g(f"print.calc.p{i}.rate", PRINT_DEF[i - 1][1])) for i in range(1, 6)]
        steps = ", ".join(f"до {pts[i + 1][0]:g} м² — {_k(r)} тыс." if i + 1 < len(pts) else f"от {m:g} м² — {_k(r)} тыс."
                          for i, (m, r) in enumerate(pts))
        return (f"Печать на стене считаем за м², чем больше площадь, тем дешевле: {steps} ₸ за м². Доработка художниками "
                f"входит. Минимальный заказ — {_money(mn)}. Точную сумму пришлём в коммерческом предложении.")
    if s == "paint":
        return (f"Покраска — от {_money(g('paint.rate_from', 5000))} за м² вместе с материалом, берём объекты от "
                f"{g('paint.min_m2', 200):g} м². Точную сумму пришлём в коммерческом предложении.")
    if s == "picture":
        return "Картины — от 35 000 ₸ за небольшой формат, дальше цена зависит от размера и материала. Менеджер посчитает точно."
    if s == "fix":
        fx = [g(f"fix.{k}", FIX_DEF[k][1]) for k in ("lite", "hard", "excl")]
        return (f"Готовые рисунки из каталога по фиксированной цене: {' / '.join(_money(x) for x in fx)} "
                f"(лёгкий, сложный, эксклюзив), в Астане и Шымкенте. Менеджер пришлёт каталог.")
    out = (f"Расчёт у нас индивидуальный: он зависит от детализации, сроков, работы на высоте и площади. Чтобы вы могли "
           f"сориентироваться: роспись стоит от {_k(lo)} до {_k(hi)} тысяч за м² в зависимости от сложности, а на площади "
           f"от 100 м² ставка ниже. Минимальный заказ — {_money(mn)}. Точную сумму пришлём в коммерческом предложении.")
    a = f.get("area")
    if a and 0 < a < 100:
        out += f" На {a:g} м² это примерно {_k(max(mn, a * lo))}–{_k(max(mn, a * hi))} тысяч ₸."
    return out


def big(f: dict) -> bool:
    return bool((f.get("area") or 0) > 1000 or f.get("ceiling") and f.get("service") == "mural")


# HEAD 01.12 («когда он сомневается — переносить на МОП срочно»; скрин: «3 корпуса школы, на много миллионов» — бот спрашивал
# площадь дальше): крупный проект и сомнение бота — сразу МОП (и HEAD), клиенту одно сообщение, дальше бот молчит.
HOT = re.compile(r"школ|корпус|\bтц\b|торгов\w* (?:центр|дом)|отел|гостиниц|бизнес.?центр|\bбц\b|миллион|\bмлн|тендер|госзакуп|"
                 r"акимат|несколько объект|сеть (?:кафе|магазин|ресторан|клиник)|завод|больниц|поликлиник|детск\w* сад|"
                 r"университет|колледж|образовательн\w* центр|учебн\w* центр|центр развития|жк\b|жил\w* комплекс|застройщик|аэропорт|вокзал|стадион|фасад", re.I)
OFFSCRIPT = re.compile(r"когда (?:сможете|начн|приступ)|сколько (?:дней|времени)|материал|краск\w* как|гаранти|пример\w* (?:работ|похож)|"
                       r"портфолио|отзыв|адрес (?:офис|студи)|где вы находитесь|вы (?:ип|тоо)|работаете ли", re.I)
ASK_KEYS = [("в каком городе", "city"), ("что хотите сделать", "service"), ("примерно площадь", "area")]


def triage(p: dict, f: dict) -> tuple[str, str]:
    """→ (вид, почему): ("hot", …) — крупный проект, ("doubt", …) — бот не уверен; ("", "") — бот продолжает сам."""
    client = [m for m in p["msgs"] if m["who"] == "client" and m["text"]]
    low = " ".join(m["text"].lower() for m in client)
    hit = HOT.search(low)
    if hit:
        return "hot", f"крупный проект («{hit.group(0)}»)"
    if (f.get("area") or 0) >= 100:
        return "hot", f"крупный проект ({f['area']:g} м²)"
    if big(f):
        return "hot", "сложный объект"
    last = client[-1]["text"] if client else ""
    if OFFSCRIPT.search(last):
        return "doubt", "вопрос вне скрипта"
    # бот спросил, клиент ответил текстом, а бот ответ не понял
    mine = [m for m in p["msgs"] if m["who"] == "bot"]
    if mine:
        q = mine[-1]
        after = [m for m in client if (m["at"] or q["at"]) > q["at"]] if q["at"] else []
        for phrase, key in ASK_KEYS:
            if phrase in q["text"].lower() and after and not f.get(key):
                return "doubt", "бот не понял ответ клиента"
    asked = [_norm(m["text"]) for m in mine]
    if len(asked) != len(set(asked)):
        return "doubt", "бот повторил вопрос"
    return "", ""


def dialog_url(hist: dict) -> str:
    from . import bxw
    base = bxw.portal()
    return f"{base}/online/?IM_DIALOG=chat{hist.get('chatId')}" if base and hist.get("chatId") else ""


# ---------- ответ клиенту ----------

def step_reply(p: dict, f: dict, v: dict, channel: str, now: datetime, first: bool, mop: str = "") -> tuple[str, bool]:
    """Ответ по шагам скрипта (без ИИ): следующий недостающий вопрос. → (текст, передать МОП).
    mop — имя менеджера: черновик для МОП в приложении («Ответ клиенту», 30.11) пишется от его имени, без «я ассистент»;
    скидку, договор, оплату, >1000 м² МОП решает сам — черновика нет (пустой текст, True)."""
    when = next_open(v, now)
    if mop:
        hello = f"Здравствуйте{', ' + p['name'].split()[0] if p.get('name') else ''}! Это {mop}, ARTGAME. " if first else ""
    else:
        hello = "Здравствуйте! Это ARTGAME, я ассистент, помогу сориентироваться по цене, менеджер подключится следом. " if first else ""
    if f.get("handover"):
        return ("", True) if mop else ((hello + f"Передал ваш вопрос менеджеру, он ответит {when}."), True)
    if big(f):
        return ("", True) if mop else ((hello + f"Такие проекты у нас считает руководитель лично, он свяжется с вами {when}."), True)
    asked = " ".join(m["text"].lower() for m in p["msgs"] if m["who"] in ("bot", "out"))
    if not f.get("city") and "в каком городе" not in asked:
        return hello + "В каком городе объект?", False
    if not f.get("service") and "что хотите сделать" not in asked:
        return hello + ("Что хотите сделать: роспись стены, печать на стене, картину, покраску или готовый рисунок из "
                        "каталога? Для какого помещения?"), False
    if not f.get("deadline") and "к какому сроку" not in asked:
        return hello + "К какому сроку нужно?", False
    if not f.get("area") and f.get("service") != "picture" and "примерно площадь" not in asked:
        return hello + "Какая примерно площадь? Можно на глаз: ширина × высота.", False
    if not f.get("photos") and "пришлите, пожалуйста, фото" not in asked:
        return hello + "Пришлите, пожалуйста, фото стены и, если есть, пример того, что нравится.", False
    if "расчёт у нас индивидуальный" not in asked and "считаем за м²" not in asked and "покраска — от" not in asked \
            and "картины — от" not in asked and "готовые рисунки из каталога" not in asked:
        return hello + price_phrase(f, v), False
    if channel == "instagram" and not f.get("phone") and "номер whatsapp" not in asked:
        return ("Оставите номер WhatsApp? Пришлю туда каталог и расчёт." if mop else
                "Оставите номер WhatsApp? Менеджер пришлёт туда каталог и расчёт."), False
    if mop:
        if "точный расчёт" not in asked:
            return "Спасибо! Подберу каталог работ под ваше помещение и пришлю точный расчёт сегодня.", False
        return "", False
    if "передаю менеджеру" not in asked:
        return (f"Спасибо! Передаю менеджеру, он напишет вам {when}, пришлёт каталог работ под ваше помещение и точный "
                f"расчёт."), True
    return "", True


SYSTEM = """Ты — ассистент студии росписи ARTGAME (Казахстан) в WhatsApp и Instagram. Пишешь клиенту, пока менеджер не на месте.
Строго по скрипту отдела продаж («Алгоритм ОП 2026»):
- Язык клиента (русский или казахский). Коротко, на «вы», не больше двух вопросов в сообщении, без смайликов. Что клиент уже сказал — не переспрашивай.
- Порядок вопросов (разбор 139 сделок, HEAD 04.12): к какой дате нужно → город → объект (кафе, школа, квартира…) и что хочет (роспись, печать на стене, картина, покраска, готовый рисунок из каталога) → размер стен (ширина × высота, работа выше 3 м) → фото стены → идея, логотип, фирменные цвета → ориентир цены (фраза ЦЕНА) → в Instagram номер WhatsApp → финал: «передаю менеджеру, он напишет КОГДА, пришлёт каталог и точный расчёт» (КОГДА — из блока «Сейчас» ниже).
- Первое сообщение в нерабочее время (ВРЕМЯ в блоке «Сейчас» — нерабочее): поздоровайся, «получили вашу заявку», попроси город, размеры стены и фото, чтобы менеджер КОГДА сразу назвал ориентир, и дай ссылку на наши работы (РАБОТЫ из блока «Сейчас»).
- «Помогите подобрать идеи», «не знаю, что нарисовать», «покажите работы» — сначала 2–3 идеи под его объект и ссылку РАБОТЫ («отправлю наиболее похожие»), потом один-два вопроса. Не начинай с анкеты и не спрашивай бюджет.
- «Где вы?» — «Базируемся в Астане и Шымкенте, выезжаем по Казахстану». «Только большие объёмы?» — «Берём любой объём». Срок работы не обещай: «срок назовёт менеджер после размеров», спроси, к какой дате нужно.
- Ориентир цены — ТОЛЬКО фраза ЦЕНА из блока «Сейчас» ниже, своими цифрами не дополняй.
- Готовые рисунки по фикс-цене — дешёвый вариант, если «дорого». Замер в Астане и Шымкенте бесплатный. Другой город — только фраза ВЫЕЗД из блока «Сейчас» ниже.
- Не называй итоговую сумму, не давай скидок, сам не предлагай и не обсуждай наличные и цену без НДС (HEAD 04.12: «по поводу наличных аккуратно» — это решает только менеджер), не обещай срок и дату выезда, не давай реквизиты, не проси оплату. Не обещай прислать то, что не можешь сам (фото, эскиз, КП) — «менеджер пришлёт КОГДА».
- Передай менеджеру (handover=true, ответ: «передал менеджеру, он ответит КОГДА», в next — короткий итог диалога), если: просят звонок или встречу, прислали пропущенный звонок; скидку, торг, «дорого» во второй раз, наличные, без НДС; договор, счёт, реквизиты, оплату, аванс, точную сумму; жалоба, перенос, претензия, гарантийный случай; клиент злится; нестандарт — фасад, высота больше 4 м, другой город, срок меньше 3 дней; крупный объект (от ~100 м² или бюджет от 1 млн); клиент СОГЛАСИЛСЯ на цену или эскиз («да», «устраивает», «давайте») — менеджер фиксирует шаг в тот же час; сложный рисунок на потолке; повторный клиент; вопрос не про наши услуги.
- «Дорого» в первый раз — «На какую сумму рассчитываете? Подберём под бюджет» и варианты дешевле (печать на стене, меньше площадь, проще стиль, готовые рисунки по фикс-цене). Сумму не меняй.
- Пропущенный звонок от клиента — «От вас был пропущенный звонок, подскажите, чем можем помочь?» и handover=true.
- Человек сам хочет работать у нас («вы нанимаете?», «можем ли мы с другом присоединиться к вам», «я студент-художник, возьмёте?», практика, стажировка) — handover=false, job=true, ответ не пиши (анкету отправит система). Клиент, которому нужны наши художники («нужен художник расписать кафе», «пришлите портфолио»), и предложения партнёров, рекламы, поставщиков — job=false. Не уверен — job=false.
- Вопрос необычный или сложный, в скриптах и правилах ответа нет, или ты не уверен — не выдумывай: handover=true, клиенту «передал менеджеру, он ответит КОГДА», в reason — почему, в next — что менеджеру ответить.
- Не дезинформируй (HEAD 03.12: «по делу и не дезинформировал»): цены, сроки, условия, гарантию, адреса, что входит в работу и что мы умеем — говори ТОЛЬКО то, что есть в этих правилах, скриптах, шпаргалке и блоке «Сейчас». Чего там нет — не придумывай и не угадывай: handover=true, клиенту «уточню у менеджера, он ответит КОГДА», в reason — чего не хватило. Не обещай за менеджера (сроки, скидки, бесплатный эскиз, выезд). Отвечай на то, что клиент спросил, коротко, без воды.
- Цифры (ЦЕНА, ВЫЕЗД) — ориентир, а не окончательная цена (HEAD 03.12: «значения использовать мягко»): всегда «от», «ориентировочно», «в среднем» и добавляй, что точную сумму менеджер посчитает после фото, размеров или замера — по факту она бывает другой (сложность рисунка, высота, поверхность, сроки). Не называй итоговую сумму и не складывай свои расчёты.
- Голосовые клиента расшифрованы автоматически: текст с пометкой «(голосовое)». Расшифровка может быть с ошибками — отвечай по сути; если смысл неясен, переспроси одну деталь. Если пришло [audio] без расшифровки — поблагодари и попроси коротко написать главное текстом (город, что хотите сделать), голосовые послушает менеджер. Не делай вид, что прослушал.
- Реакция в директ без вопроса (эмодзи, «красиво», «вау») от НОВОГО человека — коротко поблагодари и спроси, что хотели бы у себя (роспись, печать, картина) и для какого помещения; дай ссылку РАБОТЫ. Один раз: если ты уже писал этому человеку такое или похожее — reply пустой.
- Упоминания нас в сторис и ответы на наши сторис без вопроса («(упомянул нас в сторис)», «(ответ на сторис) …») — это не заявка (партнёры, знакомые, сотрудники): reply пустой. Видео из сторис ты не видишь — никогда не пиши «видео не вижу», «напишите текстом». Комментарии под постами сюда не приходят — на них бот отвечает сам смайликом под комментарием.
- Не повторяйся: если по смыслу это уже было в твоих прошлых сообщениях (Ассистент) — reply пустой.
- Если на вопрос «вы бот?» — «Я ассистент ARTGAME, менеджер подключится и продолжит».
- Если клиент уже получил финал и пишет «спасибо/ок» — reply пустой.
Ответ — JSON по схеме. В facts — только то, что клиент прямо сказал."""

SCHEMA = {"type": "object", "additionalProperties": False,
          "required": ["reply", "handover", "reason", "job", "summary", "next", "facts"],
          "properties": {
              "reply": {"type": "string", "description": "сообщение клиенту; пусто — не писать"},
              "handover": {"type": "boolean"}, "reason": {"type": "string"}, "job": {"type": "boolean"},
              "summary": {"type": "string", "description": "одной строкой для менеджера: кто, что хочет, что уже сказано"},
              "next": {"type": "string", "description": "совет менеджеру, что сделать дальше"},
              "facts": {"type": "object", "additionalProperties": False,
                        "required": ["city", "service", "room", "area", "deadline", "budget", "height", "design"],
                        "properties": {"city": {"type": "string"}, "service": {"type": "string"}, "room": {"type": "string"},
                                       "area": {"type": "number"}, "deadline": {"type": "string"}, "budget": {"type": "string"},
                                       "height": {"type": "boolean"}, "design": {"type": "string"}}}}}


def transcript(p: dict, limit: int = 40) -> str:
    who = {"client": "Клиент", "out": "Менеджер", "bot": "Ассистент", "story": "Клиент"}
    lines = []
    # сначала убираем служебное, потом режем: «Обращение перенаправлено…» каждые 10 минут вытесняло весь разговор (лид 7351, 30.12)
    for m in [m for m in p["msgs"] if m["who"] != "system"][-limit:]:
        t = m["text"] or ""
        if m["files"]:
            t = (t + " " + " ".join(f"[{k}]" for k in m["files"])).strip()
        lines.append(f"{who[m['who']]}: {t}")
    return "\n".join(lines)


MOP_VOICE = """
ВАЖНО: сейчас ты пишешь ЧЕРНОВИК для менеджера {mop} — он прочитает, поправит и отправит сам от своего имени.
Пиши от первого лица менеджера («Это {mop}, ARTGAME», «пришлю», «посчитаю»), не называй себя ассистентом и не пиши
«передаю менеджеру». Финал скрипта: «пришлю каталог работ под ваше помещение и точный расчёт сегодня».
Если вопрос из списка «передай менеджеру» (скидка, договор, оплата, звонок, жалоба, >1000 м² …) — handover=true,
reply пустой, а в next коротко подскажи менеджеру, что ответить."""


# Опыт отдела продаж (выводы разбора переписок 03.12) — «шпаргалка» бота. Правится файлом, без кода.
KNOWLEDGE_FILE = Path(__file__).with_name("sales_knowledge.md")
KNOWLEDGE_FILES = (KNOWLEDGE_FILE, Path(__file__).with_name("sales_agent_rules.md"))   # + раздел 6 разбора 139 сделок (04.12)


def knowledge() -> str:
    out = []
    for f in KNOWLEDGE_FILES:
        try:
            out.append(f.read_text(encoding="utf-8").strip())
        except OSError:
            pass
    return "\n\n".join(x for x in out if x)


def scripts_text() -> str:
    """Свод скриптов МОП (как в «Учёба → Скрипты», с принятыми HEAD правками) — бот пишет теми же репликами.
    [Имя] и подобные пометки бот заполняет сам. Нет ключа содержимого или свода — пусто, бот работает по правилам выше."""
    from . import scriptprop
    try:
        with db.pool.connection() as conn:
            data = scriptprop.scripts_for(conn)
    except Exception:  # noqa: BLE001
        return ""
    lines = []
    for part in ("p1", "p2"):
        for title, items in ((data or {}).get("scr") or {}).get(part) or []:
            lines.append(f"\n## {title}")
            lines += [f"[{it.get('c')}] {it.get('s') or ''}: {it.get('ru') or ''}".strip() for it in items if it.get("ru")]
    if not lines:
        return ""
    return ("СКРИПТЫ ОТДЕЛА ПРОДАЖ (реплики МОП; бери их за основу, подставляй имя и факты клиента, не меняй цифры "
            "и смысл; ориентир цены — всё равно только фраза ЦЕНА):" + "\n".join(lines))


def works_link(v: dict, channel: str) -> str:
    """Где посмотреть работы — сайт и Instagram из «Значений» (contact.*)."""
    site, ig = str(v.get("contact.site") or "").strip(), str(v.get("contact.instagram") or "").strip()
    parts = [x for x in ((f"Instagram {ig}" if ig else ""), site) if x] if channel == "instagram" else \
        [x for x in (site, (f"Instagram {ig}" if ig else "")) if x]
    return " и ".join(parts) or "менеджер пришлёт подборку работ"


def travel_phrase(v: dict) -> str:
    """Условия выезда — из «Значений» (travel.*); чего-то нет — «уточнит менеджер», цифр не выдумываем."""
    try:
        near = f"до 150–200 км от Астаны и Шымкента — от {_money(float(v['travel.near.min']))} и +{float(v['travel.near.pct']):g} % на дорогу"
        far = f"дальше — выезжаем от {float(v['travel.min_m2']):g} м² и при бюджете от {_money(float(v['travel.min_budget']))}"
        return f"{near}; {far}"
    except (KeyError, TypeError, ValueError):
        return "условия выезда в другой город уточнит менеджер"


def ai_reply(p: dict, f: dict, v: dict, channel: str, now: datetime, mop: str = "") -> dict:
    from . import ai
    # Неизменная часть (правила + опыт) — первой и в кеше Claude: повторное чтение в 20 раз дешевле.
    # Всё, что меняется от диалога к диалогу, — после неё, иначе кеш не сработает.
    stable = "\n\n".join(x for x in (SYSTEM, scripts_text(), knowledge()) if x)
    now_part = (f"Сейчас:\n- КОГДА (когда ответит менеджер): {next_open(v, now)}\n- ЦЕНА (фраза ориентира): «{price_phrase(f, v)}»\n"
                f"- ВЫЕЗД (другой город): «{travel_phrase(v)}»\n"
                f"- ВРЕМЯ: {'рабочее, менеджер на месте' if work_time(v, now) else 'нерабочее (вечер, ночь, выходной)'}\n"
                f"- РАБОТЫ (наши работы): {works_link(v, channel)}\n"
                f"Канал: {channel}. Клиент: {p.get('name') or 'без имени'}.")
    if mop:
        now_part += MOP_VOICE.replace("{mop}", mop)
    r = ai.client().messages.create(
        model=ai.model("reply"), max_tokens=2000,
        output_config={"effort": "low", "format": {"type": "json_schema", "schema": SCHEMA}},
        system=[{"type": "text", "text": stable, "cache_control": {"type": "ephemeral"}},
                {"type": "text", "text": now_part}],
        messages=[{"role": "user", "content": transcript(p)[:15000]}],
    )
    if r.stop_reason == "refusal":
        raise RuntimeError("refusal")
    return json.loads(next((b.text for b in r.content if b.type == "text"), "{}"))


def compose(p: dict, f: dict, v: dict, channel: str, now: datetime, mop: str = "") -> dict:
    """→ {reply, handover, summary, next, facts, source}. ИИ, если есть ключ; иначе (или при сбое) — шаги скрипта.
    mop — имя менеджера: черновик от его имени (приложение, «Ответ клиенту»)."""
    first = not any(m["who"] in ("bot", "out") for m in p["msgs"])
    # Лид без переписки (звонок, заявка с сайта): писать не о чем, пустое сообщение Claude отклоняет с ошибкой 400 (30.12)
    if settings.anthropic_key and transcript(p).strip():
        try:
            j = ai_reply(with_history(p), f, v, channel, now, mop)
            ff = {**f, **{k: x for k, x in (j.get("facts") or {}).items() if x not in ("", 0, None, False)}}
            if big(ff) and not j.get("handover") and not j.get("job"):   # правило 3.2 сильнее ИИ
                raise RuntimeError("big")
            return {**j, "facts": ff, "source": "ai"}
        except Exception as ex:  # noqa: BLE001
            print("salesbot ai:", str(ex)[:120])
    text, hand = step_reply(p, f, v, channel, now, first, mop)
    return {"reply": text, "handover": hand, "reason": "", "job": bool(f.get("job")), "facts": f, "source": "rules",
            "summary": "", "next": ""}


# ---------- отправка ----------

def wz_send(wz: dict, text: str) -> None:
    r = httpx.post("https://api.wazzup24.com/v3/message", timeout=30,
                   headers={"Authorization": f"Bearer {settings.wazzup_key}"},
                   json={"channelId": wz["channelId"], "chatType": wz["chatType"], "chatId": wz["chatId"], "text": text})
    if r.status_code >= 300:
        raise RuntimeError(f"Ваззап {r.status_code}: {r.text[:150]}")


SEND_CLIENT = wz_send   # тесты подменяют


def wz_comment(wz: dict, text: str, ref: str) -> None:
    """Ответ ПОД комментарием к посту (публично): цитата комментария по id сообщения Ваззапа (refMessageId)."""
    r = httpx.post("https://api.wazzup24.com/v3/message", timeout=30,
                   headers={"Authorization": f"Bearer {settings.wazzup_key}"},
                   json={"channelId": wz["channelId"], "chatType": wz["chatType"], "chatId": wz["chatId"], "text": text,
                         "refMessageId": ref})
    if r.status_code >= 300:
        raise RuntimeError(f"Ваззап {r.status_code}: {r.text[:150]}")


SEND_COMMENT = wz_comment   # тесты подменяют
SEND_LINE = openline.send   # родной Instagram; тесты подменяют


def comment_reply(text: str) -> str:
    """Короткий ответ в комментариях смайликами по контексту (HEAD 08.12: «смайликами что-то в контексте»). Без директа."""
    t = re.sub(r"^\s*Комментарий к посту:\s*", "", text or "", flags=re.I).strip()
    low = t.lower()
    if "?" in t or re.search(r"сколько|цен|стоим|почём|почем|прайс|заказ|можно|есть ли|у вас|где|адрес|город|какой|какая|как |номер|"
                                 r"контакт|связ|ватсап|whatsapp|хочу|нужн|сдела|делаете|работаете|выезж", low):
        return "Спасибо за интерес! 🙌 Напишите нам в директ — всё подскажем 🎨"
    if re.search(r"🔥|огонь|топ|круто|класс|супер|💪", low):
        return "🔥🙌"
    if re.search(r"❤|😍|🥰|💖|💕|красив|кайф|нрав|обожа|восторг|wow|вау", low):
        return "🥰🙏"
    if re.search(r"👏|браво|молодц|талант", low):
        return "🙏✨"
    return "🙏🎨"


def tg(tg_id: int | None, text: str, rows: list | None = None) -> bool:
    if not tg_id:
        return False
    from . import notify
    try:
        notify.SEND(tg_id, text, rows)
        return True
    except Exception as ex:  # noqa: BLE001
        print("salesbot tg:", ex)
        return False


def card(p: dict, f: dict, ent: str, eid: int, channel: str, c: dict | None = None) -> str:
    """Расклад для МОП одной карточкой."""
    ch = {"whatsapp": "WhatsApp", "instagram": "Instagram"}.get(channel, channel)
    svc = {"mural": "роспись", "print": "печать", "picture": "картина", "paint": "покраска", "fix": "готовый рисунок",
           "design": "дизайн"}.get(f.get("service"), f.get("service") or "")
    parts = [x for x in (svc, (f.get("room") or ""), f"~{f['area']:g} м²" if f.get("area") else "",
                         "высота" if f.get("height") else "", f"срок: {f['deadline']}" if f.get("deadline") else "",
                         f"бюджет: {f['budget']}" if f.get("budget") else "", f"{f['photos']} фото" if f.get("photos") else "")
             if x]
    head = f"<b>{p.get('name') or 'Клиент'} — {f.get('city') or 'город ?'} · {ch}</b> · {'лид' if ent == 'lead' else 'сделка'} № {eid}"
    out = head + ("\n" + " · ".join(parts) if parts else "")
    if c and c.get("summary"):
        out += f"\n{c['summary']}"
    if c and c.get("next"):
        out += f"\n<b>Дальше:</b> {c['next']}"
    return out


# ---------- Битрикс ----------

def lead_to_vacancy(lead_id: int, name: str, city: str, kind: str) -> str:
    """Лид соискателя → колонка «Вакансии…» и название по шаблону 02 (HEAD 30.11). Возвращает название колонки."""
    from . import bxw, leads
    st = leads.vacancy(leads.statuses())
    pick = next((k for k, s in st.items() if city and city.lower()[:5] in s["name"].lower()), None) \
        or next((k for k, s in st.items() if s["semantic"] == "process"), None) or next(iter(st), None)
    if not pick or not bxw.enabled():
        return ""
    title = f"Вакансия — {name or 'Без имени'} — {city or 'Город ?'} — {JOB_TITLE.get(kind, 'Художник')}"
    bxw.CALL("crm.lead.update", {"id": lead_id, "fields": {"STATUS_ID": pick, "TITLE": title}})
    bxw.CALL("crm.timeline.comment.add", {"fields": {"ENTITY_ID": lead_id, "ENTITY_TYPE": "lead",
                                                     "COMMENT": f"🤖 Бот: соискатель, отправлена анкета HR ({kind}). В продажи не идёт."}})
    with db.pool.connection() as conn:
        db.audit(conn, None, "bx_write", "lead", lead_id, {"what": "salesbot_vacancy", "status": pick, "title": title})
    return st[pick]["name"]


def timeline(ent: str, eid: int, text: str) -> None:
    from . import bxw
    if not bxw.enabled():
        return
    try:
        bxw.CALL("crm.timeline.comment.add", {"fields": {"ENTITY_ID": eid, "ENTITY_TYPE": ent, "COMMENT": text}})
    except Exception as ex:  # noqa: BLE001
        print("salesbot timeline:", ex)


def urgent(conn, d, p, f, hist, channel, kind, why, mop, heads, night: bool) -> bool:
    """Срочно МОП (HEAD 02.12: только МОП): кто, почему, последнее от клиента, кнопка в диалог."""
    if not mop:
        return False
    last = next((m["text"] for m in reversed(p["msgs"]) if m["who"] == "client" and m["text"]), "")
    title = "🔥 Крупный клиент" if kind == "hot" else "❓ Бот не уверен, нужен МОП"
    body = f"{title}\n{card(p, f, d['entity'], d['eid'], channel)}\nПочему: {why}."
    if last:
        body += f"\nПоследнее от клиента: «{last[:200]}»"
    if night:
        body += "\nБот ответил клиенту, что передал диалог, и больше сам не пишет."
    url = dialog_url(hist)
    rows = [[{"text": "Открыть диалог", "url": url}]] if url else None
    sent = False
    if _once(conn, mop["id"], f"sb:urgent:{d['sid']}"):
        sent = tg(mop["tg_id"], body, rows) or sent
    return sent   # HEAD 02.12: «только МОП, мне не надо» — HEAD бот не пишет


# ---------- один проход ----------

def _dialogs() -> list[dict]:
    since = (datetime.now(timezone.utc) - timedelta(days=DAYS)).isoformat(timespec="seconds")
    acts = bx.read_all("crm.activity.list", {"filter": {"PROVIDER_ID": "IMOPENLINES_SESSION", "COMPLETED": "N",
                                                        ">=LAST_UPDATED": since}, "order": {"LAST_UPDATED": "DESC"},
                                             "select": ["ID", "OWNER_TYPE_ID", "OWNER_ID", "ASSOCIATED_ENTITY_ID", "RESPONSIBLE_ID"]},
                       fresh=True)
    out, seen = [], set()
    for a in acts:
        tid, oid, sid = str(a.get("OWNER_TYPE_ID")), str(a.get("OWNER_ID")), str(a.get("ASSOCIATED_ENTITY_ID") or "")
        if tid not in chats.ENTITY or not sid.isdigit() or not oid.isdigit() or sid in seen:
            continue
        seen.add(sid)
        out.append({"sid": int(sid), "entity": chats.ENTITY[tid], "eid": int(oid), "bx_user": int(a.get("RESPONSIBLE_ID") or 0)})
        if len(out) >= MAX_DIALOGS:
            break
    return out


def _junk(ids: list[int]) -> set[int]:
    """Лиды в «Некачественном лиде» (JUNK): МОП так помечает своих, партнёров, спам — бот им не пишет (HEAD 18.12, hantso.media)."""
    if not ids:
        return set()
    try:
        rows = bx.read_all("crm.lead.list", {"filter": {"ID": sorted(set(ids)), "STATUS_ID": "JUNK"}, "select": ["ID"]}, fresh=True)
    except Exception as ex:  # noqa: BLE001 — не прочитали статус: работаем как раньше
        print("salesbot junk:", str(ex)[:120])
        return set()
    return {int(r["ID"]) for r in rows if str(r.get("ID") or "").isdigit()}


JUNK = _junk  # тесты подменяют


def _people(conn) -> tuple[dict, list]:
    by_bx = {int(r["bitrix_user_id"]): dict(r) for r in conn.execute(
        "SELECT id, tg_id, bitrix_user_id, role_code FROM people WHERE status='active' AND bitrix_user_id IS NOT NULL").fetchall()}
    heads = [dict(r) for r in conn.execute("SELECT id, tg_id FROM people WHERE status='active' AND role_code='head' "
                                           "AND tg_id IS NOT NULL ORDER BY id").fetchall()]
    return by_bx, heads


def _once(conn, person_id: int | None, key: str) -> bool:
    """True, если событие ещё не отправляли (и помечает отправленным)."""
    if not person_id:
        return False
    r = conn.execute("INSERT INTO notices (person_id, key) VALUES (%s, %s) ON CONFLICT DO NOTHING RETURNING key",
                     (person_id, key)).fetchone()
    return bool(r)


def handle(d: dict, hist: dict, v: dict, now: datetime, conn, by_bx: dict, heads: list) -> list[str]:
    """Один диалог: что сделали (для лога и тестов)."""
    from psycopg.types.json import Jsonb

    from . import bxw, notify
    done = []
    ent_id = str((hist.get("chat") or {}).get(str(hist.get("chatId")), {}).get("entityId") or "")
    line = ent_id.split("|")[1] if ent_id.count("|") >= 2 else ""
    if line and line not in LINES:
        return done
    channel = LINES.get(line, "")
    conn_ = openline.connector(hist)
    native = conn_ == openline.NATIVE   # Instagram родным коннектором Битрикса — отвечаем через открытую линию, не через Ваззап
    if conn_.startswith("fbinstagram") and not native:
        return done   # комментарии к постам отдельным коннектором: бот в них не пишет
    p = parse(hist)
    # INSTAGRAM, только комментарии к постам (HEAD 08.12): в директ не пишем, отвечаем под комментарием смайликами по
    # контексту — один раз на комментарий. Полный ответ бота — только когда клиент сам написал в директ.
    cl = [m for m in p["msgs"] if m["who"] == "client"]
    if (line == "5" or (p["wz"] or {}).get("chatType") == "instagram") and cl and all(m.get("comment") for m in cl):
        done_c = {r["text"] for r in conn.execute("SELECT text FROM salesbot_msgs WHERE session_id=%s", (d["sid"],)).fetchall()}
        for m in cl[-3:]:
            key = f"[коммент {m['mid'] or m['id']}] "
            if not m["mid"] or any(x.startswith(key) for x in done_c) or not p["wz"]:
                continue
            txt, ok, err = comment_reply(m["text"]), False, None
            if settings.wazzup_key and settings.salesbot_send:
                try:
                    SEND_COMMENT(p["wz"], txt, m["mid"])
                    ok = True
                except Exception as ex:  # noqa: BLE001
                    err = str(ex)[:300]
            else:
                err = "нет ключа Ваззапа" if not settings.wazzup_key else "отправка выключена"
            conn.execute("INSERT INTO salesbot_msgs (session_id, sent_at, text, sent, error) VALUES (%s,%s,%s,%s,%s)",
                         (d["sid"], now, key + txt, ok, err))
            done.append("comment:sent" if ok else "comment:draft")
        return done
    try:   # голосовые клиента → текст (бот — oneshot-служба, расшифровка здесь, API только читает готовое)
        voice.fill(conn, p["msgs"], p["audio"], live=True)
    except Exception as ex:  # noqa: BLE001 — без расшифровки бот просит написать текстом
        print("salesbot voice:", str(ex)[:120])
    if not channel and p["wz"]:
        channel = "instagram" if p["wz"]["chatType"] == "instagram" else "whatsapp"
    mine = conn.execute("SELECT text, sent, sent_at FROM salesbot_msgs WHERE session_id=%s ORDER BY sent_at", (d["sid"],)).fetchall()
    tag_bot(p["msgs"], [r["text"] for r in mine if r["sent"]])
    st = conn.execute("SELECT * FROM salesbot_dialogs WHERE session_id=%s", (d["sid"],)).fetchone()
    f = facts(p["msgs"])
    try:   # «Откуда заявки»: кодовое слово публикации в первых сообщениях клиента (HEAD 03.12)
        from . import mktsrc
        if mktsrc.attribute(conn, d, p["msgs"], channel, note=timeline):
            done.append("source")
    except Exception as ex:  # noqa: BLE001 — атрибуция не должна мешать ответу клиенту
        print("salesbot source:", str(ex)[:120])
    try:   # ответ клиента на просьбу об отзыве (HEAD 03.12, mktreview) — маркетингу
        from . import mktreview
        if mktreview.on_dialog(conn, d, p["msgs"]):
            done.append("review")
    except Exception as ex:  # noqa: BLE001
        print("salesbot review:", str(ex)[:120])
    wait = waiting_since(p["msgs"])
    last_client = next((m["at"] for m in reversed(p["msgs"]) if m["who"] == "client"), None)
    # Уведомления — только МОП (HEAD 02.12): ответственный не МОП (HEAD, никто) → дежурный МОП из «Людей»
    resp = by_bx.get(d["bx_user"])
    mops = [x for x in by_bx.values() if x["role_code"] in ("mop", "mop_vip") and x.get("tg_id")]
    mop = resp if resp and resp["role_code"] in ("mop", "mop_vip") else (sorted(mops, key=lambda x: x["id"])[0] if mops else None)

    def save(**kw):
        cur = dict(st) if st else {}
        cur.update(kw)
        conn.execute("""INSERT INTO salesbot_dialogs (session_id, entity, entity_id, bx_user, channel, facts, summary, next_step, stopped)
                        VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)
                        ON CONFLICT (session_id) DO UPDATE SET facts=EXCLUDED.facts, summary=EXCLUDED.summary, next_step=EXCLUDED.next_step,
                        stopped=EXCLUDED.stopped, bx_user=EXCLUDED.bx_user, updated_at=now()""",
                     (d["sid"], d["entity"], d["eid"], d["bx_user"], channel, Jsonb(cur.get("facts") or f),
                      cur.get("summary") or "", cur.get("next_step") or "", bool(cur.get("stopped"))))

    hint_key = int(last_client.timestamp()) if last_client else 0

    _made: list = []

    def compose_once() -> dict:
        """Ответ по диалогу один раз на каждое новое сообщение клиента: подсказки 10/30/120 мин берут готовый."""
        h = (st.get("hint") if st else None) or {}
        if h.get("w") == hint_key and isinstance(h.get("c"), dict):
            return h["c"]
        if not _made:
            _made.append(compose(p, f, v, channel, now))
        return _made[0]

    def remember(c: dict) -> None:
        conn.execute("UPDATE salesbot_dialogs SET hint=%s WHERE session_id=%s", (Jsonb({"w": hint_key, "c": c}), d["sid"]))

    _eng: list = []

    def engaged() -> bool:
        if not _eng:
            _eng.append(_engaged())
        return _eng[0]

    def _engaged() -> bool:
        """С клиентом уже говорит человек (МОП, дизайнер, ГИП) — в этом диалоге или в чате за ENGAGED_DAYS.
        Тогда бот клиенту не пишет совсем, только подсказки МОП (HEAD 03.12: бот влез в утверждение эскиза у дизайнера)."""
        if any(m["who"] == "out" for m in p["msgs"]):
            return True
        if not p.get("chat_id"):
            return False
        try:
            old = HISTORY(p["chat_id"])
        except Exception as ex:  # noqa: BLE001 — истории нет: не рискуем, молчим
            print("salesbot engaged:", str(ex)[:120])
            return True
        tag_bot(old, [r["text"] for r in mine if r["sent"]])
        since = now - timedelta(days=ENGAGED_DAYS)
        return any(m["who"] == "out" and m["at"] and m["at"] >= since for m in old)

    def client_send(text: str) -> bool:
        ok, err = False, None
        if native:
            uid = (mop or {}).get("bitrix_user_id")
            if not settings.salesbot_send or not bxw.enabled() or not uid or not p["chat_id"]:
                err = "отправка выключена" if not settings.salesbot_send else "нет МОП или чата открытой линии"
            else:
                try:
                    SEND_LINE(d["entity"], d["eid"], p["chat_id"], int(uid), text)
                    ok = True
                except Exception as ex:  # noqa: BLE001
                    err = "Битрикс: " + str(ex)[:280]
        elif settings.wazzup_key and settings.salesbot_send and p["wz"]:
            try:
                SEND_CLIENT(p["wz"], text)
                ok = True
            except Exception as ex:  # noqa: BLE001
                err = str(ex)[:300]
        else:
            err = "нет ключа Ваззапа" if not settings.wazzup_key else "отправка выключена" if not settings.salesbot_send else "нет чата Ваззапа"
        conn.execute("INSERT INTO salesbot_msgs (session_id, sent_at, text, sent, error) VALUES (%s,%s,%s,%s,%s)",
                     (d["sid"], now, text, ok, err))
        return ok

    if native and mop:   # канал сообщает об отказе уже после отправки: МОП узнаёт, что ответ бота клиент не видел
        lost = openline.undelivered(p["msgs"])
        if lost and lost["who"] == "bot" and _once(conn, mop["id"], f"sb:lost:{d['sid']}:{lost['id']}"):
            url = dialog_url(hist)
            tg(mop["tg_id"], "⚠️ Instagram не доставил ответ бота — клиент его не видел, ответьте сами:\n" +
               card(p, f, d["entity"], d["eid"], channel) + f"\n\n«{lost['text'][:500]}»",
               [[{"text": "Открыть диалог", "url": url}]] if url else None)
            done.append("lost")

    if not wait or not last_client:
        # клиент не ждёт. Утром — расклад МОП по диалогам, которые бот вёл ночью
        if work_time(v, now) and st and any(m["who"] == "bot" for m in p["msgs"][-6:]) and mop and \
                _once(conn, mop["id"], f"sb:morning:{d['sid']}:{now.astimezone(TZ).date()}"):
            tg(mop["tg_id"], "☀️ Ночью бот вёл диалог:\n" + card(p, st["facts"] or f, d["entity"], d["eid"], channel,
                                                                {"summary": st["summary"], "next": st["next_step"]}),
               [[notify.deal_button(d["eid"])]] if d["entity"] == "deal" else None)
            done.append("morning")
        # 03.12, лид 6783: ночной диалог, который утром никто не взял, — «горит» с кнопками в hot.py
        return done

    fresh = (now - last_client).total_seconds()
    work = work_time(v, now)
    last_mop = next((m["at"] for m in reversed(p["msgs"]) if m["who"] == "out"), None)
    if st and st["stopped"] and last_mop and st["updated_at"] and last_mop > st["updated_at"]:
        st = {**dict(st), "stopped": False}   # МОП подключился после передачи — со следующей ночи бот снова помогает

    # ВАКАНСИЯ — всегда сам (HEAD 30.11). Узнаём по фразам (facts.job), остальное — ИИ (ai_job), до передачи менеджеру.
    def vacancy() -> list[str]:
        low = " ".join(m["text"].lower() for m in p["msgs"] if m["who"] == "client")
        kind = job_kind(low)
        given = any(m["who"] in ("out", "bot") and JOB_SENT.search(m["text"]) for m in p["msgs"])   # МОП уже дал анкету сам
        if not given and (fresh < TYPING_SEC or any(r["sent_at"] and r["sent_at"] >= last_client for r in mine)):
            return done
        if not given:
            text = job_text(job_link(kind, channel, d["eid"] if d["entity"] == "lead" else None))
            # старое сообщение (до запуска или после простоя бота) — клиенту не пишем, текст отдаём МОП
            ok = fresh <= FRESH_MIN * 60 and client_send(text)
            if not ok and mop and _once(conn, mop["id"], f"sb:job:{d['sid']}"):
                tg(mop["tg_id"], f"👷 Соискатель {p['name'] or ''} ({channel}), {'лид' if d['entity'] == 'lead' else 'сделка'} № {d['eid']}: "
                                 f"анкета не ушла сама, отправьте ему:\n\n{text}")
        col = ""
        if d["entity"] == "lead" and not given:   # анкету дал МОП — колонку он выбирает сам
            try:
                col = lead_to_vacancy(d["eid"], p["name"], f.get("city", ""), kind)
            except Exception as ex:  # noqa: BLE001
                print("salesbot vacancy:", ex)
        save(facts={**f, "job": kind, "job_name": p["name"] or "", "job_at": now.isoformat()}, summary=f"соискатель ({JOB_TITLE.get(kind)}), " +
             ("анкету отправил МОП" if given else "анкета отправлена" if ok else "анкета — у МОП на отправку") +
             (f", лид в «{col}»" if col else ""), stopped=True)
        done.append("vacancy:given" if given else "vacancy" if ok else "vacancy:mop")
        return done

    def ai_job() -> bool:
        """Перед «передал менеджеру»: не соискатель ли это (ИИ, один раз на сообщение клиента). Только лиды, где человек ещё не писал."""
        if not settings.anthropic_key or d["entity"] != "lead" or engaged():
            return False
        c = compose_once()
        if c.get("job"):
            return True
        save()
        remember(c)
        return False

    if st and (st["facts"] or {}).get("job"):
        return done   # соискателю анкета уже ушла
    if f.get("job"):
        return vacancy()

    # Отказ или «спасибо, хорошо» — клиенту бот не пишет ни днём, ни ночью (Ануар 04.12). При отказе МОП — одна заметка.
    if refused(p["msgs"]):
        if not (st and st["stopped"]):
            save(facts=f, summary="клиент отказался", stopped=True)
        last = next((m["text"] for m in reversed(p["msgs"]) if m["who"] == "client" and m["text"]), "")
        if work and mop and _once(conn, mop["id"], f"sb:refuse:{d['sid']}:{int(last_client.timestamp())}"):
            url = dialog_url(hist)
            rows = [[{"text": "Открыть диалог", "url": url}]] if url else []
            if d["entity"] == "deal":
                rows.append([notify.deal_button(d["eid"])])
            tg(mop["tg_id"], f"🙅 Клиент ответил отказом: «{last[:200]}». Бот ему не пишет. Уточните причину и закройте "
                             f"{'сделку' if d['entity'] == 'deal' else 'лид'} с причиной.\n" + card(p, f, d["entity"], d["eid"], channel),
               rows or None)
            done.append("refuse")
        return done
    if closing(p["msgs"]):
        return done

    if not work:
        # НОЧЬ / ВЫХОДНОЙ: бот отвечает сам
        if st and st["stopped"] or fresh < TYPING_SEC or fresh > FRESH_MIN * 60:
            return done
        if last_mop and (now - last_mop).total_seconds() < float(v["mop.reply_min"]) * 60:
            return done   # МОП ещё в разговоре после конца рабочего дня — не перебиваем
        if any(r["sent_at"] and r["sent_at"] >= last_client for r in mine):
            return done   # на это сообщение уже ответили (или черновик уже у МОП)
        if sum(1 for r in mine if r["sent_at"] and (now - r["sent_at"]).total_seconds() < 14 * 3600) >= MAX_BOT_MSGS:
            return done
        if engaged():
            return done   # клиент в работе у человека — утром ответит он
        kind, why = triage(p, f)
        if kind and ai_job():
            return vacancy()
        if kind:
            text = (f"Спасибо! Ваш проект передаю руководителю, он свяжется с вами {next_open(v, now)}." if kind == "hot" else
                    f"Спасибо за вопрос! Передал его менеджеру, он ответит {next_open(v, now)}.")
            ok = client_send(text)
            done.append(f"{kind}:{'sent' if ok else 'draft'}")
            save(facts=f, summary=why, stopped=True)
            urgent(conn, d, p, f, hist, channel, kind, why, mop, heads, night=True)
            timeline(d["entity"], d["eid"], f"🤖 Бот передал диалог: {why}.")
            return done
        c = compose_once()
        if c.get("job") and d["entity"] == "lead":
            return vacancy()
        if c.get("reply") and repeat(c["reply"], [r["text"] for r in mine]):
            done.append("repeat")
            return done
        if c.get("reply"):
            ok = client_send(c["reply"])
            done.append("sent" if ok else "draft")
            if not ok and mop and _once(conn, mop["id"], f"sb:draft:{d['sid']}:{int(last_client.timestamp())}"):
                tg(mop["tg_id"], "🤖 Бот ответил бы клиенту (ответ не ушёл: " +
                   ("нет ключа Ваззапа" if not settings.wazzup_key and not native else "ошибка отправки") + "):\n" +
                   card(p, c["facts"], d["entity"], d["eid"], channel) + f"\n\n«{c['reply']}»")
        save(facts=c["facts"], summary=c.get("summary") or "", next_step=c.get("next") or "", stopped=bool(c.get("handover")))
        if c.get("handover"):
            timeline(d["entity"], d["eid"], "🤖 Бот: " + re.sub(r"<[^>]+>", "", card(p, c["facts"], d["entity"], d["eid"], channel, c)))
        return done

    # РАБОЧЕЕ ВРЕМЯ: подсказки МОП
    if not mop:
        return done
    kind, why = triage(p, f)
    if kind and fresh >= TYPING_SEC and not any(m["who"] == "out" for m in p["msgs"]) and ai_job():
        return vacancy()
    if kind == "hot" and fresh >= TYPING_SEC and not any(m["who"] == "out" for m in p["msgs"]):
        if urgent(conn, d, p, f, hist, channel, kind, why, mop, heads, night=False):
            done.append("hot")
            return done
    start = max(wait, now.astimezone(TZ).replace(hour=int(_hour(v["mop.work_from"])), minute=0, second=0, microsecond=0))
    mins = (now - start).total_seconds() / 60
    new = not any(m["who"] in ("out", "bot") for m in p["msgs"])
    key_w = int(wait.timestamp())

    # МОП молчит bot.day_reply_min минут — бот отвечает сам, МОП подхватывает
    day_min = float(v.get("bot.day_reply_min") or 0)
    if day_min and not (st and st["stopped"]) and mins >= day_min and TYPING_SEC <= fresh <= (day_min + FRESH_MIN) * 60 \
            and not (last_mop and (now - last_mop).total_seconds() < day_min * 60) \
            and not any(r["sent_at"] and r["sent_at"] >= last_client for r in mine) \
            and sum(1 for r in mine if r["sent_at"] and (now - r["sent_at"]).total_seconds() < 14 * 3600) < MAX_BOT_MSGS \
            and not engaged():
        url = dialog_url(hist)
        rows = [[{"text": "Открыть диалог", "url": url}]] if url else None
        if kind:
            ok = client_send("Спасибо! Передал ваш вопрос менеджеру, он скоро с вами свяжется.")
            save(facts=f, summary=why, stopped=True)
            urgent(conn, d, p, f, hist, channel, kind, why, mop, heads, night=True)
            done.append(f"day:{kind}:{'sent' if ok else 'draft'}")
            return done
        c = compose_once()
        if c.get("job") and d["entity"] == "lead":
            return vacancy()
        if c.get("reply") and not c.get("job") and repeat(c["reply"], [r["text"] for r in mine]):
            done.append("day:repeat")
            return done
        if c.get("reply") and not c.get("job"):
            ok = client_send(c["reply"])
            save(facts=c["facts"], summary=c.get("summary") or "", next_step=c.get("next") or "", stopped=bool(c.get("handover")))
            remember(c)
            if _once(conn, mop["id"], f"sb:day:{d['sid']}:{key_w}"):
                tg(mop["tg_id"], (f"🤖 Клиент ждал {int(mins)} мин — бот ответил сам. Подхватите диалог:\n" if ok else
                                  f"⏳ Клиент ждёт {int(mins)} мин, бот не смог ответить сам — ответьте:\n") +
                   card(p, c["facts"], d["entity"], d["eid"], channel, c) + f"\n\n«{c['reply']}»", rows)
            for s_ in ("n", "r"):   # «горит» вдогонку не шлём — МОП уже получил «подхватите»
                _once(conn, mop["id"], f"sb:{s_}:{d['sid']}:{key_w}")
            done.append("day:sent" if ok else "day:draft")
            return done
    # СТРАХОВКА (вариант 3, «да» HEAD 03.12; 0 в «Значениях» = выкл.): клиент сотрудника ждёт bot.hold_min — бот один раз «ответим до …»;
    # новый лид без человека bot.lead_head_min — сигнал HEAD
    hold = float(v.get("bot.hold_min") or 0)
    last_human = next((m["at"] for m in reversed(p["msgs"]) if m["who"] == "out"), None)
    # stopped не мешает: это вежливое «ответим до …», а не продажа (07.12, лид 6927: после ночной передачи МОП ответил,
    # клиент прислал фото, 3 часа тишины — бот молчал из-за stopped)
    if hold and mins >= hold and fresh >= TYPING_SEC and last_human and last_human < last_client \
            and not any(r["sent_at"] and r["sent_at"] >= last_client for r in mine) \
            and _once(conn, mop["id"], f"sb:hold:{d['sid']}:{key_w}"):
        loc = now.astimezone(TZ)
        to = _hour(v["mop.work_to"])
        until = (f"сегодня до {int(to):02d}:{int(round(to % 1 * 60)):02d}" if loc.hour + loc.minute / 60 <= to - 1
                 else next_open(v, now + timedelta(hours=2)))
        ok = client_send(f"Спасибо, сообщение получили. Менеджер ответит {until}.")
        url = dialog_url(hist)
        tg(mop["tg_id"], f"⏳ Клиент ждёт ответа {int(mins)} мин, бот написал ему «ответим {until}». Ответьте:\n" +
           card(p, f, d["entity"], d["eid"], channel), [[{"text": "Открыть диалог", "url": url}]] if url else None)
        done.append("hold:sent" if ok else "hold:draft")
        return done
    lead_head = float(v.get("bot.lead_head_min") or 0)
    if lead_head and not last_human and mins >= lead_head and fresh >= TYPING_SEC and not engaged():
        for x in heads:
            if _once(conn, x["id"], f"sb:leadhead:{d['sid']}:{key_w}"):
                url = dialog_url(hist)
                tg(x["tg_id"], f"🚨 Лид {int(mins) // 60} ч без ответа человека — никто не взял:\n" +
                   card(p, f, d["entity"], d["eid"], channel), [[{"text": "Открыть диалог", "url": url}]] if url else None)
                done.append("lead:head")
    # «Горит» (30 мин) и «2 часа» — карточкой с кнопками «Беру / Открыть / Через 15 мин» из hot.py (HEAD 03.12)
    steps = [(0 if new else float(v["bot.mop_nudge_min"]), "n")]
    due = [s for t, s in steps if mins >= t]
    if not due or fresh < TYPING_SEC:
        return done
    stage = due[-1]
    if not _once(conn, mop["id"], f"sb:{stage}:{d['sid']}:{key_w}"):
        return done
    for s in due[:-1]:   # пропущенные ступени не шлём вдогонку
        _once(conn, mop["id"], f"sb:{s}:{d['sid']}:{key_w}")
    c = compose_once()
    if c.get("job") and d["entity"] == "lead" and not engaged():
        return vacancy()
    save(facts=c["facts"], summary=c.get("summary") or "", next_step=c.get("next") or "", stopped=bool(st and st["stopped"]))
    remember(c)
    last = next((m["text"] for m in reversed(p["msgs"]) if m["who"] == "client" and m["text"]), "")
    m = int(mins)
    title = ("🆕 Новый диалог" if new and stage == "n" else
             f"⏳ Клиент ждёт ответа {m} мин" if stage == "n" else
             f"🔥 Горит: клиент ждёт {m} мин" if stage == "r" else f"🚨 Клиент ждёт {m // 60} ч")
    body = f"{title}\n{card(p, c['facts'], d['entity'], d['eid'], channel, c)}"
    if last:
        body += f"\nКлиент: «{last[:200]}»"
    if c.get("reply"):
        body += f"\n\n<b>Ответ по скрипту:</b>\n{c['reply']}"
    rows = [[notify.deal_button(d["eid"])]] if d["entity"] == "deal" else None
    tg(mop["tg_id"], body, rows)
    done.append(f"hint:{stage}")
    return done


def take_answered(conn, ds: list, hists: dict) -> list[int]:
    """Лиды, где клиенту уже ответил человек (не бот), из «Новый лид» → «Взято в работу»."""
    from . import leads
    done = []
    for d in ds:
        if d["entity"] != "lead" or d["sid"] not in hists:
            continue
        msgs = parse(hists[d["sid"]])["msgs"]
        if not any(m["who"] == "out" for m in msgs):
            continue
        sent = [r["text"] for r in conn.execute("SELECT text FROM salesbot_msgs WHERE session_id=%s AND sent", (d["sid"],)).fetchall()]
        tag_bot(msgs, sent)
        if not any(m["who"] == "out" for m in msgs):
            continue   # писал только бот — лид не взят человеком
        lead = (bx.read("crm.lead.get", {"id": d["eid"]}) or {}).get("result") or {}
        if str(lead.get("STATUS_ID") or "") != leads.FRESH_LEAD:
            continue
        if leads.take(d["eid"], "МОП", "ответил клиенту в переписке", lead=lead):
            done.append(d["eid"])
    return done


def run(now: datetime | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    v = vals()
    ds = _dialogs()
    res, err = bx.read_many("imopenlines.session.history.get", {f"s{d['sid']}": {"SESSION_ID": d["sid"]} for d in ds}, fresh=True)
    if err:
        print("salesbot history:", err[:200])
    hists = {}
    for d in ds:
        j = res.get(f"s{d['sid']}")
        hist = (j or {}).get("result") if isinstance(j, dict) else None
        if isinstance(hist, dict):
            hists[d["sid"]] = hist
    junk = JUNK([d["eid"] for d in ds if d["entity"] == "lead"])
    for d in ds:
        d["junk"] = d["entity"] == "lead" and d["eid"] in junk
    out = {"dialogs": len(ds), "done": {}}
    with db.pool.connection() as conn:
        by_bx, heads = _people(conn)
        if settings.salesbot_on:
            for d in ds:
                if d["sid"] not in hists or d.get("junk"):
                    continue   # лид в «Некачественном» (свои, партнёры, спам) — бот молчит (HEAD 18.12)
                try:
                    r = handle(d, hists[d["sid"]], v, now, conn, by_bx, heads)
                except Exception as ex:  # noqa: BLE001 — один сломанный диалог не мешает остальным
                    print(f"salesbot {d['sid']}: {ex}")
                    continue
                if r:
                    out["done"][d["sid"]] = r
            why = voice.problem()
            if why:   # раз в день HEAD: иначе сбой голосовых виден только в журнале сервера
                out["voice"] = why
                day = now.astimezone(TZ).strftime("%Y%m%d")
                for x in heads:
                    if _once(conn, x["id"], f"sb:voiceerr:{day}"):
                        tg(x["tg_id"], f"🎙 Голосовые клиентов: {why}. Бот пока просит клиентов написать текстом.")
        else:
            # HEAD 03.12: «отключаем пока что, пишет даже тем, с кем идёт диалог» — бот молчит, но «горит» МОП работает всегда
            out["off"] = True
        try:   # МОП написал клиенту в Битриксе — лид «Взято в работу» (Ануар, «да» HEAD 08.12); работает и при выключенном боте
            t = take_answered(conn, ds, hists)
            if t:
                out["taken"] = t
        except Exception as ex:  # noqa: BLE001
            print("salesbot take:", str(ex)[:200])
        from . import hot
        try:
            out["hot"] = hot.run(conn, ds, hists, v, now)
        except Exception as ex:  # noqa: BLE001
            print("hot:", ex)
    return out


def main():
    db.open_pool()
    print(json.dumps(run(), ensure_ascii=False))


if __name__ == "__main__":
    main()
