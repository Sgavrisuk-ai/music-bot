from __future__ import annotations

import logging

from aiogram import Router
from aiogram.types import ErrorEvent

from services import formatting

log = logging.getLogger(__name__)
router = Router(name="errors")


@router.errors()
async def on_error(event: ErrorEvent) -> bool:
    log.exception("Необроблена помилка в апдейті", exc_info=event.exception)
    update = event.update
    try:
        if update.message:
            await update.message.answer(formatting.GENERIC_ERROR)
        elif update.callback_query:
            await update.callback_query.answer(formatting.GENERIC_ERROR, show_alert=True)
    except Exception:  # noqa: BLE001 - повідомити не вдалося, але апдейт не повторюємо
        log.debug("Не вдалося повідомити користувача про помилку", exc_info=True)
    return True
