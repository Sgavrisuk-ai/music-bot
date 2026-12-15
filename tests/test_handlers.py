"""Хендлери на мок-боті: головне — жодного send_audio без дозволу."""
from __future__ import annotations

from datetime import datetime
from unittest.mock import AsyncMock

import pytest
from aiogram.filters import CommandObject
from aiogram.types import CallbackQuery, Chat, Message, User

from database import repositories as repo
from database.models import Download
from handlers import admin, callbacks, start
from handlers.admin import IsAdmin
from keyboards.results import results_keyboard, track_keyboard
from services import formatting
from services.licensing import AudioDeliveryService, LicensePolicy
from services.listen_links import build_listen_links
from services.search import PageData
from sqlalchemy import select
from tests.factories import make_licensed_track


def make_cb(bot, data: str, user_id: int = 5) -> CallbackQuery:
    msg = Message(message_id=1, date=datetime.now(), chat=Chat(id=77, type="private")).as_(bot)
    return CallbackQuery(
        id="cb1",
        from_user=User(id=user_id, is_bot=False, first_name="T"),
        chat_instance="ci",
        data=data,
        message=msg,
    ).as_(bot)


def alert_texts(bot) -> list[str]:
    out = []
    for call in bot.await_args_list:
        method = call.args[0] if call.args else None
        if getattr(method, "show_alert", None):
            out.append(method.text)
    return out


@pytest.fixture
def bot():
    return AsyncMock()


@pytest.fixture
def svc():
    return AudioDeliveryService(LicensePolicy())


async def test_audio_denied_for_unverified_track_never_sends(session, bot, svc):
    track = await make_licensed_track(session, verified=False)
    await callbacks.on_audio(make_cb(bot, f"au:{track.id}"), session=session, audio_service=svc)
    bot.send_audio.assert_not_called()
    assert any("Аудіо недоступне" in t for t in alert_texts(bot))
    assert (await session.execute(select(Download))).first() is None


@pytest.mark.parametrize("data", ["au:abc", "au:", "au:1:2", "au:-", "au:999999"])
async def test_audio_with_garbage_or_unknown_id_never_sends(session, bot, svc, data):
    await callbacks.on_audio(make_cb(bot, data), session=session, audio_service=svc)
    bot.send_audio.assert_not_called()


async def test_audio_for_track_without_license_never_sends(session, bot, svc):
    track = await make_licensed_track(session, no_license=True)
    await callbacks.on_audio(make_cb(bot, f"au:{track.id}"), session=session, audio_service=svc)
    bot.send_audio.assert_not_called()


async def test_audio_sent_and_logged_when_fully_licensed(session, bot, svc):
    await repo.upsert_user(session, 5, "u", "U", "uk")
    track = await make_licensed_track(session)
    await callbacks.on_audio(make_cb(bot, f"au:{track.id}", user_id=5), session=session, audio_service=svc)
    bot.send_audio.assert_awaited_once()
    kwargs = bot.send_audio.await_args.kwargs
    assert kwargs["audio"] == "https://example.org/a.mp3" and kwargs["chat_id"] == 77
    assert "CC BY 4.0" in kwargs["caption"]
    dl = (await session.execute(select(Download))).scalar_one()
    assert dl.track_id == track.id and dl.license_snapshot["spdx_id"] == "CC-BY-4.0"


async def test_stale_callbacks_do_not_crash(session, bot, svc, settings):
    for data in ["tr:x:y:z", "tr:1:2", "fv:1", "pg:1", "tr:424242:0:0"]:
        cb = make_cb(bot, data)
        if data.startswith("tr"):
            await callbacks.on_track(cb, session=session, audio_service=svc, settings=settings)
        elif data.startswith("fv"):
            await callbacks.on_favorite(cb, session=session, audio_service=svc, settings=settings)
    assert alert_texts(bot)  # користувач бачить «кнопка застаріла»


async def test_track_card_has_listen_links_and_no_audio_button_when_unlicensed(session, svc, settings):
    track = await make_licensed_track(session, verified=False)
    decision = await svc.preview(session, track.id)
    links = build_listen_links(track.artist, track.title, settings.listen_service_list)
    kb = track_keyboard(track, decision, links, 3, 0, False)
    buttons = [b for row in kb.inline_keyboard for b in row]
    assert not any((b.callback_data or "").startswith("au:") for b in buttons)
    assert sum(1 for b in buttons if b.url) == 4
    assert "🔒" in formatting.format_track_card(track, decision)


async def test_track_card_has_audio_button_when_licensed(session, svc, settings):
    track = await make_licensed_track(session)
    decision = await svc.preview(session, track.id)
    kb = track_keyboard(track, decision, [], 0, 0, True)
    buttons = [b for row in kb.inline_keyboard for b in row]
    assert any(b.callback_data == f"au:{track.id}" for b in buttons)
    assert not any((b.callback_data or "").startswith("pg:") for b in buttons)  # search_id=0 → без «назад»


async def test_keyboards_callback_data_fits_telegram_limit(session):
    track = await make_licensed_track(session)
    page = PageData(search_id=10**9, query="q", page=99, pages=100, total=500, tracks=[track])
    kb = results_keyboard(page, 5)
    for row in kb.inline_keyboard:
        for b in row:
            assert len((b.callback_data or "").encode()) <= 64


async def test_result_text_escapes_html(session):
    track = await make_licensed_track(session, title="<b>Evil</b> & <script>", artist="A<i>")
    page = PageData(search_id=1, query="<q>", page=0, pages=1, total=1, tracks=[track])
    text = formatting.format_results_text(page)
    assert "<script>" not in text and "&lt;script&gt;" in text and "&lt;q&gt;" in text


async def test_start_and_help_answer():
    for fn, expected in [(start.cmd_start, "Привіт"), (start.cmd_help, "Як користуватись")]:
        msg = AsyncMock()
        await fn(msg)
        assert expected in msg.answer.await_args.args[0]


async def test_empty_favorites_message(session):
    msg = AsyncMock()
    msg.from_user = User(id=9, is_bot=False, first_name="x")
    await start.cmd_favorites(msg, session=session)
    msg.answer.assert_awaited_once_with(formatting.NO_FAVORITES)


async def test_admin_filter_and_takedown(session, settings):
    s = settings.model_copy(update={"admin_ids": "42, 43,abc"})
    assert s.admin_id_set == {42, 43}
    admin_msg, user_msg = AsyncMock(), AsyncMock()
    admin_msg.from_user = User(id=42, is_bot=False, first_name="a")
    user_msg.from_user = User(id=7, is_bot=False, first_name="u")
    assert await IsAdmin()(admin_msg, s) is True
    assert await IsAdmin()(user_msg, s) is False

    track = await make_licensed_track(session)
    await admin.disable_track(admin_msg, CommandObject(command="disable_track", args=f"{track.id} скарга"), session)
    await session.refresh(track)
    assert track.disabled_at is not None and track.disabled_reason == "скарга"
    await admin.enable_track(admin_msg, CommandObject(command="enable_track", args=str(track.id)), session)
    await session.refresh(track)
    assert track.disabled_at is None
    await admin.disable_source(admin_msg, CommandObject(command="disable_source", args="testsrc"), session)
    await session.refresh(track.source)
    assert track.source.enabled is False
    await admin.disable_track(admin_msg, CommandObject(command="disable_track", args="abc"), session)
    assert "Використання" in admin_msg.answer.await_args.args[0]
