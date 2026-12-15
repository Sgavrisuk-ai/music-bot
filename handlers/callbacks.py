from __future__ import annotations

import logging

from aiogram import F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.types import CallbackQuery, Message
from sqlalchemy.ext.asyncio import AsyncSession

from config.settings import Settings
from database import repositories as repo
from database.models import Track
from handlers.common import edit_or_answer
from keyboards.results import results_keyboard, track_keyboard
from services import formatting
from services.delivery import deliver_audio
from services.licensing import AudioDeliveryService, AudioNotAllowed
from services.listen_links import build_listen_links
from services.search import SearchService

log = logging.getLogger(__name__)
router = Router(name="callbacks")


def _ints(data: str | None, count: int) -> list[int] | None:
    parts = (data or "").split(":")[1:]
    if len(parts) != count:
        return None
    try:
        return [int(p) for p in parts]
    except ValueError:
        return None


@router.callback_query(F.data == "noop")
async def on_noop(cb: CallbackQuery) -> None:
    await cb.answer()


@router.callback_query(F.data.startswith("pg:"))
async def on_page(
    cb: CallbackQuery, session: AsyncSession, search_service: SearchService, settings: Settings
) -> None:
    nums = _ints(cb.data, 2)
    if nums is None:
        await cb.answer(formatting.STALE_BUTTON, show_alert=True)
        return
    page = await search_service.get_page(session, nums[0], cb.from_user.id, nums[1])
    if page is None or not page.tracks:
        await cb.answer(formatting.STALE_BUTTON, show_alert=True)
        return
    await edit_or_answer(
        cb, formatting.format_results_text(page), results_keyboard(page, settings.page_size)
    )
    await cb.answer()


async def _card_parts(
    session: AsyncSession,
    audio_service: AudioDeliveryService,
    settings: Settings,
    track: Track,
    user_id: int,
    search_id: int,
    page: int,
):
    decision = await audio_service.preview(session, track.id)
    links = build_listen_links(track.artist, track.title, settings.listen_service_list)
    fav = await repo.is_favorite(session, user_id, track.id)
    text = formatting.format_track_card(track, decision)
    kb = track_keyboard(track, decision, links, search_id, page, fav)
    return text, kb


@router.callback_query(F.data.startswith("tr:"))
async def on_track(
    cb: CallbackQuery,
    session: AsyncSession,
    audio_service: AudioDeliveryService,
    settings: Settings,
) -> None:
    nums = _ints(cb.data, 3)
    if nums is None:
        await cb.answer(formatting.STALE_BUTTON, show_alert=True)
        return
    track_id, search_id, page = nums
    track = await session.get(Track, track_id)
    if track is None or not repo.is_visible(track):
        await cb.answer(formatting.STALE_BUTTON, show_alert=True)
        return
    text, kb = await _card_parts(
        session, audio_service, settings, track, cb.from_user.id, search_id, page
    )
    msg = cb.message
    if settings.enable_covers and track.cover_url and isinstance(msg, Message):
        try:
            await msg.answer_photo(track.cover_url, caption=text, reply_markup=kb)
            await cb.answer()
            return
        except TelegramBadRequest:
            log.info("Обкладинку не вдалося показати, показую текстову картку")
    await edit_or_answer(cb, text, kb)
    await cb.answer()


@router.callback_query(F.data.startswith("fv:"))
async def on_favorite(
    cb: CallbackQuery,
    session: AsyncSession,
    audio_service: AudioDeliveryService,
    settings: Settings,
) -> None:
    nums = _ints(cb.data, 3)
    if nums is None:
        await cb.answer(formatting.STALE_BUTTON, show_alert=True)
        return
    track_id, search_id, page = nums
    track = await session.get(Track, track_id)
    if track is None or not repo.is_visible(track):
        await cb.answer(formatting.STALE_BUTTON, show_alert=True)
        return
    uid = cb.from_user.id
    if await repo.is_favorite(session, uid, track_id):
        await repo.remove_favorite(session, uid, track_id)
        note = "Прибрано з обраного"
    else:
        await repo.add_favorite(session, uid, track_id)
        note = "Додано в обране ⭐"
    _, kb = await _card_parts(session, audio_service, settings, track, uid, search_id, page)
    if isinstance(cb.message, Message):
        try:
            await cb.message.edit_reply_markup(reply_markup=kb)
        except TelegramBadRequest:
            pass
    await cb.answer(note)


@router.callback_query(F.data.startswith("au:"))
async def on_audio(
    cb: CallbackQuery, session: AsyncSession, audio_service: AudioDeliveryService
) -> None:
    nums = _ints(cb.data, 1)
    if nums is None or not isinstance(cb.message, Message):
        await cb.answer(formatting.STALE_BUTTON, show_alert=True)
        return
    try:
        audio = await audio_service.authorize(session, nums[0])
    except AudioNotAllowed as exc:
        await repo.incr_stat(session, "audio_denied")
        await cb.answer(f"🔒 Аудіо недоступне: {formatting.deny_text(exc.decision)}", show_alert=True)
        return
    await cb.answer("Надсилаю…")
    try:
        await deliver_audio(cb.bot, cb.message.chat.id, audio)
    except TelegramBadRequest:
        log.warning("Telegram не зміг отримати аудіо для треку %s", audio.track_id)
        await cb.message.answer(formatting.GENERIC_ERROR)
        return
    await repo.record_download(session, cb.from_user.id, audio.track_id, audio.license_snapshot)
    await repo.incr_stat(session, "audio_delivered")
