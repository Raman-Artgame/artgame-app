-- HEAD 04.12: «в расчётах округление 500 или 1000» — строка начисления «округление» (шаг и сторона — pay.round.* в «Значениях»).
ALTER TABLE fin_accruals DROP CONSTRAINT IF EXISTS fin_accruals_kind_check;
ALTER TABLE fin_accruals ADD CONSTRAINT fin_accruals_kind_check
    CHECK (kind IN ('piece','bonus','topup','salary','mop_pct','mop_bonus','reimburse','manual','design_units','catalog','reels','trip_food','appeal','prod_hold','round'));
