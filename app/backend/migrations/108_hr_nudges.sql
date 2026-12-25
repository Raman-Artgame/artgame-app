-- Карточка кандидата и сигналы HEAD (HEAD 28.11 «анкету открытой только при первом ознакомлении», «это нужно продумать»).
ALTER TABLE candidates ADD COLUMN IF NOT EXISTS seen_at            timestamptz;   -- HEAD открыл карточку впервые: дальше анкета свёрнута
ALTER TABLE candidates ADD COLUMN IF NOT EXISTS trial_wait_at      timestamptz;   -- с какого момента день ждёт подтверждения куратора
ALTER TABLE candidates ADD COLUMN IF NOT EXISTS trial_late_sent_at timestamptz;   -- HEAD: куратор не подтвердил за 12 ч (один раз на день)
ALTER TABLE candidates ADD COLUMN IF NOT EXISTS nostart_sent_at    timestamptz;   -- HEAD: кандидат не нажал «Старт» в боте за сутки (один раз)
-- момент «ждёт куратора» ставит сама база: любой путь в trial_state='wait' (кандидат выбрал день, HEAD поставил дату, перенос)
CREATE OR REPLACE FUNCTION candidates_trial_wait() RETURNS trigger AS $$
BEGIN
  IF NEW.trial_state = 'wait' AND (OLD.trial_state IS DISTINCT FROM 'wait' OR NEW.trial_on IS DISTINCT FROM OLD.trial_on) THEN
    NEW.trial_wait_at := now(); NEW.trial_late_sent_at := NULL;
  END IF;
  RETURN NEW;
END $$ LANGUAGE plpgsql;
DROP TRIGGER IF EXISTS candidates_trial_wait ON candidates;
CREATE TRIGGER candidates_trial_wait BEFORE UPDATE ON candidates FOR EACH ROW EXECUTE FUNCTION candidates_trial_wait();
UPDATE candidates SET trial_wait_at = updated_at WHERE trial_state = 'wait' AND trial_wait_at IS NULL;
UPDATE candidates SET seen_at = created_at WHERE seen_at IS NULL AND stage <> 'new';   -- уже разобранные — сразу свёрнуты
