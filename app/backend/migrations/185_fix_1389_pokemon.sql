-- HEAD 06.12: «почему в сделке 1389 продакшн другого проекта покемон Шымкент?» Раскладка фотоотчётов из Telegram (10–11.11)
-- по дате и городу положила 6 кадров «Кафе Покемон» (сделка 1325, Шымкент, октябрь) в «МЕДИА/Отчёты» сделки 1389
-- (Ресторан, Шымкент), а подтяжка Диска (03.12) завела их в 1389. Переносим карточки этих файлов в 1325 (ничего не удаляем).
-- Тот же drive_id второй раз в 1389 не заведётся: mediasync теперь не заводит файл, уже известный в любой сделке.
-- В чистой базе (нет объекта 1325 или этих файлов) — ничего. Повтор — без изменений.
UPDATE files SET object_id = 1325
 WHERE object_id = 1389
   AND drive_id IN ('1IOeS0n1CeJqZtqObObtlnJBHuopMtqU-', '135cUjEEsrcfL2nbyDBMIHzyl-N3qx2xp', '11gDAuuDwKlTldeLckh99P7BI2i7hz4ms',
                    '1mPXzQm16wnOwXcT-ibGOUkrv6N0sxWWV', '14wOpAgRZxnGu1QGipubr6JBwQPcfL76H', '1-29028xytbfXhL1Hbfcf6lVXjfcmjBGN')
   AND EXISTS (SELECT 1 FROM objects WHERE id = 1325);
