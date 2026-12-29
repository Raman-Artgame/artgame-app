"""Claude по ключу ARTGAME_ANTHROPIC_KEY: какая модель на какое действие (HEAD 03.12.2026).

HEAD 03.12: «можем подключить разные версии для разных действий?» — да: клиенту отвечает Sonnet (лицо компании),
простые разборы (поля сделки, накладная) — Haiku (в 20 раз дешевле). Модель берётся из листа «Значения»
(ключи ai.model.*), если там нет — значение по умолчанию ниже. Так модель меняется в таблице, без программиста.
Расчёт расходов — Claude Doc «Сколько стоит ключ Claude на сервере» (03.12).
"""
from . import constants, db
from .config import settings

MODELS = {
    "reply": "claude-sonnet-5-5",    # ответ клиенту: бот продаж, «Ответ клиенту» в приложении
    "fill": "claude-haiku-5-5",      # разобрать переписку/анкету в поля сделки
    "invoice": "claude-haiku-5-5",   # фото накладной → строки
    "sketch": "claude-sonnet-5-5",   # идеи эскизов по брифу и фото стены (sketchai.py, HEAD 03.12)
    "learn": "claude-sonnet-5-5",    # раз в неделю: правки скриптов по переписке недели (scriptlearn)
    "requisites": "claude-haiku-5-5",  # карточка предприятия / фото / переписка → реквизиты клиента (HEAD 03.12)
    "doccheck": "claude-haiku-5-5",    # КП, договор, счёт перед отправкой клиенту → цифры и стороны (HEAD 03.12)
    "contract": "claude-haiku-5-5",    # помощник по договору: условия словами → пункты договора (HEAD 04.12)
    "mktbeauty": "claude-sonnet-5-5",  # арт-директор: красивые готовые работы для Threads (HEAD 07.12: «не понимает, что красиво»)
    "photo": "claude-haiku-5-5",     # проверка фото-отчётов смен (HEAD 03.12)
    "photo_strict": "claude-sonnet-5-5",  # второе мнение, если Haiku нашла проблему в фото смены (HEAD 05.12: «каждый раз ошибается»)
    "receipt": "claude-haiku-5-5",   # проверка чеков расходов: сумма, дата, чек ли это (HEAD 05.12)
    "receipt_strict": "claude-sonnet-5-5",  # второе мнение, если Haiku нашла расхождение в чеке
    "scenario": "claude-opus-5-5",    # сценарий рилс по рубрике и человеку в кадре («Идеи»; HEAD 03.12: «тренды и сценарии на опусе»)
    "trend_pick": "claude-opus-5-5",  # агент трендов: отбор постов Instagram (HEAD 03.12: «тренды и сценарии на опусе»)
    "trend_idea": "claude-opus-5-5",  # агент трендов: идеи-карточки под Книгу бренда
    "storyhint": "claude-haiku-5-5",    # «✨ Подсказать» в редакторе сторис: рамка, элементы, текст (HEAD 03.12)
    "threads_plan": "claude-fable-5-2",   # Threads-агент: план недели (HEAD 18.12: «самую классную модель» — Fable, было Opus)
    "threads_post": "claude-fable-5-2",   # Threads-агент: тексты постов — 3 черновика, в пост лучший (HEAD 18.12; 04.12 «не нейро»)
    "threads_hunt": "claude-sonnet-5-5",  # Threads-агент: чужие посты «ищу художника» → наш ли клиент + комментарий (HEAD 04.12)
    "threads_reply": "claude-haiku-5-5",  # Threads-агент: разбор комментариев и черновик ответа
    "tiktok_caption": "claude-haiku-5-5",  # TikTok: подпись и хэштеги к рилс из Instagram (HEAD 04.12)
    "tiktok_cut": "claude-sonnet-5-5",    # TikTok: собрать историю из кусков видео проекта, крючок, подпись (HEAD 04.12, 29.12)
    "tiktok_check": "claude-sonnet-5-5",  # TikTok: посмотреть собранный ролик глазами зрителя — повторы, порядок, финал (HEAD 29.12)
    "tiktok_sounds": "claude-sonnet-5-5", # TikTok: раз в неделю — трендовые звуки (поиск в сети) для SMM (HEAD 04.12)
    "kpassist": "claude-haiku-5-5",     # помощник конструктора КП: правки словами (kpassist.py, HEAD 04.12)
    "mediatag": "claude-haiku-5-5",     # автометки фото/видео в «Медиа» по рубрикам и категориям (HEAD 03.12: «Да, на Haiku»)
}


def model(kind: str) -> str:
    """ai.model.<kind> из «Значений» (утверждённое), иначе по умолчанию. Мусор в ячейке — тоже по умолчанию."""
    try:
        with db.pool.connection() as conn:
            v = constants.latest(conn).get(f"ai.model.{kind}")
    except Exception:  # noqa: BLE001 — база недоступна: модель по умолчанию
        v = None
    v = str(v or "").strip()
    return v if v.startswith("claude-") else MODELS[kind]


def client(timeout: int = 60):
    import anthropic
    return anthropic.Anthropic(api_key=settings.anthropic_key, timeout=timeout, max_retries=1)
