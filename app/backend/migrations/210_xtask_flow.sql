-- «Задачи от HEAD» с ходом работы (HEAD 22.12: «нужно что бы были дедлайны, процессы, фотографии итд»):
-- шаги с фото, лента (комментарии и события), перенос срока с согласия HEAD, отметка «вернул с правкой».
ALTER TABLE extra_tasks ADD COLUMN IF NOT EXISTS due_asked date;
ALTER TABLE extra_tasks ADD COLUMN IF NOT EXISTS due_why text;
ALTER TABLE extra_tasks ADD COLUMN IF NOT EXISTS returned_at timestamptz;
CREATE TABLE IF NOT EXISTS extra_task_steps (
    id         bigserial PRIMARY KEY,
    task_id    bigint NOT NULL REFERENCES extra_tasks(id),
    title      text NOT NULL,
    att_ids    bigint[] NOT NULL DEFAULT '{}',
    done_at    timestamptz,
    status     text NOT NULL DEFAULT 'active' CHECK (status IN ('active','cancelled')),
    created_by bigint NOT NULL REFERENCES people(id),
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS extra_task_steps_task ON extra_task_steps (task_id) WHERE status = 'active';
CREATE TABLE IF NOT EXISTS extra_task_feed (
    id         bigserial PRIMARY KEY,
    task_id    bigint NOT NULL REFERENCES extra_tasks(id),
    person_id  bigint NOT NULL REFERENCES people(id),
    kind       text NOT NULL CHECK (kind IN ('comment','event')),
    text       text NOT NULL,
    att_ids    bigint[] NOT NULL DEFAULT '{}',
    client_uid uuid UNIQUE,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS extra_task_feed_task ON extra_task_feed (task_id, id);
