-- 205 искала троих по старой роли, а HEAD 22.12 в 15:17–15:19 сменил их роли в «Команде» сам — планы не создались, и смены с 15.12
-- остались со старой ролью. Здесь те же планы с уже новой ролью: apply_due досчитает смены, личную ставку Индиры и порядок выплат.
INSERT INTO role_changes (person_id, from_role, to_role, from_date, note)
SELECT p.id, x.f, x.t, x.d::date, 'HEAD 22.12'
  FROM (VALUES (59, '%Вдовин%',     'artist',  'lead_artist', '2026-12-15'),
               (79, '%Урынгалиев%', 'support', 'artist',      '2026-12-15'),
               (82, '%Буторин%',    'support', 'artist',      '2026-12-15')) AS x(id, ln, f, t, d)
  JOIN people p ON p.id = x.id AND p.role_code IN (x.f, x.t) AND p.full_name ILIKE x.ln
 WHERE NOT EXISTS (SELECT 1 FROM role_changes rc WHERE rc.person_id = p.id AND rc.from_date = x.d::date)
ON CONFLICT DO NOTHING;
