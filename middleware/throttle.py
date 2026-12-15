"""Простий антиспам у пам'яті процесу. Для кількох інстансів замінити на Redis."""
from __future__ import annotations

import time
from collections.abc import Awaitable, Callable
from typing import Any

from aiogram import BaseMiddleware
from aiogram.types import CallbackQuery, Message, TelegramObject

from services import formatting


class ThrottleMiddleware(BaseMiddleware):
    def __init__(self, interval: float) -> None:
        self._interval = interval
        self._last: dict[int, float] = {}

    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        user = data.get("event_from_user")
        if user is None or self._interval <= 0:
            return await handler(event, data)
        now = time.monotonic()
        if now - self._last.get(user.id, 0.0) < self._interval:
            if isinstance(event, CallbackQuery):
                await event.answer()
            elif isinstance(event, Message):
                await event.answer(formatting.THROTTLED)
            return None
        self._last[user.id] = now
        if len(self._last) > 10_000:  # проста чистка
            cutoff = now - 60
            self._last = {k: v for k, v in self._last.items() if v > cutoff}
        return await handler(event, data)
