-- Каталоги референсов у МОП (HEAD 30.11.2026 «добавить каталоги, чтобы они были у МОП в доступе, те, которые мы сделали»).
-- Файлы лежат на общем Диске в «07 КАТАЛОГИ РЕФЕРЕНСОВ» по темам; доступ «все, у кого есть ссылка — читатель»:
-- МОП и клиент открывают и скачивают, но не меняют и не удаляют. В приложении — только список и ссылки, файлы не копируем.
-- Внесены 16 каталогов, которые HEAD утвердил 27.11. Возвращённые на переделку (Муралы, Детские сады, Арены, Отели) — не внесены,
-- HEAD добавит их кнопкой «+ Каталог», когда примет. Цены внутри PDF — по константам от 24.11.2026 (сверено с «Значениями» 30.11).
CREATE TABLE IF NOT EXISTS sales_catalogs (
    id          serial PRIMARY KEY,
    title       text NOT NULL,
    theme       text NOT NULL DEFAULT '',
    file_id     text NOT NULL UNIQUE,      -- ID файла PDF на Google Диске
    works       int,
    prices_on   date,                      -- «цены по константам от …» внутри PDF
    sort        int NOT NULL DEFAULT 100,
    hidden      boolean NOT NULL DEFAULT false,
    created_by  int REFERENCES people(id),
    created_at  timestamptz NOT NULL DEFAULT now()
);

INSERT INTO sales_catalogs (title, theme, file_id, works, prices_on, sort) VALUES
    ('Рестораны, кафе, фастфуд',        'Еда и гостеприимство',      '1vkVoWonyy-Z6S-LvAoIkYstT6_y_486h', 82,   '2026-11-24', 11),
    ('Бары',                            'Еда и гостеприимство',      '1vy8f9HeYcc3YRuW1EG6hVXB1xaWSqAl5', NULL, '2026-11-24', 12),
    ('Кондитерские',                    'Еда и гостеприимство',      '1BNA1ms2m9EBngdxSi4F8j-H2ppHwLxol', NULL, '2026-11-24', 13),
    ('Игровые клубы',                   'Игры и развлечения',        '1cmGZAztMIuF-TyrW2LC8-kdrNssfcmB0', NULL, '2026-11-24', 21),
    ('Боулинг',                         'Игры и развлечения',        '1ejzcNGaEGk2GYoN9fJbr5Jetf2ZEVd1u', NULL, '2026-11-24', 22),
    ('Детские центры и батуты',         'Игры и развлечения',        '1qAdDxDhTLToj0hAO-VQGswii6Jj9wKow', NULL, '2026-11-24', 23),
    ('SPA',                             'Красота, здоровье и спорт', '17HZSTkeC0OQwiQAnvI_LuLIUj_UUj17k', NULL, '2026-11-24', 31),
    ('Барбершопы',                      'Красота, здоровье и спорт', '1WaY0cKzBhjTo6fLs60CHSkFEEGn-O3YF', NULL, '2026-11-24', 32),
    ('Клиники',                         'Красота, здоровье и спорт', '17_ItY_QP5PMDOSVFWELVe7Sg7jUM7q2y', NULL, '2026-11-24', 33),
    ('Фитнес',                          'Красота, здоровье и спорт', '1WWtYQXf7mKL8_Bc4Lt69GeU6AAbULisC', NULL, '2026-11-24', 34),
    ('Школы',                           'Дети и образование',        '1kX4Vmf-zdszug05mX8xLdYLPPoOfXM9e', NULL, '2026-11-24', 41),
    ('Дворцы школьников',               'Дети и образование',        '1oXWsMR6mk8FBtCsp3FCJwBYBjAYO3Vu2', 26,   '2026-11-24', 42),
    ('Офисы',                           'Офисы и учреждения',        '1zKuudj6AOKIbp0fc6CfEhKrau5yQ7ySi', NULL, '2026-11-24', 51),
    ('Авто, СТО, детейлинг',            'Авто и торговля',           '1-s4FkVKQo8TepFthK6dsuvcHyFOa30T9', NULL, '2026-11-24', 61),
    ('Лобби, подъезды, дворы',          'Жилые комплексы и дома',    '1AK0yPQwCBcc2vHnyc8OJBE0R8qURIi4E', NULL, '2026-11-24', 81),
    ('Дом и интерьеры',                 'Жилые комплексы и дома',    '1S-lEo-fhMPllF9it4CmfOvmUqEnz0rA3', NULL, '2026-11-24', 82)
ON CONFLICT (file_id) DO NOTHING;
