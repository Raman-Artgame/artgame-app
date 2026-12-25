"""«Что ответить» по смыслу переписки (HEAD 30.11: «чтобы контекст понимался, что нужно сделать — сейчас топорно»;
«нужно полноценно проанализировать, чтобы оно не предлагало и не писало хрень»).

Было: черновик брал только последний диалог открытой линии (Битрикс режет переписку на диалоги), поэтому любой клиент со
старой сделкой выглядел новым — «Здравствуйте! Это Ануар, ARTGAME. К какому сроку нужно?» в ответ на «заказчик отменил проект».
Стало:
  1) читаем всю переписку чата (im.dialog.messages.get, последние 50), а не один диалог;
  2) сначала понимаем, что сейчас происходит: что клиент написал после нашего последнего сообщения (отказ, «думаем»,
     вопрос о цене/сроках, фото, голосовое, пропущенный звонок, «спасибо») или клиент молчит после нашего сообщения;
  3) вопросы первого контакта (город, срок, площадь) — только новому клиенту, с которым ещё не переписывались;
  4) на что готового текста нет (скидка, договор, оплата, жалоба, голосовое) — пустое поле и подсказка МОП, что сделать.
Отказ → вежливый ответ с вопросом о причине (если причина не названа) и кнопка «Закрыть неуспешно» с причиной из списка.
Цифры — только из сделки и «Значений» (price_phrase), сроки работ и скидки не обещаем.
"""
import re
from datetime import datetime

from . import chats, salesbot

# ---------- что сейчас происходит ----------

LOST = re.compile(
    r"отмен|отказ|не актуал|неактуал|уже не (?:нужно|надо|актуал)|не нужн[оа]|не надо|передумал|нашли друг|выбрали друг|"
    r"другого подрядчик|другую компани|другим подрядчик|сделали сами|сами сделаем|сами нарису|не будем|не интересн|"
    r"не потянем|не подходит по цен|бюджет не позвол|слишком дорого|очень дорого|не получится|закрыли проект|проект закрыт|"
    r"заморозил|не состоится|керек емес|қажет емес|болмайды", re.I)
POSTPONE = re.compile(
    r"подума|думаем|пока не готов|не готов[ыа]? ещ|ещё не готов|еще не готов|позже|попозже|отлож|после нов\w+ год|"
    r"в следующ\w+ (?:год|месяц|недел)|потепле|кон(?:ец|це|цу) (?:\w+ )?(?:недел|месяц|год)|(?:я )?(?:вам )?(?:обязательно )?напишу|"
    r"весной|летом|осенью|согласов|на согласовании|пока тишина|пока нет новост|новостей нет|"
    r"ждём|ждем|переговор|посоветую|обсудим|обсужу|с коллегами|с руководств|\bос дам|дам ос|обратную связь дам|как будет|как появ|сообщу|напишу (?:вам|сам|позже)|свяжусь|дам знать|конце недел|конце месяц|"
    r"на следующей неделе|через (?:неделю|месяц|пару|две|несколько)|руководств|директор (?:ещё|еще|пока)", re.I)
PRICE = re.compile(r"сколько (?:стоит|будет|выйдет|по цене)|по цене|сориентир|цен[аыу]|стоимост|прайс|почём|почем|расцен|бюджет\s*\?|қанша|бағас", re.I)
TIMING = re.compile(r"за сколько (?:дней|времени)|какие сроки|по срокам|срок[иа]? (?:работ|выполн)|когда (?:сможете|начн|приед|будет готов)|"
                    r"сколько (?:дней|времени) (?:займ|нужно|понадоб)|за какое время|қашан", re.I)
WORKS = re.compile(r"пример\w* работ|портфолио|ваши работы|ваших работ|каталог|фото работ|что делали|кейс", re.I)
SKETCH = re.compile(r"эскиз|макет|дизайн|визуализац", re.I)
THANKS = re.compile(r"^(?:\W*(?:спасибо|спс|благодарю|рахмет|ок|окей|ok|хорошо|понял[а]?|принято|договорились|ясно|отлично|"
                    r"супер|да|ага|угу|жақсы|түсіндім)\W*)+$", re.I)
NOTYET = re.compile(r"^(?:\W*(?:здравствуйте|добрый день)\W*)?(?:нет|пока нет|ещё нет|еще нет)\b|не удалось|не получилось|не успел|"
                    r"ещё не (?:смотрел|видел|решил)|еще не (?:смотрел|видел|решил)", re.I)
EXPENSIVE = re.compile(r"дорог|не по карману|выше бюджета|бюджет меньше|дешевле", re.I)
JOB = re.compile(salesbot.JOB.pattern + r"|в (?:вашу )?команду|собеседован|к вам на работу|у вас работать", re.I)
CLOSED = ("WON", "LOSE", "APOLOGY")          # сделка уже закрыта (успешно или нет)
IN_WORK = ("UC_AV00QK", "UC_BMKDS4", "FINAL_INVOICE")   # договор/оплата/работы: «удалось посмотреть расчёт?» не к месту
HELLO = re.compile(r"^(?:\W*(?:здравствуйте|здраствуйте|добрый (?:день|вечер)|доброе утро|привет|салем|сәлем|саламатсыз ба|"
                   r"ассалаумағалейкум|hello|hi)\W*)+$", re.I)
MISSED = re.compile(r"пропущенн\w+ звон", re.I)

# причина отказа → код из списка «Закрыть неуспешно» (bxw.REASONS)
WHY = [(re.compile(r"дорог|бюджет|не потянем|по цене", re.I), "price"),
       (re.compile(r"друг\w+ (?:подрядчик|компани|студи|художник)|нашли друг|выбрали друг|сделали сами|сами", re.I), "competitor"),
       (re.compile(r"срок|не успе", re.I), "terms"),
       (re.compile(r"эскиз|дизайн не", re.I), "sketch"),
       (re.compile(r"отмен|передумал|отлож|заморозил|не состоится|не актуал|неактуал|закрыли проект|проект закрыт", re.I), "postponed")]

LABEL = {"lost": "Клиент отказывается", "postpone": "Клиент взял паузу", "price": "Спрашивает цену", "timing": "Спрашивает про сроки",
         "works": "Просит примеры работ", "sketch": "Про эскиз и дизайн", "handover": "Тут решаете вы", "missed": "Пропущенный звонок",
         "voice": "Голосовое сообщение", "files": "Прислал фото или файл", "thanks": "Клиент поблагодарил", "hello": "Клиент поздоровался",
         "question": "Клиент задал вопрос", "notyet": "Клиент ещё не готов", "expensive": "Клиенту дорого",
         "job": "Кандидат на работу, не клиент", "closed": "Сделка закрыта", "info": "Клиент ответил", "silent": "Клиент молчит", "new": "Новый клиент", "empty": ""}


def tail(msgs: list) -> list:
    """Сообщения клиента после нашего последнего (то, на что сейчас отвечаем)."""
    out = []
    for m in reversed(msgs):
        if m["who"] in ("system", "story"):
            continue
        if m["who"] != "client":
            break
        out.append(m)
    return list(reversed(out))


def unquote(text: str) -> str:
    """Клиент отвечает цитатой (>>наше сообщение) — смысл только в его строках."""
    return "\n".join(x for x in (text or "").splitlines() if not x.lstrip().startswith(">") and "Исходящее сообщение" not in x).strip()


def why(text: str) -> str:
    return next((code for rx, code in WHY if rx.search(text)), "")


def understand(msgs: list, now: datetime) -> dict:
    """→ {intent, label, text (что сказал клиент), talked (уже переписывались), hours (сколько молчит после нашего),
    last_out (наше последнее), reason (код причины отказа)}."""
    real = [m for m in msgs if m["who"] != "system"]
    talked = any(m["who"] in ("out", "bot") for m in real)
    t = tail(real)
    last_out = next((m for m in reversed(real) if m["who"] in ("out", "bot")), None)
    base = {"talked": talked, "last_out": last_out["text"] if last_out else "", "reason": "", "hours": 0, "text": ""}
    if not real:
        return {**base, "intent": "empty", "label": ""}
    if not t:
        h = int((now - last_out["at"]).total_seconds() // 3600) if last_out and last_out.get("at") else 0
        return {**base, "intent": "silent", "label": LABEL["silent"], "hours": h}
    text = " \n".join(unquote(m["text"]) for m in t if m["text"]).strip()
    low = text.lower()
    files = [k for m in t for k in m["files"]]
    base["text"] = text
    if MISSED.search(low):
        intent = "missed"
    elif JOB.search(low) or any(JOB.search(m["text"] or "") for m in real if m["who"] == "client"):
        intent = "job"
    elif LOST.search(low) and not re.search(r"не отказ|отказываться не", low):
        intent = "lost"
        base["reason"] = why(low)
    elif salesbot.HANDOVER.search(low):
        intent = "handover"
    elif EXPENSIVE.search(low) and len(low) < 200:
        intent = "expensive"
        base["reason"] = "price"
    elif POSTPONE.search(low):
        intent = "postpone"
    elif NOTYET.search(low):
        intent = "notyet"
    elif PRICE.search(low):
        intent = "price"
    elif TIMING.search(low):
        intent = "timing"
    elif WORKS.search(low):
        intent = "works"
    elif not text and "audio" in files:
        intent = "voice"
    elif not text and files:
        intent = "files"
    elif THANKS.match(low):
        intent = "thanks"
    elif HELLO.match(low):
        intent = "hello"
    elif SKETCH.search(low) and "?" in text:
        intent = "sketch"
    elif "?" in text:
        intent = "question"
    else:
        intent = "info"
    if not talked and intent in ("info", "hello", "question", "price", "timing", "files", "works", "sketch", "notyet"):
        base["new"] = True
    return {**base, "intent": intent, "label": LABEL.get(intent, "")}


# ---------- что ответить ----------

def _hello(now_local: datetime) -> str:
    h = now_local.hour
    return "Доброе утро" if h < 11 else "Добрый день" if h < 18 else "Добрый вечер"


def _when(text: str) -> str:
    """Когда вернуться к клиенту — по его словам."""
    low = text.lower()
    for rx, w in [(r"кон(?:ец|це|цу)\w* (?:\w+ )?недел", "в конце недели"), (r"следующ\w+ недел", "на следующей неделе"),
                  (r"кон(?:ец|це|цу)\w* (?:\w+ )?месяц", "в конце месяца"), (r"после нов\w+ год", "после Нового года"),
                  (r"следующ\w+ месяц", "в следующем месяце"), (r"завтра", "завтра"), (r"весн|потепле", "весной, когда потеплеет")]:
        if re.search(rx, low):
            return w
    return "через несколько дней"


def _money(x) -> str:
    try:
        n = float(x or 0)
    except (TypeError, ValueError):
        return ""
    return salesbot._money(n) if n > 0 else ""


def reply(u: dict, ctx: dict, p: dict, f: dict, v: dict, channel: str, now: datetime, mop: str) -> dict | None:
    """Ответ по смыслу. None — новый клиент: дальше ведёт скрипт первого контакта (salesbot.compose).
    ctx: {entity, sum, kp (КП отправлено), stage_name}. → {reply, next, intent, label, lose, reason}."""
    name = (p.get("name") or "").split()[0] if p.get("name") else ""
    if name.lower() in ("гость", "guest", "клиент"):
        name = ""
    local = now.astimezone(salesbot.TZ)
    # приветствие — только если сегодня ещё не переписывались
    today = [m for m in p["msgs"] if m["who"] in ("out", "bot") and m.get("at") and m["at"].astimezone(salesbot.TZ).date() == local.date()]
    hi = "" if today else f"{_hello(local)}{', ' + name if name else ''}! "
    intent = u["intent"]
    out = {"intent": intent, "label": u["label"], "lose": False, "reason": u.get("reason", ""), "next": "", "reply": "", "handover": False}
    stage = str(ctx.get("stage") or "").split(":")[-1]
    if intent == "job":
        out["next"] = "Это кандидат на работу, не клиент: анкету HR бот уже отправляет. Сделку не ведите."
        return out
    if intent == "empty":
        return None
    if u.get("new"):
        if intent == "price":   # спросил цену с порога — сначала ориентир, потом вопрос по скрипту
            q = "" if f.get("city") else " Подскажите, в каком городе объект?"
            return {**out, "reply": f"Здравствуйте{', ' + name if name else ''}! Это {mop}, ARTGAME. " + salesbot.price_phrase(f, v) + q,
                    "next": "Новый клиент спросил цену — дальше по скрипту: город, помещение, площадь, фото."}
        return None
    if intent == "silent" and stage in CLOSED:
        out["intent"], out["label"] = "closed", LABEL["closed"]
        out["next"] = "Сделка закрыта, клиент молчит — писать не нужно."
        return out
    if intent == "lost":
        out["lose"] = True
        if u["reason"]:
            out["reply"] = (hi + "Понял, жаль. Спасибо, что сообщили! Если проект вернётся или появится новый — будем рады помочь, "
                            "пишите в любое время.")
            out["next"] = "Клиент отказался и назвал причину — закройте сделку неуспешно, причина уже выбрана."
        else:
            out["reply"] = (hi + "Понял, жаль. Спасибо, что сообщили! Подскажите, пожалуйста, что повлияло на решение: бюджет, сроки "
                            "или выбрали другого подрядчика? Нам важно это понять.")
            out["next"] = "Клиент отказывается — узнайте причину и закройте сделку неуспешно."
        return out
    if intent == "expensive":
        out["lose"] = True
        out["reply"] = hi + ("Понимаю вас. Можем подобрать вариант дешевле: готовые рисунки из каталога по фиксированной цене "
                             "или упростить рисунок и площадь. Показать варианты?")
        out["next"] = "Клиенту дорого — предложите каталог по фикс-цене. Если отказался окончательно — «Закрыть неуспешно», причина «Дорого»."
        return out
    if intent == "notyet":
        out["reply"] = hi + "Понял, спасибо! Как будет возможность — напишите, я на связи."
        out["next"] = "Клиент пока не готов — поставьте «Жду ответа» и напомните через пару дней."
        return out
    if intent == "postpone":
        w = _when(u["text"])
        out["reply"] = hi + f"Понял, спасибо! Тогда напишу вам {w}. Если появятся вопросы раньше — пишите, я на связи."
        out["next"] = f"Поставьте «Жду ответа» — вернуться {w}."
        return out
    if intent == "missed":
        out["reply"] = hi + "Увидел пропущенный звонок — сейчас перезвоню. Если удобнее, напишите здесь."
        out["next"] = "Клиент звонил — перезвоните сейчас и запишите «Итог звонка»."
        return out
    if intent == "handover":
        out["handover"] = True
        out["next"] = ("Скидка, договор, оплата, звонок или жалоба — тут решаете вы. Ответьте сами по сути, "
                       "договорённость запишите заметкой в сделку.")
        return out
    if intent == "voice":
        out["next"] = "Клиент прислал голосовое — послушайте его в Битриксе («Открыть переписку») и ответьте по сути."
        return out
    if intent == "files":
        out["reply"] = hi + "Спасибо, получил! Посмотрю и вернусь к вам сегодня."
        out["next"] = "Клиент прислал фото или файл — посмотрите в Битриксе."
        return out
    if intent == "price":
        s = _money(ctx.get("sum"))
        if s and ctx.get("entity") == "deal":
            out["reply"] = hi + (f"По вашему объекту сейчас выходит {s}. Могу расписать, из чего складывается сумма, "
                                 f"или подобрать вариант дешевле — например, готовые рисунки из каталога по фиксированной цене.")
        else:
            out["reply"] = hi + salesbot.price_phrase(f, v)
        out["next"] = "Если клиент просит скидку — решаете вы."
        return out
    if intent == "timing":
        out["reply"] = hi + ("Срок зависит от площади и сложности рисунка — посчитаю точно вместе с расчётом. "
                             "Подскажите, к какой дате вам нужно? Проверю, успеваем ли.")
        out["next"] = "Сроки не обещайте без проверки загрузки художников."
        return out
    if intent == "works":
        out["reply"] = hi + "Конечно! Пришлю каталог наших работ под ваше помещение."
        out["next"] = "Пришлите каталог из вкладки «Каталоги» — выберите под помещение клиента."
        return out
    if intent == "sketch":
        out["reply"] = hi + ("Эскиз делаем после согласования расчёта: дизайнер готовит его под вашу стену. "
                             "Пришлите, пожалуйста, фото стены и пример того, что нравится.")
        out["next"] = "Вопрос про эскиз — при необходимости нажмите «+ Нужен дизайн» в сделке."
        return out
    if intent == "thanks":
        out["next"] = "Клиент поблагодарил — отвечать не обязательно. Поставьте следующее касание («Жду ответа»)."
        return out
    if intent == "hello":
        out["reply"] = hi + "Чем могу помочь?"
        out["next"] = "Клиент поздоровался — спросите, чем помочь, или продолжите с того места, где остановились."
        return out
    if intent == "silent":
        h = u["hours"]
        if stage in IN_WORK:
            out["next"] = "Проект в работе, последнее сообщение — ваше. Напоминать про расчёт не нужно."
            return out
        if h < 20:
            out["next"] = "Последнее сообщение — ваше, клиент ещё не ответил. Подождите до завтра."
            return out
        if re.search(r"есть (?:ли )?новост|актуал\w* (?:ли )?вопрос|вопрос актуал|удалось посмотреть|напоминаю|ожидаем обратн|решили ли", u["last_out"].lower()):
            out["next"] = ("Вы уже напоминали, клиент молчит. Позвоните ему; если не выйдет на связь — "
                           "закройте сделку неуспешно с причиной «Не вышел на связь».")
            out["lose"] = True
            out["reason"] = "silent"
            out["reply"] = hi + "Подскажите, пожалуйста, вопрос ещё актуален? Если сейчас неудобно — напишите, когда вернуться к разговору."
            return out
        kp = ctx.get("kp")
        out["reply"] = hi + ("Удалось посмотреть расчёт? Если есть вопросы — с радостью отвечу." if kp else
                             "Подскажите, удалось обдумать? Если есть вопросы — с радостью отвечу.")
        out["next"] = "Клиент молчит больше суток после вашего сообщения — мягко напомните."
        return out
    if intent == "question":
        out["next"] = "Клиент задал вопрос — ответьте по сути. Готового текста под этот вопрос нет."
        return out
    # info — клиент что-то сообщил: общих фраз не пишем, МОП отвечает по сути
    out["next"] = "Клиент ответил — прочитайте и ответьте по сути, готового текста под это нет."
    return out


# ---------- вся переписка чата ----------

def from_dialog(res: dict) -> list:
    """im.dialog.messages.get → сообщения в формате salesbot.parse (who: client | out | system)."""
    users = {str(u.get("id")): u for u in (res.get("users") or []) if isinstance(u, dict)}
    files = {str(fl.get("id")): "audio" if fl.get("isVoiceNote") or fl.get("isvoicenote") or fl.get("type") == "audio" else (fl.get("type") or "file")
             for fl in (res.get("files") or []) if isinstance(fl, dict)}
    out = []
    for m in res.get("messages") or []:
        if not isinstance(m, dict):
            continue
        text = str(m.get("text") or "")
        sid = str(m.get("author_id") or "0")
        if sid == "0":
            who = "system"
        else:
            u = users.get(sid) or {}
            client = (u.get("connector") or u.get("type") == "extranet") and not chats.is_out(text)
            who = "system" if chats.is_auto(text) else "client" if client else "out"
            if "SYSTEM WZ" in text[:20]:   # служебное Ваззапа: пропущенный звонок — от клиента, остальное — служебное
                who = "client" if MISSED.search(text) else "system"
        params = m.get("params") if isinstance(m.get("params"), dict) else {}
        fids = params.get("FILE_ID") or params.get("fileId") or []
        kinds = [files.get(str(i), "file") for i in fids]
        t = salesbot.clean(text)
        t = re.sub(r"^SYSTEM WZ\s*=+\s*", "", t)
        st_ = salesbot.story(t) if who == "client" else None
        if st_:
            who, t = ("story" if st_[0] else who), st_[1]
            kinds = [] if st_[0] else kinds
        out.append({"id": int(m.get("id") or 0), "at": chats._dt(m.get("date")), "who": who, "text": t, "files": kinds,
                    "audio": [int(i) for i in fids if str(i).isdigit() and files.get(str(i)) == "audio"]})
    out.sort(key=lambda x: (x["at"].timestamp() if x["at"] else 0, x["id"]))
    return out


def merge(a: list, b: list) -> list:
    """a — вся история чата, b — текущий диалог; одно и то же сообщение берём из b (там уже метки бота и голосовые)."""
    seen, out = set(), []
    for m in sorted(b + a, key=lambda x: (x["at"].timestamp() if x["at"] else 0, x["id"])):
        if m["id"] and m["id"] in seen:
            continue
        seen.add(m["id"])
        out.append(m)
    return out

