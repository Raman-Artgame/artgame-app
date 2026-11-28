-- Гостевая неделя новичка (HEAD 28.11 «недельный тестовый доступ с ограниченным функционалом»): после пробной HEAD
-- нажимает «Гостевая неделя» — человек входит через бот, видит только смену, правила и ТБ; без героя, рангов и чата.
-- Смены оплачиваются как у всех (по понедельникам). Через 7 дней или 3 смены куратор ГИП даёт рекомендацию,
-- HEAD решает: принять / продлить / отказ. Нет ответа HEAD 2 дня — неделя продлевается сама.
ALTER TABLE people ADD COLUMN IF NOT EXISTS guest_until date;
ALTER TABLE candidates ADD COLUMN IF NOT EXISTS guest_asked_at    timestamptz,   -- куратору и HEAD ушло «решите»
                       ADD COLUMN IF NOT EXISTS guest_stars       smallint CHECK (guest_stars BETWEEN 1 AND 5),
                       ADD COLUMN IF NOT EXISTS guest_verdict     text CHECK (guest_verdict IN ('take', 'maybe', 'no')),
                       ADD COLUMN IF NOT EXISTS guest_comment     text,
                       ADD COLUMN IF NOT EXISTS guest_reviewed_at timestamptz,
                       ADD COLUMN IF NOT EXISTS guest_reviewed_by bigint REFERENCES people(id),
                       ADD COLUMN IF NOT EXISTS guest_extended    smallint NOT NULL DEFAULT 0;
ALTER TABLE candidates DROP CONSTRAINT IF EXISTS candidates_stage_check;
ALTER TABLE candidates ADD CONSTRAINT candidates_stage_check
  CHECK (stage IN ('new', 'talk', 'interview', 'trial', 'guest', 'hired', 'reserve', 'rejected'));
