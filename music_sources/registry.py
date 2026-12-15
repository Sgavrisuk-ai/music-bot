from __future__ import annotations

from config.settings import Settings
from music_sources.base import MusicSource
from music_sources.musicbrainz import MusicBrainzSource


def build_registry(settings: Settings) -> dict[str, MusicSource]:
    """Єдине місце, де підключаються джерела. Нове джерело додається тут."""
    sources: list[MusicSource] = [MusicBrainzSource(settings)]
    return {s.name: s for s in sources}
