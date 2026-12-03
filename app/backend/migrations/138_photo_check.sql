-- Проверка фото-отчётов смен (HEAD 03.12: «Давай хорошо делаем про фото отчётам»): Claude смотрит «до», «после» и доп. фото,
-- плюс бесплатная сверка повторов по отпечатку картинки. Ничего не блокирует: у смены в «Ждут оценки» — ⚠ с причиной.
CREATE TABLE IF NOT EXISTS shift_photo_checks (
    shift_id    bigint PRIMARY KEY REFERENCES shifts(id),
    status      text NOT NULL DEFAULT 'running' CHECK (status IN ('running', 'ok', 'warn', 'error', 'redo')),
    flags       jsonb NOT NULL DEFAULT '[]',     -- [{"code": "dup", "text": "…"}]
    model       text,                            -- пусто — без Claude (нет ключа): только повторы
    tries       int NOT NULL DEFAULT 0,
    started_at  timestamptz NOT NULL DEFAULT now(),
    checked_at  timestamptz
);
-- отпечатки фото: sha — тот же файл, dhash — та же картинка после пересжатия/скриншота
CREATE TABLE IF NOT EXISTS photo_hashes (
    file_id     bigint PRIMARY KEY REFERENCES files(id),
    sha         text NOT NULL,
    dhash       bigint NOT NULL,
    created_at  timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS photo_hashes_sha ON photo_hashes (sha);
