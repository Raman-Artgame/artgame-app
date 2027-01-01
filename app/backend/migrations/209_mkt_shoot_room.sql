-- HEAD 22.12: съёмка агентства в одном месте — дата (ГИП), ТЗ и сценарии (HEAD), переписка по съёмке
ALTER TABLE mkt_shoots ADD COLUMN IF NOT EXISTS doc_url text;
ALTER TABLE mkt_ideas ADD COLUMN IF NOT EXISTS shoot_id integer REFERENCES mkt_shoots(id) ON DELETE SET NULL;
CREATE INDEX IF NOT EXISTS mkt_ideas_shoot_idx ON mkt_ideas (shoot_id);
CREATE TABLE IF NOT EXISTS mkt_shoot_msgs (
  id serial PRIMARY KEY,
  shoot_id integer NOT NULL REFERENCES mkt_shoots(id) ON DELETE CASCADE,
  person_id integer NOT NULL REFERENCES people(id),
  text text NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS mkt_shoot_msgs_shoot_idx ON mkt_shoot_msgs (shoot_id, id);
