-- Смена должности с даты (HEAD 22.12): «с 1 января Куаныш и Елизавета — Про, Ангелина с 15 декабря Главный, Индира и Аля — художники с 15 числа».
-- Строка = план. В день from_date rolechange.apply_due (таймер, каждые 10 минут) меняет роль человека; смены с этой даты — по новой ставке,
-- смены и минимум прошлых дней и месяцев — по прежней. Дата в прошлом — применяется сразу, смены с этой даты получают новую роль.
CREATE TABLE IF NOT EXISTS role_changes (
  id         bigserial PRIMARY KEY,
  person_id  bigint NOT NULL REFERENCES people(id),
  from_role  text   NOT NULL REFERENCES roles(code),
  to_role    text   NOT NULL REFERENCES roles(code),
  from_date  date   NOT NULL,
  note       text,
  status     text   NOT NULL DEFAULT 'active' CHECK (status IN ('active','cancelled')),
  applied_at timestamptz,
  created_at timestamptz NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX IF NOT EXISTS role_changes_one ON role_changes (person_id, from_date) WHERE status='active';

-- Личная ставка в час (people.hour_rate) с новой должностью заканчивается: прежняя остаётся только для смен до past_hour_until.
ALTER TABLE people
  ADD COLUMN IF NOT EXISTS past_hour_rate  numeric,
  ADD COLUMN IF NOT EXISTS past_hour_until date;

-- Пятеро по словам HEAD 22.12 — по id на test (сверено с базой 22.12); фамилия и нынешняя роль — страховка: в чистой базе — ничего.
INSERT INTO role_changes (person_id, from_role, to_role, from_date, note)
SELECT p.id, x.f, x.t, x.d::date, 'HEAD 22.12'
  FROM (VALUES (85, '%Набибек%',     'lead_artist', 'artist_pro',  '2027-01-01'),
               (53, '%Звягин%',      'lead_artist', 'artist_pro',  '2027-01-01'),
               (59, '%Вдовин%',      'artist',      'lead_artist', '2026-12-15'),
               (79, '%Урынгалиев%',  'support',     'artist',      '2026-12-15'),
               (82, '%Буторин%',     'support',     'artist',      '2026-12-15')) AS x(id, ln, f, t, d)
  JOIN people p ON p.id = x.id AND p.role_code = x.f AND p.full_name ILIKE x.ln
ON CONFLICT DO NOTHING;
