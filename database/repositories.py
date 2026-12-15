"""Робота з БД. Усі функції приймають AsyncSession; commit робить middleware."""
from __future__ import annotations

from collections.abc import Sequence
from datetime import date
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from database.base import utcnow
from database.models import (
    Download,
    Favorite,
    License,
    Source,
    Statistic,
    Track,
    User,
)
from music_sources.base import MusicSource, TrackCandidate
from services.text import make_dedupe_key


# ---------- users ----------
async def upsert_user(
    session: AsyncSession,
    user_id: int,
    username: str | None,
    first_name: str | None,
    language_code: str | None,
) -> tuple[User, bool]:
    user = await session.get(User, user_id)
    if user is None:
        user = User(
            id=user_id, username=username, first_name=first_name, language_code=language_code
        )
        session.add(user)
        await session.flush()
        return user, True
    user.username = username
    user.first_name = first_name
    user.language_code = language_code
    user.last_seen_at = utcnow()
    return user, False


# ---------- sources ----------
async def ensure_source(session: AsyncSession, src: MusicSource) -> Source:
    """Створює запис джерела, якщо немає. Прапорець enabled НЕ чіпає."""
    row = (await session.execute(select(Source).where(Source.name == src.name))).scalar_one_or_none()
    if row is None:
        row = Source(
            name=src.name,
            display_name=src.display_name,
            base_url=src.base_url,
            terms_url=src.terms_url,
            enabled=True,
        )
        session.add(row)
        await session.flush()
    return row


async def get_source_by_name(session: AsyncSession, name: str) -> Source | None:
    return (await session.execute(select(Source).where(Source.name == name))).scalar_one_or_none()


async def list_enabled_sources(session: AsyncSession) -> list[Source]:
    rows = await session.execute(select(Source).where(Source.enabled.is_(True)).order_by(Source.id))
    return list(rows.scalars())


async def set_source_enabled(session: AsyncSession, name: str, enabled: bool) -> bool:
    row = await get_source_by_name(session, name)
    if row is None:
        return False
    row.enabled = enabled
    await session.flush()
    return True


# ---------- tracks ----------
async def upsert_track(session: AsyncSession, source: Source, cand: TrackCandidate) -> Track:
    existing = await _find_track(session, source.id, cand.external_id)
    if existing is None:
        try:
            async with session.begin_nested():
                track = Track(
                    source_id=source.id,
                    external_id=cand.external_id,
                    title=cand.title,
                    artist=cand.artist,
                    album=cand.album,
                    duration_ms=cand.duration_ms,
                    cover_url=cand.cover_url,
                    source_url=cand.source_url,
                    audio_url=cand.audio_url,
                    dedupe_key=make_dedupe_key(cand.artist, cand.title),
                )
                session.add(track)
                await session.flush()
        except IntegrityError:  # паралельна вставка того ж треку
            existing = await _find_track(session, source.id, cand.external_id)
            if existing is None:
                raise
        else:
            _attach_license(session, track, cand)
            await session.flush()
            await session.refresh(track)
            return track

    track = existing
    # Зміна audio_url робить попередню перевірку ліцензії недійсною.
    if track.audio_url != cand.audio_url and track.license and track.license.verified_at:
        track.license.verified_at = None
        track.license.verified_by = None
    track.title = cand.title
    track.artist = cand.artist
    track.album = cand.album
    track.duration_ms = cand.duration_ms
    track.cover_url = cand.cover_url
    track.source_url = cand.source_url
    track.audio_url = cand.audio_url
    track.dedupe_key = make_dedupe_key(cand.artist, cand.title)
    track.updated_at = utcnow()
    if track.license is None:
        _attach_license(session, track, cand)
    await session.flush()
    await session.refresh(track)
    return track


def _attach_license(session: AsyncSession, track: Track, cand: TrackCandidate) -> None:
    """Заява джерела про ліцензію зберігається як НЕПІДТВЕРДЖЕНА."""
    if cand.license is None:
        return
    lic = cand.license
    session.add(
        License(
            track_id=track.id,
            spdx_id=lic.spdx_id,
            license_url=lic.license_url,
            rights_holder=lic.rights_holder,
            attribution_text=lic.attribution_text,
            allowed_uses=list(lic.allowed_uses),
            evidence_url=lic.evidence_url,
            evidence_snapshot=lic.evidence_snapshot,
            verified_at=None,
            verified_by=None,
        )
    )


async def _find_track(session: AsyncSession, source_id: int, external_id: str) -> Track | None:
    return (
        await session.execute(
            select(Track).where(Track.source_id == source_id, Track.external_id == external_id)
        )
    ).scalar_one_or_none()


async def get_tracks_ordered(session: AsyncSession, ids: Sequence[int]) -> list[Track]:
    if not ids:
        return []
    rows = (await session.execute(select(Track).where(Track.id.in_(list(ids))))).scalars()
    by_id = {t.id: t for t in rows}
    return [by_id[i] for i in ids if i in by_id]


def is_visible(track: Track) -> bool:
    return track.disabled_at is None and bool(track.source and track.source.enabled)


async def set_track_disabled(
    session: AsyncSession, track_id: int, reason: str | None
) -> bool:
    track = await session.get(Track, track_id)
    if track is None:
        return False
    track.disabled_at = utcnow()
    track.disabled_reason = (reason or "без причини")[:500]
    await session.flush()
    return True


async def set_track_enabled(session: AsyncSession, track_id: int) -> bool:
    track = await session.get(Track, track_id)
    if track is None:
        return False
    track.disabled_at = None
    track.disabled_reason = None
    await session.flush()
    return True


# ---------- favorites ----------
async def add_favorite(session: AsyncSession, user_id: int, track_id: int) -> bool:
    if await session.get(Favorite, (user_id, track_id)) is not None:
        return False
    session.add(Favorite(user_id=user_id, track_id=track_id))
    await session.flush()
    return True


async def remove_favorite(session: AsyncSession, user_id: int, track_id: int) -> bool:
    res = await session.execute(
        delete(Favorite).where(Favorite.user_id == user_id, Favorite.track_id == track_id)
    )
    return (res.rowcount or 0) > 0


async def is_favorite(session: AsyncSession, user_id: int, track_id: int) -> bool:
    return await session.get(Favorite, (user_id, track_id)) is not None


async def list_favorite_tracks(session: AsyncSession, user_id: int, limit: int = 20) -> list[Track]:
    ids = (
        await session.execute(
            select(Favorite.track_id)
            .where(Favorite.user_id == user_id)
            .order_by(Favorite.created_at.desc(), Favorite.track_id.desc())
            .limit(limit)
        )
    ).scalars()
    tracks = await get_tracks_ordered(session, list(ids))
    return [t for t in tracks if is_visible(t)]


# ---------- downloads / statistics ----------
async def record_download(
    session: AsyncSession, user_id: int, track_id: int, license_snapshot: dict[str, Any]
) -> None:
    session.add(Download(user_id=user_id, track_id=track_id, license_snapshot=license_snapshot))
    await session.flush()


async def incr_stat(session: AsyncSession, metric: str, amount: int = 1) -> None:
    today = date.today()
    for _ in range(2):
        row = (
            await session.execute(
                select(Statistic).where(Statistic.day == today, Statistic.metric == metric)
            )
        ).scalar_one_or_none()
        if row is not None:
            row.value += amount
            await session.flush()
            return
        try:
            async with session.begin_nested():
                session.add(Statistic(day=today, metric=metric, value=amount))
                await session.flush()
            return
        except IntegrityError:
            continue
