from __future__ import annotations

from aiogram import F, Router
from aiogram.filters import Command, CommandObject
from aiogram.types import Message
from sqlalchemy.ext.asyncio import AsyncSession

from config.settings import Settings
from handlers.common import run_search
from keyboards.menu import MENU_TEXTS
from services.search import SearchService

router = Router(name="search")


@router.message(Command("search"))
async def cmd_search(
    message: Message,
    command: CommandObject,
    session: AsyncSession,
    search_service: SearchService,
    settings: Settings,
) -> None:
    if not message.from_user:
        return
    query = (command.args or "").strip()
    if not query:
        await message.answer("Додайте запит, наприклад:\n<code>/search Queen Bohemian Rhapsody</code>")
        return
    await run_search(message, session, search_service, settings, message.from_user.id, query)


@router.message(F.text, ~F.text.startswith("/"), ~F.text.in_(MENU_TEXTS))
async def text_search(
    message: Message,
    session: AsyncSession,
    search_service: SearchService,
    settings: Settings,
) -> None:
    if not message.from_user or not message.text:
        return
    await run_search(message, session, search_service, settings, message.from_user.id, message.text)
