"""Точка входу: python -m bot.main  (режим задає змінна MODE=polling|webhook)."""
from __future__ import annotations

import asyncio
import logging

from aiohttp import web
from aiogram.webhook.aiohttp_server import SimpleRequestHandler, setup_application

from bot.app import App, build_app
from config.settings import ConfigError, Settings, get_settings

log = logging.getLogger("bot")


async def run_polling(settings: Settings) -> None:
    app = await build_app(settings)
    try:
        await app.bot.delete_webhook(drop_pending_updates=False)
        log.info("Запуск у режимі polling")
        await app.dp.start_polling(
            app.bot, allowed_updates=app.dp.resolve_used_update_types()
        )
    finally:
        await app.close()


async def make_web_app(settings: Settings) -> web.Application:
    app: App = await build_app(settings)
    secret = settings.webhook_secret.get_secret_value()
    url = settings.webhook_base_url.rstrip("/") + settings.webhook_path

    async def health(_: web.Request) -> web.Response:
        return web.json_response({"status": "ok"})

    async def on_startup(bot) -> None:  # type: ignore[no-untyped-def]
        await bot.set_webhook(
            url=url,
            secret_token=secret,
            allowed_updates=app.dp.resolve_used_update_types(),
        )
        log.info("Webhook встановлено: %s", url)

    async def on_cleanup(_: web.Application) -> None:
        await app.close()

    web_app = web.Application()
    web_app.router.add_get("/health", health)
    SimpleRequestHandler(dispatcher=app.dp, bot=app.bot, secret_token=secret).register(
        web_app, path=settings.webhook_path
    )
    app.dp.startup.register(on_startup)
    setup_application(web_app, app.dp, bot=app.bot)
    web_app.on_cleanup.append(on_cleanup)
    return web_app


def main() -> None:
    settings = get_settings()
    logging.basicConfig(
        level=settings.log_level.upper(),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    try:
        settings.validate_for_runtime()
    except ConfigError as exc:
        raise SystemExit(f"Помилка конфігурації: {exc}") from exc

    if settings.mode == "webhook":
        web.run_app(make_web_app(settings), host=settings.host, port=settings.port)
    else:
        asyncio.run(run_polling(settings))


if __name__ == "__main__":
    main()
