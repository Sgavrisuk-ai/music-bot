#!/bin/sh
set -e
# Міграції БД перед стартом (безпечно запускати повторно)
alembic upgrade head
exec python -m bot.main
