-- HEAD 03.12: в контент-плане видно «кто в кадре» у каждой публикации
ALTER TABLE mkt_posts ADD COLUMN IF NOT EXISTS person_id bigint REFERENCES people(id);
