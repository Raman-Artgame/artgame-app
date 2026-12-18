-- HEAD 30.11 «какие рычаги давления для кураторов ГИП, которые вовремя не скидывают продакшн… МОП страдает, сделку закрыть
-- не может» → «Давай попробуем такую механику» (меняет правило 24.11 «без продакшна сдачу отмечает только HEAD»):
-- 1) МОП закрывает сделку по оплате и АВР; продакшн закрытие не держит — проект ждёт его отдельно (prod_due_at).
-- 2) Лестница куратору ГИП от prod_due_at: сразу → повтор (плашка у МОП) → HEAD → заморозка начислений за его смены на объекте.
-- 3) Загрузить может любой из бригады объекта — файл ждёт куратора (gip_ok=false), куратор подтверждает.
-- 4) Загрузили в первые часы — бонус всей бригаде (кэпы в игре): пока только запись в prod_bonus.
ALTER TABLE objects
  ADD COLUMN IF NOT EXISTS prod_due_at    timestamptz,   -- с этого момента ждём продакшн (сдача отмечена или сделка закрыта без него)
  ADD COLUMN IF NOT EXISTS prod_got_at    timestamptz,   -- продакшн пришёл (загрузил куратор/Про/HEAD или куратор подтвердил загрузку бригады)
  ADD COLUMN IF NOT EXISTS prod_frozen_at timestamptz;   -- начисления за смены куратора ГИП на объекте заморожены до продакшна

ALTER TABLE files ADD COLUMN IF NOT EXISTS gip_ok boolean;   -- NULL — подтверждение не нужно; false — ждёт куратора ГИП; true — подтвердил

CREATE TABLE IF NOT EXISTS prod_bonus (
  object_id  bigint NOT NULL REFERENCES objects(id),
  person_id  bigint NOT NULL REFERENCES people(id),
  caps       numeric(10,2) NOT NULL,
  hours      numeric(6,1) NOT NULL,          -- через сколько часов после prod_due_at пришёл продакшн
  status     text NOT NULL DEFAULT 'recorded' CHECK (status IN ('recorded', 'paid', 'cancelled')),
  created_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (object_id, person_id)
);

-- заморозка: смены куратора ГИП на объекте без продакшна — не в начислении, а строкой «заморожено до продакшна» (pending)
ALTER TABLE fin_accruals DROP CONSTRAINT IF EXISTS fin_accruals_kind_check;
ALTER TABLE fin_accruals ADD CONSTRAINT fin_accruals_kind_check
    CHECK (kind IN ('piece','bonus','topup','salary','mop_pct','mop_bonus','reimburse','manual','design_units','catalog','reels','trip_food','appeal','prod_hold'));
