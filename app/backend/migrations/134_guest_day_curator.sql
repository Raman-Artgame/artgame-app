-- Первый выход гостя назначает куратор ГИП (HEAD 01.12 «мне нужны итоговые решения, а не предварительные»):
-- когда куратору сказали «договорись и впиши» — один раз.
ALTER TABLE candidates ADD COLUMN IF NOT EXISTS guest_day_asked_at timestamptz;
