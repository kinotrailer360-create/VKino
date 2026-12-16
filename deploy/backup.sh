#!/usr/bin/env bash
# Ночной бэкап базы бота (пользователи, избранное, история постов, настройки, словари /say и /title,
# вход в YouTube). Ставит install.sh в cron: каждую ночь в 03:47. Копии лежат в /opt/vkino-backups 14 дней,
# свежая копия уходит админу в личку бота — на случай, если сервер пропадёт целиком.
# Восстановить: docker compose exec -T db pg_restore -U vkino -d vkino --clean < /opt/vkino-backups/<файл>.dump
set -uo pipefail
DIR=/opt/vkino
OUT=/opt/vkino-backups
mkdir -p "$OUT" && chmod 700 "$OUT"
cd "$DIR/deploy" || exit 1
file="$OUT/vkino_$(date +%F).dump"
if ! docker compose exec -T db pg_dump -U vkino -Fc vkino > "$file.tmp" || [ ! -s "$file.tmp" ]; then
  rm -f "$file.tmp"
  echo "$(date '+%F %T') бэкап не удался"
  status="❌ Ночной бэкап базы не удался — проверь: tail -20 /var/log/vkino-backup.log"
else
  mv "$file.tmp" "$file"
  find "$OUT" -name 'vkino_*.dump' -mtime +14 -delete
  echo "$(date '+%F %T') бэкап готов: $file ($(du -h "$file" | cut -f1))"
  status=""
fi

# Weekly voice-only backup, with an atomic rolling archive and disk headroom.
# Database dump above preserves the pronunciation dictionary.
if [ "$(date +%u)" = "1" ]; then
  voicefile="$OUT/vkino-voice-weekly.tar.gz"
  if docker compose exec -T bot python -c '
import os,shutil,sys,tarfile
os.chdir("/data")
names=("voice_cache","spoken_cache.json","voice_library","usage.json")
def size(p):
    return sum(os.path.getsize(os.path.join(r,f)) for r,_,fs in os.walk(p) for f in fs) if os.path.isdir(p) else os.path.getsize(p) if os.path.isfile(p) else 0
if shutil.disk_usage("/data").free < sum(size(n) for n in names) + 2*1024**3:
    sys.exit("Not enough disk space for safe voice backup")
with tarfile.open(fileobj=sys.stdout.buffer,mode="w|gz") as archive:
    for name in names:
        if os.path.exists(name): archive.add(name,arcname=name)
' > "$voicefile.tmp" && [ -s "$voicefile.tmp" ]; then
    mv "$voicefile.tmp" "$voicefile"
    echo "Weekly voice library backup OK: $voicefile"
  else
    rm -f "$voicefile.tmp"
    echo "Weekly voice library backup failed; prior backup retained"
  fi
fi

token=$(grep -E '^BOT_TOKEN=' .env | head -1 | cut -d= -f2- | tr -d "\"' \r")
admins=$(grep -E '^ADMIN_IDS=' .env | head -1 | cut -d= -f2- | tr -d "\"' \r")
admin=${admins%%,*}
[ -n "$token" ] && [ -n "$admin" ] || exit 0
if [ -n "$status" ]; then
  curl -fsS -m 20 "https://api.telegram.org/bot${token}/sendMessage" --data-urlencode "chat_id=${admin}" \
    --data-urlencode "text=${status}" >/dev/null 2>&1 || true
elif [ "$(date +%u)" = "1" ] && [ "$(stat -c %s "$file")" -lt 45000000 ]; then
  # раз в неделю (понедельник) — копия в Telegram: если сервер умрёт, база не потеряется
  curl -fsS -m 120 -F "chat_id=${admin}" -F "document=@${file}" \
    -F "caption=🗄 Еженедельный бэкап базы бота. Храни этот чат закрытым (в базе ID пользователей)." \
    "https://api.telegram.org/bot${token}/sendDocument" >/dev/null 2>&1 || true
fi
