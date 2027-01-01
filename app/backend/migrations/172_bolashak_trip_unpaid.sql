-- Командировочные ноября по «Академии Болашак, Караганда» (№1693) 10.11 НЕ выдавали (HEAD 04.12: «так же не выплачивали — оставляй к выплате»).
-- Как 171: из выплаты «Командировочные 10.11» (fix0412:trip/trip2/trip3) убираем дни Болашака — старая строка cancelled, остаток новой
-- fix0412:trip4:<id>, при 0 — только отмена. Начисление остаётся — к выплате в ноябре. Ничего не удаляется. Только test; повтор — без дублей.
DO $$
DECLARE
  hid bigint; r record; food numeric; days int; amt_new numeric;
BEGIN
  IF NOT EXISTS (SELECT 1 FROM objects WHERE id=1693)
     OR NOT EXISTS (SELECT 1 FROM fin_ledger WHERE source_ref LIKE 'fix0412:trip%') THEN
    RAISE NOTICE '172: нет объекта 1693 или выплат fix0412 — пропуск';
    RETURN;
  END IF;
  IF EXISTS (SELECT 1 FROM fin_ledger WHERE source_ref LIKE 'fix0412:trip4:%')
     OR EXISTS (SELECT 1 FROM audit_log WHERE action='fin_ledger_cancel' AND data->>'fix'='миграция 172') THEN
    RAISE NOTICE '172: уже применена — пропуск';
    RETURN;
  END IF;
  SELECT id INTO hid FROM people WHERE id=1;   -- HEAD (Раман) на test

  FOR r IN
    SELECT l.*, a.detail AS tf_detail,
           (SELECT count(DISTINCT (s.started_at AT TIME ZONE 'Asia/Almaty')::date)
              FROM fin_accruals p JOIN shifts s ON s.id = ANY(string_to_array(p.ref, ',')::bigint[])
             WHERE p.payee_id=l.payee_id AND p.period='2026-11' AND p.kind='piece' AND p.status='active'
               AND s.trip AND s.object_id=1693
               AND NOT EXISTS (SELECT 1 FROM shifts s2 WHERE s2.id = ANY(string_to_array(p.ref, ',')::bigint[]) AND s2.trip
                                AND s2.object_id<>1693 AND (s2.started_at AT TIME ZONE 'Asia/Almaty')::date = (s.started_at AT TIME ZONE 'Asia/Almaty')::date)) AS d
      FROM fin_ledger l
      LEFT JOIN fin_accruals a ON a.payee_id=l.payee_id AND a.kind='trip_food' AND a.period='2026-11' AND a.status='active'
     WHERE l.source_ref LIKE 'fix0412:trip%' AND l.status='active' AND l.period='2026-11'
  LOOP
    days := r.d;
    CONTINUE WHEN days = 0;
    food := coalesce(nullif(substring(replace(coalesce(r.tf_detail, ''), ' ', '') FROM '×([0-9]+)₸'), '')::numeric, 3000);
    amt_new := greatest(r.amount - food * days, 0);
    UPDATE fin_ledger SET status='cancelled' WHERE id=r.id;
    INSERT INTO audit_log (person_id, action, entity, entity_id, data)
    VALUES (hid, 'fin_ledger_cancel', 'fin_ledger', r.id::text,
            jsonb_build_object('why', 'Болашак 10.11 не выдавали, HEAD 04.12', 'fix', 'миграция 172', 'amount', r.amount, 'minus', food * days));
    IF amt_new > 0 THEN
      INSERT INTO fin_ledger (client_uid, op_date, account_code, direction, amount, article_code, period, payee_id, note, source, source_ref, created_by, official)
      VALUES (gen_random_uuid(), r.op_date, r.account_code, 'out', amt_new, 'payroll', '2026-11', r.payee_id,
              r.note, 'manual', 'fix0412:trip4:' || r.payee_id, hid, false);
    END IF;
  END LOOP;
END $$;
