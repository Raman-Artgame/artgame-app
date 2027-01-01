-- HEAD 04.12: «часть официально, часть не официально» — у выплаты ФОТ метка «официально» (по ведомости).
ALTER TABLE fin_ledger ADD COLUMN IF NOT EXISTS official boolean NOT NULL DEFAULT false;
