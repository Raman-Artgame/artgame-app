-- HEAD 05.12: дизайнеры (Глеб, Малика) в конце рабочего дня расписывают, что и сколько делали: строки по сделкам,
-- доп. заданиям, задачам HEAD и «прочему» + хотя бы один скрин. Из этого — сводка HEAD «КПД дизайна» за месяц.
ALTER TABLE shifts ADD COLUMN IF NOT EXISTS report jsonb;          -- [{kind: deal|xtask|head|other, ref, title, hours, note}]
ALTER TABLE shifts ADD COLUMN IF NOT EXISTS report_att bigint[];   -- скрины работы (chat_files)
