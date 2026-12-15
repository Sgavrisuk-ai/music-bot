from __future__ import annotations

import asyncio

from sqlalchemy import func, select

from database import repositories as repo
from database.models import Statistic, Track
from music_sources.base import MusicSource, SourceUnavailable, TrackCandidate
from services.cache import DbSearchCache
from services.search import SearchService


class FakeSource(MusicSource):
    display_name = "Fake"
    base_url = "https://fake.example"
    terms_url = "https://fake.example/terms"

    def __init__(self, name="fake", results=None, error=None, delay=0.0):
        self.name = name
        self.results = results if results is not None else []
        self.error = error
        self.delay = delay
        self.calls = 0

    async def search(self, query, limit=25, offset=0):
        self.calls += 1
        if self.delay:
            await asyncio.sleep(self.delay)
        if self.error:
            raise self.error
        return list(self.results)


def cands(n, prefix="t"):
    return [
        TrackCandidate(external_id=f"{prefix}{i}", title=f"Song {i}", artist="Artist", duration_ms=180000)
        for i in range(n)
    ]


async def setup(session, settings, *sources):
    for s in sources:
        await repo.ensure_source(session, s)
    await repo.upsert_user(session, 1, "u", "U", "uk")
    return SearchService(settings, {s.name: s for s in sources}, DbSearchCache())


async def test_search_ok_and_pagination(session, settings):
    src = FakeSource(results=cands(7))
    svc = await setup(session, settings, src)
    out = await svc.search(session, 1, "  Artist   Song ")
    assert out.status == "ok" and out.total == 7 and not out.from_cache
    p0 = await svc.get_page(session, out.search_id, 1, 0)
    p1 = await svc.get_page(session, out.search_id, 1, 1)
    assert (p0.pages, len(p0.tracks), len(p1.tracks)) == (2, 5, 2)
    assert [t.title for t in p0.tracks + p1.tracks] == [f"Song {i}" for i in range(7)]
    # вихід за межі сторінок обрізається, а не падає
    assert (await svc.get_page(session, out.search_id, 1, 99)).page == 1
    assert (await svc.get_page(session, out.search_id, 1, -5)).page == 0


async def test_second_identical_query_uses_cache(session, settings):
    src = FakeSource(results=cands(3))
    svc = await setup(session, settings, src)
    await svc.search(session, 1, "Queen Bohemian")
    out = await svc.search(session, 1, "  QUEEN   bohemian ")
    assert src.calls == 1 and out.from_cache and out.status == "ok"


async def test_empty_results(session, settings):
    svc = await setup(session, settings, FakeSource(results=[]))
    out = await svc.search(session, 1, "nothing here")
    assert out.status == "empty" and out.total == 0


async def test_too_short_query(session, settings):
    src = FakeSource(results=cands(1))
    svc = await setup(session, settings, src)
    for q in ["", " ", "a", "  x "]:
        assert (await svc.search(session, 1, q)).status == "too_short"
    assert src.calls == 0


async def test_source_failure_returns_error_and_is_not_cached(session, settings):
    src = FakeSource(error=SourceUnavailable("down"))
    svc = await setup(session, settings, src)
    assert (await svc.search(session, 1, "queen")).status == "error"
    src.error = None
    src.results = cands(2)
    out = await svc.search(session, 1, "queen")
    assert out.status == "ok" and src.calls == 2  # помилку не закешовано


async def test_source_timeout_is_handled(session, settings):
    s = settings.model_copy(update={"source_timeout_seconds": 0.05})
    svc = await setup(session, s, FakeSource(delay=1.0, results=cands(1)))
    assert (await svc.search(session, 1, "slow query")).status == "error"


async def test_partial_failure_still_returns_results_and_skips_cache(session, settings):
    good = FakeSource("good", results=cands(2))
    bad = FakeSource("bad", error=SourceUnavailable("x"))
    svc = await setup(session, settings, good, bad)
    out = await svc.search(session, 1, "mixed")
    assert out.status == "ok" and out.total == 2
    await svc.search(session, 1, "mixed")
    assert good.calls == 2  # часткову відповідь не кешуємо


async def test_no_enabled_sources(session, settings):
    src = FakeSource(results=cands(1))
    svc = await setup(session, settings, src)
    await repo.set_source_enabled(session, "fake", False)
    assert (await svc.search(session, 1, "anything")).status == "error"


async def test_upsert_is_idempotent_no_duplicates(session, settings):
    src = FakeSource(results=cands(4))
    svc = await setup(session, settings, src)
    await svc.search(session, 1, "first query")
    await svc.search(session, 1, "second query")  # інший запит, ті самі треки
    count = (await session.execute(select(func.count()).select_from(Track))).scalar_one()
    assert count == 4 and src.calls == 2


async def test_disabled_track_disappears_from_pages(session, settings):
    src = FakeSource(results=cands(3))
    svc = await setup(session, settings, src)
    out = await svc.search(session, 1, "takedown test")
    page = await svc.get_page(session, out.search_id, 1, 0)
    await repo.set_track_disabled(session, page.tracks[0].id, "скарга")
    page2 = await svc.get_page(session, out.search_id, 1, 0)
    assert page2.total == 2 and page.tracks[0].id not in [t.id for t in page2.tracks]
    # навіть із кешу вимкнений трек не повертається
    out2 = await svc.search(session, 1, "takedown test")
    assert out2.from_cache and out2.total == 2


async def test_user_cannot_read_foreign_search(session, settings):
    svc = await setup(session, settings, FakeSource(results=cands(2)))
    out = await svc.search(session, 1, "private search")
    assert await svc.get_page(session, out.search_id, 2, 0) is None
    assert await svc.get_page(session, 424242, 1, 0) is None


async def test_statistics_are_counted(session, settings):
    svc = await setup(session, settings, FakeSource(results=cands(1)))
    await svc.search(session, 1, "stats one")
    await svc.search(session, 1, "stats one")
    rows = {r.metric: r.value for r in (await session.execute(select(Statistic))).scalars()}
    assert rows["searches"] == 2 and rows["cache_hits"] == 1
