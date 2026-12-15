"""ЄДИНЕ місце в проєкті, яке надсилає аудіо користувачеві.

Приймає тільки AuthorizedAudio (його видає services.licensing). Статичний тест
tests/test_static_guard.py перевіряє, що ніде більше медіа не надсилається.
"""
from __future__ import annotations

from aiogram import Bot

from services.licensing import AuthorizedAudio


async def deliver_audio(bot: Bot, chat_id: int, audio: AuthorizedAudio) -> None:
    if not isinstance(audio, AuthorizedAudio):
        raise TypeError("deliver_audio приймає лише AuthorizedAudio")
    await bot.send_audio(
        chat_id=chat_id,
        audio=audio.audio_url,
        caption=audio.caption,
        title=audio.title,
        performer=audio.performer,
    )
