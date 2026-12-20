-- Обращения сразу к HEAD + «Передать Claude» (HEAD 20.12): статус «У Claude», кто взял, устройство и ошибки отправки из телефона.
ALTER TABLE feedback DROP CONSTRAINT IF EXISTS feedback_status_check;
ALTER TABLE feedback ADD CONSTRAINT feedback_status_check CHECK (status IN ('new', 'work', 'claude', 'done'));
ALTER TABLE feedback ADD COLUMN IF NOT EXISTS taken_by bigint REFERENCES people(id);
ALTER TABLE feedback ADD COLUMN IF NOT EXISTS taken_at timestamptz;
ALTER TABLE feedback ADD COLUMN IF NOT EXISTS claude_at timestamptz;
ALTER TABLE feedback ADD COLUMN IF NOT EXISTS device text;              -- браузер/телефон (User-Agent) и размер экрана
ALTER TABLE feedback ADD COLUMN IF NOT EXISTS client_log jsonb;         -- последние ошибки отправки из очереди телефона
