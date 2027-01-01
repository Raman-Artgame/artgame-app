-- Бот проверяет «Правки» (HEAD 27.12: «в правки так же нужно бота закинуть, чтобы проверял»). Ничего не решает: в «Проверке»
-- у обращения видно, что сходится и что нет. Здесь — только то, что читает Claude (чек, фото); часы и пересечения считаются на лету.
CREATE TABLE IF NOT EXISTS appeal_checks (
    appeal_id   bigint PRIMARY KEY REFERENCES appeals(id),
    status      text NOT NULL DEFAULT 'running' CHECK (status IN ('running', 'ok', 'warn', 'error')),
    flags       jsonb NOT NULL DEFAULT '[]',     -- что не сходится: [{"code": "amount", "text": "На чеке 2 300 ₸, вписано 3 200 ₸"}]
    facts       jsonb NOT NULL DEFAULT '[]',     -- что сходится: ["На чеке 3 640 ₸, 17.12.2026"]
    model       text,
    sha         text,                            -- файл чека: тот же чек в другом обращении — повтор
    dhash       bigint,
    tries       int NOT NULL DEFAULT 0,
    started_at  timestamptz NOT NULL DEFAULT now(),
    checked_at  timestamptz
);
