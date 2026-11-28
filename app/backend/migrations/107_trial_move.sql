-- Перенос пробного дня (HEAD 28.11, кейс Льва: «не смогу 29.11, с 7 декабря свободен»).
-- Кандидат жмёт в боте «Приду» / «Не смогу, перенести»; HEAD — «Перенести пробную» в карточке.
ALTER TABLE candidates ADD COLUMN IF NOT EXISTS trial_coming_at timestamptz;   -- кандидат нажал «Приду»
ALTER TABLE candidates ADD COLUMN IF NOT EXISTS trial_moves     smallint NOT NULL DEFAULT 0;   -- сколько раз переносили
-- HEAD 28.11 «диапазон ставить, а он ставит точную дату»: HEAD/куратор задаёт окно дат, кандидат выбирает день из него.
-- Ни один не подходит — «Другие даты» текстом (trial_other), куратору и HEAD уведомление.
ALTER TABLE candidates ADD COLUMN IF NOT EXISTS trial_from  date;
ALTER TABLE candidates ADD COLUMN IF NOT EXISTS trial_to    date;
ALTER TABLE candidates ADD COLUMN IF NOT EXISTS trial_other text;
