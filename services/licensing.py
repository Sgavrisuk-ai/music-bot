"""Ліцензійна «воротниця». Єдиний шлях до аудіо — AudioDeliveryService.authorize().

Принцип: невідомий статус прав = ЗАБОРОНЕНО.
AuthorizedAudio неможливо створити поза цим модулем (приватний токен), а
services/delivery.py приймає лише його.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from enum import Enum
from html import escape
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from config.settings import Settings
from database.base import utcnow
from database.models import License, Track


class DenyReason(str, Enum):
    TRACK_NOT_FOUND = "track_not_found"
    TRACK_DISABLED = "track_disabled"
    SOURCE_DISABLED = "source_disabled"
    NO_LICENSE = "no_license"
    LICENSE_UNVERIFIED = "license_unverified"
    NO_EVIDENCE = "no_evidence"
    LICENSE_NOT_ALLOWED = "license_not_allowed"
    ATTRIBUTION_MISSING = "attribution_missing"
    USE_NOT_PERMITTED = "use_not_permitted"
    NO_AUDIO_URL = "no_audio_url"


@dataclass(frozen=True)
class Decision:
    allowed: bool
    reason: DenyReason | None = None
    detail: str = ""


@dataclass(frozen=True)
class Verdict:
    allowed: bool
    needs_attribution: bool
    detail: str = ""


_FREE_CODES = {"CC0-1.0", "PUBLIC-DOMAIN", "PDM-1.0"}
_CC_RE = re.compile(r"^CC-BY(?P<nc>-NC)?(?P<x>-SA|-ND)?-\d\.\d$")


@dataclass(frozen=True)
class LicensePolicy:
    allow_share_alike: bool = False
    allow_noncommercial: bool = False
    allow_no_derivatives: bool = False

    @classmethod
    def from_settings(cls, settings: Settings) -> LicensePolicy:
        return cls(
            allow_share_alike=settings.allow_share_alike,
            allow_noncommercial=settings.allow_noncommercial,
            allow_no_derivatives=settings.allow_no_derivatives,
        )

    def classify(self, spdx_id: str | None) -> Verdict:
        code = (spdx_id or "").strip().upper()
        if code in _FREE_CODES:
            return Verdict(True, False)
        m = _CC_RE.match(code)
        if not m:
            return Verdict(False, False, f"невідома ліцензія: {spdx_id!r}")
        if m.group("nc") and not self.allow_noncommercial:
            return Verdict(False, True, "NC вимкнено політикою")
        if m.group("x") == "-SA" and not self.allow_share_alike:
            return Verdict(False, True, "SA вимкнено політикою")
        if m.group("x") == "-ND" and not self.allow_no_derivatives:
            return Verdict(False, True, "ND вимкнено політикою")
        return Verdict(True, True)


def evaluate_audio_access(
    track: Track | None, policy: LicensePolicy, *, require_audio_url: bool = True
) -> Decision:
    """Чиста функція: усі умови з ARCHITECTURE.md §4. Перша невиконана — відмова."""
    if track is None:
        return Decision(False, DenyReason.TRACK_NOT_FOUND)
    if track.disabled_at is not None:
        return Decision(False, DenyReason.TRACK_DISABLED, track.disabled_reason or "")
    if track.source is None or not track.source.enabled:
        return Decision(False, DenyReason.SOURCE_DISABLED)
    lic: License | None = track.license
    if lic is None:
        return Decision(False, DenyReason.NO_LICENSE)
    if lic.verified_at is None:
        return Decision(False, DenyReason.LICENSE_UNVERIFIED)
    if not (lic.evidence_url or "").strip() or not (lic.evidence_snapshot or "").strip():
        return Decision(False, DenyReason.NO_EVIDENCE)
    verdict = policy.classify(lic.spdx_id)
    if not verdict.allowed:
        return Decision(False, DenyReason.LICENSE_NOT_ALLOWED, verdict.detail)
    if verdict.needs_attribution and not (lic.attribution_text or "").strip():
        return Decision(False, DenyReason.ATTRIBUTION_MISSING)
    if "distribute" not in (lic.allowed_uses or []):
        return Decision(False, DenyReason.USE_NOT_PERMITTED)
    if require_audio_url and not (track.audio_url or "").lower().startswith("https://"):
        return Decision(False, DenyReason.NO_AUDIO_URL)
    return Decision(True)


class AudioNotAllowed(Exception):
    def __init__(self, decision: Decision) -> None:
        super().__init__(f"audio denied: {decision.reason}")
        self.decision = decision


_ISSUE_TOKEN = object()


@dataclass(frozen=True)
class AuthorizedAudio:
    """Дозвіл на видачу аудіо. Створюється ЛИШЕ в _issue() цього модуля."""

    track_id: int
    audio_url: str
    title: str
    performer: str
    caption: str
    license_snapshot: dict[str, Any]
    _token: object = field(repr=False, compare=False, default=None)

    def __post_init__(self) -> None:
        if self._token is not _ISSUE_TOKEN:
            raise PermissionError("AuthorizedAudio можна отримати лише через AudioDeliveryService")


def _issue(track: Track) -> AuthorizedAudio:
    lic = track.license
    assert lic is not None and track.audio_url
    caption_lines = [f"<b>{escape(track.title)}</b> — {escape(track.artist)}"]
    if lic.attribution_text:
        caption_lines.append(escape(lic.attribution_text))
    license_line = escape(lic.spdx_id)
    if lic.license_url:
        license_line += f" ({escape(lic.license_url)})"
    caption_lines.append(f"Ліцензія: {license_line}")
    if track.source_url:
        caption_lines.append(f"Джерело: {escape(track.source_url)}")
    snapshot = {
        "spdx_id": lic.spdx_id,
        "license_url": lic.license_url,
        "rights_holder": lic.rights_holder,
        "attribution_text": lic.attribution_text,
        "evidence_url": lic.evidence_url,
        "verified_at": lic.verified_at.isoformat() if lic.verified_at else None,
        "verified_by": lic.verified_by,
        "audio_url": track.audio_url,
        "issued_at": utcnow().isoformat(),
    }
    return AuthorizedAudio(
        track_id=track.id,
        audio_url=track.audio_url,
        title=track.title,
        performer=track.artist,
        caption="\n".join(caption_lines)[:1024],
        license_snapshot=snapshot,
        _token=_ISSUE_TOKEN,
    )


class AudioDeliveryService:
    def __init__(self, policy: LicensePolicy) -> None:
        self.policy = policy

    async def preview(self, session: AsyncSession, track_id: int) -> Decision:
        """Для інтерфейсу: чи показувати кнопку «Аудіо». Не видає дозволу."""
        track = await session.get(Track, track_id)
        return evaluate_audio_access(track, self.policy)

    async def authorize(self, session: AsyncSession, track_id: int) -> AuthorizedAudio:
        track = await session.get(Track, track_id)
        decision = evaluate_audio_access(track, self.policy)
        if not decision.allowed:
            raise AudioNotAllowed(decision)
        assert track is not None
        return _issue(track)
