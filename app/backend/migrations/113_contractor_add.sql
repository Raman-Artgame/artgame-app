-- Подрядчики от команды (HEAD 28.11 «ребятам ставить оценки… заносить контакты, чтобы другие пользовались»).
-- Добавил сотрудник — статус «Не проверен», HEAD подтверждает одной кнопкой (verified_at). Оценки — talent_ratings, по проекту.
ALTER TABLE talent ADD COLUMN IF NOT EXISTS added_by bigint REFERENCES people(id);
ALTER TABLE talent ADD COLUMN IF NOT EXISTS verified_at timestamptz;
CREATE INDEX IF NOT EXISTS talent_unverified ON talent (kind) WHERE added_by IS NOT NULL AND verified_at IS NULL;
