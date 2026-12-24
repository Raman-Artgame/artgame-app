-- HEAD 24.12: «после утверждения аванса сразу направлять Дмитрию Яковлеву в бот информацию, чтобы он оплатил»
-- и «после того как оплатили — мне в бот, что оплата произведена».
-- people.pays_advances — галочка «Оплачивает авансы» (ставит лично HEAD в «Команде»); ему — одобренный аванс в бот.
-- advance_requests.payer_notified_at — когда ушло «оплатить»: шлём один раз, в том числе одобренные до этой выкладки.
ALTER TABLE people ADD COLUMN IF NOT EXISTS pays_advances boolean NOT NULL DEFAULT false;
ALTER TABLE advance_requests ADD COLUMN IF NOT EXISTS payer_notified_at timestamptz;

UPDATE people SET pays_advances = true
 WHERE status = 'active'
   AND (full_name ILIKE 'Дмитрий%Яковлев%' OR full_name ILIKE 'Дима%Яковлев%' OR full_name ILIKE 'Яковлев%Дмитрий%'
        OR full_name ILIKE 'Dmitr%Yakovlev%' OR full_name ILIKE 'Yakovlev%Dmitr%');
