-- Голосовые клиентов → текст (HEAD 03.12.2026): кеш расшифровок faster-whisper.
-- key: «bx-file:<id>» — файл чата Битрикса, «call:<id>» — запись звонка (тред карточки сделки).
CREATE TABLE IF NOT EXISTS voice_texts (
    key        text PRIMARY KEY,
    text       text NOT NULL DEFAULT '',
    error      text,
    seconds    numeric,
    tries      int NOT NULL DEFAULT 1,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now()
);
