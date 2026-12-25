-- HEAD 04.12: «не суточные, а командировочные» — подпись строки начисления trip_food в уже посчитанных месяцах.
UPDATE fin_accruals SET detail = replace(detail, 'суточные ', 'командировочные ') WHERE kind = 'trip_food' AND detail LIKE 'суточные %';
