-- «Откуда заявки» (HEAD 03.12.2026: «всё утверждаем»). У публикации — кодовое слово для призыва («Пишите «ЛОФТ»»).
-- Бот продаж видит слово в первых сообщениях клиента в Instagram/WhatsApp → заявка засчитывается публикации,
-- в карточку лида/сделки Битрикса уходит комментарий «Пришёл с публикации …». Поля Битрикса не меняем.
ALTER TABLE mkt_posts ADD COLUMN IF NOT EXISTS code text;
CREATE UNIQUE INDEX IF NOT EXISTS mkt_posts_code ON mkt_posts (lower(code)) WHERE code IS NOT NULL AND status <> 'cancelled';
CREATE TABLE IF NOT EXISTS mkt_lead_src (
    entity     text   NOT NULL,          -- lead | deal
    entity_id  bigint NOT NULL,
    post_id    bigint NOT NULL REFERENCES mkt_posts(id),
    code       text   NOT NULL,
    channel    text,                     -- instagram | whatsapp
    session_id bigint,
    at         timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (entity, entity_id)
);
CREATE INDEX IF NOT EXISTS mkt_lead_src_post ON mkt_lead_src (post_id);
