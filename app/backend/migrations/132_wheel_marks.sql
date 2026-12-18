-- Колесо баланса (HEAD 01.12 «оценка из большого количества пунктов — чистоплотность, пунктуальность… карта человека
-- рисовалась для дальнейшей аналитики»). Каждая оценка — 12 пунктов по 1–5; источник — пробная (дальше — гостевая
-- неделя и проекты). Досье рисует по средним карту человека.
CREATE TABLE IF NOT EXISTS wheel_marks (
  id         bigserial PRIMARY KEY,
  source     text NOT NULL CHECK (source IN ('trial', 'guest', 'project')),
  cand_id    bigint REFERENCES candidates(id) ON DELETE CASCADE,
  person_id  bigint REFERENCES people(id),
  object_id  bigint,
  by_id      bigint REFERENCES people(id),
  marks      jsonb NOT NULL,                 -- {"time": 4, "neat": 5, …}
  at         timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS wheel_marks_cand ON wheel_marks (cand_id);
CREATE INDEX IF NOT EXISTS wheel_marks_person ON wheel_marks (person_id);
