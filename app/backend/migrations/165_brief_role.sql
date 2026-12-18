-- HEAD 04.12: «он не понял, что с одной картинки нужно просто взять логотип и работать на второй стенке».
-- Метка материала дизайна: wall — на этой стене рисуем; logo — логотип клиента (перенести как есть); ref — пример.
ALTER TABLE files ADD COLUMN IF NOT EXISTS brief_role text CHECK (brief_role IN ('wall', 'logo', 'ref'));
