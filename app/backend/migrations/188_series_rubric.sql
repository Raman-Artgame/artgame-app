-- HEAD 07.12: выбранный сценарий из постоянной рубрики («Лицо ARTGAME», «Процесс»…) уходит HEAD и в съёмку без ручного выбора
-- рубрики Диска: у каждой постоянной рубрики своя папка-рубрика по умолчанию.
ALTER TABLE mkt_series ADD COLUMN IF NOT EXISTS rubric_id bigint REFERENCES mkt_rubrics(id);
UPDATE mkt_series s SET rubric_id = r.id
FROM (VALUES ('Основатель говорит', 'Эксперт'), ('Лицо ARTGAME', 'Стили и идеи'), ('Қазақша', 'Процесс росписи'),
             ('Андеграунд', 'Стили и идеи'), ('Процесс', 'Процесс росписи'), ('Как купить стену', 'Эксперт'),
             ('От эскиза к стене', 'Стили и идеи'), ('Тренд недели', 'Стили и идеи')) AS v(s, r)
JOIN mkt_rubrics r ON r.title = v.r AND NOT r.project
WHERE s.title = v.s AND s.rubric_id IS NULL;
