-- HEAD 04.12: видео из «06 МАРКЕТИНГ / 01 Бренд» (ролики 2024, переходы и элементы для монтажа, уроки CapCut) в приложении не нужны.
-- На Диске остаются; карточки в приложении — в архив (не удаляем), ночная подтяжка их больше не заводит (mediasync).
UPDATE files SET status='archived'
WHERE kind='src' AND src_folder LIKE '01 БРЕНД%' AND mime LIKE 'video/%' AND status='ready';
