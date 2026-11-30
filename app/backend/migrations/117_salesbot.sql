-- Бот продаж (HEAD 30.11.2026 «пусть пишет вне рабочего времени МОП и подсказывает во время рабочего»).
-- Правила и тексты: Claude Doc «Ночной бот ARTGAME — тексты и правила» (версия 2, «да» HEAD 30.11).
-- Что бот написал клиенту (или написал бы, пока нет ключа Ваззапа) и что разобрал из диалога — для расклада МОП.
CREATE TABLE IF NOT EXISTS salesbot_dialogs (
    session_id  bigint PRIMARY KEY,          -- диалог открытой линии Битрикса
    entity      text NOT NULL,               -- lead | deal
    entity_id   bigint NOT NULL,
    bx_user     bigint,                      -- ответственный в Битриксе
    channel     text NOT NULL DEFAULT '',    -- whatsapp | instagram
    facts       jsonb NOT NULL DEFAULT '{}', -- город, услуга, м², срок, фото…
    summary     text NOT NULL DEFAULT '',
    next_step   text NOT NULL DEFAULT '',
    stopped     boolean NOT NULL DEFAULT false,   -- передал МОП (жалоба, скидка, договор…) — клиенту больше не пишет
    updated_at  timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS salesbot_msgs (
    id          bigserial PRIMARY KEY,
    session_id  bigint NOT NULL,
    sent_at     timestamptz NOT NULL DEFAULT now(),
    text        text NOT NULL,
    sent        boolean NOT NULL,            -- ушло клиенту через Ваззап; false — только черновик (нет ключа, ошибка)
    error       text
);
CREATE INDEX IF NOT EXISTS salesbot_msgs_session ON salesbot_msgs (session_id, sent_at);
