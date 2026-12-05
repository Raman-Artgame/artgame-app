-- Перерасход смен на Пульте (HEAD 01.12 «так что мне с этим делать-то?»): у строки появляются решения.
-- «Принять перерасход» — объект уходит из списка; «Спросить куратора ГИП» — вопрос куратору в бот, в строке видно, когда спросили.
CREATE TABLE IF NOT EXISTS shifts_over_ack (
  object_id     bigint PRIMARY KEY REFERENCES objects(id),
  accepted_at   timestamptz,
  accepted_by   bigint REFERENCES people(id),
  accepted_done numeric,
  asked_at      timestamptz,
  asked_by      bigint REFERENCES people(id)
);
