-- Агент трендовых идей для съёмок (HEAD 03.12.2026: «агент, который собирает реально трендовые идеи для съёмок с
-- референсами… не только арт, в целом стильное и кайфовое»; «на нормальных моделях, чтобы шлак не снимали»).
-- Раз в неделю: посты из Instagram (хэштеги + аккаунты брендов с сильной подачей) → Haiku отбирает → Sonnet пишет идеи
-- под Книгу бренда. Карточки «от агента»: 👍 / 👎 с причиной / «В идеи». Решения учат следующую подборку.
CREATE TABLE IF NOT EXISTS mkt_trend_posts (
    permalink   text PRIMARY KEY,                -- ссылка на пост в Instagram: по ней не берём один пост дважды
    source      text NOT NULL,                   -- '#interiordesign' или '@aesop'
    caption     text,
    media_type  text,
    likes       int,
    comments    int,
    followers   int,
    posted_at   timestamptz,
    picked      boolean NOT NULL DEFAULT false,  -- Haiku взял в шорт-лист
    seen_at     timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS mkt_trends (
    id          bigserial PRIMARY KEY,
    run_at      timestamptz NOT NULL DEFAULT now(),
    title       text NOT NULL,
    trend       text,                            -- что за тренд в референсе
    adapt       text,                            -- как это сделать по-нашему
    text        text,                            -- сценарий одним текстом
    pillar      text,
    why         text,
    series_id   bigint REFERENCES mkt_series(id),
    ref_url     text,
    ref_source  text,
    status      text NOT NULL DEFAULT 'new' CHECK (status IN ('new', 'like', 'nope', 'taken')),
    reason      text,                            -- «👎 Не то»: почему
    voted_by    bigint REFERENCES people(id),
    idea_id     bigint REFERENCES mkt_ideas(id)
);
CREATE INDEX IF NOT EXISTS mkt_trends_run ON mkt_trends (run_at DESC);
