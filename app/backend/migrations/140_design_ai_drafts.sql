-- ИИ-черновики эскизов по брифу (HEAD 03.12.2026 «да давай»): Claude придумывает идеи, модель картинок рисует их
-- на фото стены. Черновик — подсказка дизайнеру, не утверждённый эскиз. Пилот (task_id пуст, pilot='p1') —
-- сравнение двух моделей картинок на старых сделках, дизайнеры голосуют вслепую.
ALTER TABLE files DROP CONSTRAINT IF EXISTS files_kind_check;
ALTER TABLE files ADD CONSTRAINT files_kind_check CHECK (kind IN ('photo', 'design', 'receipt', 'doc', 'media', 'pub', 'src', 'brief', 'ai'));

CREATE TABLE IF NOT EXISTS design_ai_drafts (
  id          bigserial PRIMARY KEY,
  task_id     bigint REFERENCES design_tasks(id),
  deal_id     bigint NOT NULL,
  pilot       text,                                   -- метка пилота; у черновиков задания пусто
  batch       uuid NOT NULL,                          -- одно нажатие кнопки = одна пачка
  parent_id   bigint REFERENCES design_ai_drafts(id), -- «Ещё похожих» / «Поправить словами» — от какого черновика
  ask         text,                                   -- правка словами или свой запрос дизайнера
  mode        text NOT NULL DEFAULT 'brief' CHECK (mode IN ('brief', 'more', 'fix', 'own', 'final')),
  quality     text,                                   -- low — черновик, high — «Чистовик»
  cost_usd    numeric(10,4) NOT NULL DEFAULT 0,       -- оценка: Claude по токенам + картинка по прайсу поставщика
  title       text NOT NULL DEFAULT '',
  idea        text NOT NULL DEFAULT '',               -- идея по-русски для дизайнера
  prompt      text NOT NULL DEFAULT '',               -- задание модели картинок
  provider    text,
  model       text,
  status      text NOT NULL DEFAULT 'queued' CHECK (status IN ('queued', 'drawing', 'idea', 'done', 'error')),
  mark        text CHECK (mark IN ('pick', 'no')),
  file_id     bigint REFERENCES files(id),
  error       text,
  created_by  bigint NOT NULL REFERENCES people(id),
  created_at  timestamptz NOT NULL DEFAULT now(),
  updated_at  timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS design_ai_drafts_task ON design_ai_drafts (task_id, id);
CREATE INDEX IF NOT EXISTS design_ai_drafts_pilot ON design_ai_drafts (pilot, deal_id) WHERE pilot IS NOT NULL;

CREATE TABLE IF NOT EXISTS design_ai_votes (
  draft_id    bigint NOT NULL REFERENCES design_ai_drafts(id),
  person_id   bigint NOT NULL REFERENCES people(id),
  vote        smallint NOT NULL CHECK (vote IN (-1, 1)),
  at          timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (draft_id, person_id)
);
