-- Команда объекта (HEAD 30.11: «если люди выходят на проект — автоматически попадают в команду»; саппорт выходит только туда, куда поставлен).
-- Чтобы после выкладки никого не закрыло: все, кто с 1.11 уже выходил на объект, который сейчас в работе, встают в его команду («вышел сам»).
INSERT INTO object_crew (object_id, person_id, added_by)
SELECT DISTINCT s.object_id, s.person_id, s.person_id
FROM shifts s
JOIN objects o ON o.id = s.object_id AND o.id > 0 AND o.status = 'active' AND o.bitrix_stage = 'UC_AV00QK'
JOIN people p ON p.id = s.person_id AND p.status = 'active'
WHERE s.started_at >= '2026-11-01'
ON CONFLICT DO NOTHING;
