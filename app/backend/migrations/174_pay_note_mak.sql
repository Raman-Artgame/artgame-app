-- Отметка о переплате саппорту Ажар Мак за ноябрь 2026 (HEAD 05.12: «у саппортов нужно отметить, что была переплата»). Как у Урынгалиевой (173).
-- Только test (есть выплаты fix0412); в чистой базе — ничего. Повтор — без дублей. Деньги не меняет.
INSERT INTO fin_pay_notes (period, payee_id, text, created_by)
SELECT '2026-11', f.id,
       'Командировочные за ноябрь (15 000 ₸, ТЦ Айболит) выплачены дважды: 10.11 отдельно и в понедельник 20.11. Переплата 15 000 ₸ — осталось отработать.',
       (SELECT id FROM people WHERE id=1)
  FROM fin_payees f
 WHERE f.name ILIKE '%Ажар%Мак%'
   AND EXISTS (SELECT 1 FROM fin_ledger WHERE source_ref LIKE 'fix0412:trip%')
   AND NOT EXISTS (SELECT 1 FROM fin_pay_notes n WHERE n.period='2026-11' AND n.payee_id=f.id AND n.status='active')
 LIMIT 1;
