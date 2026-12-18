-- Ползунки в конце смены (HEAD 01.12: «просто ползунки добавим: заливка, детализация и готовность рисунка, и то, что он делал — каждому,
-- кто работает»). Временная версия до полной системы КПД по видам работ (2027). Куратор ГИП видит и правит при оценке.
ALTER TABLE shifts ADD COLUMN IF NOT EXISTS fill_pct    smallint CHECK (fill_pct BETWEEN 0 AND 100),     -- доля смены на заливку, %
                   ADD COLUMN IF NOT EXISTS detail_pct  smallint CHECK (detail_pct BETWEEN 0 AND 100),   -- доля смены на детализацию, %
                   ADD COLUMN IF NOT EXISTS ready_pct   smallint CHECK (ready_pct BETWEEN 0 AND 100),    -- готовность рисунка на объекте после смены, %
                   ADD COLUMN IF NOT EXISTS progress_by bigint REFERENCES people(id),                     -- кто поправил (куратор ГИП / HEAD)
                   ADD COLUMN IF NOT EXISTS progress_at timestamptz,
                   ADD COLUMN IF NOT EXISTS progress_was jsonb;                                           -- что было до правки
-- Доп. работы за смену — отметки, можно несколько (HEAD 01.12: «проклейка, исправление и так далее — поля именно для выбора»)
ALTER TABLE shifts ADD COLUMN IF NOT EXISTS works text[];
