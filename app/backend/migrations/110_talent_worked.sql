-- База: «выходил» — не только статус «В команде», но и слова комментария («был суппортом», «выходила с Димой», «пробный день»…) (HEAD 28.11).
-- Считает перенос (talent.sync); NULL — ещё не считали, перенос запустится сам при первом тике.
ALTER TABLE talent ADD COLUMN IF NOT EXISTS worked boolean;
ALTER TABLE talent ADD COLUMN IF NOT EXISTS worked_note text;
