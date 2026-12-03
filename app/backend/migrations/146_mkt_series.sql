-- Постоянные рубрики «Идей» под людей в кадре + генератор сценариев (HEAD 03.12.2026: «в идеях продумать полноценно рубрики
-- разные перманентно и добавить генераторы сценариев»; состав «кого снимаем» — HEAD 03.12).
CREATE TABLE IF NOT EXISTS mkt_series (
    id          bigserial PRIMARY KEY,
    title       text NOT NULL UNIQUE,
    about       text NOT NULL,                      -- о чём рубрика: подсказка людям и генератору
    person_id   bigint REFERENCES people(id),       -- кто в кадре по умолчанию; NULL — любой подходящий
    person_hint text,                               -- как HEAD назвал человека (пока не связан с «Командой»)
    lang        text NOT NULL DEFAULT 'ru' CHECK (lang IN ('ru', 'kz')),
    sort        int NOT NULL DEFAULT 0,
    active      boolean NOT NULL DEFAULT true
);
-- «Роль в кадре» у человека: что ему подходит снимать (HEAD 03.12: Куаныш — казахский, Грузков — андеграунд и т. п.)
ALTER TABLE people ADD COLUMN IF NOT EXISTS on_camera text;
ALTER TABLE mkt_ideas ADD COLUMN IF NOT EXISTS series_id bigint REFERENCES mkt_series(id);
ALTER TABLE mkt_ideas ADD COLUMN IF NOT EXISTS person_id bigint REFERENCES people(id);   -- кого снимаем

INSERT INTO mkt_series (title, about, person_hint, lang, sort) VALUES
 ('Основатель говорит', 'Экспертность основателя: ошибки в интерьере, сколько стоит и почему, как мы работаем, мнение о трендах. Говорящая голова, прямой взгляд в камеру.', 'Раман — основатель, экспертность', 'ru', 1),
 ('Лицо ARTGAME', 'Лицо бренда в любой идее: тренды, «до/после», реакция заказчика, лёгкий юмор, живая подача.', 'Ангелина — любая идея, лицо ARTGAME', 'ru', 2),
 ('Қазақша', 'Лучшие темы недели на казахском языке: процесс, до/после, советы. Субтитры на русском.', 'Куаныш — контент на казахском', 'kz', 3),
 ('Андеграунд', 'Необычное: улица, граффити, эксперименты с материалом, ночные съёмки, нестандартные форматы.', 'Владимир Грузков — необычное, андеграунд', 'ru', 4),
 ('Процесс', 'Руки, кисть, таймлапс, рилс под трендовый звук; любые идеи на объекте.', 'Владимир Маликов — любые идеи', 'ru', 5),
 ('Как купить стену', 'Продажи: кейсы и цифры объекта, отзыв клиента, ответы на частые вопросы, как проходит заказ от заявки до сдачи.', 'Ануар — продажи', 'ru', 6),
 ('От эскиза к стене', 'Дизайн: эскиз → готовая стена, как выбирают стиль, правки, сравнение эскиза и результата.', 'Глеб — дизайн', 'ru', 7),
 ('Тренд недели', 'Стильные и «кайфовые» тренды (лайфстайл, интерьер, креативные форматы рилс, бренды с крутой подачей), снятые у нас. Человек — по роли.', NULL, 'ru', 8)
ON CONFLICT (title) DO NOTHING;

-- Связать с «Командой», если имя однозначно (иначе HEAD выберет человека в «Идеях → Рубрики»)
DO $$
DECLARE r record; pid bigint; n int;
BEGIN
  FOR r IN SELECT * FROM (VALUES ('Основатель говорит', '%Холопов%'), ('Лицо ARTGAME', 'Ангелина%'), ('Қазақша', 'Куаныш%'),
                                 ('Андеграунд', '%Грузков%'), ('Процесс', '%Маликов%'), ('Как купить стену', 'Ануар%'),
                                 ('От эскиза к стене', 'Глеб%')) AS v(t, pat) LOOP
    SELECT count(*), min(id) INTO n, pid FROM people WHERE full_name ILIKE r.pat;
    IF n = 1 THEN
      UPDATE mkt_series SET person_id = pid WHERE title = r.t AND person_id IS NULL;
      UPDATE people SET on_camera = (SELECT person_hint FROM mkt_series WHERE title = r.t) WHERE id = pid AND on_camera IS NULL;
    END IF;
  END LOOP;
END $$;

-- «Съёмки» (HEAD 03.12): карточки объектов + площадки не на объекте; «Кто в кадре» и сценарий человеку в бот
ALTER TABLE mkt_shoots ADD COLUMN IF NOT EXISTS on_cam bigint[] NOT NULL DEFAULT '{}';         -- кого снимаем (people.id)
ALTER TABLE mkt_shoots ADD COLUMN IF NOT EXISTS place_kind text;                                 -- object|studio|workshop|street|photostudio|other
ALTER TABLE mkt_shoots ADD COLUMN IF NOT EXISTS cam_answers jsonb NOT NULL DEFAULT '{}';         -- {person_id: yes|later|no}
ALTER TABLE mkt_shoots ADD COLUMN IF NOT EXISTS sent_at timestamptz;                             -- сценарий отправлен в бот
