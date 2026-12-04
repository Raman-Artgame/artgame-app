-- Сумма из файла КП — только после «да» HEAD (HEAD 04.12.2026: «по старым там могли быть другие суммы давай это утвердим»).
-- Робот читает файл КП и кладёт предложение сюда; в сделку пишет только HEAD с Пульта («Записать» или своя сумма).
CREATE TABLE IF NOT EXISTS kp_sum_asks (
    deal_id     bigint PRIMARY KEY,
    title       text NOT NULL DEFAULT '',
    stage       text NOT NULL DEFAULT '',
    total       numeric(14,2),
    source      text NOT NULL DEFAULT '',          -- agreed | file
    file_id     bigint,
    note        text NOT NULL DEFAULT '',
    status      text NOT NULL DEFAULT 'new' CHECK (status IN ('new','written','skipped')),
    written     numeric(14,2),
    created_at  timestamptz NOT NULL DEFAULT now(),
    decided_by  bigint,
    decided_at  timestamptz
);
