"""MusicBrainz — ЛИШЕ метадані (аудіо немає).

Умови (перевірено 15.12.2026, див. SOURCES.md):
- обов'язковий User-Agent «Назва/версія ( контакт )»;
- ≈ 1 запит/с з IP; перевищення → HTTP 503.

НЕ ПЕРЕВІРЕНО на живому API (мережа в середовищі розробки заблокована):
- формат Lucene-запиту та якість ранжування — перевірте першим реальним запуском.
"""
from __future__ import annotations

import asyncio
import re
import time
from typing import Any

import httpx

from config.settings import ConfigError, Settings
from music_sources.base import (
    MusicSource,
    SourceRateLimited,
    SourceUnavailable,
    TrackCandidate,
)

_LUCENE_SPECIAL = re.compile(r'([+\-&|!(){}\[\]^"~*?:\\/])')
_DASH_SPLIT = re.compile(r"\s+[-–—]\s+")


def escape_lucene(text: str) -> str:
    return _LUCENE_SPECIAL.sub(r"\\\1", text)


def build_query(user_query: str) -> str:
    """«Artist - Title» → точний запит; інакше шукаємо слова в назві/виконавці/релізі."""
    parts = _DASH_SPLIT.split(user_query, maxsplit=1)
    if len(parts) == 2 and parts[0].strip() and parts[1].strip():
        artist, title = (escape_lucene(p.strip()) for p in parts)
        return f'artist:"{artist}" AND recording:"{title}"'
    q = escape_lucene(user_query.strip())
    return f"recording:({q}) OR artist:({q}) OR release:({q})"


class _RateLimiter:
    """Не частіше одного запиту на `interval` секунд (в межах процесу)."""

    def __init__(self, interval: float) -> None:
        self._interval = interval
        self._lock = asyncio.Lock()
        self._last = 0.0

    async def wait(self) -> None:
        async with self._lock:
            delay = self._last + self._interval - time.monotonic()
            if delay > 0:
                await asyncio.sleep(delay)
            self._last = time.monotonic()


class MusicBrainzSource(MusicSource):
    name = "musicbrainz"
    display_name = "MusicBrainz"
    base_url = "https://musicbrainz.org"
    terms_url = "https://musicbrainz.org/doc/MusicBrainz_API/Rate_Limiting"

    API = "https://musicbrainz.org/ws/2"

    def __init__(
        self,
        settings: Settings,
        client: httpx.AsyncClient | None = None,
        min_interval: float = 1.1,
        retries: int = 2,
        backoff: float = 1.5,
    ) -> None:
        self._settings = settings
        self._client = client
        self._owns_client = client is None
        self._limiter = _RateLimiter(min_interval)
        self._retries = retries
        self._backoff = backoff

    def _http(self) -> httpx.AsyncClient:
        if not self._settings.mb_contact.strip():
            raise ConfigError("MB_CONTACT не заданий — MusicBrainz вимагає контакт у User-Agent")
        if self._client is None:
            self._client = httpx.AsyncClient(timeout=10.0)
        return self._client

    async def search(self, query: str, limit: int = 25, offset: int = 0) -> list[TrackCandidate]:
        client = self._http()
        params = {
            "query": build_query(query),
            "fmt": "json",
            "limit": str(min(max(limit, 1), 100)),
            "offset": str(max(offset, 0)),
        }
        headers = {"User-Agent": self._settings.user_agent, "Accept": "application/json"}

        last_error: Exception | None = None
        for attempt in range(self._retries + 1):
            await self._limiter.wait()
            try:
                resp = await client.get(f"{self.API}/recording", params=params, headers=headers)
            except httpx.HTTPError as exc:
                last_error = exc
                await asyncio.sleep(self._backoff * (attempt + 1))
                continue
            if resp.status_code == 503:
                last_error = SourceRateLimited("MusicBrainz: HTTP 503 (ліміт запитів)")
                await asyncio.sleep(self._backoff * (attempt + 1))
                continue
            if resp.status_code != 200:
                raise SourceUnavailable(f"MusicBrainz: HTTP {resp.status_code}")
            return self._parse(resp)
        if isinstance(last_error, SourceRateLimited):
            raise last_error
        raise SourceUnavailable(f"MusicBrainz недоступний: {last_error}")

    def _parse(self, resp: httpx.Response) -> list[TrackCandidate]:
        try:
            data: Any = resp.json()
            if not isinstance(data, dict):
                raise TypeError("response is not an object")
            recordings = data.get("recordings", [])
            if not isinstance(recordings, list):
                raise TypeError("recordings is not a list")
        except (ValueError, TypeError) as exc:
            raise SourceUnavailable(f"MusicBrainz: некоректна відповідь ({exc})") from exc

        out: list[TrackCandidate] = []
        for rec in recordings:
            try:
                rec_id = str(rec["id"])
                title = str(rec["title"]).strip()
            except (KeyError, TypeError):
                continue
            artist = self._artist_name(rec.get("artist-credit"))
            if not title or not artist:
                continue
            release = None
            releases = rec.get("releases") or []
            if releases and isinstance(releases[0], dict):
                release = releases[0]
            album = release.get("title") if release else None
            cover = None
            if self._settings.enable_covers and release and release.get("id"):
                cover = f"https://coverartarchive.org/release/{release['id']}/front-250"
            length = rec.get("length")
            out.append(
                TrackCandidate(
                    external_id=rec_id,
                    title=title,
                    artist=artist,
                    album=album,
                    duration_ms=length if isinstance(length, int) else None,
                    cover_url=cover,
                    source_url=f"{self.base_url}/recording/{rec_id}",
                    audio_url=None,  # MusicBrainz аудіо не дає
                    license=None,
                )
            )
        return out

    @staticmethod
    def _artist_name(credit: Any) -> str:
        if not isinstance(credit, list):
            return ""
        parts: list[str] = []
        for item in credit:
            if not isinstance(item, dict):
                continue
            name = item.get("name") or (item.get("artist") or {}).get("name") or ""
            parts.append(f"{name}{item.get('joinphrase', '')}")
        return "".join(parts).strip()

    async def aclose(self) -> None:
        if self._client is not None and self._owns_client:
            await self._client.aclose()
