"""Наскрізний тест: справжній Dispatcher + middleware + хендлери + SQLite, Telegram замінено записувачем."""
from __future__ import annotations

import importlib
from datetime import datetime
from typing import Any

import pytest
from aiogram import Bot
from aiogram.client.session.base import BaseSession
from aiogram.methods import (
    AnswerCallbackQuery,
    EditMessageReplyMarkup,
    EditMessageText,
    GetMe,
    SendAudio,
    SendMessage,
    SendPhoto,
)
from aiogram.types import CallbackQuery, Chat, Message, Update, User

from bot.app import build_dispatcher
from database import repositories as repo
from handlers import admin, callbacks, errors, search, start
from tests.factories import make_licensed_track
from tests.test_search_service import FakeSource, cands

ME = User(id=1, is_bot=True, first_name="Bot", username="test_bot")
USER = User(id=5, is_bot=False, first_name="Tester", username="tester", language_code="uk")
CHAT = Chat(id=77, type="private")


class RecordingSession(BaseSession):
    def __init__(self) -> None:
        super().__init__()
        self.requests: list[Any] = []

    async def close(self) -> None:
        return None

    async def stream_content(self, *a, **k):  # pragma: no cover
        raise NotImplementedError

    async def make_request(self, bot, method, timeout=None):
        self.requests.append(method)
        if isinstance(method, GetMe):
            return ME
        if isinstance(method, (SendMessage, EditMessageText, SendPhoto, SendAudio)):
            text = getattr(method, "text", None) or "ok"
            return Message(message_id=len(self.requests) + 100, date=datetime.now(), chat=CHAT, text=text)
        return True

    def of(self, kind):
        return [r for r in self.requests if isinstance(r, kind)]


@pytest.fixture
def rec() -> RecordingSession:
    return RecordingSession()


@pytest.fixture
def bot(rec) -> Bot:
    return Bot(token="123456:TEST", session=rec)


@pytest.fixture
async def dp(settings, session_factory):
    src = FakeSource(results=cands(7))
    async with session_factory() as s:
        await repo.ensure_source(s, src)
        await s.commit()
    # Роутери aiogram — модульні синглтони й прикріплюються до одного Dispatcher.
    # У проді Dispatcher будується один раз; для тестів перезавантажуємо модулі хендлерів.
    for mod in (errors, admin, start, callbacks, search):
        importlib.reload(mod)
    dispatcher = build_dispatcher(settings, session_factory, {src.name: src})
    dispatcher.fake_source = src  # type: ignore[attr-defined]
    return dispatcher


_ids = iter(range(1, 10_000))


def msg_update(text: str) -> Update:
    return Update(
        update_id=next(_ids),
        message=Message(message_id=next(_ids), date=datetime.now(), chat=CHAT, from_user=USER, text=text),
    )


def cb_update(data: str, bot: Bot) -> Update:
    message = Message(message_id=next(_ids), date=datetime.now(), chat=CHAT, text="x")
    return Update(
        update_id=next(_ids),
        callback_query=CallbackQuery(
            id=str(next(_ids)), from_user=USER, chat_instance="c", data=data, message=message
        ),
    )


def first_callback_data(markup, prefix: str) -> str:
    for row in markup.inline_keyboard:
        for b in row:
            if (b.callback_data or "").startswith(prefix):
                return b.callback_data
    raise AssertionError(f"кнопки {prefix}* немає")


async def test_start_command_shows_menu(dp, bot, rec):
    await dp.feed_update(bot, msg_update("/start"))
    sent = rec.of(SendMessage)
    assert len(sent) == 1 and "Привіт" in sent[0].text and sent[0].reply_markup is not None


async def test_plain_text_search_pagination_and_card(dp, bot, rec):
    await dp.feed_update(bot, msg_update("Artist Song"))
    results = rec.of(SendMessage)[-1]
    assert "Знайдено: 7" in results.text and "сторінка 1/2" in results.text
    assert len([b for r in results.reply_markup.inline_keyboard for b in r if b.callback_data.startswith("tr:")]) == 5

    # наступна сторінка
    await dp.feed_update(bot, cb_update(first_callback_data(results.reply_markup, "pg:"), bot))
    edited = rec.of(EditMessageText)[-1]
    assert "сторінка 2/2" in edited.text

    # відкрити картку треку — аудіо недоступне, є лише посилання «Слухати на…»
    await dp.feed_update(bot, cb_update(first_callback_data(results.reply_markup, "tr:"), bot))
    card = rec.of(EditMessageText)[-1]
    assert "🔒" in card.text
    buttons = [b for r in card.reply_markup.inline_keyboard for b in r]
    assert any(b.url for b in buttons) and not any((b.callback_data or "").startswith("au:") for b in buttons)

    # навіть якщо хтось підробить callback «au:» — аудіо не піде
    track_id = first_callback_data(card.reply_markup, "fv:").split(":")[1]
    await dp.feed_update(bot, cb_update(f"au:{track_id}", bot))
    assert rec.of(SendAudio) == []
    assert any(r.show_alert for r in rec.of(AnswerCallbackQuery))


async def test_licensed_track_audio_flow_end_to_end(dp, bot, rec, session_factory):
    async with session_factory() as s:
        track = await make_licensed_track(s, external_id="lic-1")
        await s.commit()
    await dp.feed_update(bot, cb_update(f"tr:{track.id}:0:0", bot))
    card = rec.of(EditMessageText)[-1]
    assert "✅" in card.text
    await dp.feed_update(bot, cb_update(first_callback_data(card.reply_markup, "au:"), bot))
    audio = rec.of(SendAudio)
    assert len(audio) == 1 and audio[0].audio == "https://example.org/a.mp3"

    # скарга правовласника → одразу заборонено
    async with session_factory() as s:
        await repo.set_track_disabled(s, track.id, "скарга")
        await s.commit()
    await dp.feed_update(bot, cb_update(f"au:{track.id}", bot))
    assert len(rec.of(SendAudio)) == 1  # нових відправок немає


async def test_empty_result_and_too_short(dp, bot, rec):
    dp.fake_source.results = []
    await dp.feed_update(bot, msg_update("zzzz nothing"))
    assert "Нічого не знайшлося" in rec.of(SendMessage)[-1].text
    await dp.feed_update(bot, msg_update("a"))
    assert "хоча б 2 символи" in rec.of(SendMessage)[-1].text


async def test_source_down_shows_friendly_error(dp, bot, rec):
    from music_sources.base import SourceUnavailable

    dp.fake_source.error = SourceUnavailable("boom")
    await dp.feed_update(bot, msg_update("queen"))
    assert "не відповідає" in rec.of(SendMessage)[-1].text


async def test_unexpected_exception_is_reported_not_crashed(dp, bot, rec):
    dp.fake_source.error = RuntimeError("bug")  # не SourceError — непередбачена помилка
    await dp.feed_update(bot, msg_update("queen"))
    assert "Щось пішло не так" in rec.of(SendMessage)[-1].text


async def test_search_command_without_args_and_favorites(dp, bot, rec):
    await dp.feed_update(bot, msg_update("/search"))
    assert "Додайте запит" in rec.of(SendMessage)[-1].text
    await dp.feed_update(bot, msg_update("/search Artist Song"))
    results = rec.of(SendMessage)[-1]
    tr = first_callback_data(results.reply_markup, "tr:")
    await dp.feed_update(bot, cb_update(tr, bot))
    card = rec.of(EditMessageText)[-1]
    await dp.feed_update(bot, cb_update(first_callback_data(card.reply_markup, "fv:"), bot))
    assert rec.of(EditMessageReplyMarkup)
    await dp.feed_update(bot, msg_update("⭐ Обране"))
    assert "Обране" in rec.of(SendMessage)[-1].text and "(1)" in rec.of(SendMessage)[-1].text


async def test_non_admin_cannot_disable(dp, bot, rec, session_factory):
    async with session_factory() as s:
        track = await make_licensed_track(s, external_id="adm-1")
        await s.commit()
    await dp.feed_update(bot, msg_update(f"/disable_track {track.id} spam"))
    async with session_factory() as s:
        from database.models import Track

        assert (await s.get(Track, track.id)).disabled_at is None


async def test_blocked_user_is_ignored(dp, bot, rec, session_factory):
    async with session_factory() as s:
        user, _ = await repo.upsert_user(s, USER.id, "t", "T", "uk")
        user.is_blocked = True
        await s.commit()
    await dp.feed_update(bot, msg_update("/start"))
    assert rec.of(SendMessage) == []
