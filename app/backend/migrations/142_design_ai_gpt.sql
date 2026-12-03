-- Промпт для ChatGPT по брифу (HEAD 03.12 «качественные промпты для работы в ГПТ»): Claude пишет промпт дизайнеру,
-- строка в design_ai_drafts (mode='gpt', status='idea') — чтобы промпт остался в задании и расход посчитался. Квоту картинок не тратит.
ALTER TABLE design_ai_drafts DROP CONSTRAINT IF EXISTS design_ai_drafts_mode_check;
ALTER TABLE design_ai_drafts ADD CONSTRAINT design_ai_drafts_mode_check CHECK (mode IN ('brief', 'more', 'fix', 'own', 'final', 'gpt'));
