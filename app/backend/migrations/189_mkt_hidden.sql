-- HEAD 07.12 «кнопку скрыть или удалить — там прям много хлама»: скрытое уходит из «Медиа», ночная подтяжка его не возвращает
-- (карточка файла остаётся, Диск не трогаем — ничего не удаляем). Вернуть — «Медиа → Скрытые».
ALTER TABLE files ADD COLUMN IF NOT EXISTS mkt_hidden_at timestamptz;
ALTER TABLE files ADD COLUMN IF NOT EXISTS mkt_hidden_by bigint REFERENCES people(id);
