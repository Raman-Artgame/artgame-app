-- Запрос аванса сотрудником (HEAD 13.12: «чтобы ребята могли запрашивать аванс через приложение, в любое время,
-- но не более того, что они уже наработали»). Ничего не удаляется: отказ/отмена — статусом.
-- asked → approved (HEAD «Одобрить») → paid (строка ФОТ в журнале денег, ledger_id) | rejected | cancelled.
CREATE TABLE IF NOT EXISTS advance_requests (
    id          bigserial PRIMARY KEY,
    client_uid  uuid UNIQUE,
    person_id   bigint NOT NULL REFERENCES people(id),
    payee_id    bigint NOT NULL REFERENCES fin_payees(id),
    period      text NOT NULL,                       -- месяц, из заработка которого аванс (YYYY-MM)
    amount      numeric(14,2) NOT NULL CHECK (amount > 0),
    can_at_ask  numeric(14,2) NOT NULL,              -- сколько было можно в момент запроса
    note        text,                                -- комментарий сотрудника
    status      text NOT NULL DEFAULT 'asked' CHECK (status IN ('asked','approved','paid','rejected','cancelled')),
    reason      text,                                -- причина отказа (HEAD)
    created_at  timestamptz NOT NULL DEFAULT now(),
    decided_by  bigint REFERENCES people(id),
    decided_at  timestamptz,
    ledger_id   bigint REFERENCES fin_ledger(id),
    paid_at     timestamptz
);
CREATE INDEX IF NOT EXISTS advance_requests_open ON advance_requests (status) WHERE status IN ('asked','approved');
CREATE INDEX IF NOT EXISTS advance_requests_person ON advance_requests (person_id, created_at DESC);
