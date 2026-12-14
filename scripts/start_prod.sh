#!/usr/bin/env sh
set -eu

python manage.py migrate --noinput
python manage.py seed_demo

exec gunicorn config.wsgi:application \
  --bind "0.0.0.0:${PORT:-8000}" \
  --workers "${WEB_CONCURRENCY:-2}" \
  --threads 2 \
  --timeout 60 \
  --access-logfile - \
  --error-logfile -
