-- Отзывы клиентов ботом после сдачи (HEAD 03.12.2026: «всё утверждаем»). HEAD закрыл сделку → через 2 дня МОП получает
-- в бот готовую просьбу об отзыве с кнопкой «Отправить клиенту» (уходит в открытую линию, как «Ответ клиенту»).
-- Ответ клиента бот продаж кладёт сюда, маркетинг видит его в конвейере объекта.
CREATE TABLE IF NOT EXISTS mkt_review_ask (
    deal_id    bigint PRIMARY KEY,
    title      text NOT NULL DEFAULT '',
    mop_id     bigint REFERENCES people(id),
    status     text NOT NULL DEFAULT 'wait' CHECK (status IN ('wait', 'asked', 'sent', 'skip', 'got', 'fail')),
    ask_on     date NOT NULL,
    text       text,
    sent_at    timestamptz,
    answer     text,
    files      int  NOT NULL DEFAULT 0,
    answer_at  timestamptz,
    note       text,
    created_at timestamptz NOT NULL DEFAULT now()
);
