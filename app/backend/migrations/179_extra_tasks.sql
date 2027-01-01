-- «Доп. задания от HEAD» (HEAD 05.12, пока только Глебу): сотрудник сам описывает задачу → HEAD ставит сумму →
-- «Готово» с фото → HEAD «Принять» → сумма в ФОТ месяца принятия (строка extra_task). Включается в «Команде» галочкой.
ALTER TABLE people ADD COLUMN IF NOT EXISTS extra_tasks boolean NOT NULL DEFAULT false;
CREATE TABLE IF NOT EXISTS extra_tasks (
    id          bigserial PRIMARY KEY,
    client_uid  uuid UNIQUE,
    person_id   bigint NOT NULL REFERENCES people(id),
    title       text NOT NULL,
    descr       text,
    due         date,
    att_ids     bigint[] NOT NULL DEFAULT '{}',
    status      text NOT NULL DEFAULT 'proposed' CHECK (status IN ('proposed','work','done','accepted','rejected','cancelled')),
    amount      numeric(12,2),
    head_note   text,
    done_note   text,
    done_att    bigint[] NOT NULL DEFAULT '{}',
    created_by  bigint NOT NULL REFERENCES people(id),
    created_at  timestamptz NOT NULL DEFAULT now(),
    taken_at    timestamptz,
    done_at     timestamptz,
    decided_by  bigint REFERENCES people(id),
    accepted_at timestamptz,
    pay_ym      text
);
CREATE INDEX IF NOT EXISTS extra_tasks_person ON extra_tasks (person_id, status);
CREATE INDEX IF NOT EXISTS extra_tasks_pay ON extra_tasks (pay_ym) WHERE status = 'accepted';
