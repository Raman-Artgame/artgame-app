-- Глеб 01.12: в «Каталогах» («На переделку», «У HEAD») старое замечание HEAD висит и после переделки/утверждения.
-- Кнопка «Убрать замечание» не стирает его, а переносит в архив каталога: текст, когда и кто убрал.
ALTER TABLE design_catalogs ADD COLUMN IF NOT EXISTS comment_archive jsonb NOT NULL DEFAULT '[]';
