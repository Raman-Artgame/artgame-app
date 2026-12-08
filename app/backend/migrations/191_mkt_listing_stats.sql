-- Статистика объявлений площадок (HEAD 08.12.2026: «проанализировать наш OLX… и подтянуть её в приложение»).
-- API статистики у OLX.kz нет: Claude снимает цифры из кабинета через браузер HEAD и загружает пачкой
-- (POST /api/mkt/places/import). Счётчики OLX — за всю жизнь объявления: просмотры, показы телефона, сообщения, избранное.
ALTER TABLE mkt_listings ADD COLUMN IF NOT EXISTS ext_id   text;          -- ID объявления на площадке (OLX: 402379875)
ALTER TABLE mkt_listings ADD COLUMN IF NOT EXISTS views    int;
ALTER TABLE mkt_listings ADD COLUMN IF NOT EXISTS phones   int;           -- «показать телефон»: у OLX это главный контакт
ALTER TABLE mkt_listings ADD COLUMN IF NOT EXISTS msgs     int;
ALTER TABLE mkt_listings ADD COLUMN IF NOT EXISTS favs     int;
ALTER TABLE mkt_listings ADD COLUMN IF NOT EXISTS promo    text;          -- последнее продвижение: «Турбо до 27.11»
ALTER TABLE mkt_listings ADD COLUMN IF NOT EXISTS promo_cost numeric(12,2);
ALTER TABLE mkt_listings ADD COLUMN IF NOT EXISTS stats_at timestamptz;
CREATE UNIQUE INDEX IF NOT EXISTS mkt_listings_ext ON mkt_listings (platform, ext_id) WHERE ext_id IS NOT NULL;
