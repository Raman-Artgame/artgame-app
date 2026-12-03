-- Threads-агент (HEAD 03.12.2026: «Да, всё по плану»). Агент пишет черновики недели публикациями контент-плана
-- (канал threads, agent='threads'); выходят только после «Утверждаю» HEAD; публикует сам через Threads API в своё время.
-- Комментарии: агент разбирает и пишет черновик ответа, отправка — по кнопке; цена и заказ — МОП.
ALTER TABLE mkt_posts ADD COLUMN IF NOT EXISTS agent   text;     -- кто написал черновик: threads | NULL (человек)
ALTER TABLE mkt_posts ADD COLUMN IF NOT EXISTS at_time text;     -- ЧЧ:ММ — когда выкладывать (Threads публикует сам)
ALTER TABLE mkt_posts ADD COLUMN IF NOT EXISTS ext_id  text;     -- id поста на площадке (Threads media id)
ALTER TABLE mkt_posts ADD COLUMN IF NOT EXISTS pub_error text;   -- площадка не приняла публикацию
CREATE TABLE IF NOT EXISTS mkt_threads_stats (
    post_id    bigint PRIMARY KEY REFERENCES mkt_posts(id),
    views      int, likes int, replies int, reposts int, quotes int,
    fetched_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS mkt_threads_replies (
    id         text PRIMARY KEY,                -- id комментария в Threads
    post_id    bigint REFERENCES mkt_posts(id),
    username   text,
    text       text,
    at         timestamptz,
    kind       text,                            -- thanks | question | order | spam | other
    draft      text,
    status     text NOT NULL DEFAULT 'new' CHECK (status IN ('new', 'asked', 'sent', 'skip', 'mop', 'fail')),
    by_id      bigint REFERENCES people(id),
    sent_at    timestamptz,
    created_at timestamptz NOT NULL DEFAULT now()
);
