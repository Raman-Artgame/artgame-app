-- Имена без украшений, строже (HEAD 21.12, второй скрин: у «Али Нуриден» значок остался после 203).
-- 203 убирала только известные диапазоны значков; у Али, судя по виду, знаки из других блоков (¤, надстрочные знаки
-- других письменностей). Здесь наоборот: оставляем только буквы латиницы и кириллицы (с казахскими), греческие,
-- цифры, пробел и простую пунктуацию — всё прочее убираем. Новые имена и так чистит clean_name в main.py.
CREATE OR REPLACE FUNCTION pg_temp.clean_name2(t text) RETURNS text LANGUAGE sql IMMUTABLE AS $$
  SELECT nullif(btrim(regexp_replace(regexp_replace(normalize(t, NFC),
    '[^A-Za-z0-9\u00C0-\u00D6\u00D8-\u00F6\u00F8-\u024F\u0370-\u03FF\u0400-\u0482\u048A-\u052F\u1E00-\u1EFF \-''’.,()\u00B7]',
    '', 'g'), '\s+', ' ', 'g')), '')
$$;

UPDATE people SET full_name = coalesce(pg_temp.clean_name2(full_name), full_name),
                  first_name = pg_temp.clean_name2(first_name),
                  last_name = pg_temp.clean_name2(last_name),
                  updated_at = now()
 WHERE full_name IS DISTINCT FROM coalesce(pg_temp.clean_name2(full_name), full_name)
    OR first_name IS DISTINCT FROM pg_temp.clean_name2(first_name)
    OR last_name IS DISTINCT FROM pg_temp.clean_name2(last_name);
