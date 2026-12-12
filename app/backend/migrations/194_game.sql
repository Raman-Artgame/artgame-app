-- Игра внутри приложения, этап 1 (HEAD 10.12): герой, опыт за то, что приложение уже пишет, магазин вещей героя, инвентарь.
-- Доступ закрыт для всех: видят только лично HEAD и те, кому он поставил галочку people.game (сейчас — никому; Данилу Новикова HEAD добавит сам).
ALTER TABLE people ADD COLUMN IF NOT EXISTS game boolean NOT NULL DEFAULT false;

CREATE TABLE IF NOT EXISTS game_hero (
    person_id  bigint PRIMARY KEY REFERENCES people(id),
    nick       text,
    fit        jsonb NOT NULL DEFAULT '{}',
    updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS game_buys (
    id        bigserial PRIMARY KEY,
    person_id bigint NOT NULL REFERENCES people(id),
    item      text NOT NULL,
    price     integer NOT NULL,
    at        timestamptz NOT NULL DEFAULT now(),
    UNIQUE (person_id, item)
);
