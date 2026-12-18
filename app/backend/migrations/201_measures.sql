-- Замер на объекте (HEAD 18.12, идея Ануара 14.12 «анкета для встречи»): МОП или дизайнер на выезде заполняет в приложении
-- помещения и стены с размерами и фото, поверхность, условия, услугу и пожелания. Один замер на сделку, правится; история — audit_log.
CREATE TABLE IF NOT EXISTS deal_measures (
    deal_id     bigint PRIMARY KEY,
    data        jsonb NOT NULL DEFAULT '{}',
    area        numeric(10,2) NOT NULL DEFAULT 0,          -- итог по стенам, м²
    created_by  bigint NOT NULL REFERENCES people(id),
    created_at  timestamptz NOT NULL DEFAULT now(),
    updated_by  bigint NOT NULL REFERENCES people(id),
    updated_at  timestamptz NOT NULL DEFAULT now()
);
