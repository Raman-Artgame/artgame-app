-- TikTok сам (HEAD 04.12.2026): рилс, утверждённый для Instagram, сам становится публикацией TikTok (src_post — откуда),
-- и агент предлагает нарезки из архива «Медиа» (agent='tiktok_cut'). Один рилс — один двойник в TikTok.
ALTER TABLE mkt_posts ADD COLUMN IF NOT EXISTS src_post bigint REFERENCES mkt_posts(id);
CREATE UNIQUE INDEX IF NOT EXISTS mkt_posts_src_post ON mkt_posts (src_post) WHERE src_post IS NOT NULL;
-- HEAD 04.12: «нарезка изначально под трендовую музыку» — монтаж под бит, звук ставит SMM в TikTok; агент пишет, какой.
ALTER TABLE mkt_posts ADD COLUMN IF NOT EXISTS sound text;
