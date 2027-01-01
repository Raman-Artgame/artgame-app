-- Видео «до» (по желанию) и «после» (обязательно, от 8 с) смены на объекте (HEAD 03.12: «чтобы ребята делали фотографии и видео короткие до и после
-- обязательно каждый день… с подсказками»; «строго, как с фото»). Видео ~10 с снимается в приложении, лежит в «МЕДИА / Отчёты».
-- HEAD 03.12: «не только для одной стенки — работа может вестись сразу на нескольких стенах»: wall 1 — основная
-- (фото = shifts.photo_before/photo_after), 2…4 — ещё стены: фото в shift_photos (wall, tag), видео здесь.
-- file_id пусто + reason — «Не могу снять» (камера не работает): смене ставится ⚠, решает куратор/HEAD.
CREATE TABLE IF NOT EXISTS shift_videos (
    id          bigserial PRIMARY KEY,
    shift_id    bigint NOT NULL REFERENCES shifts(id),
    wall        smallint NOT NULL DEFAULT 1 CHECK (wall BETWEEN 1 AND 4),
    tag         text NOT NULL CHECK (tag IN ('before', 'after')),
    file_id     bigint REFERENCES files(id),
    reason      text,
    created_at  timestamptz NOT NULL DEFAULT now(),
    UNIQUE (shift_id, wall, tag)
);
-- фото ещё стен: та же таблица доп. фото смены, с номером стены и «до»/«после» (у обычных доп. фото — пусто)
ALTER TABLE shift_photos ADD COLUMN IF NOT EXISTS wall smallint, ADD COLUMN IF NOT EXISTS tag text;
-- смены, начатые после запуска видео: только у них «нет видео» — ⚠ (старым не требуем)
ALTER TABLE shifts ADD COLUMN IF NOT EXISTS video_req boolean NOT NULL DEFAULT false;
-- «общий план» фото «до/после» (Claude при съёмке): человек оставил крупный план, хоть его просили переснять — ⚠ куратору
ALTER TABLE shift_videos ADD COLUMN IF NOT EXISTS close_kept boolean NOT NULL DEFAULT false;
-- план работ на смену (HEAD 03.12: «в начале смены нужно, чтобы кратко писали план работ — что планируется сделать»)
ALTER TABLE shifts ADD COLUMN IF NOT EXISTS plan text;
