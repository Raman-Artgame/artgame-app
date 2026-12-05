-- HEAD 05.12: «в ноябре история с доп. единицами (дизайн сверх нормы) не считаем — убирай». Строка design_units пересчётом
-- создаётся заново, поэтому не отменяем её, а ставим рядом ручную строку на ту же сумму с минусом (ручные пересчёт не трогает).
-- Для всех, у кого за 2026-11 есть design_units (на test — Gleb Fokin, 30 000). Повтор — без дублей. В чистой базе — ничего.
INSERT INTO fin_accruals (period, payee_id, kind, amount, detail, created_by)
SELECT '2026-11', a.payee_id, 'manual', -a.amount, 'Доп. единицы дизайна за ноябрь не считаем (решение HEAD 05.12)', (SELECT id FROM people WHERE id=1)
  FROM fin_accruals a
 WHERE a.period='2026-11' AND a.kind='design_units' AND a.status='active' AND a.amount > 0
   AND NOT EXISTS (SELECT 1 FROM fin_accruals m WHERE m.period='2026-11' AND m.payee_id=a.payee_id AND m.kind='manual'
                   AND m.status='active' AND m.detail LIKE 'Доп. единицы дизайна за ноябрь не считаем%');
