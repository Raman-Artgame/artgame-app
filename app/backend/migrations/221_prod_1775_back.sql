-- HEAD 01.01 («все вопросы, что есть, отрабатывай»): объект 1775 (KFC, Караганда), видео 14774 Ангелины. 26.12 автометка приняла
-- готовую роспись за «процесс» из-за стройки вокруг и сняла видео; норма рассыпалась, с 29.12 начисления кураторов заморожены.
-- Кадры посмотрели: роспись та же, что на утверждённом HEAD фото. Возвращаем, как в 219. Решение человека не трогаем.
DO $$
DECLARE n int; a record;
BEGIN
  UPDATE files SET review = 'pending', review_note = NULL, reviewed_at = NULL
   WHERE id = 14774 AND object_id = 1775 AND kind = 'media' AND status = 'ready'
     AND review = 'rejected' AND reviewed_by IS NULL AND review_note = 'Оставить в отчётах';
  GET DIAGNOSTICS n = ROW_COUNT;
  IF n = 0 THEN RAISE NOTICE '221: снятого видео 14774 нет — пропуск'; RETURN; END IF;
  SELECT at, coalesce((data->>'hours')::numeric, 0) AS hours INTO a FROM audit_log
   WHERE action = 'prod_arrived' AND entity = 'objects' AND entity_id = '1775' ORDER BY at DESC LIMIT 1;
  IF a.at IS NOT NULL THEN
    UPDATE objects SET prod_got_at = a.at, prod_due_at = a.at - a.hours * interval '1 hour', prod_frozen_at = NULL
     WHERE id = 1775 AND prod_got_at IS NULL;
  END IF;
  INSERT INTO audit_log (person_id, action, entity, entity_id, data)
  VALUES (NULL, 'prod_restore', 'objects', '1775', jsonb_build_object('files', n, 'why', 'миграция 221: сняла автометка'));
END $$;
