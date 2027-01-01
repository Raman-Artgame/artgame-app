-- Каталоги (HEAD 30.11.2026, после обеда):
-- 1) «Торговые центры» и «Каллиграфия» — «два недостающих выгружены… догружай, чтобы у МОП вся эта история была». Новые PDF выгружены 30.11
--    в «07 КАТАЛОГИ РЕФЕРЕНСОВ»; цены сверены с «Значениями» (по константам от 24.11.2026); доступ по ссылке — читатель (выдан 30.11).
--    Старые «Каллиграфия 2026» / «Торговые_центры 2026» (цены 15/10, 20/15, 25/20) в список не входят.
-- 2) Каталоги и у дизайнеров: «чтобы видели, что у них есть, чего у них не хватает». status: ready — у МОП и дизайнеров;
--    rework — возвращён HEAD на переделку (видят дизайнеры и HEAD, МОП — нет), note — что исправить. «Готов» ставит HEAD.
ALTER TABLE sales_catalogs ADD COLUMN IF NOT EXISTS status text NOT NULL DEFAULT 'ready';
ALTER TABLE sales_catalogs ADD COLUMN IF NOT EXISTS note text;

INSERT INTO sales_catalogs (title, theme, file_id, works, prices_on, sort) VALUES
    ('Торговые центры и магазины', 'Авто и торговля', '1c_MCvEp4QhXW9BlgC4H_aZzzNJ9j3keS', 51, '2026-11-24', 62),
    ('Каллиграфия',                'Стили росписи',   '1hLXpuppkkWFfuFGAqOVwmgo7eYCmcb19', 49, '2026-11-24', 91)
ON CONFLICT (file_id) DO NOTHING;

-- возвращённые HEAD 27.11 (замечания — ZAMECHANIYA_HEAD_2026-11-27.txt в «00 НА ПЕРЕДЕЛКУ»)
INSERT INTO sales_catalogs (title, theme, file_id, prices_on, sort, status, note) VALUES
    ('Отели',         'Еда и гостеприимство',   '1jrqNNvriM6u7iga2RkBLdu4DfANhYW1K', '2026-11-24', 14, 'rework', 'Мало работ и всё в одном нейро-стиле — добавить разные стили и наши проекты'),
    ('Арены',         'Игры и развлечения',     '11zgKDZa_L-427lpqQa8PGLO_F6GjI3C1', '2026-11-24', 24, 'rework', 'Убрать вагоны, добавить больше иллюстраций'),
    ('Детские сады',  'Дети и образование',     '1ZPU9Oy6L4due7cEBmeWnhl7mA-FgwET-', '2026-11-24', 43, 'rework', 'Мало работ: добавить проект детсада Биай и иллюстрации Кати (июль 2025)'),
    ('Муралы',        'Муралы и фасады',        '18gKNELakXwMPCpRiIpnEi5WyEiy5gnKT', '2026-11-24', 71, 'rework', 'Только наши концепции и разработки — без работ чужих художников')
ON CONFLICT (file_id) DO NOTHING;
