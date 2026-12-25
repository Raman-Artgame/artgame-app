-- Threads-агент: поиск чужих постов «ищу художника», «роспись стен»… и комментарий от artgame.kz (HEAD 04.12:
-- «было бы классно, чтобы он автоматически искал и писал комментарии»). Сам — только уверенные и не больше лимита в день,
-- остальное — карточкой в бот «Ответить / Не надо». Ничего не удаляем: пропущенные остаются со статусом skip.
CREATE TABLE IF NOT EXISTS mkt_threads_hunt (
    id         text PRIMARY KEY,                 -- id чужого поста в Threads
    username   text,
    text       text,
    permalink  text,
    at         timestamptz,
    query      text,                             -- по какому слову нашли
    kind       text,                             -- client (ищут исполнителя) | artist (ищут художника в команду/на работу) | other
    score      int,                              -- 0–10: насколько это наш клиент
    draft      text,
    status     text NOT NULL DEFAULT 'new' CHECK (status IN ('new', 'asked', 'go', 'sent', 'skip', 'fail')),
    auto       boolean NOT NULL DEFAULT false,   -- ответил сам (без кнопки)
    reply_id   text,
    by_id      bigint REFERENCES people(id),
    sent_at    timestamptz,
    answer     text,                             -- человек ответил под нашим комментарием (тёплый лид — МОП)
    answered_at timestamptz,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS mkt_threads_hunt_day ON mkt_threads_hunt (sent_at);
-- Отдельный канал продаж (HEAD 04.12): заявки из откликов считаются по слову «ТРЕДС» в директе — служебная публикация-якорь
-- (agent='threads_hunt', без даты, в плане не видна) держит это слово в «Откуда заявки».
