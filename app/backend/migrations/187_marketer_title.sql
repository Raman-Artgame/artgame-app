-- HEAD 07.12: «давай не маркетолог а маркетинг просто назовем». Код роли marketer не меняем — только название, которое видят люди.
UPDATE roles SET title = 'Маркетинг' WHERE code = 'marketer';
-- HEAD 07.12 «у маркетинга не должно быть баннера»: HANTSO — внешнее агентство, корпоратив только для своей команды.
UPDATE team_party SET skip_roles = array_append(skip_roles, 'marketer') WHERE NOT ('marketer' = ANY(skip_roles));
ALTER TABLE team_party ALTER COLUMN skip_roles SET DEFAULT '{support,marketer}';
