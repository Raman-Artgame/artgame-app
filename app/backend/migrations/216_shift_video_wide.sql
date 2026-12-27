-- HEAD 27.12: горизонтальное видео смены принимаем с пометкой ⚠ (с 14.12 приложение его отклоняло, и смена оставалась совсем без видео)
ALTER TABLE shift_videos ADD COLUMN IF NOT EXISTS wide boolean NOT NULL DEFAULT false;
