-- HEAD 24.12: съёмку на объекте решает Куратор ГИП — снимается сам или назначает человека с объекта; агентство только
-- пишет пожелание «кого снять». Назначенный отвечает в боте «Буду / Не смогу»; «Не смогу» возвращается куратору.
-- Молчит куратор — через сутки напоминание, за день до даты — HEAD.
ALTER TABLE mkt_shoots ADD COLUMN IF NOT EXISTS shooter_id     bigint REFERENCES people(id);
ALTER TABLE mkt_shoots ADD COLUMN IF NOT EXISTS shooter_answer text CHECK (shooter_answer IN ('yes', 'no'));
ALTER TABLE mkt_shoots ADD COLUMN IF NOT EXISTS shooter_note   text;
ALTER TABLE mkt_shoots ADD COLUMN IF NOT EXISTS wish           text;
ALTER TABLE mkt_shoots ADD COLUMN IF NOT EXISTS gip_nudged_at  timestamptz;
ALTER TABLE mkt_shoots ADD COLUMN IF NOT EXISTS head_nudged_at timestamptz;
