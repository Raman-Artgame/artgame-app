"""Настройки только из переменных среды. Секретов в репозитории нет."""
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="ARTGAME_", env_file=None)

    database_url: str = "postgresql://artgame@localhost/artgame"
    bot_token: str = ""                 # ARTGAME_BOT_TOKEN, только на сервере
    head_tg_id: int = 0                 # Telegram ID HEAD: первый вход получает роль head
    initdata_max_age: int = 24 * 3600   # сек, сколько живёт подпись Telegram
    private_key: str = ""               # ключ шифрования ИИН/реквизитов (pgcrypto)
    env_name: str = "test"              # test | prod
    backfill_from: str = "2026-11-01"   # «Прошлая смена / расход» (HEAD 09.11): с какого дня можно внести задним числом
    backfill_until: str = "2026-11-15"  # и до какого дня включительно открыта кнопка (ARTGAME_BACKFILL_UNTIL)
    public_origin: str = "https://app.artgame.world"
    gateway_url: str = ""              # шлюз ARTGAME (MCP) на localhost, чтение Битрикса через bitrix_read
    gateway_token: str = ""            # если шлюз требует токен
    bitrix_webhook: str = ""           # входящий вебхук Битрикса (права CRM): запись из приложения, решение HEAD 05.11
    pay_push: bool = False             # ARTGAME_PAY_PUSH=1: итоги оплат сделок пишет приложение (deal_money, HEAD 10.11) —
                                       # только в одной среде и только когда робот FIN03 на сервере выключен
    drive_bind: bool = False           # ARTGAME_DRIVE_BIND=1: папку сделки, найденную/созданную приложением, пишем в сделку (drive.bind_deal, 22.11; включать только после «да» HEAD)
    drive_inbox: str = ""              # устарело: чеки без сделки — drive.RECEIPTS_ROOT_ID / drive_receipts
    drive_receipts: str = ""           # запасной ID папки «10 ФИНАНСЫ / Расходы чеки» (если RECEIPTS_ROOT_ID пуст)
    google_sa_file: str = ""            # путь к JSON сервисного аккаунта на сервере
    # Google Таблица-витрина «Финансы 2026 — витрина (из приложения)» (HEAD 06.11): сервер пишет, руками не правим
    fin_sheet_id: str = "1-beqAb-w27ZJnLepsdCZBbxIRQYWSUFDsJMdoBneS-s"
    fin_sheet_year: int = 2026   # год витрины; новый год — новый файл и новый ARTGAME_FIN_SHEET_ID/_YEAR
    anthropic_key: str = ""             # ARTGAME_ANTHROPIC_KEY: ИИ-помощник карточки сделки; пусто — разбор правилами
    openai_key: str = ""                # ARTGAME_OPENAI_KEY: картинки ИИ-черновиков эскизов (sketchai.py); пусто — только идеи словами
    google_ai_key: str = ""             # ARTGAME_GOOGLE_AI_KEY: вторая модель картинок (Gemini) — для пилота и запасная
    wazzup_key: str = ""                # ARTGAME_WAZZUP_KEY: API-ключ Ваззапа — бот продаж пишет клиентам (salesbot.py), только в env сервера
    salesbot_on: bool = False           # ARTGAME_SALESBOT_ON=1 — бот продаж работает. HEAD 03.12: выключен до агента на новом аккаунте
    salesbot_send: bool = True          # ARTGAME_SALESBOT_SEND=0 — бот только подсказывает МОП, клиентам не пишет
    autofill_on: bool = False           # ARTGAME_AUTOFILL_ON=1 — карточка из звонков и переписки пишет пустые поля в Битрикс сама («да» HEAD 03.12); 0 — только разбирает
    reply_send: bool = True             # ARTGAME_REPLY_SEND=0 — «Ответ клиенту» без кнопки «Отправить» (только «Скопировать»), «да» HEAD 30.11
    tiktok_client_key: str = ""         # ARTGAME_TIKTOK_CLIENT_KEY / _SECRET: приложение TikTok for Developers (Content Posting API, video.upload)
    tiktok_client_secret: str = ""
    threads_app_id: str = ""            # ARTGAME_THREADS_APP_ID / _SECRET: «Threads API» в Meta-приложении ARTGAME App — для кнопки «Подключить Threads»
    threads_app_secret: str = ""
    threads_token: str = ""             # ARTGAME_THREADS_TOKEN (запасной путь, если вход кнопкой не нужен): долгий токен Threads API (threads_basic, content_publish, manage_replies, read_replies, manage_insights)
    content_key: str = ""               # hex 32 байта: расшифровка рабочих мест (places/*.enc)


settings = Settings()
