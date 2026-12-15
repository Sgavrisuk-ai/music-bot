"""Спільні допоміжні функції хендлерів."""
from __future__ import annotations

from aiogram.exceptions import TelegramBadRequest
from aiogram.types import CallbackQuery, InlineKeyboardMarkup, Message
from sqlalchemy.ext.asyncio import AsyncSession

from config.settings import Settings
from keyboards.results import results_keyboard
from services import formatting
from services.search import SearchService


async def edit_or_answer(cb: CallbackQuery, text: str, kb: InlineKeyboardMarkup) -> None:
    msg = cb.message
    if not isinstance(msg, Message):
        return
    try:
        await msg.edit_text(text, reply_markup=kb)
    except TelegramBadRequest as exc:
        if "message is not modified" in str(exc):
            return
        await msg.answer(text, reply_markup=kb)  # напр. повідомлення було фото


async def run_search(
    message: Message,
    session: AsyncSession,
    search_service: SearchService,
    settings: Settings,
    user_id: int,
    query: str,
) -> None:
    outcome = await search_service.search(session, user_id, query)
    if outcome.status == "too_short":
        await message.answer(formatting.TOO_SHORT)
        return
    if outcome.status == "error":
        await message.answer(formatting.SOURCE_ERROR)
        return
    if outcome.status == "empty" or outcome.search_id is None:
        await message.answer(formatting.EMPTY)
        return
    page = await search_service.get_page(session, outcome.search_id, user_id, 0)
    if page is None or not page.tracks:
        await message.answer(formatting.EMPTY)
        return
    await message.answer(
        formatting.format_results_text(page),
        reply_markup=results_keyboard(page, settings.page_size),
    )
