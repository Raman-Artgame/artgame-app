-- Скриншоты и фото в обращениях (просил Ануар Минкеев, «да» HEAD 03.12): до 5 файлов на обращение, лежат в chat_files, как вложения чатов.
ALTER TABLE feedback ADD COLUMN IF NOT EXISTS att_ids bigint[] NOT NULL DEFAULT '{}';
ALTER TABLE feedback ADD COLUMN IF NOT EXISTS client_uid uuid UNIQUE;
