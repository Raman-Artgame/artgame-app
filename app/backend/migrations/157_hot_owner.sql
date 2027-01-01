-- Ответственный за лид = кому линия по очереди отдала диалог (HEAD 04.12 «по очереди, без кнопок»).
-- Одна строка на диалог; после первого ответа человека клиенту ответственного больше не трогаем.
CREATE TABLE IF NOT EXISTS hot_owner (
    session_id  bigint PRIMARY KEY,
    entity      text NOT NULL,
    entity_id   bigint NOT NULL,
    person_id   bigint REFERENCES people(id),
    bx_user     bigint,
    how         text NOT NULL,          -- queue (идёт за диалогом) | answer (ответили — заморожено) | take | none
    was_bx_user bigint,                 -- кто был ответственным до нас
    at          timestamptz NOT NULL DEFAULT now()
);
