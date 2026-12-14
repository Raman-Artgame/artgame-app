-- HEAD 14.12.2026: точная ссылка на место праздника. Пусто — кнопка «Открыть на карте» ищет адрес в 2ГИС.
ALTER TABLE team_party ADD COLUMN IF NOT EXISTS map_url text NOT NULL DEFAULT '';
-- Ссылка HEAD 14.12 (2ГИС, The Walls, Мангилик Ел 38). Видна вместе с адресом — с 15.12 09:00.
UPDATE team_party
   SET map_url = 'https://2gis.kz/astana/search/%D0%BC%D0%B0%D0%BD%D0%B3%D0%B5%D0%BB%D0%B8%D0%BA%20%D0%B5%D0%BB%20the%20walls/firm/70000001059358307/71.43221%2C51.105252?m=71.4322%2C51.105258%2F18&immersive=on',
       updated_at = now()
 WHERE title = 'День рождения ARTGAME'
   AND starts_at::date BETWEEN date '2026-12-14' AND date '2026-12-16';
