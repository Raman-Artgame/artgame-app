-- Имена без украшений (HEAD 21.12: у Али Нуриден значок и «столбик» из надстрочных знаков наезжали на соседние строки Пульта).
-- То же, что clean_name в main.py для новых имён: NFC, затем убрать надстрочные знаки (҈ ҉, «зальго»), эмодзи, символы и невидимые.
CREATE OR REPLACE FUNCTION pg_temp.clean_name(t text) RETURNS text LANGUAGE sql IMMUTABLE AS $$
  SELECT nullif(btrim(regexp_replace(regexp_replace(normalize(t, NFC),
    '[\u0300-\u036F\u0483-\u0489\u1AB0-\u1AFF\u1DC0-\u1DFF\u20D0-\u20FF\uFE00-\uFE2F\u200B-\u200F\u2060-\u206F\u2100-\u2BFF\u3000-\u303F\uE000-\uF8FF\U0001F000-\U0001FAFF\U000E0000-\U000E007F]',
    '', 'g'), '\s+', ' ', 'g')), '')
$$;

UPDATE people SET full_name = coalesce(pg_temp.clean_name(full_name), full_name),
                  first_name = pg_temp.clean_name(first_name),
                  last_name = pg_temp.clean_name(last_name),
                  updated_at = now()
 WHERE full_name IS DISTINCT FROM coalesce(pg_temp.clean_name(full_name), full_name)
    OR first_name IS DISTINCT FROM pg_temp.clean_name(first_name)
    OR last_name IS DISTINCT FROM pg_temp.clean_name(last_name);
