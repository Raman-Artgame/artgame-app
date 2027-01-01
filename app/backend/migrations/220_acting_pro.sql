-- HEAD 01.01.2027: «Куаныш и Елизавета пока что и.о. художников Про, нужно ещё экзамен сдать им».
-- Основная должность — снова Главный художник, Про — «и.о.» с 01.01 (правило HEAD 09.11: права и меню новой роли, ставка прежняя).
-- Полное повышение (205) отменяется, смены с 01.01 — обратно по ставке Главного. По id, фамилия и роль — страховка; после экзамена
-- HEAD ставит роль «Художник-Про» в «Команде», «и.о.» снимется само.
WITH who AS (
  SELECT p.id FROM people p JOIN (VALUES (53, '%Звягин%'), (85, '%Набибек%')) AS x(id, ln) ON p.id = x.id AND p.full_name ILIKE x.ln
   WHERE p.role_code = 'artist_pro'
     AND EXISTS (SELECT 1 FROM role_changes rc WHERE rc.person_id = p.id AND rc.to_role = 'artist_pro' AND rc.from_date = '2027-01-01' AND rc.status = 'active')
), plan AS (
  UPDATE role_changes rc SET status = 'cancelled', note = concat_ws(' · ', note, 'HEAD 01.01: пока и.о., до экзамена')
    FROM who WHERE rc.person_id = who.id AND rc.to_role = 'artist_pro' AND rc.status = 'active' RETURNING rc.id
), sh AS (
  UPDATE shifts s SET role_code = 'lead_artist'
    FROM who WHERE s.person_id = who.id AND s.role_code = 'artist_pro' AND (s.started_at AT TIME ZONE 'Asia/Almaty')::date >= '2027-01-01'
  RETURNING s.id, s.person_id
), log AS (
  INSERT INTO audit_log (action, entity, entity_id, data)
  SELECT 'role_change', 'people', who.id::text,
         jsonb_build_object('from', 'artist_pro', 'to', 'lead_artist', 'acting', 'artist_pro', 'note', 'HEAD 01.01.2027: и.о. до экзамена',
                            'shifts', (SELECT coalesce(jsonb_agg(sh.id), '[]') FROM sh WHERE sh.person_id = who.id))
    FROM who RETURNING id
)
UPDATE people p SET role_code = 'lead_artist', acting_role = 'artist_pro', acting_since = '2027-01-01', acting_promo = NULL,
                    acting_note = 'Повышение — после экзамена на Художника-Про', updated_at = now()
  FROM who WHERE p.id = who.id;
