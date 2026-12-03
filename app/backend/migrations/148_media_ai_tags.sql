-- Автометки «Медиа» (HEAD 03.12.2026: «Да, на Haiku»; «на контент — у нас есть привязка к рубрикам и категориям в Битрикс»).
-- Haiku смотрит превью и ставит: этап (до/процесс/после), тип кадра, годится ли в публикацию, столп и рубрики «Медиа».
-- Город, объект и категория проекта уже известны из папки проекта и сделки Битрикса — их ИИ не угадывает.
ALTER TABLE files ADD COLUMN IF NOT EXISTS ai_tags jsonb;              -- {"stage","shot","ok","issue","pillar","desc"}
ALTER TABLE files ADD COLUMN IF NOT EXISTS ai_tagged_at timestamptz;   -- NULL — ещё не размечен
ALTER TABLE file_tags ADD COLUMN IF NOT EXISTS auto boolean NOT NULL DEFAULT false;   -- рубрику поставил ИИ, не человек
CREATE INDEX IF NOT EXISTS files_ai_untagged ON files (id) WHERE ai_tagged_at IS NULL AND kind IN ('media', 'src', 'pub');
-- Общий бюджет ИИ маркетинга (HEAD 03.12: «чтобы 15 $ в месяц был общий лимит»): каждый вызов Claude с ценой по токенам
CREATE TABLE IF NOT EXISTS mkt_ai_use (
    id        bigserial PRIMARY KEY,
    person_id bigint REFERENCES people(id),   -- кто нажал; NULL — таймер (тренды, автометки)
    kind      text NOT NULL,                  -- scenario | trend | mediatag
    model     text,
    cost_usd  numeric(10,5) NOT NULL DEFAULT 0,
    at        timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS mkt_ai_use_at ON mkt_ai_use (at);
