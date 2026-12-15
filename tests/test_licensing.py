"""Головні тести проєкту: трек без підтвердженої ліцензії не може бути відданий жодним шляхом."""
from __future__ import annotations

from datetime import UTC, datetime

import pytest

from database import repositories as repo
from music_sources.base import LicenseInfo, TrackCandidate
from services.licensing import (
    AudioDeliveryService,
    AudioNotAllowed,
    AuthorizedAudio,
    DenyReason,
    LicensePolicy,
    evaluate_audio_access,
)
from tests.factories import make_licensed_track, make_source

STRICT = LicensePolicy()  # як за замовчуванням у Settings


@pytest.fixture
def svc() -> AudioDeliveryService:
    return AudioDeliveryService(STRICT)


async def _reason(session, svc, track_id) -> DenyReason:
    with pytest.raises(AudioNotAllowed) as exc:
        await svc.authorize(session, track_id)
    assert exc.value.decision.reason is not None
    return exc.value.decision.reason


# ---------- дозволені випадки ----------
async def test_fully_verified_cc_by_is_allowed(session, svc):
    track = await make_licensed_track(session)
    audio = await svc.authorize(session, track.id)
    assert audio.audio_url == "https://example.org/a.mp3"
    assert "CC BY 4.0" in audio.caption  # атрибуція в підписі
    assert audio.license_snapshot["evidence_url"] == "https://example.org/proof"


@pytest.mark.parametrize("code", ["CC0-1.0", "PUBLIC-DOMAIN", "PDM-1.0", "cc0-1.0"])
async def test_public_domain_and_cc0_allowed_without_attribution(session, svc, code):
    track = await make_licensed_track(
        session, license_overrides={"spdx_id": code, "attribution_text": None}
    )
    assert (await svc.authorize(session, track.id)).track_id == track.id


# ---------- кожна відсутня умова = відмова ----------
async def test_missing_track_denied(session, svc):
    assert await _reason(session, svc, 999) is DenyReason.TRACK_NOT_FOUND


async def test_no_license_denied(session, svc):
    track = await make_licensed_track(session, no_license=True)
    assert await _reason(session, svc, track.id) is DenyReason.NO_LICENSE


async def test_unverified_license_denied(session, svc):
    track = await make_licensed_track(session, verified=False)
    assert await _reason(session, svc, track.id) is DenyReason.LICENSE_UNVERIFIED


@pytest.mark.parametrize("field", ["evidence_url", "evidence_snapshot"])
@pytest.mark.parametrize("value", [None, "", "   "])
async def test_missing_evidence_denied(session, svc, field, value):
    track = await make_licensed_track(session, license_overrides={field: value})
    assert await _reason(session, svc, track.id) is DenyReason.NO_EVIDENCE


@pytest.mark.parametrize(
    "code",
    [
        "", "   ", "unknown", "ALL-RIGHTS-RESERVED", "LicenseRef-Whatever", "CC-BY",
        "CC-BY-4", "MIT", "CC-BY-5", "CC0", "CC BY 4.0",
        "CC-BY-NC-4.0", "CC-BY-NC-SA-4.0", "CC-BY-NC-ND-4.0",  # NC/SA/ND вимкнені за замовчуванням
        "CC-BY-SA-4.0", "CC-BY-ND-4.0",
    ],
)
async def test_unknown_or_restricted_license_denied(session, svc, code):
    track = await make_licensed_track(session, license_overrides={"spdx_id": code})
    assert await _reason(session, svc, track.id) is DenyReason.LICENSE_NOT_ALLOWED


@pytest.mark.parametrize("attr", [None, "", "  "])
async def test_cc_by_without_attribution_denied(session, svc, attr):
    track = await make_licensed_track(session, license_overrides={"attribution_text": attr})
    assert await _reason(session, svc, track.id) is DenyReason.ATTRIBUTION_MISSING


@pytest.mark.parametrize("uses", [[], ["stream"], ["listen"], None])
async def test_distribution_not_permitted_denied(session, svc, uses):
    track = await make_licensed_track(session, license_overrides={"allowed_uses": uses or []})
    assert await _reason(session, svc, track.id) is DenyReason.USE_NOT_PERMITTED


@pytest.mark.parametrize("url", [None, "", "http://example.org/a.mp3", "ftp://x/a.mp3", "file:///etc/passwd"])
async def test_missing_or_insecure_audio_url_denied(session, svc, url):
    track = await make_licensed_track(session, audio_url=url)
    assert await _reason(session, svc, track.id) is DenyReason.NO_AUDIO_URL


async def test_disabled_track_denied(session, svc):
    track = await make_licensed_track(session, disabled_at=datetime.now(UTC), disabled_reason="скарга")
    assert await _reason(session, svc, track.id) is DenyReason.TRACK_DISABLED


async def test_disabled_source_denied(session, svc):
    src = await make_source(session, "off", enabled=False)
    track = await make_licensed_track(session, source=src)
    assert await _reason(session, svc, track.id) is DenyReason.SOURCE_DISABLED


# ---------- політика ----------
@pytest.mark.parametrize(
    "code, flags",
    [
        ("CC-BY-SA-4.0", {"allow_share_alike": True}),
        ("CC-BY-NC-4.0", {"allow_noncommercial": True}),
        ("CC-BY-ND-4.0", {"allow_no_derivatives": True}),
        ("CC-BY-NC-SA-4.0", {"allow_noncommercial": True, "allow_share_alike": True}),
        ("CC-BY-NC-ND-4.0", {"allow_noncommercial": True, "allow_no_derivatives": True}),
    ],
)
async def test_restricted_license_needs_all_flags(session, code, flags):
    track = await make_licensed_track(session, license_overrides={"spdx_id": code})
    assert not evaluate_audio_access(track, STRICT).allowed
    assert evaluate_audio_access(track, LicensePolicy(**flags)).allowed
    # одного, але не всіх потрібних прапорців недостатньо
    for key in flags:
        partial = {k: v for k, v in flags.items() if k != key}
        if partial != flags and len(flags) > 1:
            assert not evaluate_audio_access(track, LicensePolicy(**partial)).allowed


async def test_unknown_code_never_allowed_even_with_all_flags(session):
    permissive = LicensePolicy(True, True, True)
    for code in ["", "proprietary", "CC-BY-XX-4.0", "GPL-3.0"]:
        track = await make_licensed_track(
            session, license_overrides={"spdx_id": code}, external_id=f"e-{code or 'empty'}"
        )
        assert not evaluate_audio_access(track, permissive).allowed


# ---------- підробити дозвіл неможливо ----------
def test_authorized_audio_cannot_be_forged():
    with pytest.raises(PermissionError):
        AuthorizedAudio(
            track_id=1, audio_url="https://x/a.mp3", title="t", performer="p",
            caption="c", license_snapshot={},
        )
    with pytest.raises(PermissionError):
        AuthorizedAudio(
            track_id=1, audio_url="https://x/a.mp3", title="t", performer="p",
            caption="c", license_snapshot={}, _token=object(),
        )


# ---------- заява джерела ≠ підтвердження ----------
async def test_source_claimed_license_is_stored_unverified_and_denied(session, svc):
    src = await make_source(session, "claims")
    cand = TrackCandidate(
        external_id="x1", title="Free Song", artist="Someone",
        audio_url="https://example.org/free.mp3",
        license=LicenseInfo(
            spdx_id="CC0-1.0", evidence_url="https://example.org/p",
            evidence_snapshot="CC0", allowed_uses=("distribute",),
        ),
    )
    track = await repo.upsert_track(session, src, cand)
    assert track.license is not None and track.license.verified_at is None
    assert await _reason(session, svc, track.id) is DenyReason.LICENSE_UNVERIFIED


async def test_candidate_without_license_denied(session, svc):
    src = await make_source(session, "nolic")
    cand = TrackCandidate(external_id="y1", title="Pop Hit", artist="Star",
                          audio_url="https://example.org/hit.mp3")
    track = await repo.upsert_track(session, src, cand)
    assert await _reason(session, svc, track.id) is DenyReason.NO_LICENSE


async def test_changed_audio_url_invalidates_verification(session, svc):
    src = await make_source(session, "chg")
    track = await make_licensed_track(session, source=src, external_id="z1")
    assert (await svc.authorize(session, track.id)).track_id == track.id
    cand = TrackCandidate(external_id="z1", title="Song", artist="Test Artist",
                          audio_url="https://evil.example/other.mp3")
    updated = await repo.upsert_track(session, src, cand)
    assert updated.license.verified_at is None
    assert await _reason(session, svc, track.id) is DenyReason.LICENSE_UNVERIFIED


# ---------- швидке вимкнення (скарги) ----------
async def test_takedown_track_blocks_immediately(session, svc):
    track = await make_licensed_track(session)
    await svc.authorize(session, track.id)  # було дозволено
    await repo.set_track_disabled(session, track.id, "скарга правовласника")
    assert await _reason(session, svc, track.id) is DenyReason.TRACK_DISABLED
    await repo.set_track_enabled(session, track.id)
    await svc.authorize(session, track.id)  # повернули — знову можна


async def test_takedown_source_blocks_all_its_tracks(session, svc):
    src = await make_source(session, "bulk")
    t1 = await make_licensed_track(session, source=src, external_id="a")
    t2 = await make_licensed_track(session, source=src, external_id="b")
    await repo.set_source_enabled(session, "bulk", False)
    await session.refresh(t1)
    await session.refresh(t2)
    for t in (t1, t2):
        assert await _reason(session, svc, t.id) is DenyReason.SOURCE_DISABLED


async def test_preview_matches_authorize(session, svc):
    ok = await make_licensed_track(session, external_id="p1")
    bad = await make_licensed_track(session, external_id="p2", verified=False)
    assert (await svc.preview(session, ok.id)).allowed
    assert not (await svc.preview(session, bad.id)).allowed
