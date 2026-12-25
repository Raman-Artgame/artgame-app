-- HEAD 30.11 «вот такие доработки нужны по рабочему месту дизайнеров» (пожелания дизайнеров, HEAD «делаем»):
-- 1) «Неактуально»: дизайнер снимает задание с причиной (клиент слился, сделка неактуальна) — status='dropped',
--    на доске свёрнутая колонка «Неактуально», МОП видит строку в «Сегодня», пока не нажмёт «Понял».
-- 2) Дизайнер проекта — кто ведёт задачу и делает итоговые макеты; ему единица проекта (и в поле дизайнера сделки).
-- 3) Второй дизайнер: единицы проекта делятся долями (по умолчанию пополам), сумма долей = 1.
ALTER TABLE design_tasks
  ADD COLUMN IF NOT EXISTS drop_reason  text,
  ADD COLUMN IF NOT EXISTS drop_note    text,
  ADD COLUMN IF NOT EXISTS dropped_by   bigint REFERENCES people(id),
  ADD COLUMN IF NOT EXISTS dropped_at   timestamptz,
  ADD COLUMN IF NOT EXISTS drop_seen_at timestamptz;

CREATE TABLE IF NOT EXISTS design_unit_shares (
  deal_id    bigint NOT NULL,
  person_id  bigint NOT NULL REFERENCES people(id),
  share      numeric(5,4) NOT NULL CHECK (share > 0 AND share <= 1),
  lead       boolean NOT NULL DEFAULT false,
  set_by     bigint REFERENCES people(id),
  set_at     timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (deal_id, person_id)
);
CREATE UNIQUE INDEX IF NOT EXISTS design_unit_shares_lead ON design_unit_shares (deal_id) WHERE lead;
