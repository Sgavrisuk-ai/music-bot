"""Спільний інтерфейс джерела музики.

Нове джерело = новий клас-спадкоємець MusicSource + реєстрація в registry.py.
Хендлери й сервіс пошуку про конкретні джерела нічого не знають.

ВАЖЛИВО: LicenseInfo, яку повертає джерело, — це лише ЗАЯВА джерела.
Вона зберігається як НЕПІДТВЕРДЖЕНА; аудіо віддається лише після ручного підтвердження.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field


class SourceError(Exception):
    """Базова помилка джерела."""


class SourceUnavailable(SourceError):
    """Джерело недоступне або повернуло неочікувану відповідь."""


class SourceRateLimited(SourceError):
    """Джерело просить зменшити частоту запитів."""


@dataclass(frozen=True)
class LicenseInfo:
    spdx_id: str
    license_url: str | None = None
    rights_holder: str | None = None
    attribution_text: str | None = None
    evidence_url: str | None = None
    evidence_snapshot: str | None = None
    allowed_uses: tuple[str, ...] = field(default_factory=tuple)


@dataclass(frozen=True)
class TrackCandidate:
    external_id: str
    title: str
    artist: str
    album: str | None = None
    duration_ms: int | None = None
    cover_url: str | None = None
    source_url: str | None = None
    audio_url: str | None = None
    license: LicenseInfo | None = None


class MusicSource(ABC):
    name: str
    display_name: str
    base_url: str
    terms_url: str

    @abstractmethod
    async def search(self, query: str, limit: int = 25, offset: int = 0) -> list[TrackCandidate]:
        """Повертає кандидатів. Кидає SourceError при збоях."""

    async def aclose(self) -> None:  # pragma: no cover - за замовчуванням нічого закривати
        return None
