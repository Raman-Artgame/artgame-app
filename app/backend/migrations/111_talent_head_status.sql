-- База: статус от HEAD главнее таблицы (HEAD 28.11 «Евгений Субботин уволен! как они в команде?»).
-- fired — уволен (с причиной, не звать), past — работал раньше, team — в команде. Табличное «В команде» без активного аккаунта
-- со сменами за 60 дней показывается как «Работал раньше» (считается в запросе, talent.ST).
ALTER TABLE talent ADD COLUMN IF NOT EXISTS head_status text CHECK (head_status IN ('fired', 'past', 'team'));
ALTER TABLE talent ADD COLUMN IF NOT EXISTS head_status_note text;
ALTER TABLE talent ADD COLUMN IF NOT EXISTS head_status_at timestamptz;
UPDATE talent SET head_status='fired', head_status_note='Уволен (HEAD 28.11)', head_status_at=now()
 WHERE kind='person' AND lower(name) LIKE 'евгений субботин%' AND head_status IS NULL;
