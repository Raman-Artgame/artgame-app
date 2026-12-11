-- Гостевая неделя: человеку — конкретные указания (HEAD 01.12 «нужно, чтобы человеку пришли указания… непонятно, что ей делать»).
-- Первый выход: день, куда и во сколько (подставляется из «Следующего выхода» куратора); когда бот отправил указания.
ALTER TABLE candidates ADD COLUMN IF NOT EXISTS guest_first_on   date,
                       ADD COLUMN IF NOT EXISTS guest_first_note text,
                       ADD COLUMN IF NOT EXISTS guest_info_at    timestamptz;
