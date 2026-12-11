-- Кабинет таргетолога (HEAD 07.12: «креативы не очень, продумать нормально»): реклама запускается в Ads Manager,
-- а в приложении креатив до запуска утверждает HEAD или Алина. У рекламной публикации — бриф (аудитория, бюджет в день $,
-- дней, цель), разбор креатива по Книге бренда (ИИ) и объявления Meta, с которыми её связали после запуска.
ALTER TABLE mkt_posts ADD COLUMN IF NOT EXISTS ad_brief jsonb;
ALTER TABLE mkt_posts ADD COLUMN IF NOT EXISTS ad_review jsonb;
ALTER TABLE mkt_posts ADD COLUMN IF NOT EXISTS ad_ids text[] NOT NULL DEFAULT '{}';
