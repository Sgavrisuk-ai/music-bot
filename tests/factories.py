from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from database.models import License, Source, Track
from services.text import make_dedupe_key

GOOD_LICENSE: dict[str, Any] = dict(
    spdx_id="CC-BY-4.0",
    license_url="https://creativecommons.org/licenses/by/4.0/",
    rights_holder="Test Artist",
    attribution_text="© Test Artist, CC BY 4.0",
    allowed_uses=["distribute"],
    evidence_url="https://example.org/proof",
    evidence_snapshot="Сторінка джерела: ліцензовано CC BY 4.0",
    verified_by="admin",
)


async def make_source(session: AsyncSession, name: str = "testsrc", enabled: bool = True) -> Source:
    existing = (await session.execute(select(Source).where(Source.name == name))).scalar_one_or_none()
    if existing is not None:
        return existing
    src = Source(name=name, display_name=name.title(), enabled=enabled)
    session.add(src)
    await session.flush()
    return src


async def make_licensed_track(
    session: AsyncSession,
    *,
    source: Source | None = None,
    license_overrides: dict[str, Any] | None = None,
    verified: bool = True,
    no_license: bool = False,
    **track_overrides: Any,
) -> Track:
    """За замовчуванням — трек, якому дозволено віддавати аудіо. Окремі умови ламаються параметрами."""
    source = source or await make_source(session)
    fields: dict[str, Any] = dict(
        external_id="ext-1",
        title="Song",
        artist="Test Artist",
        audio_url="https://example.org/a.mp3",
    )
    fields.update(track_overrides)
    track = Track(
        source_id=source.id,
        dedupe_key=make_dedupe_key(fields["artist"], fields["title"]),
        **fields,
    )
    session.add(track)
    await session.flush()
    if not no_license:
        lic_fields = {**GOOD_LICENSE, **(license_overrides or {})}
        session.add(
            License(
                track_id=track.id,
                verified_at=datetime.now(UTC) if verified else None,
                **lic_fields,
            )
        )
        await session.flush()
    await session.refresh(track)  # підтягує source і license (як це робить реальний запит)
    return track
