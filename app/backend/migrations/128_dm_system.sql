-- «Чат» (HEAD 01.12 «Делаем»): в диалоге «HEAD» — только живая переписка. Уведомления системы, которые раньше писались туда
-- («Сделка № … закрыта», «… возвращена с закрытия»), помечаем via='system': в чат они больше не попадают, ничего не удаляем —
-- видны в «Объявлениях» свёрнутым списком «Прошлые уведомления». Новые уведомления идут только в бот.
ALTER TABLE dm DROP CONSTRAINT IF EXISTS dm_via_check;
ALTER TABLE dm ADD CONSTRAINT dm_via_check CHECK (via IN ('app', 'tg', 'system'));
UPDATE dm SET via = 'system'
 WHERE via <> 'system' AND from_head AND broadcast_id IS NULL AND head_id IS NULL
   AND (text LIKE '✅ Сделка № % закрыта.%' OR text LIKE '↩️ Сделка № % возвращена с закрытия.%');
DO $$ BEGIN RAISE NOTICE 'Чат: уведомлений перенесено из диалога «HEAD»: %', (SELECT count(*) FROM dm WHERE via='system'); END $$;
