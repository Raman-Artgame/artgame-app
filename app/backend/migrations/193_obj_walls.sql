-- Норма продакшна по стенам (HEAD 09.12: «связать с тем, на сколько проект большой… чтобы у каждой стены было 2–3 фото и 1 видео»).
-- Стен приложение считает само (номера стен в отчётах смен, утверждённые эскизы); objects.walls — поправка куратора ГИП / МОП / HEAD.
-- Пусто — считаем сами. Норма = стен × prod.wall.photos / prod.wall.videos из «Значений».
ALTER TABLE objects ADD COLUMN IF NOT EXISTS walls smallint CHECK (walls BETWEEN 1 AND 99);
ALTER TABLE objects ADD COLUMN IF NOT EXISTS walls_by bigint REFERENCES people(id);
