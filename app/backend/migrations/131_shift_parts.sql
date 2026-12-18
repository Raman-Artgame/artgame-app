-- Этапы смены ползунками + примерные м² (HEAD 01.12: «Подходит, делаем; и для принтерщиков в таком же формате — перестановка,
-- подготовка… А где примерное количество квадратных метров?»). parts = {"fill": {"pct": 60, "m2": 12}, ...}: доля смены и ≈ м² по этапу.
-- fill_pct/detail_pct остаются (старые смены и офлайн-очередь старых телефонов), для новых смен пишутся из parts.
ALTER TABLE shifts ADD COLUMN IF NOT EXISTS parts jsonb;
UPDATE shifts SET parts = jsonb_strip_nulls(jsonb_build_object(
         'fill',   CASE WHEN fill_pct   > 0 THEN jsonb_build_object('pct', fill_pct)   END,
         'detail', CASE WHEN detail_pct > 0 THEN jsonb_build_object('pct', detail_pct) END))
 WHERE parts IS NULL AND (fill_pct > 0 OR detail_pct > 0);
-- «Перенос эскиза» был отметкой, стал этапом-ползунком: старые отметки оставляем как есть (в карточке дня покажется названием)
