-- Рубрика «Отдел продаж» на Пульте (HEAD 28.11): причина каждой проигранной сделки — МОП / дизайн / цена / клиент.
-- Бот разбора переписки предлагает причину и цитату (файл LOST-REVIEW-*.json), HEAD подтверждает или меняет — здесь.
CREATE TABLE IF NOT EXISTS sales_lost (
    deal_id     bigint PRIMARY KEY,
    cause       text NOT NULL CHECK (cause IN ('mop', 'design', 'price', 'client')),
    quote       text,
    note        text,
    set_by      bigint REFERENCES people(id),
    set_at      timestamptz NOT NULL DEFAULT now()
);
