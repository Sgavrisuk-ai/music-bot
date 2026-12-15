from __future__ import annotations

import httpx
import pytest
import respx

from config.settings import ConfigError, Settings
from music_sources.base import SourceRateLimited, SourceUnavailable
from music_sources.musicbrainz import MusicBrainzSource, build_query, escape_lucene

URL = "https://musicbrainz.org/ws/2/recording"

SAMPLE = {
    "recordings": [
        {
            "id": "rec-1",
            "title": "Believer",
            "length": 204000,
            "artist-credit": [{"name": "Imagine Dragons", "joinphrase": "", "artist": {"name": "Imagine Dragons"}}],
            "releases": [{"id": "rel-1", "title": "Evolve"}],
        },
        {
            "id": "rec-2",
            "title": "Collab",
            "artist-credit": [
                {"name": "A", "joinphrase": " feat. "},
                {"name": "B", "joinphrase": ""},
            ],
        },
        {"id": "bad-no-title"},
        {"title": "bad-no-id", "artist-credit": [{"name": "X"}]},
    ]
}


def make_source(settings: Settings, **kw) -> MusicBrainzSource:
    return MusicBrainzSource(
        settings, client=httpx.AsyncClient(), min_interval=0, backoff=0, **kw
    )


@respx.mock
async def test_parses_results_and_skips_broken_items(settings):
    respx.get(URL).mock(return_value=httpx.Response(200, json=SAMPLE))
    res = await make_source(settings).search("imagine dragons believer")
    assert [r.external_id for r in res] == ["rec-1", "rec-2"]
    first, second = res
    assert (first.title, first.artist, first.album, first.duration_ms) == (
        "Believer", "Imagine Dragons", "Evolve", 204000,
    )
    assert second.artist == "A feat. B" and second.album is None and second.duration_ms is None
    assert first.source_url == "https://musicbrainz.org/recording/rec-1"
    assert first.audio_url is None and first.license is None  # MusicBrainz аудіо не дає
    assert first.cover_url is None  # обкладинки вимкнені за замовчуванням


@respx.mock
async def test_covers_only_when_enabled(settings):
    respx.get(URL).mock(return_value=httpx.Response(200, json=SAMPLE))
    s = settings.model_copy(update={"enable_covers": True})
    res = await make_source(s).search("x")
    assert res[0].cover_url == "https://coverartarchive.org/release/rel-1/front-250"


@respx.mock
async def test_sends_required_user_agent_and_params(settings):
    route = respx.get(URL).mock(return_value=httpx.Response(200, json={"recordings": []}))
    await make_source(settings).search("queen", limit=10, offset=5)
    req = route.calls.last.request
    assert req.headers["user-agent"] == "MusicSearchBot/0.1.0 ( test@example.com )"
    assert req.url.params["fmt"] == "json"
    assert req.url.params["limit"] == "10" and req.url.params["offset"] == "5"


@respx.mock
async def test_empty_result(settings):
    respx.get(URL).mock(return_value=httpx.Response(200, json={"recordings": []}))
    assert await make_source(settings).search("zzzzzz") == []


@respx.mock
async def test_503_then_success_retries(settings):
    route = respx.get(URL).mock(
        side_effect=[httpx.Response(503), httpx.Response(200, json=SAMPLE)]
    )
    res = await make_source(settings).search("x")
    assert len(res) == 2 and route.call_count == 2


@respx.mock
async def test_persistent_503_raises_rate_limited(settings):
    route = respx.get(URL).mock(return_value=httpx.Response(503))
    with pytest.raises(SourceRateLimited):
        await make_source(settings, retries=2).search("x")
    assert route.call_count == 3


@respx.mock
@pytest.mark.parametrize("status", [400, 404, 500, 502])
async def test_other_http_errors_raise_unavailable(settings, status):
    respx.get(URL).mock(return_value=httpx.Response(status))
    with pytest.raises(SourceUnavailable):
        await make_source(settings).search("x")


@respx.mock
@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(200, text="<html>not json</html>"),
        httpx.Response(200, json={"recordings": "oops"}),
        httpx.Response(200, json=[1, 2, 3]),
    ],
)
async def test_malformed_response_raises_unavailable(settings, response):
    respx.get(URL).mock(return_value=response)
    with pytest.raises(SourceUnavailable):
        await make_source(settings).search("x")


@respx.mock
async def test_network_error_raises_unavailable(settings):
    respx.get(URL).mock(side_effect=httpx.ConnectError("boom"))
    with pytest.raises(SourceUnavailable):
        await make_source(settings, retries=1).search("x")


async def test_missing_contact_refuses_to_call(settings):
    s = settings.model_copy(update={"mb_contact": " "})
    with pytest.raises(ConfigError):
        await make_source(s).search("x")


def test_build_query_artist_dash_title():
    assert build_query("Queen - Bohemian Rhapsody") == 'artist:"Queen" AND recording:"Bohemian Rhapsody"'


def test_build_query_free_text_and_escaping():
    q = build_query("AC/DC (Live)!")
    assert "AC\\/DC \\(Live\\)\\!" in q and q.startswith("recording:(")
    assert escape_lucene('a"b') == 'a\\"b'
