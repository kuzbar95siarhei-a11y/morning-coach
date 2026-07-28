#!/usr/bin/env sh
set -eu

if [ -z "${BOT_TOKEN:-}" ]; then
  echo "Ошибка: переменная BOT_TOKEN не задана." >&2
  exit 1
fi

if [ -z "${GOOGLE_SHEET_ID:-}" ]; then
  echo "Ошибка: переменная GOOGLE_SHEET_ID не задана." >&2
  exit 1
fi

if [ -z "${GOOGLE_CREDENTIALS_JSON:-}" ] && [ ! -f "credentials.json" ]; then
  echo "Ошибка: задайте GOOGLE_CREDENTIALS_JSON или добавьте credentials.json." >&2
  exit 1
fi

exec python app.py
