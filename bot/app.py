"""Збірка застосунку: БД, джерела, сервіси, Dispatcher."""
from __future__ import annotations

from dataclasses import dataclass

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from config.settings import Settings
from database import repositories as repo
from database.session import create_engine, create_session_factory
from handlers import admin, callbacks, errors, search, start
from middleware.db import DbSessionMiddleware, UserMiddleware
from middleware.throttle import ThrottleMiddleware
from music_sources.base import MusicSource
from music_sources.registry import build_registry
from services.cache import DbSearchCache
from services.licensing import AudioDeliveryService, LicensePolicy
from services.search import SearchService


@dataclass
class App:
    bot: Bot
    dp: Dispatcher
    engine: AsyncEngine
    registry: dict[str, MusicSource]

    async def close(self) -> None:
        for src in self.registry.values():
            await src.aclose()
        await self.bot.session.close()
        await self.engine.dispose()


def build_dispatcher(
    settings: Settings,
    session_factory: async_sessionmaker[AsyncSession],
    registry: dict[str, MusicSource],
) -> Dispatcher:
    # Увага: роутери в handlers/* — модульні об'єкти aiogram і прикріплюються лише до одного
    # Dispatcher. Викликайте цю функцію один раз на процес (тести перезавантажують модулі).
    dp = Dispatcher(
        settings=settings,
        search_service=SearchService(settings, registry, DbSearchCache()),
        audio_service=AudioDeliveryService(LicensePolicy.from_settings(settings)),
    )
    dp.update.outer_middleware(DbSessionMiddleware(session_factory))
    dp.update.outer_middleware(UserMiddleware())
    dp.message.outer_middleware(ThrottleMiddleware(settings.throttle_seconds))
    dp.callback_query.outer_middleware(ThrottleMiddleware(min(settings.throttle_seconds, 0.3)))

    dp.include_router(errors.router)
    dp.include_router(admin.router)
    dp.include_router(start.router)
    dp.include_router(callbacks.router)
    dp.include_router(search.router)  # останнім: ловить будь-який текст
    return dp


async def build_app(settings: Settings) -> App:
    engine = create_engine(settings)
    factory = create_session_factory(engine)
    registry = build_registry(settings)

    async with factory() as session:  # таблиця sources має існувати (alembic upgrade head)
        for src in registry.values():
            await repo.ensure_source(session, src)
        await session.commit()

    bot = Bot(
        token=settings.bot_token.get_secret_value(),
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )
    dp = build_dispatcher(settings, factory, registry)
    return App(bot=bot, dp=dp, engine=engine, registry=registry)
