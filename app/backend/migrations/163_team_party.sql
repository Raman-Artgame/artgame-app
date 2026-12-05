-- Праздник команды на самом верху приложения (HEAD 04.12.2026: день рождения ARTGAME 15.12, 16:00, Алматы).
-- Красный баннер с таймером у приглашённых, закрыть нельзя, уходит сам после праздника (hide_at). Рассылки в бот нет.
-- Адрес до address_open_at сервер не отдаёт (вместо него — «Адрес откроется …»), HEAD вписывает его заранее на Пульте.
-- Кто приглашён: активные сотрудники, кроме основной роли из skip_roles; плюс add_ids, минус drop_ids (правит HEAD).
CREATE TABLE IF NOT EXISTS team_party (
    id              bigserial PRIMARY KEY,
    title           text NOT NULL,
    starts_at       timestamptz NOT NULL,
    address_open_at timestamptz NOT NULL,
    hide_at         timestamptz NOT NULL,
    lead            text NOT NULL DEFAULT '',
    address         text NOT NULL DEFAULT '',
    dress           text NOT NULL DEFAULT '',
    gift            text NOT NULL DEFAULT '',
    skip_roles      text[] NOT NULL DEFAULT '{support}',
    add_ids         bigint[] NOT NULL DEFAULT '{}',
    drop_ids        bigint[] NOT NULL DEFAULT '{}',
    status          text NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'cancelled')),
    updated_by      bigint,
    updated_at      timestamptz NOT NULL DEFAULT now(),
    created_at      timestamptz NOT NULL DEFAULT now()
);

-- Текст — со слов HEAD 04.12; дальше правит HEAD на Пульте. Из саппортов приглашены только Аля Буторина и Индира.
INSERT INTO team_party (title, lead, starts_at, address_open_at, hide_at, dress, gift, add_ids)
SELECT 'День рождения ARTGAME',
       'Собираемся всей командой, чтобы отметить год, который мы раскрасили вместе. Будет красиво, вкусно и громко — ждём каждого.',
       timestamp '2026-12-15 16:00' AT TIME ZONE 'Asia/Almaty',
       timestamp '2026-12-15 12:00' AT TIME ZONE 'Asia/Almaty',
       timestamp '2026-12-16 06:00' AT TIME ZONE 'Asia/Almaty',
       'Светский вечер. Платья, костюмы, блеск — приходи так, чтобы самому захотелось сделать фото.',
       'Грязный Санта: принеси подарок до 7 777 ₸, красиво упакованный и с сюрпризом. Его могут забрать — а могут и украсть.',
       coalesce((SELECT array_agg(id ORDER BY id) FROM people
                 WHERE status = 'active' AND role_code = 'support'
                   AND (full_name ILIKE '%Буторин%' OR full_name ILIKE 'Индира%' OR full_name ILIKE '% Индира%'
                        OR first_name ILIKE 'Индира' OR last_name ILIKE 'Буторин%')), '{}')
WHERE NOT EXISTS (SELECT 1 FROM team_party);
