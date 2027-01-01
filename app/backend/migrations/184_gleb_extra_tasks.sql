-- HEAD 06.12: «задания нужно, чтобы Глеб так же сам мог делать с моих слов, а я утверждаю» — галочка «Доп. задания от HEAD»
-- у Главного дизайнера (Глеб). Остальным — когда понадобится, галочкой в «Команде».
UPDATE people SET extra_tasks = true WHERE role_code = 'lead_designer' AND status = 'active' AND full_name ILIKE 'Глеб%';
