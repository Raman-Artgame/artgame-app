-- Табель и выходные (HEAD 01.12: «полноценный график, как табель… база лидерборда»; «формирование выходных в начале недели»).
-- Выходные: человек сам отмечает дни на неделю (до понедельника, срок — dayoff.deadline в «Значениях», иначе 10:00).
-- В табеле выходной отличается от «не вышел без отметки». Ничего не удаляем: снятая отметка — removed_at.
CREATE TABLE IF NOT EXISTS days_off (
  id          bigserial PRIMARY KEY,
  person_id   bigint NOT NULL REFERENCES people(id),
  day         date   NOT NULL,
  late        boolean NOT NULL DEFAULT false,      -- отмечен после срока (заболел, семейное) — не прогул, но видно
  by_id       bigint REFERENCES people(id),        -- кто отметил: сам или HEAD
  created_at  timestamptz NOT NULL DEFAULT now(),
  removed_at  timestamptz,
  removed_by  bigint REFERENCES people(id)
);
CREATE UNIQUE INDEX IF NOT EXISTS days_off_live ON days_off (person_id, day) WHERE removed_at IS NULL;
CREATE INDEX IF NOT EXISTS days_off_day ON days_off (day) WHERE removed_at IS NULL;

-- Неделя отмечена («Сохранить», даже без выходных = работаю всю неделю) и напоминание бота в воскресенье
CREATE TABLE IF NOT EXISTS days_off_weeks (
  person_id    bigint NOT NULL REFERENCES people(id),
  week         date   NOT NULL,                     -- понедельник
  saved_at     timestamptz,
  reminded_at  timestamptz,
  PRIMARY KEY (person_id, week)
);
