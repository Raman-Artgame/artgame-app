-- Единая база людей и подрядчиков (HEAD 28.11 «полноценный отдел HR… резерв с удобным поиском подрядчиков»).
-- Источник — «БАЗА КАНДИДАТОВ И ПОДРЯДЧИКОВ» (листы направлений + «Подрядчики»), раз в сутки и по кнопке HEAD.
-- Рейтинг 1–5: стартовый — из комментария в базе (rating_src='comment', цитата в rating_quote), HEAD правит руками,
-- дальше — оценки кураторов после проектов (talent_ratings). Надёжность (ok / risk) — отдельно: «не выходила», «стабильно».
CREATE TABLE IF NOT EXISTS talent (
  id            bigserial PRIMARY KEY,
  kind          text NOT NULL DEFAULT 'person' CHECK (kind IN ('person', 'contractor')),
  sheet         text NOT NULL,                 -- лист базы: Художники, Продажи, …, Подрядчики
  name          text NOT NULL,
  phone         text NOT NULL DEFAULT '',
  city          text,
  status        text,                          -- В команде / Пригласить / Резерв / Не актуален / Не приглашать / Работаем / Новый
  comment       text,
  portfolio     text,
  age           text,
  last_contact  text,
  category      text,                          -- подрядчики: категория, что делает, цена, 2ГИС
  service       text,
  price         text,
  rating_2gis   text,
  rating        smallint CHECK (rating BETWEEN 1 AND 5),
  rating_src    text CHECK (rating_src IN ('comment', 'head', 'curator')),
  rating_quote  text,
  reliable      text CHECK (reliable IN ('ok', 'risk')),
  person_id     bigint REFERENCES people(id),
  candidate_id  bigint REFERENCES candidates(id) ON DELETE SET NULL,
  key           text NOT NULL,                 -- телефон, а без него — имя: повторный перенос не плодит дубли
  seen_at       timestamptz NOT NULL DEFAULT now(),
  created_at    timestamptz NOT NULL DEFAULT now(),
  updated_at    timestamptz NOT NULL DEFAULT now(),
  UNIQUE (sheet, key)
);
CREATE INDEX IF NOT EXISTS talent_city ON talent (kind, city);
CREATE INDEX IF NOT EXISTS talent_phone ON talent (phone) WHERE phone <> '';
-- оценки после проекта: куратор / HEAD ставит человеку или подрядчику (HEAD 28.11 «на основе комментариев… рейтинга»)
CREATE TABLE IF NOT EXISTS talent_ratings (
  id         bigserial PRIMARY KEY,
  talent_id  bigint NOT NULL REFERENCES talent(id) ON DELETE CASCADE,
  stars      smallint NOT NULL CHECK (stars BETWEEN 1 AND 5),
  comment    text,
  object_id  bigint,
  by_id      bigint REFERENCES people(id),
  at         timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS talent_sync (id int PRIMARY KEY DEFAULT 1, at timestamptz, rows int, note text);
