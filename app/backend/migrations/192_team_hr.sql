-- «Команда» 08.12 (HEAD: «полноценно всё просмотреть, дыры и починить», «да» на план 08.12 12:15).
-- 1) Селфи сотрудника — отдельной таблицей (в people не кладём: people читается SELECT * на каждый запрос).
CREATE TABLE IF NOT EXISTS person_photos (
  person_id  bigint PRIMARY KEY REFERENCES people(id),
  data       bytea NOT NULL,
  at         timestamptz NOT NULL DEFAULT now()
);
ALTER TABLE people ADD COLUMN IF NOT EXISTS photo_at timestamptz;      -- есть селфи (для подписи ссылки и метки «нет фото»)
ALTER TABLE people ADD COLUMN IF NOT EXISTS photo_later date;          -- «Позже» на экране селфи — спросим на следующий день

-- 2) Колесо баланса не только на пробной: собеседование, куратор, HEAD, самооценка; подробный отзыв к оценке.
ALTER TABLE wheel_marks DROP CONSTRAINT IF EXISTS wheel_marks_source_check;
ALTER TABLE wheel_marks ADD CONSTRAINT wheel_marks_source_check
  CHECK (source IN ('trial', 'guest', 'project', 'interview', 'curator', 'head', 'self'));
ALTER TABLE wheel_marks ADD COLUMN IF NOT EXISTS note text;

-- 3) «Договорились» в карточке кандидата: что, к какому дню, кто делает; просрочено — видно в «Воронке».
CREATE TABLE IF NOT EXISTS cand_agreements (
  id         bigserial PRIMARY KEY,
  cand_id    bigint NOT NULL REFERENCES candidates(id) ON DELETE CASCADE,
  text       text NOT NULL,
  due_on     date,
  who        text NOT NULL DEFAULT 'we' CHECK (who IN ('we', 'cand', 'curator')),
  by_id      bigint REFERENCES people(id),
  at         timestamptz NOT NULL DEFAULT now(),
  done_at    timestamptz,
  done_by    bigint REFERENCES people(id)
);
CREATE INDEX IF NOT EXISTS cand_agreements_cand ON cand_agreements (cand_id);

-- 4) Связь с человеком из «Базы» и подрядчиком: написали / позвали на проект / ответил — чтобы не писать дважды и видеть историю.
CREATE TABLE IF NOT EXISTS talent_contacts (
  id         bigserial PRIMARY KEY,
  talent_id  bigint NOT NULL REFERENCES talent(id) ON DELETE CASCADE,
  kind       text NOT NULL CHECK (kind IN ('msg', 'project', 'trial', 'co_call')),
  object_id  bigint,
  day        date,
  note       text,
  price      text,
  reply      text CHECK (reply IN ('yes', 'no', 'silent')),
  reply_at   timestamptz,
  by_id      bigint REFERENCES people(id),
  at         timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS talent_contacts_talent ON talent_contacts (talent_id);
