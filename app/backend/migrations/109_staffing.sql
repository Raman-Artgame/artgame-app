-- «Нужны люди» из проекта (HEAD 28.11 «Делаем, посмотрим как оно работает»): куратор ГИП / HEAD пишет, сколько и кого нужно
-- на какие дни; приложение подбирает своих свободных (нет смены в эти дни), бот спрашивает «Да / Нет», первые «Да» — в команду
-- объекта (object_crew). HEAD дополнительно видит людей из «Базы» по городу и рейтингу с контактами.
CREATE TABLE IF NOT EXISTS staff_requests (
  id          bigserial PRIMARY KEY,
  object_id   bigint NOT NULL REFERENCES objects(id),
  need        smallint NOT NULL CHECK (need BETWEEN 1 AND 30),
  roles       text[] NOT NULL,
  date_from   date NOT NULL,
  date_to     date NOT NULL,
  city        text,
  note        text,
  status      text NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'filled', 'closed')),
  by_id       bigint REFERENCES people(id),
  late_sent_at timestamptz,                    -- HEAD: за сутки не набрали
  created_at  timestamptz NOT NULL DEFAULT now(),
  closed_at   timestamptz
);
CREATE INDEX IF NOT EXISTS staff_requests_obj ON staff_requests (object_id, status);
CREATE TABLE IF NOT EXISTS staff_offers (
  id          bigserial PRIMARY KEY,
  request_id  bigint NOT NULL REFERENCES staff_requests(id) ON DELETE CASCADE,
  person_id   bigint REFERENCES people(id),
  talent_id   bigint REFERENCES talent(id),
  reason      text,
  status      text NOT NULL DEFAULT 'sent' CHECK (status IN ('sent', 'yes', 'no', 'late', 'nobot', 'base')),
  sent_at     timestamptz NOT NULL DEFAULT now(),
  answered_at timestamptz,
  UNIQUE (request_id, person_id),
  UNIQUE (request_id, talent_id)
);
