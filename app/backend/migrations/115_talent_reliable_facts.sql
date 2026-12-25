-- Надёжность по фактам (HEAD 28.11 «5. Обязательно»): не только слова комментария, а что было на деле —
-- не пришёл на пробную, сказал «да» на «Нужны люди» и не вышел, переносы, отклонённые смены, «опоздал» у куратора.
-- reliable_src: откуда оценка (comment — слова в базе, facts — дела в приложении, head — HEAD руками, главнее всего);
-- reliable_why — коротко на чём основано, видно в Базе и в Досье.
ALTER TABLE talent ADD COLUMN IF NOT EXISTS reliable_src text CHECK (reliable_src IN ('comment', 'facts', 'head')),
                   ADD COLUMN IF NOT EXISTS reliable_why text;
UPDATE talent SET reliable_src='comment' WHERE reliable IS NOT NULL AND reliable_src IS NULL;
