"""API для сквозного теста: Google Диск подменён памятью."""
import re
import uvicorn
from fastapi import Body, Request

from artgame import drive
from artgame.config import settings

settings.public_origin = "https://test.app.artgame.world"   # e2e = среда test: открыт «Пройти как сотрудник · тест»
from artgame.main import app  # noqa: E402
import artgame.main as _main  # noqa: E402
from artgame import ads as _ads  # noqa: E402
_ads._nb_fetch = lambda day: 470.0   # курс Нацбанка в e2e не запрашиваем
from artgame import adcreative as _adc  # noqa: E402
_adc.ASK = lambda imgs, text: {'score': 6, 'verdict': 'поправить', 'strong': 'Готовая стена в первом кадре', 'issues': ['Текст на картинке мелкий', 'Нет призыва написать в WhatsApp'], 'fix': 'Убери плашку с текстом, добавь в подпись «Напишите в WhatsApp — посчитаем стену».', '_usd': 0.01}
from artgame import team as _team  # noqa: E402
from datetime import date as _date  # noqa: E402
_team.PHOTO_MUST_FROM = _date(2100, 1, 1)   # селфи обязательно с 13.12 (HEAD 12.12) — проверяет pytest, сценарии экрана не держим
_main.NDA_ON_ROLE = False      # соглашение маркетолога при входе проверяет pytest, сценарии экрана его не проходят

STORE, PENDING, SESSIONS = {}, [], []   # PENDING — начатые загрузки по порядку (18.12: «Продакшн» грузит по два файла сразу)


class FakeDrive:
    def project_folder(self, obj): return f"deal-{obj['id']}"
    def child(self, parent, name): return f"{parent}/{name}"

    def ls(self, parent):
        """Папка сделки 731 на Диске: ДИЗАЙН / Утвержденные дизайны / эскиз — для живой карточки."""
        F = "application/vnd.google-apps.folder"
        if parent == "deal-731":
            return [{"id": "dz731", "name": "ДИЗАЙН", "mimeType": F}]
        if parent == "dz731":
            return [{"id": "ok731", "name": "Утвержденные дизайны", "mimeType": F}]
        if parent == "ok731":
            STORE.setdefault("drvSKETCH731", {"parents": ["ok731"], "size": "1", "mimeType": "image/png",
                                              "data": open(__file__.replace("fake_api.py", "chek.png"), "rb").read()})
            return [{"id": "drvSKETCH731", "name": "Эскиз кафе.png", "mimeType": "image/png", "size": "1"}]
        png = open(__file__.replace("fake_api.py", "chek.png"), "rb").read()   # «Бренд»: полка «Лого» (marketing.cjs)
        if parent == "1UpHC3JnuI-Rl-XeHqx4Id0Ahld-j1u2S":   # «Пак элементов — новые»
            STORE.setdefault("drvKITNEW1", {"name": "Звезда новая.png", "size": str(len(png)), "mimeType": "image/png", "data": png})
            return [{"id": "drvKITNEW1", "name": "Звезда новая.png", "mimeType": "image/png", "size": str(len(png))}]
        if parent == "11nFXvEyYdRgu5PHkW-ipAA1adozukx4q":
            for i in ("drvLOGO1", "drvLOGO2"):
                STORE.setdefault(i, {"name": i + ".png", "size": str(len(png)), "mimeType": "image/png", "data": png})
            return [{"id": "brNEON", "name": "Лого Стилизация", "mimeType": F},
                    {"id": "drvLOGO1", "name": "ARTGAME logo white.png", "mimeType": "image/png", "size": str(len(png))},
                    {"id": "drvLOGO2", "name": "ARTGAME logo black.png", "mimeType": "image/png", "size": str(len(png))},
                    {"id": "drvLOGOAI", "name": "ARTGAME logo.ai", "mimeType": "application/postscript", "size": "5200000"}]
        return []

    def upload(self, parent, name, data, mime):
        i = f"drv{len(STORE):08d}"
        STORE[i] = {"parents": [parent], "size": str(len(data)), "mimeType": mime, "data": data}
        return i

    def resumable(self, parent, name, mime, size, origin):
        data = b"x" * size
        if "@100x" in name:   # эскиз-PNG, которому Диск не дал миниатюру (HEAD 22.11): настоящая картинка, миниатюру делает приложение
            from io import BytesIO
            from PIL import Image, ImageDraw
            im = Image.new("RGBA", (2400, 1400), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
            d.ellipse((300, 150, 2100, 1250), fill=(230, 0, 65, 255)); d.rectangle((900, 500, 1500, 900), fill=(20, 20, 30, 255))
            buf = BytesIO(); im.save(buf, "PNG"); data = buf.getvalue()
        k = len(SESSIONS)
        SESSIONS.append({"parents": [parent], "size": str(size), "mimeType": mime, "data": data, "name": name})
        PENDING.append(SESSIONS[k])
        return f"https://upload.example/session/{k}"

    def meta(self, fid):
        if fid not in STORE and fid.startswith("drvBIG"):
            m = re.fullmatch(r"drvBIGS(\d+)", fid)   # тест вернул id по номеру сессии загрузки — файлы шли параллельно (18.12)
            if m:
                STORE[fid] = SESSIONS[int(m[1])]
                PENDING.remove(STORE[fid])
            else:
                STORE[fid] = PENDING.pop()   # последняя начатая: брошенные загрузки (без сети) не мешают
        return STORE[fid]

    def move(self, fid, parent, name=None):
        STORE[fid]["parents"] = [parent]
        if name:
            STORE[fid]["name"] = name

    def trash(self, fid):
        STORE[fid]["trashed"] = True

    def copy(self, fid, parent, name=None):
        i = f"drv{len(STORE):08d}"
        STORE[i] = {**STORE[fid], "parents": [parent]}
        return i

    def stream(self, fid, rng=None):
        if fid not in STORE:   # каталоги PDF (sales_catalogs из миграции) — одностраничный PDF для планшета без сети
            yield _pdf(fid)
            return
        d = STORE[fid]["data"]
        if rng:
            a, b = map(int, rng.split("=")[1].split("-"))
            d = d[a:b + 1]
        yield d
    def thumbnail(self, fid): return None if "@100x" in STORE[fid].get("name", "") else STORE[fid]["data"]

    def pdf_from_html(self, parent, name, html):   # паспорт сделки (closing.save_pdf): PDF — в «ДОКУМЕНТЫ» сделки
        return self.upload(parent, name, html.encode(), "application/pdf")


def _pdf(title):
    """Минимальный PDF с одной страницей и строкой текста."""
    text = f"BT /F1 28 Tf 60 740 Td (ARTGAME catalog {title[:20]}) Tj ET".encode()
    objs = [b"<< /Type /Catalog /Pages 2 0 R >>", b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
            b"<< /Length %d >>\nstream\n" % len(text) + text + b"\nendstream", b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    out, offs = bytearray(b"%PDF-1.4\n"), []
    for i, o in enumerate(objs, 1):
        offs.append(len(out)); out += b"%d 0 obj\n" % i + o + b"\nendobj\n"
    x = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1) + b"".join(b"%010d 00000 n \n" % o for o in offs)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objs) + 1, x)
    return bytes(out)


drive.Drive = FakeDrive

# «Медиа» ← «02 КОНТЕНТ» и «03 ВЫШЛО» (HEAD 30.11, e2e/media_drive.cjs): кусок настоящей раскладки, картинки — из ассетов
from artgame import mediasync as _ms  # noqa: E402
_IMG = "/mnt/project-files/design-kit/client-docs/assets/"
_F = drive.FOLDER


def _img(i, name, src):
    try:
        data = open(_IMG + src, "rb").read()
    except OSError:
        data = open(__file__.replace("fake_api.py", "chek.png"), "rb").read()
    STORE.setdefault(i, {"name": name, "size": str(len(data)), "mimeType": "image/jpeg", "data": data})
    return {"id": i, "name": name, "mimeType": "image/jpeg", "size": str(len(data)), "createdTime": "2026-10-26T05:00:00Z"}


def _mkt_ls(d, parent):
    if parent == drive.MKT_CONTENT_ID:
        return [{"id": "e2eR1", "name": "01 Процесс росписи", "mimeType": _F}, {"id": "e2eR2", "name": "02 Печать на стене", "mimeType": _F},
                {"id": "e2eR10", "name": "10 Отсъемы в процессе", "mimeType": _F}, {"id": "e2eW", "name": "00 В работе", "mimeType": _F}]
    if parent == drive.MKT_READY_ID:
        return [{"id": "e2eGR", "name": "Готовые ролики (проверить, выходили ли)", "mimeType": _F}]
    return {"e2eR1": [_img("e2eM1", "391_IMG_0574.jpg", "wall1.jpg"), _img("e2eM2", "БН-2024-01_IMG_9596.jpg", "do_mural.jpg")],
            "e2eR2": [_img("e2eM3", "19_57EAD89A.jpg", "print_horses.jpg"), _img("e2eM4", "IMG_0546.jpg", "print_balasagun.jpg")],
            "e2eR10": [_img("e2eM5", "943_IMG_4160.jpg", "s03.jpg")],
            "e2eGR": [{"id": "e2eE", "name": "05 Эксперт", "mimeType": _F}],
            "e2eE": [_img("e2eM6", "Захар мы продаем эмоции.jpg", "team.jpg")]}.get(parent, [])


_ms._ls = _mkt_ls

# Битрикс: те же ответы шлюза, что в tests/test_bx.py (только чтение)
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend", "tests"))
from artgame import bx  # noqa: E402
from test_bx import fake as fake_bx  # noqa: E402
# стадии воронки 0 как в Битриксе: и «Оплата+закрывающие документы», и «Оплата получена» (закрытие сделки, zakrytie.cjs)
CLOSE_STAGES = [{"STATUS_ID": "UC_BMKDS4", "NAME": "Оплата+закрывающие документы", "SORT": "120"},
                {"STATUS_ID": "WON", "NAME": "Оплата получена", "SORT": "200", "EXTRA": {"SEMANTICS": "success"}}]


def _read(method, params):
    # «Заявка по звонку» (HEAD 25.11): дубль ищется по телефону в лидах и контактах; источники лида
    if method == "crm.lead.list" and "PHONE" in params["filter"]:
        tail = "".join(ch for ch in params["filter"]["PHONE"] if ch.isdigit())[-10:]
        return {"result": [l for l in LEADS.values() if l.get("STATUS_ID") not in ("CONVERTED",)
                           and any(tail and "".join(ch for ch in x.get("VALUE", "") if ch.isdigit()).endswith(tail) for x in l.get("PHONE") or [])]}
    if method == "crm.contact.list":
        return {"result": []}
    if method == "crm.status.list" and params["filter"].get("ENTITY_ID") == "SOURCE":
        return {"result": [{"STATUS_ID": "CALL", "NAME": "Звонок", "SORT": "10"}, {"STATUS_ID": "3|WZ_WHATSAPP_X", "NAME": "WhatsApp (Wazzup)", "SORT": "20"},
                           {"STATUS_ID": "WEB", "NAME": "Сайт", "SORT": "30"}, {"STATUS_ID": "REPEAT_SALE", "NAME": "Сарафан", "SORT": "40"},
                           {"STATUS_ID": "CALLBACK", "NAME": "Холодная база", "SORT": "60"}]}
    if method == "crm.contact.get" and str(params["id"]) in NEW_CONTACTS:
        return {"result": NEW_CONTACTS[str(params["id"])]}
    r = fake_bx(method, params)
    if method == "crm.status.list" and params["filter"].get("ENTITY_ID") == "DEAL_STAGE":
        r = {"result": sorted(r["result"] + CLOSE_STAGES, key=lambda x: int(x["SORT"]))}
    return r


bx.READ = _read
NEW_CONTACTS = {}   # «+ Контакт» в карточке сделки (kontakty.cjs, HEAD 03.12)

# WhatsApp: клиентка лида 3001 (Дана) написала 2 ч назад и ждёт ответа
from datetime import datetime, timedelta, timezone  # noqa: E402
from test_bx import DIALOGS, HISTORY  # noqa: E402
DIALOGS.append({"ID": "1", "OWNER_TYPE_ID": "1", "OWNER_ID": "3001", "ASSOCIATED_ENTITY_ID": "71",
                "LAST_UPDATED": datetime.now(timezone.utc).isoformat()})
HISTORY[71] = {"chatId": 2411, "chat": {"2411": {"entityId": "wz_whatsapp_x|3|84ce|4995"}},   # «Ответ клиенту» (otvet.cjs)
              "users": {"4995": {"connector": True}}, "message": {"1": {"id": "1", "senderid": "4995", "text": "Сколько стоит роспись?",
                                                                        "date": (datetime.now(timezone.utc) - timedelta(hours=2)).isoformat()}}}
# «Лиды» → «Новые сообщения» (HEAD 01.12): клиент написал в проигранную сделку 1663 15 мин назад — в списке лидов её нет
DIALOGS.append({"ID": "2", "OWNER_TYPE_ID": "2", "OWNER_ID": "1663", "ASSOCIATED_ENTITY_ID": "75", "RESPONSIBLE_ID": "4565",
                "SUBJECT": 'Чат открытой линии - "Гараж - WZ" (WAZZUP: WhatsApp)', "LAST_UPDATED": datetime.now(timezone.utc).isoformat()})
HISTORY[75] = {"users": {"4996": {"connector": True, "name": "Ерлан"}},
               "message": {"1": {"id": "1", "senderid": "4996", "text": "Мы передумали, давайте всё-таки гараж сделаем",
                                 "date": (datetime.now(timezone.utc) - timedelta(minutes=15)).isoformat()}}}

# Запись в Битрикс: вебхук подменён, вызовы складываются в BX_CALLS (смотрит тест через /api/_e2e/bx_calls)
from artgame import bxw  # noqa: E402
from artgame.config import settings  # noqa: E402
from test_bx import DEALS, LEADS  # noqa: E402
settings.bitrix_webhook = "https://fake.bitrix24.kz/rest/1/key/"
# «Проекты»: объект в работе у другого МОП (Тимур), старт 2 дня назад, норма 12 смен / 10 раб. дней
DEALS["1700"] = {"ID": "1700", "TITLE": "1700 · ШКОЛА — ШЫМКЕНТ", "STAGE_ID": "UC_AV00QK", "CATEGORY_ID": "0", "OPPORTUNITY": "2400000.00",
                 "ASSIGNED_BY_ID": "4693", "CONTACT_ID": "0", "COMPANY_ID": "0", "UF_CRM_6881101914D8D": None,
                 "DATE_MODIFY": (datetime.now(timezone.utc) - timedelta(days=2)).isoformat(), "UF_CRM_ARTGAME_AREA_M2": "120",
                 "UF_CRM_ARTGAME_NORM_SHIFTS": "12", "UF_CRM_ARTGAME_TERM_DAYS": "10", "UF_CRM_ARTGAME_COMPLEXITY": "901"}
# «Отдел продаж» (HEAD 28.11): проигранная сделка месяца — ответили через 5 дней
DEALS["1663"] = {"ID": "1663", "TITLE": "1663 · ГАРАЖ — КАРАГАНДА", "STAGE_ID": "LOSE", "CATEGORY_ID": "0", "OPPORTUNITY": "200000.00",
                 "ASSIGNED_BY_ID": "4565", "MOVED_TIME": datetime.now(timezone.utc).isoformat()}
# «Месяц» МОП (sdelki.cjs: 2,5 млн, ступень 1): успешная 1590 закрыта в ТЕКУЩЕМ месяце — 1-го числа, а не 03.11
# (в тестовых данных бэкенда дата зашита ноябрём; 1 декабря e2e падал)
_m1 = datetime.now(timezone(timedelta(hours=5))).replace(day=1, hour=10, minute=0, second=0, microsecond=0).isoformat()
DEALS["1590"] = {**DEALS["1590"], "CLOSEDATE": _m1, "DATE_MODIFY": _m1}
BX_CALLS = []
DEALS["1601"]["_CONTACT_IDS"] = [2223, 905]   # у кафе в Битриксе два контакта: Айгерим и завхоз Бауыржан (kontakty.cjs)


REQ, BANK, ADDR = {}, {}, []   # реквизиты, банк и юр. адрес, которые МОП внёс из «Клиент и реквизиты»
# Реестр юрлиц (stat.gov.kz) подменён: один известный БИН (rekvizity.cjs, HEAD 03.12)
from artgame import requisites as _rq  # noqa: E402
_rq._registry = lambda b: {"name": "ТОО \"Ромашка Арт\"", "fio": "СИДОРОВ САМАТ", "katoAddress": "г. Астана, ул. Достык, 5",
                           "okedCode": "90030", "okedName": "Художественное творчество", "ip": False} if b == "000740001307" else {}


def fake_write(method, params):
    BX_CALLS.append({"method": method, "params": {k: v for k, v in params.items() if k != "fields"} | {"fields": {
        k: ("файл" if isinstance(v, (dict, list)) else v) for k, v in (params.get("fields") or {}).items()}}})
    if method in ("crm.contact.get", "crm.company.get"):
        return fake_bx(method, params)
    if method == "crm.requisite.list":
        f = params["filter"]
        return {"result": sorted([r for r in REQ.values() if r["ENTITY_TYPE_ID"] == f["ENTITY_TYPE_ID"] and r["ENTITY_ID"] == f["ENTITY_ID"]], key=lambda r: -int(r["ID"]))}
    if method == "crm.requisite.bankdetail.list":
        return {"result": [x for x in BANK.values() if x["ENTITY_ID"] == params["filter"]["ENTITY_ID"]]}
    if method in ("crm.requisite.add", "crm.requisite.bankdetail.add"):
        n = 800 + len(REQ) + len(BANK)
        (REQ if method == "crm.requisite.add" else BANK)[str(n)] = {"ID": str(n), **params["fields"]}
        return {"result": n}
    if method in ("crm.requisite.update", "crm.requisite.bankdetail.update"):
        (REQ if method == "crm.requisite.update" else BANK)[str(params["id"])].update(params["fields"])
        return {"result": True}
    if method == "crm.address.list":
        f = params["filter"]
        return {"result": [a for a in ADDR if a["ENTITY_ID"] == f["ENTITY_ID"] and a["TYPE_ID"] == f["TYPE_ID"]]}
    if method in ("crm.address.add", "crm.address.update"):
        ADDR[:] = [a for a in ADDR if a["ENTITY_ID"] != params["fields"]["ENTITY_ID"]] + [params["fields"]]
        return {"result": True}
    if method == "crm.lead.add":
        lid = str(3100 + len(LEADS))
        LEADS[lid] = {**params["fields"], "ID": lid, "DATE_CREATE": datetime.now(timezone.utc).isoformat(),
                      "DATE_MODIFY": datetime.now(timezone.utc).isoformat(), "CONTACT_ID": None, "COMPANY_ID": None}
        return {"result": int(lid)}
    if method == "tasks.task.add":
        return {"result": {"task": {"id": "777"}}}
    if method == "crm.deal.update":
        # файл ложится в поле как в Битриксе: {id, downloadUrl}; простые поля — как есть
        fake = {"id": 500 + len(BX_CALLS), "downloadUrl": "https://fake.bitrix24.kz/file"}
        DEALS[str(params["id"])].update({k: (fake if isinstance(v, dict) else [fake] * len(v) if isinstance(v, list) else v)
                                         for k, v in params["fields"].items()})
    if method == "crm.lead.update":
        LEADS[str(params["id"])].update(params["fields"])
    if method == "crm.contact.add":
        cid = 2300 + len(NEW_CONTACTS)
        NEW_CONTACTS[str(cid)] = {"ID": str(cid), "NAME": params["fields"].get("NAME"), "POST": params["fields"].get("POST"),
                                  "PHONE": params["fields"].get("PHONE") or []}
        return {"result": cid}
    if method == "crm.deal.contact.add":
        d = DEALS[str(params["id"])]
        d["_CONTACT_IDS"] = (d.get("_CONTACT_IDS") or [int(d.get("CONTACT_ID") or 0)]) + [params["fields"]["CONTACT_ID"]]
    if method == "crm.deal.add":
        DEALS["9100"] = {**params["fields"], "ID": "9100", "DATE_MODIFY": "2026-11-05T10:00:00+05:00", "CATEGORY_ID": "0",
                         "COMPANY_ID": "0", "CONTACT_ID": str(params["fields"].get("CONTACT_ID") or 0)}
        return {"result": 9100}
    return {"result": True}


bxw.CALL = fake_write


@app.get("/api/_e2e/bx_calls")
def _bx_calls():
    return BX_CALLS


@app.post("/api/_e2e/deal/{deal_id}")
def _deal_fields(deal_id: str, fields: dict):
    """Поля сделки в подменённом Битриксе: например, «Поступление 1» без даты, как вносили до 10.11 (oplaty.cjs).
    Сделки ещё нет — заводится (zakrytie.cjs)."""
    DEALS.setdefault(deal_id, {"ID": deal_id, "CATEGORY_ID": "0", "CONTACT_ID": "0", "COMPANY_ID": "0"}).update(fields)
    bx._cache.clear()
    return DEALS[deal_id]


# Бот: сообщения складываются в SENT (код входа с компьютера смотрит тест)
from artgame import notify  # noqa: E402
SENT = []
notify.SEND = lambda tg, text, rows=None: SENT.append({"tg": tg, "text": text, **({"rows": rows} if rows else {})})
from artgame import dm  # noqa: E402
from artgame import tgbot  # noqa: E402
tgbot.CALL = lambda m, **p: SENT.append({"tg": p.get("chat_id"), "text": p.get("text"), "cand": True}) or {}   # бот кандидату (HEAD 28.11)
dm.SEND = lambda tg, text: SENT.append({"tg": tg, "text": text, "dm": True}) and None   # «Диалог с HEAD»: бот никуда не пишет
dm.BOT = lambda m, **p: SENT.append({"bot": m, **{k: v for k, v in p.items() if k != "reply_markup"}}) or {"message_id": len(SENT)}   # уведомление «Новое сообщение»


@app.get("/api/_e2e/sent")
def _sent():
    return SENT


@app.post("/api/_e2e/store/{fid}")
async def _store(fid: str, request: Request):
    """Картинка в подменённом Диске (marketing.cjs): тело запроса — байты файла."""
    STORE[fid] = {"parents": ["e2e"], "size": "1", "mimeType": request.headers.get("content-type", "image/jpeg"), "data": await request.body()}
    return {"ok": True}


@app.post("/api/_e2e/hints")
def _hints(rows: list[dict] = Body(...)):
    """Утренний файл ботов-аналитиков (sdelki.cjs): кладётся в отдельную временную папку, поле date — сегодня."""
    import json
    import os
    import tempfile
    from artgame import mophints
    d = os.environ.setdefault("ARTGAME_HINTS_DIR", tempfile.mkdtemp(prefix="artgame-hints-"))
    day = mophints._today()
    with open(os.path.join(d, "MOP-HINTS-" + day.replace("-", "") + ".json"), "w", encoding="utf-8") as f:
        json.dump([{**r, "date": r.get("date", day)} for r in rows], f, ensure_ascii=False)
    mophints._cache.update(path="", mtime=0.0, rows=[])
    return {"ok": True, "dir": d}


@app.post("/api/_e2e/lost")
def _lost(rows: list[dict] = Body(...)):
    """Причины потерь от бота разбора переписки (prodazhi.cjs): LOST-REVIEW-ГГГГММДД.json в папке подсказок."""
    import json
    import os
    import tempfile
    from artgame import mophints
    d = os.environ.setdefault("ARTGAME_HINTS_DIR", tempfile.mkdtemp(prefix="artgame-hints-"))
    with open(os.path.join(d, "LOST-REVIEW-" + mophints._today().replace("-", "") + ".json"), "w", encoding="utf-8") as f:
        json.dump(rows, f, ensure_ascii=False)
    return {"ok": True}


@app.post("/api/_e2e/consts")
def _consts(values: dict):
    from psycopg.types.json import Jsonb
    from artgame import db
    with db.pool.connection() as conn:
        conn.execute("INSERT INTO constants_versions (checksum, values) VALUES (md5(random()::text), %s)",
                     (Jsonb({k: {"value": v, "status": "Утверждено"} for k, v in values.items()}),))
    return {"ok": True}


# Анкета «Мои данные» (HEAD 09.11): в сквозных тестах люди считаются заполнившими анкету, кроме tg 8800 —
# на нём kabinety.cjs проверяет саму анкету при первом входе.
# аванс (HEAD 16.11; с 13.12 — в любой день): в e2e «16-е» текущего месяца — оклад считается за прошедшие дни одинаково в любой день запуска
from artgame import advances  # noqa: E402
from artgame.finance import TZ as _TZ  # noqa: E402
advances.today = lambda: datetime.now(_TZ).date().replace(day=16)
# зарплата за прошлый месяц (HEAD 04.12) — до pay.final_day; в e2e всегда «3-е» текущего месяца
from artgame import payday as _pd  # noqa: E402
_pd.today = lambda: datetime.now(_TZ).date().replace(day=3)
from artgame import db as _db  # noqa: E402


@app.middleware("http")
async def _profile_done(request, call_next):
    resp = await call_next(request)
    if request.url.path == "/api/register":
        with _db.pool.connection() as c:
            c.execute("UPDATE people SET profile_at=now() WHERE profile_at IS NULL AND tg_id <> 8800")
            # селфи при входе (HEAD 08.12) не мешает старым тестам: просим только у 8810 (e2e/komanda_0812.cjs)
            c.execute("UPDATE people SET photo_later='2099-01-01' WHERE photo_at IS NULL AND photo_later IS NULL AND tg_id <> 8810")
    return resp



# HR (HEAD 26.11): таблицы Диска подменены — строки складываются в HR_ROWS (смотрит e2e/kandidaty.cjs)
from artgame import hr_sheets as _hs  # noqa: E402
HR_ROWS: list = []
_hs.find_prior = lambda ph: {"sheet": "Художники", "status": "Резерв", "comment": "звать, когда набор", "contact": "окт 2026"} if ph == "87015550000" else None
_hs.base_upsert = lambda sheet, c, lvl, url: HR_ROWS.append(["base", sheet, c["full_name"], _hs.status_of(c), lvl]) or 2
_hs.staff_append = lambda c, title, sup: HR_ROWS.append(["staff", c["full_name"], title, sup]) or 60


@app.get("/api/_e2e/hr_rows")
def _hr_rows():
    return HR_ROWS


# ИИ-эскизы (HEAD 03.12): с E2E_AI=1 ключи «есть», Claude и модель картинок подменены — картинка рисуется здесь (eskizy_ii.cjs)
if os.environ.get("E2E_AI"):
    from artgame import sketchai as _sk  # noqa: E402
    settings.anthropic_key, settings.openai_key = "e2e", "e2e"
    _IDEAS = [("Горы и барс", "Барс на скале, горы уходят вдаль, тёплый закат. Справа чистое место под надпись."),
              ("Кофейные волны", "Крупные мягкие волны цвета карамели и терракоты на всю стену, чашки как лодки."),
              ("Меловая история", "Белый мел на тёмном фоне: путь зерна от поля до чашки, одна яркая ветка.")]

    def _concepts(ctx, wall, refs, n, base=None, ask=None, own=None, learn=None):
        if own or ask:
            return [{"title": "По запросу" if own else (base or {}).get("title", "Правка"), "idea": f"Сделано: {own or ask}.", "prompt": "e2e"}], 0.02
        return [{"title": t, "idea": i, "prompt": "e2e"} for t, i in _IDEAS[:n]], 0.04

    def _render(prov, prompt, images, q="low"):
        from io import BytesIO
        from PIL import Image, ImageDraw
        import random as _r
        im = Image.new("RGB", (1536, 1024), (226, 214, 196))
        d = ImageDraw.Draw(im)
        d.rectangle((0, 820, 1536, 1024), fill=(120, 96, 80))            # пол
        rnd = _r.Random(len(STORE))
        base = [(196, 100, 63), (42, 157, 143), (217, 164, 65), (46, 64, 120)]
        for k in range(9):                                                 # «роспись» на стене
            c = base[(k + len(STORE)) % 4]
            x, y, r = rnd.randint(150, 1350), rnd.randint(120, 700), rnd.randint(80, 260)
            d.ellipse((x - r, y - r, x + r, y + r), fill=c)
        d.rectangle((1180, 380, 1300, 820), fill=(90, 70, 55))           # дверь — не закрашена
        out = BytesIO(); im.save(out, "JPEG", quality=85)
        return out.getvalue()
    def _gpt(ctx, wall, style, task, ask):
        return {"title": f"{(style or {}).get('name', 'По брифу')} · кофейня",
                "prompt": "Прикладываю фото стены. Нарисуй на ЭТОЙ стене роспись так, будто она уже готова: сохрани ракурс и свет. "
                          f"Стиль: {(style or {}).get('name', 'по брифу')} — тонкий ровный контур, чашки и кофейные зёрна, акцент терракота #c4643f "
                          "только на одной чашке. 50% стены — чистый фон. Не надо: людей, текста."}, 0.01
    _sk.concepts, _sk.render, _sk.gpt_prompt = _concepts, _render, _gpt
    _sk.RUN = lambda fn, *a: fn(*a)   # синхронно: экран сразу видит готовое


@app.post("/api/_e2e/hot")
def _hot(row: dict = Body(...)):
    """«Клиент ждёт» (goryachee.cjs, HEAD 03.12): горящий диалог без таймера бота."""
    from datetime import timedelta
    from artgame import db as _db
    since = datetime.now(timezone.utc) - timedelta(minutes=int(row.get("mins", 25)))
    with _db.pool.connection() as c:
        if row.get("clear"):   # в конце теста: остальные e2e «Сегодня» видят без полосы
            c.execute("DELETE FROM hot_cards")
            c.execute("DELETE FROM hot_waits")
            return {"ok": True}
        c.execute("""INSERT INTO hot_waits (session_id, entity, entity_id, name, channel, last_text, url, reason, bx_user, since)
                     VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT (session_id) DO NOTHING""",
                  (row["sid"], row.get("entity", "lead"), row["id"], row.get("name", ""), row.get("channel", "whatsapp"),
                   row.get("text", ""), row.get("url", ""), row.get("reason", "client"), row.get("bx_user"), since))
    return {"ok": True}

# «Идеи»: генератор сценария без Claude (HEAD 03.12)
from artgame import mktgen as _mg  # noqa: E402
_mg.GENERATE = lambda ctx: {"title": "Руки художника под трендовый бит", "hook": "Крупно: кисть касается белой стены",
                            "shots": ["0–3 с: белая стена, рука с кистью", "3–8 с: таймлапс первых линий", "8–15 с: художник поворачивается к камере"],
                            "on_screen": "Из белой стены — в историю", "sound": "трендовый бит без слов", "cta": "Хочешь так же? Пиши «ЭСКИЗ»",
                            "tips": "Свет сбоку, телефон на штативе", "pillar": "Закулисье",
                            "why": "Руки художника и ручная роспись крупно — без логотипа понятно, что это мы",
                            "voice": "без голоса", "best": 0,
                            "concepts": [{"title": "Руки художника под трендовый бит", "idea": "кисть по белой стене", "hook": "кисть касается стены",
                                          "format": "таймлапс", "score": 8, "weak": "-"},
                                         {"title": "Угадай, что будет", "idea": "пустая стена и вопрос", "hook": "Что здесь будет?",
                                          "format": "угадай", "score": 7, "weak": "-"}]}




# Агент трендов без Meta и Claude (HEAD 03.12)
from artgame import mkttrend as _mt  # noqa: E402
_mt.COLLECT = lambda conn, c, errors: [
    {"permalink": f"https://www.instagram.com/p/e2e{i}/", "source": s, "caption": cap, "media_type": "VIDEO",
     "likes": 1000 * i, "comments": 10 * i, "followers": None, "posted_at": None}
    for i, (s, cap) in enumerate([("#interiordesign", "Камера с пола, медленный подъём"), ("@aesop", "Звук процесса без музыки"),
                                  ("#streetart", "Склейка «было/стало» на хлопок")], 1)]
_mt.PICK = lambda pool: [{"n": i, "why": p["caption"]} for i, p in enumerate(pool)]
_SC = {"shots": ["0–3 с: камера на полу у белой стены", "3–8 с: медленный подъём, художник в кадре", "8–15 с: готовая стена целиком"],
       "on_screen": "42 м² · 5 ночей", "sound": "звук баллона, без музыки", "cta": "Эскиз — до старта", "tips": "Штатив, дневной свет"}
_mt.WRITE = lambda conn, refs, c: [
    {**_SC, "ref": 0, "title": "Подъём с пола на готовый мурал", "trend": "камера стартует с пола и медленно поднимается",
     "adapt": "снимаем так раскрытие готовой стены", "hook": "Пол, капли краски — и вверх", "pillar": "Работы", "series": "Процесс",
     "why": "работа — главный герой, руки и фактура"},
    {**_SC, "ref": 1, "title": "ASMR мастерской", "trend": "звук процесса вместо трека", "adapt": "баллон, кисть, валик крупно",
     "hook": "Шшш — первый слой", "pillar": "Закулисье", "series": "Андеграунд", "why": "наш звук и руки художника"},
    {**_SC, "ref": 2, "title": "Хлопок: было — стало", "trend": "склейка на хлопок", "adapt": "серая стена → роспись на хлопок Ангелины",
     "hook": "Хлопок — и стена другая", "pillar": "Вовлечение", "series": "Лицо ARTGAME", "why": "факт м² и живое лицо бренда"}]

# «✨ Подсказать» в редакторе сторис без Claude (HEAD 03.12)
from artgame import mktstory as _ms  # noqa: E402
_ms.ASK = lambda b: {"frame": (b.frames[0]["id"] if b.frames else ""), "elements": ["star_crimson", "pin"], "text": "АСТАНА\nРУКАМИ",
                     "font": "compacta", "color": "#FFFFFF", "place": "top", "why": "Уличный регистр: работа в центре, одна малиновая звезда и пин города",
                     "_usd": 0.002, "_model": "claude-haiku-5-5"}

# Threads-агент без Claude и без Threads API (HEAD 03.12)
from artgame import mktthreads as _th  # noqa: E402
_th.WRITE = lambda conn, week, bank=None: [
    {"day": 6, "slot": 0, "pillar": "Работы", "topic": "Стена за пять ночей", "text": "Пять ночей, одна стена, двое художников. Днём здесь кафе, ночью — мы. Утром бариста первым увидел, что получилось."},
    {"day": 5, "slot": 1, "pillar": "Вовлечение", "topic": "Роспись или печать?", "text": "Две стены рядом: одну расписали руками, вторую напечатали. Где что? Ответ завтра."}]


if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=8100)
