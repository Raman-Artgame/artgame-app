-- Видео «до» и «после» каждой смены на объекте (HEAD 03.12: «чтобы ребята делали фотографии и видео короткие до и после
-- обязательно каждый день… с подсказками»). Видео ~10 с снимается в приложении, лежит в «МЕДИА / Отчёты» сделки.
-- file_id пусто + reason — «Не могу снять» (камера не работает): смене ставится ⚠, решает куратор/HEAD.
CREATE TABLE IF NOT EXISTS shift_videos (
    id          bigserial PRIMARY KEY,
    shift_id    bigint NOT NULL REFERENCES shifts(id),
    tag         text NOT NULL CHECK (tag IN ('before', 'after')),
    file_id     bigint REFERENCES files(id),
    reason      text,
    created_at  timestamptz NOT NULL DEFAULT now(),
    UNIQUE (shift_id, tag)
);
-- смены, начатые после запуска видео: только у них «нет видео» — ⚠ (старым не требуем)
ALTER TABLE shifts ADD COLUMN IF NOT EXISTS video_req boolean NOT NULL DEFAULT false;
