-- HEAD 22.12: «не увидел кнопки задачи от HEAD». 184 искала имя «Глеб…», а в базе он записан латиницей («Gleb Fokin») —
-- галочка «Доп. задания от HEAD» не включилась, и блок не показывался ни ему, ни HEAD на Пульте.
UPDATE people SET extra_tasks = true, updated_at = now()
 WHERE role_code = 'lead_designer' AND status = 'active' AND NOT extra_tasks
   AND (full_name ILIKE '%Глеб%' OR full_name ILIKE '%Gleb%');
