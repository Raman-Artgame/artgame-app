-- Проверка чеков расходов (HEAD 05.12: «бот, который будет проверять все чеки и суммы, что ребята написали, и то, что не является
-- чеком, помечать»; такси — лимит в день). Ничего не блокирует: у траты в «Проверке» и в «К выплате» — ⚠ с причиной.
CREATE TABLE IF NOT EXISTS expense_receipt_checks (
    expense_id  bigint PRIMARY KEY REFERENCES expenses(id),
    status      text NOT NULL DEFAULT 'running' CHECK (status IN ('running', 'ok', 'warn', 'error', 'redo')),
    flags       jsonb NOT NULL DEFAULT '[]',     -- [{"code": "amount", "text": "На чеке 2 300 ₸, вписано 3 200 ₸"}]
    model       text,                            -- пусто — без Claude (нет ключа): только повторы и лимит такси
    seen        jsonb,                           -- что Claude прочитал с чека: сумма, дата, вид
    sha         text,                            -- файл чека: тот же файл в другой трате — повтор
    dhash       bigint,                          -- отпечаток картинки: тот же чек пересжатым скрином
    tries       int NOT NULL DEFAULT 0,
    started_at  timestamptz NOT NULL DEFAULT now(),
    checked_at  timestamptz
);
CREATE INDEX IF NOT EXISTS expense_receipt_checks_sha ON expense_receipt_checks (sha);
