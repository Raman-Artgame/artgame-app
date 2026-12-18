-- HEAD 05.12 (Глеб): «оклад 300 остаётся + сверхурочные 1500, единицы убираем; сверхурочные — после 9 ч за день».
-- Новые строки начисления: «сверхурочные» (ставка и длина дня — pay.design.lead.* в «Значениях») и «доп. задание» (179).
ALTER TABLE fin_accruals DROP CONSTRAINT IF EXISTS fin_accruals_kind_check;
ALTER TABLE fin_accruals ADD CONSTRAINT fin_accruals_kind_check
    CHECK (kind IN ('piece','bonus','topup','salary','mop_pct','mop_bonus','reimburse','manual','design_units','catalog','reels','trip_food','appeal','prod_hold','round','overtime','extra_task'));
