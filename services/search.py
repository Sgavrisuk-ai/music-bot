from __future__ import annotations

import asyncio
import logging
import math
from dataclasses import dataclass, field
from typing import Literal

from sqlalchemy.ext.asyncio import AsyncSession

from config.settings import Settings
from database import repositories as repo
from database.models import Search, Track
from music_sources.base import MusicSource, SourceError
from services.cache import SearchCacheBackend, make_cache_key
from services.text import clean_query, normalize_query

log = logging.getLogger(__name__)

MIN_QUERY_LEN = 2


@dataclass
class SearchOutcome:
    status: Literal["ok", "empty", "error", "too_short"]
    search_id: int | None = None
    total: int = 0
    from_cache: bool = False
    message: str = ""


@dataclass
class PageData:
    search_id: int
    query: str
    page: int  # з нуля
    pages: int
    total: int
    tracks: list[Track] = field(default_factory=list)


class SearchService:
    def __init__(
        self,
        settings: Settings,
        registry: dict[str, MusicSource],
        cache: SearchCacheBackend,
    ) -> None:
        self.settings = settings
        self.registry = registry
        self.cache = cache

    async def search(self, session: AsyncSession, user_id: int, raw_query: str) -> SearchOutcome:
        query = clean_query(raw_query)
        if len(query) < MIN_QUERY_LEN:
            return SearchOutcome("too_short")
        norm = normalize_query(query)

        sources = [s for s in await repo.list_enabled_sources(session) if s.name in self.registry]
        if not sources:
            return SearchOutcome("error", message="no_sources")

        key = make_cache_key(norm, [s.name for s in sources], self.settings.max_results)
        cached = await self.cache.get(session, key)
        from_cache = cached is not None
        track_ids: list[int]

        if cached is not None:
            track_ids = [int(i) for i in cached.get("track_ids", [])]
            await repo.incr_stat(session, "cache_hits")
        else:
            track_ids = []
            failures = 0
            for src in sources:
                try:
                    candidates = await asyncio.wait_for(
                        self.registry[src.name].search(query, limit=self.settings.max_results),
                        timeout=self.settings.source_timeout_seconds,
                    )
                except (SourceError, TimeoutError) as exc:
                    failures += 1
                    log.warning("Джерело %s не відповіло: %s", src.name, exc)
                    continue
                for cand in candidates:
                    track = await repo.upsert_track(session, src, cand)
                    if track.id not in track_ids:
                        track_ids.append(track.id)
            if failures == len(sources):
                await repo.incr_stat(session, "source_errors")
                return SearchOutcome("error", message="sources_failed")
            if failures == 0:  # часткові результати не кешуємо
                await self.cache.set(
                    session, key, {"track_ids": track_ids}, self.settings.cache_ttl_seconds
                )

        visible = [t for t in await repo.get_tracks_ordered(session, track_ids) if repo.is_visible(t)]
        row = Search(
            user_id=user_id,
            query=query,
            query_norm=norm,
            results_count=len(visible),
            cache_hit=from_cache,
            track_ids=[t.id for t in visible],
        )
        session.add(row)
        await session.flush()
        await repo.incr_stat(session, "searches")
        if not visible:
            await repo.incr_stat(session, "empty_results")
            return SearchOutcome("empty", search_id=row.id, total=0, from_cache=from_cache)
        return SearchOutcome("ok", search_id=row.id, total=len(visible), from_cache=from_cache)

    async def get_page(
        self, session: AsyncSession, search_id: int, user_id: int, page: int
    ) -> PageData | None:
        row = await session.get(Search, search_id)
        if row is None or row.user_id != user_id:
            return None
        tracks = [
            t for t in await repo.get_tracks_ordered(session, [int(i) for i in row.track_ids])
            if repo.is_visible(t)  # скарги правовласників діють одразу
        ]
        size = self.settings.page_size
        pages = max(1, math.ceil(len(tracks) / size))
        page = min(max(page, 0), pages - 1)
        return PageData(
            search_id=row.id,
            query=row.query,
            page=page,
            pages=pages,
            total=len(tracks),
            tracks=tracks[page * size : (page + 1) * size],
        )
