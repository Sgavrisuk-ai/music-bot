"""Швидке вимкнення треків/джерел (скарги правовласників). Лише для ADMIN_IDS."""
from __future__ import annotations

from aiogram import Router
from aiogram.filters import BaseFilter, Command, CommandObject
from aiogram.types import Message
from sqlalchemy.ext.asyncio import AsyncSession

from config.settings import Settings
from database import repositories as repo


class IsAdmin(BaseFilter):
    async def __call__(self, message: Message, settings: Settings) -> bool:
        return bool(message.from_user and message.from_user.id in settings.admin_id_set)


router = Router(name="admin")
router.message.filter(IsAdmin())


@router.message(Command("disable_track"))
async def disable_track(message: Message, command: CommandObject, session: AsyncSession) -> None:
    args = (command.args or "").split(maxsplit=1)
    if not args or not args[0].isdigit():
        await message.answer("Використання: /disable_track <id> [причина]")
        return
    ok = await repo.set_track_disabled(session, int(args[0]), args[1] if len(args) > 1 else None)
    await message.answer("✅ Трек вимкнено" if ok else "Трек не знайдено")


@router.message(Command("enable_track"))
async def enable_track(message: Message, command: CommandObject, session: AsyncSession) -> None:
    arg = (command.args or "").strip()
    if not arg.isdigit():
        await message.answer("Використання: /enable_track <id>")
        return
    ok = await repo.set_track_enabled(session, int(arg))
    await message.answer("✅ Трек увімкнено" if ok else "Трек не знайдено")


@router.message(Command("disable_source"))
async def disable_source(message: Message, command: CommandObject, session: AsyncSession) -> None:
    name = (command.args or "").strip()
    ok = bool(name) and await repo.set_source_enabled(session, name, False)
    await message.answer("✅ Джерело вимкнено" if ok else "Джерело не знайдено")


@router.message(Command("enable_source"))
async def enable_source(message: Message, command: CommandObject, session: AsyncSession) -> None:
    name = (command.args or "").strip()
    ok = bool(name) and await repo.set_source_enabled(session, name, True)
    await message.answer("✅ Джерело увімкнено" if ok else "Джерело не знайдено")
