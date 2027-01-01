-- Wazzup: подключение Instagram (HEAD 30.11.2026 «добавь сразу в оплаты +12000 сегодняшнего дня на подключение инстаграм»).
-- 12 000 ₸ в месяц, 30-го, автосписание с карты, как сам Ваззап. Сумма — ключ fin.fixed.wazzup_instagram в «Значениях»
-- (строка 252, «Журнал изменений» строка 30), здесь только дата. Первое списание — сегодня, 30.11: строка расхода пишется сама.
INSERT INTO fin_articles (code, title, kind, plan_key, sort) VALUES
    ('sub_wazzup_instagram', 'Подписка Ваззап: Instagram', 'fixed', 'fin.fixed.wazzup_instagram', 45)
ON CONFLICT (code) DO NOTHING;
INSERT INTO fin_recurring (title, article_code, every, day, month, start_date, sort, auto)
SELECT 'Ваззап: Instagram', 'sub_wazzup_instagram', 'month', 30, NULL, '2026-11-30', 42, true
 WHERE NOT EXISTS (SELECT 1 FROM fin_recurring WHERE article_code = 'sub_wazzup_instagram');
