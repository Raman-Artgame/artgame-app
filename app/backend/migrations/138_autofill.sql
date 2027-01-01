-- Автозаполнение карточки лида/сделки из звонков и переписки («да» HEAD 03.12.2026, «Да, по схеме»).
-- autofill_seen — какие звонки и диалоги уже разобраны (звонок call:<id>, диалог chat:<sid>:<время изменения>).
-- autofill — последний разбор по лиду/сделке: что нашёл Claude, что записал сам (пустые поля),
-- расхождения с тем, что ввёл МОП (МОП сам жмёт «Заменить» или «Оставить»), данные клиента для реквизитов.
CREATE TABLE IF NOT EXISTS autofill_seen (
    key text PRIMARY KEY,
    entity text NOT NULL,
    eid bigint NOT NULL,
    seen_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS autofill (
    entity text NOT NULL,
    eid bigint NOT NULL,
    found jsonb NOT NULL DEFAULT '{}',
    written jsonb NOT NULL DEFAULT '{}',
    conflicts jsonb NOT NULL DEFAULT '{}',
    client jsonb NOT NULL DEFAULT '{}',
    sources jsonb NOT NULL DEFAULT '[]',
    updated_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (entity, eid)
);
