-- HEAD 05.12 «нужно обучить бота, чтобы качественнее изучал фотографии — каждый раз ошибается»:
-- проверка теперь знает стены и сравнивает архитектуру, а не рисунок; при «нашла проблему» — второе мнение Sonnet.
-- Свежие ⚠ от Claude проверяем заново (повторы фото — без Claude, их не трогаем: model IS NULL).
UPDATE shift_photo_checks c SET status = 'redo'
  FROM shifts s
 WHERE s.id = c.shift_id AND c.status = 'warn' AND c.model IS NOT NULL AND s.status = 'submitted';
