-- HR «Воронка» (HEAD 03.12 «чтобы я всё видел, кто где и как из кандидатов… дыры и всё починить»).
-- lead_id: анкета по ссылке из бота продаж (&lead=) — так видно, кто из позванных анкету не заполнил.
-- meet_nag_at / noapp_sent_at: сигнал HEAD один раз — собеседование прошло без итога; принят/гость сутки не входит в приложение.
ALTER TABLE candidates ADD COLUMN IF NOT EXISTS lead_id bigint;
ALTER TABLE candidates ADD COLUMN IF NOT EXISTS meet_nag_at timestamptz;
ALTER TABLE candidates ADD COLUMN IF NOT EXISTS noapp_sent_at timestamptz;
CREATE INDEX IF NOT EXISTS candidates_lead ON candidates (lead_id) WHERE lead_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS audit_log_entity ON audit_log (entity, entity_id) WHERE entity = 'candidates';
