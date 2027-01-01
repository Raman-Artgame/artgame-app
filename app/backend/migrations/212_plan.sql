-- «План» в «Табеле» (HEAD 22.12: «видеть всех и кто где задействован, прогнозировать перегрузку» → макет → «Давай. Делаем»).
-- Кто на каком объекте в какой день вперёд. Снятая отметка не удаляется — removed_at.
CREATE TABLE IF NOT EXISTS plan_days (
  id          bigserial PRIMARY KEY,
  object_id   bigint NOT NULL REFERENCES objects(id),
  person_id   bigint NOT NULL REFERENCES people(id),
  day         date   NOT NULL,
  by_id       bigint REFERENCES people(id),
  created_at  timestamptz NOT NULL DEFAULT now(),
  removed_at  timestamptz,
  removed_by  bigint REFERENCES people(id)
);
CREATE UNIQUE INDEX IF NOT EXISTS plan_days_live ON plan_days (object_id, person_id, day) WHERE removed_at IS NULL;
CREATE INDEX IF NOT EXISTS plan_days_day ON plan_days (day) WHERE removed_at IS NULL;

-- Сроки и число людей на объекте. is_on — план включён: куратор ГИП видит его у себя, бот пишет людям «Завтра ты на…»
-- и напоминает куратору в пятницу. Включает HEAD по одному объекту (проба), сразу всем не включаем.
CREATE TABLE IF NOT EXISTS plan_objects (
  object_id  bigint PRIMARY KEY REFERENCES objects(id),
  start_on   date,
  due_on     date,
  need       integer CHECK (need BETWEEN 1 AND 60),
  is_on      boolean NOT NULL DEFAULT false,
  on_at      timestamptz,                          -- с какого дня план действует: раньше «вышел не по плану» не считаем
  set_by     bigint REFERENCES people(id),
  set_at     timestamptz NOT NULL DEFAULT now(),
  CHECK (due_on IS NULL OR start_on IS NULL OR due_on >= start_on)
);

-- Что бот уже сказал человеку про день: повтор — только если план изменился
CREATE TABLE IF NOT EXISTS plan_sent (
  person_id  bigint NOT NULL REFERENCES people(id),
  day        date   NOT NULL,
  objs       bigint[] NOT NULL,
  sent_at    timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (person_id, day)
);
-- Пятница: куратору — «неделя пустая», вечером HEAD — кто не заполнил
CREATE TABLE IF NOT EXISTS plan_nags (
  object_id  bigint NOT NULL REFERENCES objects(id),
  week       date   NOT NULL,
  gip_at     timestamptz,
  head_at    timestamptz,
  PRIMARY KEY (object_id, week)
);
