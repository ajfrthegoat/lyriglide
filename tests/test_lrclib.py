from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime
from typing import Any, Callable
from urllib.parse import parse_qs, urlsplit

import pytest

from lyriglide import __version__
from lyriglide.lrclib import (
    FALLBACK_DELAY_SECONDS,
    USER_AGENT,
    HttpResponse,
    LyricsAPIError,
    LyricsClient,
    LyricsNetworkError,
    LyricsQuery,
    LyricsRateLimitedError,
    LyricsRecord,
    LyricsResult,
    parse_retry_after,
    select_best_record,
)


SYNCED_505 = "[00:12.98]I'm going back to 505\n[00:16.93]If it's a seven-hour flight"
PLAIN_505 = "I'm going back to 505\nIf it's a seven-hour flight"


def make_payload(**overrides: Any) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "id": 185385,
        "name": "505",
        "trackName": "505",
        "artistName": "Arctic Monkeys",
        "albumName": "Favourite Worst Nightmare",
        "duration": 253,
        "instrumental": False,
        "hasWordSync": False,
        "plainLyrics": PLAIN_505,
        "syncedLyrics": SYNCED_505,
        "lyricsfile": "version: '1.0'",
    }
    payload.update(overrides)
    return payload


def make_record(**overrides: Any) -> LyricsRecord:
    source = overrides.pop("source", "search")
    return LyricsRecord.from_api(make_payload(**overrides), source=source)


def json_response(
    payload: Any, status: int = 200, headers: dict[str, str] | None = None
) -> HttpResponse:
    merged = {"Content-Type": "application/json; charset=utf-8"}
    merged.update(headers or {})
    return HttpResponse(status=status, headers=merged, body=json.dumps(payload).encode("utf-8"))


class FakeTransport:
    def __init__(self, handler: Callable[[str, dict[str, str]], HttpResponse]) -> None:
        self.handler = handler
        self.calls: list[tuple[str, dict[str, str], float]] = []

    def get(self, url: str, headers: dict[str, str], timeout: float) -> HttpResponse:
        self.calls.append((url, dict(headers), timeout))
        return self.handler(url, dict(headers))

    def parsed_calls(self) -> list[tuple[str, dict[str, list[str]]]]:
        result = []
        for url, _headers, _timeout in self.calls:
            split = urlsplit(url)
            result.append((split.path, parse_qs(split.query)))
        return result


class SleepRecorder:
    def __init__(self) -> None:
        self.calls: list[float] = []

    def __call__(self, seconds: float) -> None:
        self.calls.append(seconds)


def not_found_response() -> HttpResponse:
    return json_response(
        {"message": "Failed to find specified track", "name": "TrackNotFound", "statusCode": 404},
        status=404,
    )


def make_client(handler: Callable[[str, dict[str, str]], HttpResponse]) -> tuple[LyricsClient, FakeTransport, SleepRecorder]:
    transport = FakeTransport(handler)
    sleep = SleepRecorder()
    client = LyricsClient(transport=transport, sleep=sleep)
    return client, transport, sleep


def test_user_agent_names_the_app_and_version() -> None:
    assert USER_AGENT.startswith("Lyriglide/")
    assert __version__ in USER_AGENT


def test_get_success_sends_signature_and_user_agent_without_search() -> None:
    def handler(url: str, headers: dict[str, str]) -> HttpResponse:
        assert headers["User-Agent"].startswith("Lyriglide/")
        assert headers["Accept"] == "application/json"
        return json_response(make_payload())

    client, transport, sleep = make_client(handler)
    query = LyricsQuery("505", "Arctic Monkeys", "Favourite Worst Nightmare", 253.587)

    result = client.fetch(query)

    assert result is not None
    assert result.kind == "synced"
    assert result.record.source == "get"
    assert result.record.id == 185385
    assert [line.text for line in result.synced_lines][:2] == [
        "I'm going back to 505",
        "If it's a seven-hour flight",
    ]
    assert result.plain_lines[:2] == (
        "I'm going back to 505",
        "If it's a seven-hour flight",
    )

    assert len(transport.calls) == 1
    assert transport.parsed_calls() == [
        (
            "/api/get",
            {
                "track_name": ["505"],
                "artist_name": ["Arctic Monkeys"],
                "album_name": ["Favourite Worst Nightmare"],
                "duration": ["254"],
            },
        )
    ]
    assert sleep.calls == []


def test_get_omits_optional_album_and_duration_when_unknown_or_out_of_range() -> None:
    client, transport, _sleep = make_client(lambda _url, _headers: json_response(make_payload()))

    client.fetch(LyricsQuery("505", "Arctic Monkeys", "", None))
    client.fetch(LyricsQuery("505", "Arctic Monkeys", "", 9000))

    for _path, params in transport.parsed_calls():
        assert "album_name" not in params
        assert "duration" not in params


def test_get_404_sleeps_then_falls_back_to_structured_search() -> None:
    synced = make_payload(
        id=2, artistName="Arctic Monkeys", trackName="505", duration=253, syncedLyrics=SYNCED_505
    )
    plain = make_payload(
        id=1,
        artistName="Arctic Monkeys",
        trackName="505",
        duration=253,
        syncedLyrics=None,
        plainLyrics=PLAIN_505,
    )

    def handler(url: str, _headers: dict[str, str]) -> HttpResponse:
        path = urlsplit(url).path
        if path == "/api/get":
            return not_found_response()
        return json_response([plain, synced])

    client, transport, sleep = make_client(handler)
    result = client.fetch(LyricsQuery("505", "Arctic Monkeys", "", 253.587))

    assert result is not None
    assert result.kind == "synced"
    assert result.record.id == 2
    assert result.record.source == "search"
    assert transport.parsed_calls() == [
        (
            "/api/get",
            {
                "track_name": ["505"],
                "artist_name": ["Arctic Monkeys"],
                "duration": ["254"],
            },
        ),
        (
            "/api/search",
            {"track_name": ["505"], "artist_name": ["Arctic Monkeys"]},
        ),
    ]
    assert sleep.calls == [FALLBACK_DELAY_SECONDS]


def test_empty_structured_search_falls_back_to_free_text_query() -> None:
    plain = make_payload(syncedLyrics=None, plainLyrics=PLAIN_505)

    def handler(url: str, _headers: dict[str, str]) -> HttpResponse:
        path = urlsplit(url).path
        if path == "/api/get":
            return not_found_response()
        params = parse_qs(urlsplit(url).query)
        if "q" in params:
            return json_response([plain])
        return json_response([])

    client, transport, sleep = make_client(handler)
    result = client.fetch(LyricsQuery("505", "Arctic Monkeys"))

    assert result is not None
    assert result.kind == "plain"
    assert transport.parsed_calls()[-1] == ("/api/search", {"q": ["Arctic Monkeys 505"]})
    assert sleep.calls == [FALLBACK_DELAY_SECONDS, FALLBACK_DELAY_SECONDS]


def test_empty_artist_skips_get_and_searches_by_title_only() -> None:
    plain = make_payload(syncedLyrics=None, plainLyrics=PLAIN_505, artistName="")

    def handler(_url: str, _headers: dict[str, str]) -> HttpResponse:
        return json_response([plain])

    client, transport, sleep = make_client(handler)
    result = client.fetch(LyricsQuery("505", "", "", 253))

    assert result is not None
    assert transport.parsed_calls() == [("/api/search", {"track_name": ["505"]})]
    assert len(transport.calls) == 1
    assert sleep.calls == []


def test_no_results_after_all_fallbacks_returns_none() -> None:
    def handler(url: str, _headers: dict[str, str]) -> HttpResponse:
        path = urlsplit(url).path
        if path == "/api/get":
            return not_found_response()
        return json_response([])

    client, transport, sleep = make_client(handler)
    assert client.fetch(LyricsQuery("Nonexistent Song", "Nobody")) is None
    assert [path for path, _params in transport.parsed_calls()] == [
        "/api/get",
        "/api/search",
        "/api/search",
    ]
    assert sleep.calls == [FALLBACK_DELAY_SECONDS, FALLBACK_DELAY_SECONDS]


def test_unrelated_search_results_are_rejected() -> None:
    unrelated = make_payload(trackName="Completely Different", artistName="Another Band")

    def handler(url: str, _headers: dict[str, str]) -> HttpResponse:
        if urlsplit(url).path == "/api/get":
            return not_found_response()
        return json_response([unrelated])

    client, _transport, _sleep = make_client(handler)
    assert client.fetch(LyricsQuery("505", "Arctic Monkeys", duration=253)) is None


def test_instrumental_record_from_get_is_returned_without_search() -> None:
    instrumental = make_payload(
        id=7,
        instrumental=True,
        syncedLyrics=None,
        plainLyrics=None,
        trackName="Instrumental",
        artistName="Composer",
    )
    client, transport, sleep = make_client(lambda _url, _headers: json_response(instrumental))

    result = client.fetch(LyricsQuery("Instrumental", "Composer"))

    assert result is not None
    assert result.kind == "instrumental"
    assert result.has_lyrics is False
    assert len(transport.calls) == 1
    assert sleep.calls == []


def test_rate_limit_raises_with_retry_after_and_does_not_retry() -> None:
    response = json_response(
        {"message": "Too many requests", "name": "RateLimitExceeded", "statusCode": 429},
        status=429,
        headers={"Retry-After": "12"},
    )
    client, transport, sleep = make_client(lambda _url, _headers: response)

    with pytest.raises(LyricsRateLimitedError) as info:
        client.fetch(LyricsQuery("505", "Arctic Monkeys"))

    assert info.value.status_code == 429
    assert info.value.retry_after == 12.0
    assert "12 seconds" in str(info.value)
    assert len(transport.calls) == 1
    assert sleep.calls == []


def test_503_rate_limit_also_honours_retry_after() -> None:
    response = json_response(
        {"message": "ServerOverloaded", "statusCode": 503},
        status=503,
        headers={"retry-after": "1"},
    )
    client, _transport, _sleep = make_client(lambda _url, _headers: response)

    with pytest.raises(LyricsRateLimitedError) as info:
        client.fetch(LyricsQuery("505", "Arctic Monkeys"))

    assert info.value.status_code == 503
    assert info.value.retry_after == 1.0


def test_client_rejects_requests_locally_until_retry_after_expires() -> None:
    clock = {"now": 100.0}
    limited_once = {"value": False}

    def handler(url: str, _headers: dict[str, str]) -> HttpResponse:
        if urlsplit(url).path == "/api/get" and not limited_once["value"]:
            limited_once["value"] = True
            return json_response(
                {"message": "Too many requests", "statusCode": 429},
                status=429,
                headers={"Retry-After": "12"},
            )
        return json_response(make_payload())

    transport = FakeTransport(handler)
    client = LyricsClient(
        transport=transport, sleep=SleepRecorder(), monotonic=lambda: clock["now"]
    )

    with pytest.raises(LyricsRateLimitedError) as first:
        client.fetch(LyricsQuery("505", "Arctic Monkeys"))
    assert first.value.retry_after == 12.0
    assert len(transport.calls) == 1

    clock["now"] = 105.0
    with pytest.raises(LyricsRateLimitedError) as second:
        client.fetch(LyricsQuery("505", "Arctic Monkeys"))
    assert second.value.retry_after == pytest.approx(7.0)
    assert second.value.status_code == 429
    assert len(transport.calls) == 1  # no network request during cooldown

    clock["now"] = 112.5
    result = client.fetch(LyricsQuery("505", "Arctic Monkeys"))
    assert result is not None and result.kind == "synced"
    assert len(transport.calls) == 2


def test_rate_limit_without_retry_after_uses_a_default_cooldown() -> None:
    clock = {"now": 50.0}
    response = json_response(
        {"message": "Too many requests", "statusCode": 429}, status=429
    )
    transport = FakeTransport(lambda _url, _headers: response)
    client = LyricsClient(transport=transport, monotonic=lambda: clock["now"])

    with pytest.raises(LyricsRateLimitedError) as info:
        client.fetch(LyricsQuery("505", "Arctic Monkeys"))
    assert info.value.retry_after is None

    clock["now"] = 52.0
    with pytest.raises(LyricsRateLimitedError) as second:
        client.fetch(LyricsQuery("505", "Arctic Monkeys"))
    assert second.value.retry_after is not None
    assert second.value.retry_after > 0
    assert len(transport.calls) == 1


@pytest.mark.parametrize(
    ("header", "expected"),
    [("5", 5.0), (" 2.5 ", 2.5), ("0", 0.0), ("-5", 0.0)],
)
def test_parse_retry_after_seconds(header: str, expected: float) -> None:
    assert parse_retry_after(header) == expected


def test_parse_retry_after_http_date() -> None:
    future = datetime.now(timezone.utc) + timedelta(seconds=30)
    parsed = parse_retry_after(format_datetime(future, usegmt=True))
    assert parsed is not None
    assert 25.0 <= parsed <= 32.0


def test_parse_retry_after_invalid_or_missing() -> None:
    assert parse_retry_after(None) is None
    assert parse_retry_after("") is None
    assert parse_retry_after("not a date") is None


def test_network_error_propagates() -> None:
    def handler(_url: str, _headers: dict[str, str]) -> HttpResponse:
        raise LyricsNetworkError("Could not reach LRCLIB: connection refused")

    client, transport, sleep = make_client(handler)
    with pytest.raises(LyricsNetworkError, match="connection refused"):
        client.fetch(LyricsQuery("505", "Arctic Monkeys"))
    assert len(transport.calls) == 1
    assert sleep.calls == []


def test_non_json_content_type_is_rejected() -> None:
    response = HttpResponse(200, {"Content-Type": "text/html"}, b"<html>oops</html>")
    client, _transport, _sleep = make_client(lambda _url, _headers: response)
    with pytest.raises(LyricsAPIError, match="non-JSON"):
        client.fetch(LyricsQuery("505", "Arctic Monkeys"))


def test_invalid_json_is_rejected() -> None:
    response = HttpResponse(200, {"Content-Type": "application/json"}, b"{not json")
    client, _transport, _sleep = make_client(lambda _url, _headers: response)
    with pytest.raises(LyricsAPIError, match="invalid JSON"):
        client.fetch(LyricsQuery("505", "Arctic Monkeys"))


def test_http_error_includes_server_message() -> None:
    response = json_response(
        {"message": "duration: must be between 1 and 3600", "statusCode": 400}, status=400
    )
    client, _transport, _sleep = make_client(lambda _url, _headers: response)
    with pytest.raises(LyricsAPIError) as info:
        client.fetch(LyricsQuery("505", "Arctic Monkeys"))
    assert "HTTP 400" in str(info.value)
    assert "duration" in str(info.value)


def test_malformed_get_record_is_an_api_error() -> None:
    client, _transport, _sleep = make_client(
        lambda _url, _headers: json_response({"id": "not-an-integer"})
    )
    with pytest.raises(LyricsAPIError, match="invalid record"):
        client.fetch(LyricsQuery("505", "Arctic Monkeys"))


def test_non_list_search_response_is_an_api_error() -> None:
    def handler(url: str, _headers: dict[str, str]) -> HttpResponse:
        if urlsplit(url).path == "/api/get":
            return not_found_response()
        return json_response({"unexpected": "object"})

    client, _transport, _sleep = make_client(handler)
    with pytest.raises(LyricsAPIError, match="unexpected response"):
        client.fetch(LyricsQuery("505", "Arctic Monkeys"))


def test_record_parses_missing_name_field_and_blank_lyrics_as_none() -> None:
    payload = make_payload(trackName=None, syncedLyrics="   ", plainLyrics="")
    record = LyricsRecord.from_api(payload, source="search")
    assert record.track_name == "505"
    assert record.synced_lyrics is None
    assert record.plain_lyrics is None
    assert LyricsResult.from_record(record).kind == "empty"


def test_blank_synced_lyrics_fall_back_to_plain_lines() -> None:
    payload = make_payload(syncedLyrics="  \n ", plainLyrics=PLAIN_505)
    result = LyricsResult.from_record(LyricsRecord.from_api(payload, source="get"))
    assert result.kind == "plain"
    assert result.synced_lines == ()
    assert result.plain_lines == tuple(PLAIN_505.splitlines())


class TestRanking:
    def test_exact_title_artist_and_close_duration_wins(self) -> None:
        wrong_artist = make_record(id=1, artistName="Cover Band", duration=253, syncedLyrics=None)
        wrong_duration = make_record(id=2, duration=190)
        exact = make_record(id=3, duration=253)
        chosen = select_best_record(
            [wrong_artist, wrong_duration, exact],
            LyricsQuery("505", "Arctic Monkeys", duration=253.5),
        )
        assert chosen is not None and chosen.id == 3

    def test_synced_is_preferred_over_plain_at_equal_match(self) -> None:
        plain = make_record(id=1, syncedLyrics=None, plainLyrics=PLAIN_505)
        synced = make_record(id=2)
        chosen = select_best_record(
            [plain, synced], LyricsQuery("505", "Arctic Monkeys", duration=253)
        )
        assert chosen is not None and chosen.id == 2

    def test_exact_plain_match_beats_synced_with_a_very_different_duration(self) -> None:
        far_synced = make_record(id=1, duration=170, syncedLyrics=SYNCED_505)
        exact_plain = make_record(id=2, duration=253, syncedLyrics=None, plainLyrics=PLAIN_505)
        chosen = select_best_record(
            [far_synced, exact_plain],
            LyricsQuery("505", "Arctic Monkeys", duration=253),
        )
        assert chosen is not None and chosen.id == 2

    def test_ties_keep_api_order(self) -> None:
        first = make_record(id=1)
        second = make_record(id=2)
        chosen = select_best_record(
            [first, second], LyricsQuery("505", "Arctic Monkeys", duration=253)
        )
        assert chosen is not None and chosen.id == 1

    def test_unrelated_title_is_rejected(self) -> None:
        unrelated = make_record(id=1, trackName="Different Song")
        assert (
            select_best_record(
                [unrelated], LyricsQuery("505", "Arctic Monkeys", duration=253)
            )
            is None
        )

    def test_mismatched_artist_is_rejected_unless_title_and_duration_match(self) -> None:
        wrong_artist_far = make_record(id=1, artistName="Somebody Else", duration=300)
        assert (
            select_best_record(
                [wrong_artist_far], LyricsQuery("505", "Arctic Monkeys", duration=253)
            )
            is None
        )

        wrong_artist_close = make_record(id=2, artistName="Somebody Else", duration=253)
        chosen = select_best_record(
            [wrong_artist_close], LyricsQuery("505", "Arctic Monkeys", duration=253)
        )
        assert chosen is not None and chosen.id == 2

    def test_instrumental_result_is_kept_when_it_is_the_only_match(self) -> None:
        instrumental = make_record(
            id=1, instrumental=True, syncedLyrics=None, plainLyrics=None
        )
        chosen = select_best_record(
            [instrumental], LyricsQuery("505", "Arctic Monkeys", duration=253)
        )
        assert chosen is not None and chosen.id == 1

    def test_empty_records_are_ignored(self) -> None:
        empty = make_record(id=1, syncedLyrics=None, plainLyrics=None, instrumental=False)
        assert (
            select_best_record([empty], LyricsQuery("505", "Arctic Monkeys", duration=253))
            is None
        )

    def test_contained_title_and_artist_still_match(self) -> None:
        live = make_record(
            id=1, trackName="505 (Live at Reading)", artistName="Arctic Monkeys - Topic", duration=260
        )
        chosen = select_best_record(
            [live], LyricsQuery("505", "Arctic Monkeys", duration=253)
        )
        assert chosen is not None and chosen.id == 1

    def test_album_match_breaks_a_tie(self) -> None:
        other_album = make_record(id=1, albumName="Some Other Album")
        right_album = make_record(id=2, albumName="Favourite Worst Nightmare")
        chosen = select_best_record(
            [other_album, right_album],
            LyricsQuery("505", "Arctic Monkeys", "Favourite Worst Nightmare", 253),
        )
        assert chosen is not None and chosen.id == 2
