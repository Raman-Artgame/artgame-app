-- HEAD 03.12: в «Основатель говорит» по фамилии подтянулась Алина Холопова. В кадре — Раман Холопов или Дмитрий Яковлев; Алина пока не снимается.
UPDATE mkt_series SET person_hint = 'Раман Холопов или Дмитрий Яковлев — основатели, экспертность'
 WHERE title = 'Основатель говорит';

-- Убрать Алину из всех рубрик и снять её «роль в кадре»
UPDATE mkt_series SET person_id = NULL
 WHERE person_id IN (SELECT id FROM people WHERE full_name ILIKE 'Алина%');
UPDATE people SET on_camera = NULL
 WHERE full_name ILIKE 'Алина%' AND on_camera IS NOT NULL;

-- По умолчанию в кадре Раман (Битрикс ID 17); Дмитрий Яковлев — второй вариант, HEAD выбирает в «Кто в кадре»
UPDATE mkt_series SET person_id = (SELECT id FROM people WHERE bitrix_user_id = 17)
 WHERE title = 'Основатель говорит' AND person_id IS NULL;
UPDATE people SET on_camera = 'Основатель говорит — экспертность'
 WHERE on_camera IS NULL AND (bitrix_user_id = 17 OR (full_name ILIKE 'Дмитрий%Яковлев%' AND status = 'active'));
