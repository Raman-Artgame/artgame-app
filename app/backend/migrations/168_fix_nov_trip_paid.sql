-- Исправление данных ФОТ за ноябрь 2026 на test (HEAD 04.12, «С каспи. Да фикси»). Ничего не удаляется.
-- 1) Дубли/ошибки ввода 04.12 (Дмитрий): Звягина 431 и 432 по 447 966 (на деле переведено 75 000), Набибек 434 — второй 74 800.
--    Отменяются (status='cancelled'); чеки (expenses) не трогаются — они выплачены по понедельникам отдельно.
-- 2) Звягина: одна выплата 75 000, 04.12, Kaspi, официально (как отметил Дмитрий).
-- 3) Командировочные (trip_food) за ноябрь всем — выданы 10.11 с Kaspi отдельно: выплата на сумму начисления каждого.
--    У саппортов часть уже ушла понедельником — это реальная переплата, видна в ФОТ (HEAD решает удержание).
-- Срабатывает только в базе, где есть именно эти строки (test); в чистой базе (CI, новый prod) — ничего не делает. Повтор — без дублей.
DO $$
DECLARE
  zv bigint; zv_by bigint; n int; s numeric;
BEGIN
  SELECT l.payee_id, l.created_by INTO zv, zv_by FROM fin_ledger l JOIN fin_payees f ON f.id=l.payee_id
   WHERE l.id=431 AND l.amount=447966 AND l.period='2026-11' AND f.name ILIKE '%Звягина%';
  IF zv IS NULL THEN
    RAISE NOTICE '168: строк 04.12 нет — пропуск';
    RETURN;
  END IF;

  UPDATE fin_ledger SET status='cancelled'
   WHERE status='active' AND ((id IN (431, 432) AND payee_id=zv AND amount=447966)
      OR (id=434 AND amount=74800 AND period='2026-11'
          AND payee_id=(SELECT payee_id FROM fin_ledger WHERE id=433 AND amount=74800)));
  INSERT INTO audit_log (person_id, action, entity, entity_id, data)
  SELECT 1, 'fin_ledger_cancel', 'fin_ledger', id::text, '{"why":"дубль/ошибка ввода 04.12, исправление HEAD 04.12 (миграция 168)"}'::jsonb
    FROM fin_ledger WHERE id IN (431, 432, 434) AND status='cancelled'
     AND NOT EXISTS (SELECT 1 FROM audit_log a WHERE a.action='fin_ledger_cancel' AND a.entity='fin_ledger' AND a.entity_id=fin_ledger.id::text);

  IF NOT EXISTS (SELECT 1 FROM fin_ledger WHERE source_ref='fix0412:zv75') THEN
    INSERT INTO fin_ledger (client_uid, op_date, account_code, direction, amount, article_code, period, payee_id, note, source, source_ref, created_by, official)
    VALUES (gen_random_uuid(), '2026-12-04', 'kaspi', 'out', 75000, 'payroll', '2026-11', zv,
            'Елизавета Звягина за 2026-11 (фактически 75 000, исправление HEAD 04.12)', 'manual', 'fix0412:zv75', zv_by, true);
  END IF;

  SELECT count(*), coalesce(sum(amount),0) INTO n, s FROM fin_accruals WHERE kind='trip_food' AND period='2026-11' AND status='active';
  IF n <> 12 OR s <> 168000 THEN
    RAISE NOTICE '168: командировочные за ноябрь не сходятся (% строк, % ₸) — не записываю', n, s;
  ELSE
    INSERT INTO fin_ledger (client_uid, op_date, account_code, direction, amount, article_code, period, payee_id, note, source, source_ref, created_by, official)
    SELECT gen_random_uuid(), '2026-11-10', 'kaspi', 'out', a.amount, 'payroll', '2026-11', a.payee_id,
           'Командировочные за 2026-11, выдано 10.11 (HEAD 04.12)', 'manual', 'fix0412:trip:' || a.payee_id, 1, false
      FROM fin_accruals a
     WHERE a.kind='trip_food' AND a.period='2026-11' AND a.status='active'
       AND NOT EXISTS (SELECT 1 FROM fin_ledger l WHERE l.source_ref='fix0412:trip:' || a.payee_id);
  END IF;
  INSERT INTO audit_log (person_id, action, entity, entity_id, data)
  SELECT 1, 'fin_pay', 'fin_ledger', l.id::text, jsonb_build_object('payee', l.payee_id, 'amount', l.amount, 'period', l.period, 'fix', 'миграция 168')
    FROM fin_ledger l WHERE l.source_ref LIKE 'fix0412:%'
     AND NOT EXISTS (SELECT 1 FROM audit_log a WHERE a.action='fin_pay' AND a.entity='fin_ledger' AND a.entity_id=l.id::text);
END $$;
