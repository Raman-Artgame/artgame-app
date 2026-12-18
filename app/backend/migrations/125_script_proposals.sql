-- HEAD 30.11 «Почему так коряво и почему это в пульте?» (доработка скрипта от МОП пришла простынёй в «Обращения»):
-- предложения по скриптам — отдельный блок «Скрипты» у HEAD: Было / Стало / Почему, «Принять в скрипт» или «Отклонить»;
-- на Пульте — одна строка-счётчик. Принятое ложится поверх зашифрованного свода (places/mop/scripts.json) — script_overrides.
CREATE TABLE IF NOT EXISTS script_proposals (
  id          bigserial PRIMARY KEY,
  person_id   bigint NOT NULL REFERENCES people(id),
  code        text,                       -- код реплики (С6, Д1…), NULL — HEAD выберет при «Принять»
  was         text NOT NULL DEFAULT '',
  proposed    text NOT NULL,              -- «Стало»
  why         text NOT NULL DEFAULT '',
  status      text NOT NULL DEFAULT 'new' CHECK (status IN ('new', 'accepted', 'rejected')),
  answer      text,
  decided_by  bigint REFERENCES people(id),
  decided_at  timestamptz,
  feedback_id bigint UNIQUE REFERENCES feedback(id),   -- перенесено из «Обращений»
  created_at  timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS script_proposals_status ON script_proposals (status, created_at DESC);

CREATE TABLE IF NOT EXISTS script_overrides (
  code        text PRIMARY KEY,
  ru          text NOT NULL,
  proposal_id bigint REFERENCES script_proposals(id),
  updated_by  bigint REFERENCES people(id),
  updated_at  timestamptz NOT NULL DEFAULT now()
);
