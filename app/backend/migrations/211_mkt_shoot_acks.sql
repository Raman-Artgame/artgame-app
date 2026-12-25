-- Агентство 22.12 (Зарина): видеть, что исполнители на объекте ознакомились с ТЗ и всё согласовано — «Принято» / «Ожидаем подтверждения».
-- Подтверждает Куратор ГИП объекта (он ведёт бригаду на месте). fp — отпечаток даты, времени, ТЗ и сценариев на момент «Принято»:
-- поменяли что-то из этого — старое «Принято» не считается, нужно подтвердить заново.
CREATE TABLE IF NOT EXISTS mkt_shoot_acks (
    shoot_id   integer NOT NULL REFERENCES mkt_shoots(id) ON DELETE CASCADE,
    person_id  integer NOT NULL REFERENCES people(id),
    fp         text    NOT NULL,
    at         timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (shoot_id, person_id)
);
