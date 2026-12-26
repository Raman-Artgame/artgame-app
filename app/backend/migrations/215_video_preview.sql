-- HEAD 27.12: «почему видео так долго грузятся… вообще не загружается» — рилс 258 МБ на 64 секунды (32 Мбит/с), а до телефона доходит 3–4 Мбит/с.
-- Лёгкая копия для просмотра («Да, делать лёгкую копию»): лежит в кэше сервера, оригинал на Диске не меняется и идёт в публикацию.
-- preview: NULL — ещё не делали, ready — готова, skip — и так лёгкое, fail — не вышло 3 раза, gone — убрана из кэша (сделаем снова, когда откроют).
ALTER TABLE files ADD COLUMN IF NOT EXISTS preview text;
ALTER TABLE files ADD COLUMN IF NOT EXISTS preview_want_at timestamptz;
ALTER TABLE files ADD COLUMN IF NOT EXISTS preview_tries smallint NOT NULL DEFAULT 0;
