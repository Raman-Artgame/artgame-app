-- HEAD 05.12: «куратором ГИП можно поставить меня, Диму и Анну Тарапату — у нас есть эти компетенции».
-- Куратор ГИП — не роль, а доп. инструкция (HEAD 26.11). Кроме Главного, Про и Мастера печати им может быть человек
-- с галочкой «Может быть куратором ГИП» (HEAD ставит её в «Команде»). Сразу ставим её Раману (Битрикс 17), Дмитрию Яковлеву
-- и Анне Тарапате. Алине Холоповой — нет (не просили).
ALTER TABLE people ADD COLUMN IF NOT EXISTS can_gip boolean NOT NULL DEFAULT false;

UPDATE people SET can_gip = true
 WHERE status <> 'blocked'
   AND (bitrix_user_id = 17
        OR full_name ILIKE 'Раман%Холопов%' OR full_name ILIKE 'Холопов%Раман%' OR full_name ILIKE 'Raman%Kholopov%'
        OR full_name ILIKE 'Дмитрий%Яковлев%' OR full_name ILIKE 'Дима%Яковлев%' OR full_name ILIKE 'Яковлев%Дмитрий%' OR full_name ILIKE 'Dmitr%Yakovlev%'
        OR full_name ILIKE 'Анна%Тарапат%' OR full_name ILIKE 'Тарапат%Анна%' OR full_name ILIKE 'Anna%Tarapat%');
