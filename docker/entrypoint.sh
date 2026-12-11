#!/bin/sh
# 容器入口：只有 web 负责迁移（compose 中 MIGRATE=1），worker / beat 不并发迁移。
set -e

if [ "${MIGRATE:-0}" = "1" ]; then
  echo "[entrypoint] running migrations ..."
  python manage.py migrate --noinput
fi

exec "$@"
