-- Чеки «свои деньги» Тимура (уволен давно) — HEAD 05.12: «у Тимура я выплатил всё». Помечаем выплаченными (payout_status='paid'), не удаляем.
-- У него нет получателя в финансах — в «понедельник» приложения чек не попадал, висел только в выборке. Только test; повтор — без изменений.
WITH t AS (
  UPDATE expenses e SET payout_status='paid'
    FROM people pe
   WHERE pe.id=e.person_id AND pe.full_name ILIKE 'Timur%' AND e.paid_by='own' AND e.status='approved' AND e.payout_status='to_pay'
     AND NOT EXISTS (SELECT 1 FROM fin_payees f WHERE f.person_id=pe.id)
  RETURNING e.id, e.amount)
INSERT INTO audit_log (person_id, action, entity, entity_id, data)
SELECT (SELECT id FROM people WHERE id=1), 'expense_paid', 'expenses', t.id::text,
       jsonb_build_object('amount', t.amount, 'why', 'HEAD 05.12: Тимуру выплачено всё, уволен (миграция 175)')
  FROM t;
