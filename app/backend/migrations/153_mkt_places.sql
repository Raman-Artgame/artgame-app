-- «Площадки» маркетинга (HEAD 03.12.2026: «Да, всё по плану»): Threads, OLX, доски, 2ГИС, карты в одном месте.
-- У каждого маркетолога — свой список площадок (people.mkt_places); HEAD видит всё и раздаёт.
-- Объявления и карточки (mkt_listings) со сроком «активно до» → «горит» за 3 и 1 день; «Час площадок» — раз в 1–2 недели.
CREATE TABLE IF NOT EXISTS mkt_platforms (
    key        text PRIMARY KEY,
    title      text NOT NULL,
    kind       text NOT NULL CHECK (kind IN ('social', 'board', 'map')),
    url        text,
    renew_days int,                 -- на сколько дней продлевается объявление («Продлил»); пусто — бессрочно
    sort       int  NOT NULL DEFAULT 0,
    active     boolean NOT NULL DEFAULT true
);
INSERT INTO mkt_platforms (key, title, kind, url, renew_days, sort) VALUES
    ('instagram', 'Instagram', 'social', 'https://www.instagram.com/', NULL, 10),
    ('threads', 'Threads', 'social', 'https://www.threads.com/', NULL, 20),
    ('tiktok', 'TikTok', 'social', 'https://www.tiktok.com/', NULL, 30),
    ('youtube', 'YouTube', 'social', 'https://www.youtube.com/', NULL, 40),
    ('olx', 'OLX.kz', 'board', 'https://www.olx.kz/myaccount/', 30, 50),
    ('market_kz', 'Market.kz', 'board', 'https://market.kz/', 30, 60),
    ('avito', 'Авито (Россия)', 'board', 'https://www.avito.ru/profile', 30, 70),
    ('2gis', '2ГИС', 'map', 'https://account.2gis.com/', NULL, 80),
    ('google_maps', 'Google Карты', 'map', 'https://business.google.com/', NULL, 90),
    ('yandex_maps', 'Яндекс Карты', 'map', 'https://yandex.ru/sprav/', NULL, 100)
ON CONFLICT (key) DO NOTHING;
ALTER TABLE people ADD COLUMN IF NOT EXISTS mkt_places text[];
CREATE TABLE IF NOT EXISTS mkt_listings (
    id           bigserial PRIMARY KEY,
    platform     text NOT NULL REFERENCES mkt_platforms(key),
    title        text NOT NULL,
    url          text,
    city         text,
    status       text NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'paused', 'expired', 'removed')),
    active_until date,
    owner_id     bigint REFERENCES people(id),
    code         text,                         -- кодовое слово объявления («Откуда заявки»)
    note         text,
    checked_at   timestamptz,                  -- проверка Claude на сервере через браузер
    check_status text,                         -- active | inactive | error
    check_note   text,
    renewed_at   timestamptz,
    created_by   bigint REFERENCES people(id),
    created_at   timestamptz NOT NULL DEFAULT now(),
    updated_at   timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS mkt_listings_until ON mkt_listings (active_until) WHERE status <> 'removed';
