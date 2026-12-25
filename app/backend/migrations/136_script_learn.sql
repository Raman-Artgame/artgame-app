-- Скрипты учатся сами раз в неделю (HEAD 03.12.2026, «Claude меняет сам»): новые ситуации — коды Н1, Н2…,
-- их название (когда применять) — здесь; правки от Claude — updated_by NULL.
ALTER TABLE script_overrides ADD COLUMN IF NOT EXISTS title text;
