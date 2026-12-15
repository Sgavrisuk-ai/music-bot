from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

from aiogram import BaseMiddleware
from aiogram.types import TelegramObject
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from database import repositories as repo


class DbSessionMiddleware(BaseMiddleware):
    """Одна транзакція на апдейт: commit при успіху, rollback при помилці."""

    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._factory = session_factory

    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        async with self._factory() as session:
            data["session"] = session
            try:
                result = await handler(event, data)
                await session.commit()
                return result
            except Exception:
                await session.rollback()
                raise


class UserMiddleware(BaseMiddleware):
    """Створює/оновлює користувача; заблокованих ігнорує."""

    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        tg_user = data.get("event_from_user")
        session: AsyncSession = data["session"]
        data["db_user"] = None
        if tg_user is not None and not tg_user.is_bot:
            user, created = await repo.upsert_user(
                session, tg_user.id, tg_user.username, tg_user.first_name, tg_user.language_code
            )
            if created:
                await repo.incr_stat(session, "new_users")
            if user.is_blocked:
                return None
            data["db_user"] = user
        return await handler(event, data)
