from __future__ import annotations

from aiogram import F, Router
from aiogram.filters import Command, CommandStart
from aiogram.types import Message
from sqlalchemy.ext.asyncio import AsyncSession

from database import repositories as repo
from keyboards.menu import BTN_FAVORITES, BTN_HELP, BTN_SEARCH, main_menu
from keyboards.results import favorites_keyboard
from services import formatting

router = Router(name="start")


@router.message(CommandStart())
async def cmd_start(message: Message) -> None:
    await message.answer(formatting.WELCOME, reply_markup=main_menu())


@router.message(Command("help"))
@router.message(F.text == BTN_HELP)
async def cmd_help(message: Message) -> None:
    await message.answer(formatting.HELP, reply_markup=main_menu())


@router.message(F.text == BTN_SEARCH)
async def menu_search(message: Message) -> None:
    await message.answer("Напишіть назву пісні, виконавця чи альбому 🙂")


@router.message(Command("id"))
async def cmd_id(message: Message) -> None:
    """Корисно, щоб дізнатись свій Telegram ID для ADMIN_IDS."""
    if message.from_user:
        await message.answer(f"Ваш Telegram ID: <code>{message.from_user.id}</code>")


@router.message(Command("favorites"))
@router.message(F.text == BTN_FAVORITES)
async def cmd_favorites(message: Message, session: AsyncSession) -> None:
    if not message.from_user:
        return
    tracks = await repo.list_favorite_tracks(session, message.from_user.id)
    if not tracks:
        await message.answer(formatting.NO_FAVORITES)
        return
    await message.answer(
        formatting.format_favorites_text(len(tracks)), reply_markup=favorites_keyboard(tracks)
    )
