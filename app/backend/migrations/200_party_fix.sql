-- HEAD 15.12 00:51: на test всё ещё 16:00 и адрес с 12:00. Причина: 197–199 искали праздник по названию
-- 'День рождения ARTGAME', а HEAD переименовал его в «…+НГ корпоратив» — UPDATE ничего не нашёл.
-- Здесь — по дате (15.12 по Алматы), без названия.
UPDATE team_party
   SET starts_at       = timestamp '2026-12-15 15:30' AT TIME ZONE 'Asia/Almaty',
       address_open_at = timestamp '2026-12-15 09:00' AT TIME ZONE 'Asia/Almaty',
       address = CASE WHEN btrim(address) = '' THEN 'Проспект Мангилик Ел, 38, Есильский район, Астана' ELSE address END,
       map_url = CASE WHEN btrim(map_url) = '' THEN 'https://2gis.kz/astana/search/%D0%BC%D0%B0%D0%BD%D0%B3%D0%B5%D0%BB%D0%B8%D0%BA%20%D0%B5%D0%BB%20the%20walls/firm/70000001059358307/71.43221%2C51.105252?m=71.4322%2C51.105258%2F18&immersive=on' ELSE map_url END,
       updated_at = now()
 WHERE status = 'active'
   AND (starts_at AT TIME ZONE 'Asia/Almaty')::date = date '2026-12-15';
