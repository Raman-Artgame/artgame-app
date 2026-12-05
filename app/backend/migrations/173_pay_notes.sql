-- Отметка HEAD сотруднику к расчёту месяца (HEAD 05.12: «отметить в личном кабинете, что была переплата командировочных и осталось отработать»).
-- Видна сотруднику в «Мои выплаты» и HEAD в ФОТ. Одна действующая на человека и месяц; новая — старая cancelled (не удаляется).
CREATE TABLE IF NOT EXISTS fin_pay_notes (
    id          bigserial PRIMARY KEY,
    period      text NOT NULL,
    payee_id    bigint NOT NULL REFERENCES fin_payees(id),
    text        text NOT NULL,
    status      text NOT NULL DEFAULT 'active' CHECK (status IN ('active','cancelled')),
    created_by  bigint REFERENCES people(id),
    created_at  timestamptz NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX IF NOT EXISTS fin_pay_notes_one ON fin_pay_notes (period, payee_id) WHERE status = 'active';

-- Данные test: Индира Урынгалиева, ноябрь 2026 (HEAD 05.12). В чистой базе — ничего.
INSERT INTO fin_pay_notes (period, payee_id, text, created_by)
SELECT '2026-11', f.id,
       'Командировочные за ноябрь (15 000 ₸) выплачены дважды: 10.11 отдельно и в понедельники. За смены не доплачено 9 186 ₸ — зачтено в эту переплату. Осталось отработать 5 814 ₸.',
       (SELECT id FROM people WHERE id=1)
  FROM fin_payees f
 WHERE f.name ILIKE '%Урынгалиева%'
   AND EXISTS (SELECT 1 FROM fin_ledger WHERE source_ref LIKE 'fix0412:trip%')
   AND NOT EXISTS (SELECT 1 FROM fin_pay_notes n WHERE n.period='2026-11' AND n.payee_id=f.id)
 LIMIT 1;
