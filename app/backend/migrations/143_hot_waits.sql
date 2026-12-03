-- «Горящие» (HEAD 03.12): клиент реально ждёт — карточка МОП с кнопками «Беру / Открыть диалог / Через 15 мин»,
-- висит и повторяется, пока человек не ответит клиенту. Одна строка на диалог открытой линии.
CREATE TABLE IF NOT EXISTS hot_waits (
    session_id   bigint PRIMARY KEY,
    entity       text NOT NULL,
    entity_id    bigint NOT NULL,
    name         text NOT NULL DEFAULT '',
    channel      text NOT NULL DEFAULT '',
    last_text    text NOT NULL DEFAULT '',
    url          text NOT NULL DEFAULT '',
    reason       text NOT NULL DEFAULT 'client',      -- client: клиент написал и ждёт; bot: последним писал бот, человек не подхватил
    bx_user      bigint,
    since        timestamptz NOT NULL,
    opened_at    timestamptz NOT NULL DEFAULT now(),   -- когда загорелось (первая карточка)
    taken_by     bigint REFERENCES people(id),
    taken_at     timestamptz,
    snooze_until timestamptz,
    answered_at  timestamptz,
    answered_by  text,
    updated_at   timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS hot_waits_open ON hot_waits (answered_at) WHERE answered_at IS NULL;

CREATE TABLE IF NOT EXISTS hot_cards (
    id          bigserial PRIMARY KEY,
    session_id  bigint NOT NULL,
    person_id   bigint NOT NULL REFERENCES people(id),
    tg_id       bigint NOT NULL,
    message_id  bigint,
    sent_at     timestamptz NOT NULL DEFAULT now(),
    active      boolean NOT NULL DEFAULT true
);
CREATE INDEX IF NOT EXISTS hot_cards_live ON hot_cards (session_id, person_id) WHERE active;
