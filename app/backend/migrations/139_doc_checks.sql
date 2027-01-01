-- Проверка КП, договора и счёта перед отправкой клиенту (HEAD 03.12.2026). Каждая проверка — строка; ничего не удаляем.
CREATE TABLE IF NOT EXISTS doc_checks (
    id         bigserial PRIMARY KEY,
    deal_id    bigint NOT NULL,
    kind       text NOT NULL,                 -- kp | dogovor | eskiz | invoice | avr
    name       text NOT NULL DEFAULT '',
    ok         boolean,                       -- NULL — документ не прочитан (нет ключа Claude для PDF)
    items      jsonb NOT NULL DEFAULT '[]',   -- [{ok, text}]
    facts      jsonb NOT NULL DEFAULT '{}',   -- что прочитано из документа
    source     text NOT NULL DEFAULT '',      -- ai | rules | none
    note       text NOT NULL DEFAULT '',
    person_id  bigint,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS doc_checks_deal ON doc_checks (deal_id, kind, id DESC);
