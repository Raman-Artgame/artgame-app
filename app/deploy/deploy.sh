#!/usr/bin/env bash
# Выкладка одного окружения из папки app/ репозитория: sudo app/deploy/deploy.sh test|prod
# Собирает экран (npm), ставит зависимости API в venv, перезапускает службы, проверяет /api/health.
set -euo pipefail
ENV=${1:?test|prod}
case "$ENV" in test|prod) ;; *) echo "только test или prod" >&2; exit 2 ;; esac
SRC=$(cd "$(dirname "$0")/.." && pwd)
DST=/srv/artgame-app/$ENV
test -f "/etc/artgame-app/$ENV.env" || { echo "нет /etc/artgame-app/$ENV.env (см. env.example)" >&2; exit 1; }
# Папка ночных копий базы на Google Диске: ARTGAME.HEAD / 05 СЕРВЕР / «Бэкапы базы» (сервисный аккаунт — «Редактор»). ID не секрет.
BACKUP_FOLDER_ID=1Bpg4-bxqZ0AAt6CsabObjeNpmRBrMrmm
if ! grep -q '^BACKUP_DRIVE_FOLDER=.' "/etc/artgame-app/$ENV.env"; then
  sed -i '/^BACKUP_DRIVE_FOLDER=/d' "/etc/artgame-app/$ENV.env"
  echo "BACKUP_DRIVE_FOLDER=$BACKUP_FOLDER_ID" >> "/etc/artgame-app/$ENV.env"
fi

# Готовые миниатюры — одна постоянная папка для API и таймеров (23.12). Раньше у API была своя временная (PrivateTmp),
# она пропадала при каждой выкладке, а у таймеров — /tmp/artgame-thumbs. Один раз переносим готовое, чтобы не делать заново.
THUMBS=/var/cache/artgame-app/$ENV/thumbs
if ! grep -q '^ARTGAME_THUMB_DIR=.' "/etc/artgame-app/$ENV.env"; then
  install -d -m 755 /var/cache/artgame-app
  install -d -o artgame-app -g artgame-app "/var/cache/artgame-app/$ENV" "$THUMBS"
  if [ "$ENV" = test ] && [ -d /tmp/artgame-thumbs ]; then
    sudo -u artgame-app bash -c "find /tmp/artgame-thumbs -maxdepth 1 -type f -name '*.jpg' ! -name '*.out.jpg' -print0 | xargs -0 -r cp -n -p -t '$THUMBS'" || true
  fi
  sed -i '/^ARTGAME_THUMB_DIR=/d' "/etc/artgame-app/$ENV.env"
  [ -z "$(tail -c1 "/etc/artgame-app/$ENV.env")" ] || echo >> "/etc/artgame-app/$ENV.env"
  echo "ARTGAME_THUMB_DIR=$THUMBS" >> "/etc/artgame-app/$ENV.env"
fi

# Нарезки для TikTok (mktclips, 04.12): ffmpeg/ffprobe и шрифт для текста-крючка. Ставим один раз; не вышло — выкладка идёт дальше
command -v ffmpeg >/dev/null && test -d /usr/share/fonts/truetype/dejavu || \
  DEBIAN_FRONTEND=noninteractive timeout 600 apt-get install -y -q ffmpeg fonts-dejavu-core >/dev/null 2>&1 || \
  echo "ffmpeg не поставился — нарезки TikTok будут ждать (mktclips: «нет ffmpeg на сервере»)" >&2

# Экран: сборка во временной папке, чтобы не мусорить в репозитории
BUILD=$(mktemp -d)
trap 'rm -rf "$BUILD"' EXIT
rsync -a --exclude node_modules --exclude dist "$SRC/frontend/" "$BUILD/"
(cd "$BUILD" && npm ci --no-audit --no-fund && npm run build)
test -f "$BUILD/dist/index.html"

install -d -o artgame-app -g artgame-app "$DST"
rsync -a --delete --exclude .venv --exclude __pycache__ --exclude .pytest_cache "$SRC/backend/" "$DST/backend/"
# Старые assets/ оставляем на 14 дней: Telegram и браузеры кэшируют index.html и после выкладки тянут старые
# имена файлов — без этого экран пустой, пока кэш не сбросят (HEAD 06.11).
if [ -d "$DST/web/assets" ]; then
  find "$DST/web/assets" -type f -mtime +14 -delete || true
  rsync -a --ignore-existing "$DST/web/assets/" "$BUILD/dist/assets/"
fi
rsync -a --delete "$BUILD/dist/" "$DST/web/"
# Заголовки кэша в Caddy (index.html не кэшировать, assets — навсегда): обновляем файл сайта, если он отстал от репозитория
if [ -f /etc/caddy/artgame-app.caddy ] && ! cmp -s "$SRC/deploy/Caddyfile" /etc/caddy/artgame-app.caddy; then
  install -m 644 "$SRC/deploy/Caddyfile" /etc/caddy/artgame-app.caddy
  CF=$(ps -o args= -C caddy | sed -n 's/.*--config \([^ ]*\).*/\1/p' | head -1)
  caddy reload --config "${CF:-/etc/caddy/Caddyfile}" --adapter caddyfile 2>/dev/null \
    || systemctl reload ARTGAME-MCP-https 2>/dev/null || systemctl reload caddy 2>/dev/null \
    || echo "Caddy не перечитал конфиг — заголовки кэша появятся после перезапуска Caddy" >&2
fi
rsync -a --delete "$SRC/deploy/" "$DST/deploy/"
[ -x "$DST/venv/bin/python" ] || python3 -m venv "$DST/venv"
"$DST/venv/bin/pip" install -q -r "$DST/backend/requirements.txt"
# голосовые → текст (~300 МБ пакетов + ~500 МБ модель при первой расшифровке); нет места или сети — без голосовых
if [ "$(df -Pm "$DST" | awk 'NR==2{print $4}')" -gt 2048 ]; then
  "$DST/venv/bin/pip" install -q -r "$DST/backend/requirements-voice.txt" || echo "faster-whisper не встал — голосовые не расшифровываются" >&2
else
  echo "мало места (<2 ГБ) — faster-whisper не ставим, голосовые не расшифровываются" >&2
fi
chown -R artgame-app:artgame-app "$DST"
chmod 755 /srv/artgame-app "$DST"; chmod -R a+rX "$DST/web"   # Caddy читает web/ при любом umask

install -m 644 "$SRC"/deploy/artgame-*.service "$SRC"/deploy/artgame-*.timer /etc/systemd/system/
systemctl daemon-reload
systemctl enable --now "artgame-api@$ENV" "artgame-constants@$ENV.timer" "artgame-objects@$ENV.timer" "artgame-notify@$ENV.timer" "artgame-finexport@$ENV.timer" "artgame-meta@$ENV.timer" "artgame-mediasync@$ENV.timer" "artgame-trends@$ENV.timer" "artgame-mediatag@$ENV.timer" "artgame-threads@$ENV.timer" "artgame-tiktok@$ENV.timer" "artgame-salesbot@$ENV.timer" "artgame-scriptlearn@$ENV.timer" "artgame-autofill@$ENV.timer" "artgame-kpsum@$ENV.timer" "artgame-vidview@$ENV.timer"
systemctl restart "artgame-api@$ENV"
# зависший запуск TikTok на старом коде не пускает следующие (таймер запустит новый сам)
systemctl stop "artgame-tiktok@$ENV.service" 2>/dev/null || true
# голосовые: что с движком и последними расшифровками — видно в логе выкладки (на сервер без кнопки не заглянуть)
sudo -u artgame-app bash -c "set -a; . /etc/artgame-app/$ENV.env; set +a; cd $DST/backend && ../venv/bin/python -m artgame.voice" 2>&1 | tail -8 || true
# Ночная копия базы — для каждого окружения (команда работает на test с 09.11). Старый общий таймер только для prod убран.
systemctl disable --now artgame-backup.timer 2>/dev/null || true
rm -f /etc/systemd/system/artgame-backup.service /etc/systemd/system/artgame-backup.timer
systemctl daemon-reload
systemctl enable --now "artgame-backup@$ENV.timer"

PORT=$(grep '^PORT=' "/etc/artgame-app/$ENV.env" | cut -d= -f2)
# 28.11: миграция может ждать блокировку таблиц (идёт запись сторожа папок) — ждём до 2 минут, а не 20 секунд
for i in $(seq 1 60); do
  if curl -fsS "http://127.0.0.1:$PORT/api/health"; then echo " — $ENV выложен"; exit 0; fi
  sleep 2
done
journalctl -u "artgame-api@$ENV" -n 50 --no-pager >&2
exit 1
