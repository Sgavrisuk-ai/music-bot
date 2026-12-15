from __future__ import annotations

import asyncio
import os
from logging.config import fileConfig

from alembic import context
from sqlalchemy import pool
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import create_async_engine

from config.settings import Settings, normalize_database_url
from database import models  # noqa: F401  (реєстрація моделей у metadata)
from database.base import Base

config = context.config
if config.config_file_name is not None:
    fileConfig(config.config_file_name, disable_existing_loggers=False)

target_metadata = Base.metadata


def _url_and_args() -> tuple[str, dict]:
    # Тести можуть передати URL через -x або config.attributes
    explicit = config.attributes.get("sqlalchemy_url") or os.environ.get("ALEMBIC_DATABASE_URL")
    raw = explicit or Settings().database_url
    return normalize_database_url(raw)


def run_migrations_offline() -> None:
    url, _ = _url_and_args()
    context.configure(url=url, target_metadata=target_metadata, literal_binds=True)
    with context.begin_transaction():
        context.run_migrations()


def _do_run(connection: Connection) -> None:
    context.configure(connection=connection, target_metadata=target_metadata, compare_type=True)
    with context.begin_transaction():
        context.run_migrations()


async def run_migrations_online() -> None:
    url, connect_args = _url_and_args()
    engine = create_async_engine(url, poolclass=pool.NullPool, connect_args=connect_args)
    async with engine.connect() as conn:
        await conn.run_sync(_do_run)
    await engine.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    asyncio.run(run_migrations_online())
