-- «Картины Эльмонте» (№1283) — НЕ командировка (HEAD 04.12: картины писали в мастерской в Астане; на карточке «Не выдавали — убрать»).
-- 1) Снимаем отметку с объекта и его смен с 1.11 (objects.trip=false вручную — пересчёт месяца её не вернёт).
-- 2) Командировочные ноября (trip_food) у затронутых — заново по оставшимся дням командировки: старая строка отменяется, новая пишется.
-- 3) Выплата «Командировочные 10.11» (миграция 168, fix0412:trip:<id>) — старая отменяется, новая на уменьшенную сумму (0 — без новой).
-- Ничего не удаляется. Только в базе test (есть объект 1283 «Эльмонте» и выплаты fix0412:trip); в чистой базе — пропуск. Повтор — без дублей.
DO $$
DECLARE
  hid bigint; r record; food numeric; days_new int; amt_new numeric; old_ledger record;
BEGIN
  IF NOT EXISTS (SELECT 1 FROM objects WHERE id=1283 AND title ILIKE '%ЭЛЬМОНТЕ%')
     OR NOT EXISTS (SELECT 1 FROM fin_ledger WHERE source_ref LIKE 'fix0412:trip:%') THEN
    RAISE NOTICE '170: нет объекта 1283 или выплат fix0412 — пропуск';
    RETURN;
  END IF;
  IF EXISTS (SELECT 1 FROM audit_log WHERE action='object_trip' AND entity='objects' AND entity_id='1283' AND data->>'fix'='миграция 170') THEN
    RAISE NOTICE '170: уже применена — пропуск';
    RETURN;
  END IF;

  SELECT id INTO hid FROM people WHERE id=1;   -- HEAD (Раман) на test
  UPDATE objects SET trip=false WHERE id=1283;
  CREATE TEMP TABLE m170 ON COMMIT DROP AS
    SELECT DISTINCT f.id AS payee_id FROM shifts s JOIN fin_payees f ON f.person_id=s.person_id
     WHERE s.object_id=1283 AND s.trip AND s.started_at >= '2026-11-01';
  UPDATE shifts SET trip=false WHERE object_id=1283 AND trip AND started_at >= '2026-11-01';
  INSERT INTO audit_log (person_id, action, entity, entity_id, data)
  VALUES (hid, 'object_trip', 'objects', '1283', '{"trip": false, "fix": "миграция 170", "why": "HEAD 04.12: картины в мастерской, не командировка"}'::jsonb);

  FOR r IN SELECT a.* FROM fin_accruals a JOIN m170 USING (payee_id)
            WHERE a.kind='trip_food' AND a.period='2026-11' AND a.status='active' LOOP
    food := coalesce(nullif(substring(replace(r.detail, ' ', '') FROM '×([0-9]+)₸'), '')::numeric, 3000);
    SELECT count(DISTINCT (s.started_at AT TIME ZONE 'Asia/Almaty')::date) INTO days_new
      FROM fin_accruals p JOIN shifts s ON s.id = ANY(string_to_array(p.ref, ',')::bigint[])
     WHERE p.payee_id=r.payee_id AND p.period='2026-11' AND p.kind='piece' AND p.status='active' AND s.trip;
    amt_new := food * days_new;
    CONTINUE WHEN amt_new = r.amount;
    UPDATE fin_accruals SET status='cancelled' WHERE id=r.id;
    IF days_new > 0 THEN
      INSERT INTO fin_accruals (period, payee_id, kind, amount, detail, ref, created_by)
      VALUES ('2026-11', r.payee_id, 'trip_food', amt_new,
              'командировочные ' || days_new || ' дн. × ' || replace(to_char(food, 'FM999G999'), ',', ' ') || ' ₸', r.ref, hid);
    END IF;

    SELECT * INTO old_ledger FROM fin_ledger WHERE source_ref='fix0412:trip:' || r.payee_id AND status='active';
    IF FOUND AND old_ledger.amount <> amt_new THEN
      UPDATE fin_ledger SET status='cancelled' WHERE id=old_ledger.id;
      INSERT INTO audit_log (person_id, action, entity, entity_id, data)
      VALUES (hid, 'fin_ledger_cancel', 'fin_ledger', old_ledger.id::text,
              jsonb_build_object('why', 'Эльмонте не командировка, HEAD 04.12 (миграция 170)', 'amount', old_ledger.amount));
      IF amt_new > 0 THEN
        INSERT INTO fin_ledger (client_uid, op_date, account_code, direction, amount, article_code, period, payee_id, note, source, source_ref, created_by, official)
        VALUES (gen_random_uuid(), old_ledger.op_date, old_ledger.account_code, 'out', amt_new, 'payroll', '2026-11', r.payee_id,
                old_ledger.note, 'manual', 'fix0412:trip2:' || r.payee_id, hid, false);
      END IF;
    END IF;
  END LOOP;
  INSERT INTO audit_log (person_id, action, entity, entity_id, data)
  SELECT hid, 'fin_pay', 'fin_ledger', l.id::text, jsonb_build_object('payee', l.payee_id, 'amount', l.amount, 'period', l.period, 'fix', 'миграция 170')
    FROM fin_ledger l WHERE l.source_ref LIKE 'fix0412:trip2:%'
     AND NOT EXISTS (SELECT 1 FROM audit_log a WHERE a.action='fin_pay' AND a.entity='fin_ledger' AND a.entity_id=l.id::text);
END $$;
