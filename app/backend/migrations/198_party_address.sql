-- HEAD 14.12.2026: адрес праздника 15.12 и открыть его всем приглашённым 15.12 в 09:00 (было 12:00), Алматы.
UPDATE team_party
   SET address = 'Проспект Мангилик Ел, 38, Есильский район, Астана',
       address_open_at = timestamp '2026-12-15 09:00' AT TIME ZONE 'Asia/Almaty', updated_at = now()
 WHERE title = 'День рождения ARTGAME'
   AND starts_at::date BETWEEN date '2026-12-14' AND date '2026-12-16';
