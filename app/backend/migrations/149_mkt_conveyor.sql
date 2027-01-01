-- Конвейер «объект → контент» (HEAD 03.12.2026: «Давай. В целом можем всё продумывать и внедрять»; Книга бренда, глава 6:
-- «Один раз снимаем — везде публикуем… Один объект — 8 единиц контента»). Сдали проект — маркетинг видит набор публикаций
-- по объекту; «В план» создаёт черновик в контент-плане с привязкой к объекту и пункту конвейера.
ALTER TABLE mkt_posts ADD COLUMN IF NOT EXISTS conv_key text;     -- пункт конвейера: reels_ba, carousel, stories…
CREATE TABLE IF NOT EXISTS mkt_conv_skip (                         -- «Не будем» по пункту (например, отзыва не будет)
    object_id bigint NOT NULL REFERENCES objects(id),
    conv_key  text NOT NULL,
    by_id     bigint REFERENCES people(id),
    at        timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (object_id, conv_key)
);
