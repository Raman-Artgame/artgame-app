"""Сообщение клиенту через открытую линию Битрикса (HEAD 01.01.2027: Instagram — родным коннектором, без Ваззапа).

imopenlines.crm.message.add работает, только когда диалог уже принят оператором. Пока он в очереди, Битрикс отвечает «Chat does not
belong to the CRM entity» — так не ушли 5 из 6 ответов МОП из приложения (02–24.12). Тогда диалог на секунду берёт пользователь вебхука,
отправляет текст и передаёт диалог ответственному МОП.
Доставку канал сообщает позже системной записью в чате («Ошибка отправки сообщения») — см. undelivered()."""
import re

from . import bxw
from .config import settings

NATIVE = "fbinstagramdirect"   # родной Instagram Direct Битрикса; диалоги Ваззапа начинаются с wz_
QUEUED = re.compile(r"does not belong to the CRM|CHAT_NOT_IN_CRM|не принадлежит", re.I)
COMMENT = re.compile(r"оставил\w*(?:\(-?а\))? комментарий к публикации", re.I)   # системная запись перед комментарием в родном Direct
FAILED = re.compile(r"не удалось ответить|ошибка отправки сообщения|сообщение не было доставлено|сообщение не доставлено", re.I)


def connector(hist: dict) -> str:
    """Чем подключён диалог: первая часть entityId чата (fbinstagramdirect | wz_instagram_… | wz_whatsapp_…)."""
    return str((hist.get("chat") or {}).get(str(hist.get("chatId")), {}).get("entityId") or "").split("|")[0]


def owner() -> int:
    """Пользователь вебхука: …/rest/<id>/<ключ>/."""
    m = re.search(r"/rest/(\d+)/", settings.bitrix_webhook or "")
    return int(m.group(1)) if m else 0


def _add(entity: str, eid: int, chat_id: int, uid: int, text: str) -> None:
    bxw.CALL("imopenlines.crm.message.add", {"CRM_ENTITY_TYPE": entity, "CRM_ENTITY": eid, "USER_ID": uid,
                                             "CHAT_ID": chat_id, "MESSAGE": text})


def send(entity: str, eid: int, chat_id: int, uid: int, text: str) -> None:
    """От имени uid (МОП). Не вышло — исключение: клиенту ничего не ушло."""
    try:
        return _add(entity, eid, chat_id, uid, text)
    except Exception as ex:  # noqa: BLE001
        me = owner()
        if not QUEUED.search(str(ex)) or not me:
            raise
    bxw.CALL("imopenlines.operator.answer", {"CHAT_ID": chat_id})
    try:
        _add(entity, eid, chat_id, me, text)
    finally:   # и при отказе диалог не остаётся на пользователе вебхука
        if uid != me:
            try:
                bxw.CALL("imopenlines.operator.transfer", {"CHAT_ID": chat_id, "USER_ID": uid})
            except Exception as ex:  # noqa: BLE001 — текст клиенту уже ушёл, повторять отправку нельзя
                print("openline transfer:", str(ex)[:160])


def undelivered(msgs: list) -> dict | None:
    """Последнее слово — наше, и канал сообщил, что оно не дошло (закрыто окно 24 ч, слетел вход Facebook)."""
    bad = False
    for m in reversed(msgs):
        if m["who"] == "system":
            bad = bad or bool(FAILED.search(m["text"] or ""))
            continue
        return m if bad and m["who"] in ("out", "bot") else None
    return None
