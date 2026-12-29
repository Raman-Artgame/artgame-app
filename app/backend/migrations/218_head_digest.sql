-- Сводка недели HEAD (HEAD 29.12): вместо постоянных сообщений — одна сводка по понедельникам. Собранная неделя хранится,
-- чтобы экран не перечитывал Битрикс и прошлые недели можно было открыть.
CREATE TABLE IF NOT EXISTS head_digests (
    week      date PRIMARY KEY,                        -- понедельник недели, за которую сводка
    data      jsonb NOT NULL,
    built_at  timestamptz NOT NULL DEFAULT now()
);
