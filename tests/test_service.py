from __future__ import annotations

import pytest

from lyricsync.cache import LyricsCache
from lyricsync.lrclib import (
    LyricsNetworkError,
    LyricsQuery,
    LyricsRecord,
    LyricsResult,
)
from lyricsync.service import LyricsService


def make_result(
    *, synced: bool = True, instrumental: bool = False, source: str = "get", record_id: int = 1
) -> LyricsResult:
    record = LyricsRecord.from_cache_dict(
        {
            "id": record_id,
            "trackName": "505",
            "artistName": "Arctic Monkeys",
            "albumName": "Favourite Worst Nightmare",
            "duration": 253,
            "instrumental": instrumental,
            "syncedLyrics": (
                "[00:12.98]I'm going back to 505" if synced and not instrumental else None
            ),
            "plainLyrics": (
                None if not synced or instrumental else "I'm going back to 505"
            ),
            "source": source,
        }
    )
    return LyricsResult.from_record(record)


class StubClient:
    def __init__(
        self,
        result: LyricsResult | None = None,
        error: Exception | None = None,
    ) -> None:
        self.result = result
        self.error = error
        self.queries: list[LyricsQuery] = []

    def fetch(self, query: LyricsQuery) -> LyricsResult | None:
        self.queries.append(query)
        if self.error is not None:
            raise self.error
        return self.result


def test_first_fetch_uses_network_then_second_uses_cache(tmp_path) -> None:
    client = StubClient(make_result(source="get", record_id=10))
    service = LyricsService(client=client, cache=LyricsCache(tmp_path))

    first = service.fetch("505", "Arctic Monkeys", "Favourite Worst Nightmare", 253.587)
    second = service.fetch("505", "Arctic Monkeys", "Favourite Worst Nightmare", 253.587)

    assert first.result is not None and first.from_cache is False
    assert second.result is not None and second.from_cache is True
    assert second.result.record.id == 10
    assert second.result.record.source == "get"
    assert len(client.queries) == 1
    assert client.queries[0] == LyricsQuery(
        title="505",
        artist="Arctic Monkeys",
        album="Favourite Worst Nightmare",
        duration=253.587,
    )
    assert service.cache.get("505", "Arctic Monkeys", 253.587) is not None


def test_cache_key_ignores_album_so_different_players_can_share(tmp_path) -> None:
    client = StubClient(make_result(source="search"))
    service = LyricsService(client=client, cache=LyricsCache(tmp_path))

    service.fetch("505", "Arctic Monkeys", "Favourite Worst Nightmare", 253)
    hit = service.fetch("505", "Arctic Monkeys", "", 253)

    assert hit.from_cache is True
    assert len(client.queries) == 1


def test_use_cache_false_forces_refresh_and_updates_cache(tmp_path) -> None:
    client = StubClient(make_result(source="get", record_id=1))
    service = LyricsService(client=client, cache=LyricsCache(tmp_path))
    service.fetch("505", "Arctic Monkeys", duration=253)

    client.result = make_result(source="search", record_id=2)
    refreshed = service.fetch("505", "Arctic Monkeys", duration=253, use_cache=False)

    assert refreshed.from_cache is False
    assert refreshed.result is not None and refreshed.result.record.id == 2
    assert len(client.queries) == 2
    cached = service.cache.get("505", "Arctic Monkeys", 253)
    assert cached is not None and cached.id == 2


def test_not_found_is_returned_and_never_cached(tmp_path) -> None:
    client = StubClient(result=None)
    cache = LyricsCache(tmp_path)
    service = LyricsService(client=client, cache=cache)

    first = service.fetch("Nonexistent", "Nobody", duration=100)
    second = service.fetch("Nonexistent", "Nobody", duration=100)

    assert first.result is None and first.from_cache is False
    assert second.result is None and second.from_cache is False
    assert len(client.queries) == 2
    assert cache.get("Nonexistent", "Nobody", 100) is None


def test_instrumental_result_is_cached(tmp_path) -> None:
    client = StubClient(make_result(synced=False, instrumental=True, source="get"))
    service = LyricsService(client=client, cache=LyricsCache(tmp_path))

    first = service.fetch("Instrumental", "Composer", duration=100)
    second = service.fetch("Instrumental", "Composer", duration=100)

    assert first.result is not None and first.result.kind == "instrumental"
    assert second.from_cache is True
    assert second.result is not None and second.result.kind == "instrumental"
    assert len(client.queries) == 1


def test_errors_are_not_cached_and_are_raised(tmp_path) -> None:
    client = StubClient(error=LyricsNetworkError("Could not reach LRCLIB: offline"))
    cache = LyricsCache(tmp_path)
    service = LyricsService(client=client, cache=cache)

    with pytest.raises(LyricsNetworkError):
        service.fetch("505", "Arctic Monkeys", duration=253)
    with pytest.raises(LyricsNetworkError):
        service.fetch("505", "Arctic Monkeys", duration=253)

    assert len(client.queries) == 2
    assert cache.get("505", "Arctic Monkeys", 253) is None


def test_corrupt_cache_entry_is_refetched_and_replaced(tmp_path) -> None:
    cache = LyricsCache(tmp_path)
    cache.put("505", "Arctic Monkeys", 253, make_result(source="get", record_id=1).record)
    entry = next(cache.directory.glob("*.json"))
    entry.write_text("garbage", encoding="utf-8")

    client = StubClient(make_result(source="search", record_id=2))
    service = LyricsService(client=client, cache=cache)
    outcome = service.fetch("505", "Arctic Monkeys", duration=253)

    assert outcome.from_cache is False
    assert outcome.result is not None and outcome.result.record.id == 2
    cached = cache.get("505", "Arctic Monkeys", 253)
    assert cached is not None and cached.id == 2


def test_cache_write_failure_does_not_break_lookup(tmp_path) -> None:
    blocker = tmp_path / "file"
    blocker.write_text("x", encoding="utf-8")
    client = StubClient(make_result())
    service = LyricsService(client=client, cache=LyricsCache(blocker))

    outcome = service.fetch("505", "Arctic Monkeys", duration=253)

    assert outcome.result is not None
    assert outcome.from_cache is False


def test_empty_title_is_rejected_before_calling_client(tmp_path) -> None:
    client = StubClient(make_result())
    service = LyricsService(client=client, cache=LyricsCache(tmp_path))

    with pytest.raises(ValueError, match="title is empty"):
        service.fetch("   ", "Arctic Monkeys")

    assert client.queries == []
