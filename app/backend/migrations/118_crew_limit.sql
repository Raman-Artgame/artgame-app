-- Лимит людей на объекте (HEAD 30.11 «давай делаем»): лимит = состав по норме из «Клиент согласовал КП» (или из расчёта сделки)
-- + одобренные HEAD добавки. Куратор ГИП сверх лимита не ставит — просит «Нужно больше» с причиной, HEAD решает на Пульте.
CREATE TABLE IF NOT EXISTS crew_more (
  id          bigserial PRIMARY KEY,
  object_id   bigint NOT NULL REFERENCES objects(id),
  n           smallint NOT NULL CHECK (n BETWEEN 1 AND 10),
  reason      text NOT NULL,
  status      text NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'approved', 'declined')),
  by_id       bigint NOT NULL REFERENCES people(id),
  created_at  timestamptz NOT NULL DEFAULT now(),
  decided_by  bigint REFERENCES people(id),
  decided_at  timestamptz,
  note        text
);
CREATE UNIQUE INDEX IF NOT EXISTS crew_more_one_pending ON crew_more (object_id) WHERE status = 'pending';
