-- Договор на утверждение HEAD (HEAD 04.12.2026: «договора на утверждение мне падали на пульт… утвердил или отправил обратно»).
-- Каждая версия договора — строка; ничего не удаляем. Без approved договор не ложится в сделку и стадию не двигает.
CREATE TABLE IF NOT EXISTS contract_reviews (
    id           bigserial PRIMARY KEY,
    deal_id      bigint NOT NULL,
    kind         text NOT NULL DEFAULT 'dogovor',   -- dogovor | eskiz
    name         text NOT NULL,
    file         bytea NOT NULL,                    -- сам docx/pdf этой версии
    said         text NOT NULL DEFAULT '',          -- условия словами от МОП («500 000 бартером, остальное 50/50…»)
    terms        jsonb NOT NULL DEFAULT '{}',       -- что из этого понял помощник: аванс, бартер, срок, гарантия, пункты
    gaps         jsonb NOT NULL DEFAULT '[]',       -- незаполненные пункты, которые нашёл помощник
    checks       jsonb NOT NULL DEFAULT '[]',       -- сверка с данными сделки (doccheck)
    fields       jsonb NOT NULL DEFAULT '{}',       -- поля со страницы документов (аванс, срок…) — в сделку после утверждения
    status       text NOT NULL DEFAULT 'draft',     -- draft → sent (у HEAD) → approved | returned
    created_by   bigint,
    created_at   timestamptz NOT NULL DEFAULT now(),
    sent_at      timestamptz,
    decided_by   bigint,
    decided_at   timestamptz,
    comment      text NOT NULL DEFAULT ''           -- что поправить (при «Вернуть»)
);
CREATE INDEX IF NOT EXISTS contract_reviews_deal ON contract_reviews (deal_id, id DESC);
CREATE INDEX IF NOT EXISTS contract_reviews_sent ON contract_reviews (status) WHERE status = 'sent';
