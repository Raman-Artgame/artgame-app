-- HEAD 14.12.2026: сбор гостей на дне рождения ARTGAME — 15:30 (было 16:00), Алматы.
-- Меняется только начало: строка в баннере и таймер. Адрес (с 12:00) и снятие баннера (16.12 06:00) не трогаем.
UPDATE team_party
   SET starts_at = timestamp '2026-12-15 15:30' AT TIME ZONE 'Asia/Almaty', updated_at = now()
 WHERE title = 'День рождения ARTGAME'
   AND starts_at = timestamp '2026-12-15 16:00' AT TIME ZONE 'Asia/Almaty';
