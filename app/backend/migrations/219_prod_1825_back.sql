-- HEAD 29.12 (Владимир Грузков: «загружаю продакшн, а оно слетает»). Объект 1825: 23 файла из 24 дошли, но в 18:00 автометка приняла
-- готовую роспись за «процесс» / «до» и сняла их, продакшн снова стал «не сдан», бонус бригаде отменён.
-- Возвращаем снятое автоматикой (reviewed_by пустой); решения людей не трогаем. Ничего не удаляется.
DO $$
DECLARE n int; a record;
BEGIN
  UPDATE files SET review = 'pending', review_note = NULL, reviewed_at = NULL
   WHERE id BETWEEN 14894 AND 14917 AND object_id = 1825 AND kind = 'media' AND status = 'ready'
     AND review = 'rejected' AND reviewed_by IS NULL AND review_note = 'Оставить в отчётах';
  GET DIAGNOSTICS n = ROW_COUNT;
  IF n = 0 THEN RAISE NOTICE '219: снятых файлов 1825 нет — пропуск'; RETURN; END IF;
  -- когда продакшн был принят в первый раз и сколько часов прошло после сдачи
  SELECT at, coalesce((data->>'hours')::numeric, 0) AS hours INTO a FROM audit_log
   WHERE action = 'prod_arrived' AND entity = 'objects' AND entity_id = '1825' ORDER BY at LIMIT 1;
  IF a.at IS NOT NULL THEN
    UPDATE objects SET prod_got_at = a.at, prod_due_at = a.at - a.hours * interval '1 hour', prod_frozen_at = NULL
     WHERE id = 1825 AND prod_got_at IS NULL;
    UPDATE prod_bonus SET status = 'recorded' WHERE object_id = 1825 AND status = 'cancelled';
  END IF;
  INSERT INTO audit_log (person_id, action, entity, entity_id, data)
  VALUES (NULL, 'prod_restore', 'objects', '1825', jsonb_build_object('files', n, 'why', 'миграция 219: сняла автометка'));
END $$;
