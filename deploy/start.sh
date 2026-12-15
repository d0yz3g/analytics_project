#!/bin/sh
# Ч14: запуск боевого контейнера. Миграции Alembic до старта, затем один процесс uvicorn
# (фоновые задачи Ч12 — пул потоков в процессе, несколько процессов нельзя: допущение 3 Ч12).
set -eu

# Neon и Render выдают адрес вида postgres://… или postgresql://…; SQLAlchemy нужен драйвер psycopg 3.
case "${DATABASE_URL:-}" in
  "") echo "start.sh: DATABASE_URL не задан" >&2; exit 1 ;;
  postgres://*)   DATABASE_URL="postgresql+psycopg://${DATABASE_URL#postgres://}" ;;
  postgresql://*) DATABASE_URL="postgresql+psycopg://${DATABASE_URL#postgresql://}" ;;
esac
# Внешняя база — только по TLS; таймаут подключения на случай пробуждения базы после простоя.
case "$DATABASE_URL" in *sslmode=*) ;; *@localhost*|*@127.0.0.1*|*@db:*|*@db/*) ;;
  *) case "$DATABASE_URL" in *\?*) DATABASE_URL="$DATABASE_URL&sslmode=require" ;; *) DATABASE_URL="$DATABASE_URL?sslmode=require" ;; esac ;;
esac
case "$DATABASE_URL" in *connect_timeout=*) ;;
  *\?*) DATABASE_URL="$DATABASE_URL&connect_timeout=15" ;; *) DATABASE_URL="$DATABASE_URL?connect_timeout=15" ;;
esac
export DATABASE_URL

# Миграции: до трёх попыток (первая может упереться в просыпающуюся базу).
n=1
until alembic -c backend/alembic.ini upgrade head; do
  if [ "$n" -ge 3 ]; then echo "start.sh: миграции не прошли" >&2; exit 1; fi
  n=$((n + 1)); echo "start.sh: повтор миграций через 5 с" >&2; sleep 5
done

exec uvicorn backend.deploy.asgi:app \
  --host 0.0.0.0 --port "${PORT:-10000}" --workers 1 \
  --proxy-headers --forwarded-allow-ips "*" \
  --timeout-keep-alive 30 --no-server-header
