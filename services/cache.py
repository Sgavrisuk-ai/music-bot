"""Кеш пошуку. Зараз — у PostgreSQL; для росту замініть реалізацію на Redis."""
from __future__ import annotations

import hashlib
from datetime import timedelta
from typing import Any, Protocol

from sqlalchemy.ext.asyncio import AsyncSession

from database.base import as_utc, utcnow
from database.models import SearchCache


def make_cache_key(query_norm: str, source_names: list[str], limit: int) -> str:
    raw = f"{query_norm}|{','.join(sorted(source_names))}|{limit}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


class SearchCacheBackend(Protocol):
    async def get(self, session: AsyncSession, key: str) -> dict[str, Any] | None: ...

    async def set(
        self, session: AsyncSession, key: str, payload: dict[str, Any], ttl_seconds: int
    ) -> None: ...


class DbSearchCache:
    async def get(self, session: AsyncSession, key: str) -> dict[str, Any] | None:
        row = await session.get(SearchCache, key)
        if row is None:
            return None
        expires = as_utc(row.expires_at)
        if expires is None or expires <= utcnow():
            return None
        return dict(row.payload)

    async def set(
        self, session: AsyncSession, key: str, payload: dict[str, Any], ttl_seconds: int
    ) -> None:
        expires = utcnow() + timedelta(seconds=ttl_seconds)
        row = await session.get(SearchCache, key)
        if row is None:
            session.add(SearchCache(key=key, payload=payload, expires_at=expires))
        else:
            row.payload = payload
            row.expires_at = expires
        await session.flush()
