-- HEAD 14.12: «в продакшн должны попадать только готовые фотографии, фотографии "до" не должны попадать».
-- Всё, что сейчас ждёт решения в «Проверке» → «В Продакшн» и не готово (автометка до / процесс / брак, «до» в имени без автометки,
-- фото «до» смены, кадр стены с меткой before), — «Оставить в отчётах»: файл остаётся в отчётах и на Диске, Claude его больше
-- не предложит. Ничего не удаляется; утверждённое HEAD не трогаем. Условие — как media.NOT_READY.
WITH x AS (
  UPDATE files f SET review = 'rejected', reviewed_at = now(), review_note = 'Оставить в отчётах'
   WHERE f.kind IN ('media', 'photo') AND f.review = 'pending'
     AND (coalesce(f.ai_tags->>'stage', CASE WHEN f.name ~* '(^|[^а-яё])до([^а-яё]|$)' THEN 'до' END, '') IN ('до', 'процесс', 'брак')
          OR EXISTS (SELECT 1 FROM shifts s WHERE s.photo_before = f.id)
          OR EXISTS (SELECT 1 FROM shift_photos x WHERE x.file_id = f.id AND x.tag = 'before')
          OR EXISTS (SELECT 1 FROM shift_videos x WHERE x.file_id = f.id AND x.tag = 'before'))
  RETURNING f.id, f.object_id)
INSERT INTO audit_log (person_id, action, entity, entity_id, data)
SELECT NULL, 'media_keep_reports', 'files', min(id)::text, jsonb_build_object('files', jsonb_agg(id), 'why', 'миграция 196: только готовое')
  FROM x HAVING count(*) > 0;
