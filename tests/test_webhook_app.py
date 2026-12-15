"""Webhook-режим: /health, перевірка секретного токена, обробка апдейту (Telegram замінено записувачем)."""
from __future__ import annotations

import importlib
from datetime import datetime

import pytest
from aiohttp.test_utils import TestClient, TestServer
from aiogram import Bot
from aiogram.methods import SendMessage, SetWebhook

from bot import app as app_module
from bot import main as main_module
from tests.test_integration import CHAT, USER, RecordingSession

SECRET = "s3cret_Token-1"


@pytest.fixture
async def client(settings, session_factory, engine, monkeypatch):
    s = settings.model_copy(
        update={
            "mode": "webhook",
            "webhook_base_url": "https://bot.example.com",
            "webhook_secret": __import__("pydantic").SecretStr(SECRET),
        }
    )
    rec = RecordingSession()

    async def fake_build_app(st):
        from handlers import admin, callbacks, errors, search, start

        for mod in (errors, admin, start, callbacks, search):
            importlib.reload(mod)
        dp = app_module.build_dispatcher(st, session_factory, {})
        return app_module.App(bot=Bot("123456:TEST", session=rec), dp=dp, engine=engine, registry={})

    monkeypatch.setattr(main_module, "build_app", fake_build_app)
    web_app = await main_module.make_web_app(s)
    async with TestClient(TestServer(web_app)) as c:
        c.rec = rec  # type: ignore[attr-defined]
        yield c


def update_json(text: str) -> dict:
    return {
        "update_id": 1,
        "message": {
            "message_id": 1,
            "date": int(datetime.now().timestamp()),
            "chat": {"id": CHAT.id, "type": "private"},
            "from": {"id": USER.id, "is_bot": False, "first_name": "T"},
            "text": text,
            "entities": [{"type": "bot_command", "offset": 0, "length": len(text)}] if text.startswith("/") else [],
        },
    }


async def test_health_endpoint(client):
    resp = await client.get("/health")
    assert resp.status == 200 and await resp.json() == {"status": "ok"}


async def test_webhook_is_registered_on_startup_with_secret(client):
    sent = [r for r in client.rec.requests if isinstance(r, SetWebhook)]
    assert len(sent) == 1
    assert sent[0].url == "https://bot.example.com/webhook" and sent[0].secret_token == SECRET


async def test_webhook_rejects_wrong_or_missing_secret(client):
    for headers in ({}, {"X-Telegram-Bot-Api-Secret-Token": "wrong"}):
        resp = await client.post("/webhook", json=update_json("/start"), headers=headers)
        assert resp.status == 401
    assert not [r for r in client.rec.requests if isinstance(r, SendMessage)]


async def test_webhook_accepts_valid_update(client):
    resp = await client.post(
        "/webhook", json=update_json("/start"), headers={"X-Telegram-Bot-Api-Secret-Token": SECRET}
    )
    assert resp.status == 200
    # апдейт обробляється у фоні — трохи чекаємо
    import asyncio

    for _ in range(50):
        if [r for r in client.rec.requests if isinstance(r, SendMessage)]:
            break
        await asyncio.sleep(0.05)
    sent = [r for r in client.rec.requests if isinstance(r, SendMessage)]
    assert sent and "Привіт" in sent[0].text
