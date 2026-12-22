-- HEAD 22.12: ТЗ агентства (Google Doc) прикладывается к сценарию ссылкой — утверждение в приложении, без WhatsApp
ALTER TABLE mkt_ideas ADD COLUMN IF NOT EXISTS doc_url text;
