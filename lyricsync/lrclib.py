"""Client, record model and result ranking for the LRCLIB API.

API documentation: https://lrclib.net/docs

The client first calls ``GET /api/get`` with the track signature and falls back
to ``GET /api/search`` when no record is found.  Requests are sequential, the
client identifies itself with a User-Agent, and 429/503 responses raise a
``LyricsRateLimitedError`` carrying the server's ``Retry-After`` value instead
of retrying immediately.

``LyricsClient.fetch`` performs blocking network I/O.  Command-line code may
call it directly; GUI code must call it from a worker thread (see Stage 4).
"""

from __future__ import annotations

import json
import math
import re
import time
import unicodedata
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Any, Protocol
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from . import APP_NAME, __version__
from .lrc import LyricLine, parse_lrc, split_plain_lyrics

__all__ = [
    "DEFAULT_TIMEOUT",
    "FALLBACK_DELAY_SECONDS",
    "LRCLIB_BASE_URL",
    "USER_AGENT",
    "HttpResponse",
    "LyricsAPIError",
    "LyricsClient",
    "LyricsError",
    "LyricsNetworkError",
    "LyricsQuery",
    "LyricsRateLimitedError",
    "LyricsRecord",
    "LyricsResult",
    "UrllibTransport",
    "normalize_duration",
    "parse_retry_after",
    "select_best_record",
]

LRCLIB_BASE_URL = "https://lrclib.net"
USER_AGENT = f"{APP_NAME}/{__version__}"
DEFAULT_TIMEOUT = 10.0
# The docs ask clients to leave 200-500 ms between sequential requests.
FALLBACK_DELAY_SECONDS = 0.25
# Used only if a 429/503 response arrives without a usable Retry-After header.
DEFAULT_RATE_LIMIT_COOLDOWN = 5.0
MAX_RESPONSE_BYTES = 4 * 1024 * 1024

_RECORD_SOURCES = frozenset({"get", "search"})


class LyricsError(Exception):
    """Base class for all LRCLIB lookup failures."""


class LyricsNetworkError(LyricsError):
    """LRCLIB could not be reached (DNS, connection, timeout, TLS, ...)."""


class LyricsAPIError(LyricsError):
    """LRCLIB returned an error status or an unexpected response body."""


class LyricsRateLimitedError(LyricsError):
    """LRCLIB asked the client to slow down (HTTP 429 or 503)."""

    def __init__(self, retry_after: float | None, *, status_code: int | None = None) -> None:
        self.retry_after = retry_after
        self.status_code = status_code
        if retry_after is None:
            message = "LRCLIB is rate limiting requests; wait a moment and try again"
        else:
            message = (
                "LRCLIB is rate limiting requests; wait at least "
                f"{math.ceil(max(0.0, retry_after))} seconds before trying again"
            )
        super().__init__(message)


@dataclass(frozen=True, slots=True)
class HttpResponse:
    """Minimal HTTP response used by :class:`LyricsClient` transports."""

    status: int
    headers: Mapping[str, str]
    body: bytes


class HttpTransport(Protocol):
    def get(
        self, url: str, headers: Mapping[str, str], timeout: float
    ) -> HttpResponse: ...


class UrllibTransport:
    """Standard-library HTTP transport; raises ``LyricsNetworkError`` on failure."""

    def get(self, url: str, headers: Mapping[str, str], timeout: float) -> HttpResponse:
        request = Request(url, headers=dict(headers), method="GET")
        try:
            with urlopen(request, timeout=timeout) as response:
                body = response.read(MAX_RESPONSE_BYTES + 1)
                response_headers = {key: value for key, value in response.headers.items()}
                return HttpResponse(int(response.status), response_headers, body)
        except HTTPError as exc:
            try:
                body = exc.read(MAX_RESPONSE_BYTES + 1)
            except OSError:
                body = b""
            finally:
                exc.close()
            response_headers = (
                {key: value for key, value in exc.headers.items()}
                if exc.headers is not None
                else {}
            )
            return HttpResponse(int(exc.code), response_headers, body)
        except (URLError, TimeoutError, OSError) as exc:
            reason = getattr(exc, "reason", exc)
            raise LyricsNetworkError(f"Could not reach LRCLIB: {reason}") from exc


@dataclass(frozen=True, slots=True)
class LyricsQuery:
    """A lookup request, normally built from cleaned player metadata."""

    title: str
    artist: str = ""
    album: str = ""
    duration: float | None = None


@dataclass(frozen=True, slots=True)
class LyricsRecord:
    """The subset of an LRCLIB record needed for display and caching."""

    id: int | None
    track_name: str
    artist_name: str
    album_name: str
    duration: float | None
    instrumental: bool
    synced_lyrics: str | None
    plain_lyrics: str | None
    source: str = "search"

    @classmethod
    def from_api(cls, payload: Any, *, source: str) -> "LyricsRecord":
        if not isinstance(payload, Mapping):
            raise ValueError("LRCLIB record is not a JSON object")
        if source not in _RECORD_SOURCES:
            raise ValueError(f"unknown record source {source!r}")
        return cls._from_mapping(payload, source=source)

    @classmethod
    def from_cache_dict(cls, payload: Any) -> "LyricsRecord":
        if not isinstance(payload, Mapping):
            raise ValueError("cached record is not a JSON object")
        source = payload.get("source")
        if source not in _RECORD_SOURCES:
            raise ValueError("cached record has an invalid source")
        return cls._from_mapping(payload, source=source)

    @classmethod
    def _from_mapping(cls, payload: Mapping[str, Any], *, source: str) -> "LyricsRecord":
        identifier = payload.get("id")
        if identifier is not None and (
            isinstance(identifier, bool)
            or not isinstance(identifier, int)
            or identifier < 0
        ):
            raise ValueError("record id must be a non-negative integer or null")

        track_name = payload.get("trackName")
        if track_name is None:
            track_name = payload.get("name", "")
        if not isinstance(track_name, str):
            raise ValueError("trackName must be a string")

        artist_name = payload.get("artistName", "")
        album_name = payload.get("albumName", "")
        if not isinstance(artist_name, str) or not isinstance(album_name, str):
            raise ValueError("artistName and albumName must be strings")

        duration_value = payload.get("duration")
        duration: float | None
        if duration_value is None:
            duration = None
        elif isinstance(duration_value, bool) or not isinstance(duration_value, (int, float)):
            raise ValueError("duration must be a number or null")
        else:
            duration = float(duration_value)
            if not math.isfinite(duration) or duration < 0:
                raise ValueError("duration must be finite and non-negative")

        instrumental = payload.get("instrumental", False)
        if not isinstance(instrumental, bool):
            raise ValueError("instrumental must be a boolean")

        synced_lyrics = payload.get("syncedLyrics")
        plain_lyrics = payload.get("plainLyrics")
        if synced_lyrics is not None and not isinstance(synced_lyrics, str):
            raise ValueError("syncedLyrics must be a string or null")
        if plain_lyrics is not None and not isinstance(plain_lyrics, str):
            raise ValueError("plainLyrics must be a string or null")
        if isinstance(synced_lyrics, str) and not synced_lyrics.strip():
            synced_lyrics = None
        if isinstance(plain_lyrics, str) and not plain_lyrics.strip():
            plain_lyrics = None

        return cls(
            id=identifier,
            track_name=track_name,
            artist_name=artist_name,
            album_name=album_name,
            duration=duration,
            instrumental=instrumental,
            synced_lyrics=synced_lyrics,
            plain_lyrics=plain_lyrics,
            source=source,
        )

    def to_cache_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "trackName": self.track_name,
            "artistName": self.artist_name,
            "albumName": self.album_name,
            "duration": self.duration,
            "instrumental": self.instrumental,
            "syncedLyrics": self.synced_lyrics,
            "plainLyrics": self.plain_lyrics,
            "source": self.source,
        }


def record_kind(record: LyricsRecord) -> str:
    """Classify a record as ``synced``, ``plain``, ``instrumental`` or ``empty``."""

    if record.synced_lyrics and parse_lrc(record.synced_lyrics):
        return "synced"
    if record.plain_lyrics and split_plain_lyrics(record.plain_lyrics):
        return "plain"
    if record.instrumental:
        return "instrumental"
    return "empty"


@dataclass(frozen=True, slots=True)
class LyricsResult:
    """A record with parsed synced and plain lines ready for display."""

    record: LyricsRecord
    synced_lines: tuple[LyricLine, ...]
    plain_lines: tuple[str, ...]

    @classmethod
    def from_record(cls, record: LyricsRecord) -> "LyricsResult":
        synced_lines = tuple(parse_lrc(record.synced_lyrics))
        plain_lines = tuple(split_plain_lyrics(record.plain_lyrics))
        if not plain_lines and synced_lines:
            # Keep a plain representation available for the plain-lyrics view
            # even when LRCLIB only returned syncedLyrics for this record.
            plain_lines = tuple(line.text for line in synced_lines)
        return cls(record=record, synced_lines=synced_lines, plain_lines=plain_lines)

    @property
    def kind(self) -> str:
        if self.synced_lines:
            return "synced"
        if self.plain_lines:
            return "plain"
        if self.record.instrumental:
            return "instrumental"
        return "empty"

    @property
    def has_lyrics(self) -> bool:
        return self.kind in ("synced", "plain")


def normalize_duration(duration: float | None) -> int | None:
    """Round a duration to whole seconds accepted by LRCLIB (1..3600)."""

    if duration is None or isinstance(duration, bool):
        return None
    try:
        rounded = int(round(float(duration)))
    except (TypeError, ValueError, OverflowError):
        return None
    if not 1 <= rounded <= 3600:
        return None
    return rounded


def _normalize_tokens(value: str) -> list[str]:
    normalized = unicodedata.normalize("NFKC", value).casefold()
    return re.findall(r"[^\W_]+", normalized)


def _similarity(query_tokens: list[str], candidate_tokens: list[str]) -> tuple[float, bool]:
    """Return (similarity 0..1, exact token match) for two token lists."""

    if not query_tokens or not candidate_tokens:
        return 0.0, False
    if query_tokens == candidate_tokens:
        return 1.0, True

    query_join = "".join(query_tokens)
    candidate_join = "".join(candidate_tokens)
    if query_join == candidate_join:
        return 1.0, True
    if query_join in candidate_join or candidate_join in query_join:
        return 0.85, False

    query_set = set(query_tokens)
    candidate_set = set(candidate_tokens)
    intersection = len(query_set & candidate_set)
    if not intersection:
        return 0.0, False

    jaccard = intersection / len(query_set | candidate_set)
    overlap = intersection / min(len(query_set), len(candidate_set))
    return max(jaccard, 0.65 * overlap), False


def select_best_record(
    records: Iterable[LyricsRecord], query: LyricsQuery
) -> LyricsRecord | None:
    """Pick the most plausible search result for a lookup query.

    Candidates must have a title related to the query and, when an artist was
    supplied, either a related artist or an exact title with a duration within
    two seconds.  Within that gate, exact title/artist matches, synced lyrics,
    matching albums and especially a duration within ±2 s rank highest.  Ties
    keep the API's original result order.
    """

    query_title_tokens = _normalize_tokens(query.title)
    query_artist_tokens = _normalize_tokens(query.artist)
    query_album_tokens = _normalize_tokens(query.album)
    query_duration = normalize_duration(query.duration)

    best_record: LyricsRecord | None = None
    best_score = float("-inf")

    for record in records:
        kind = record_kind(record)
        if kind == "empty":
            continue

        title_similarity, _ = _similarity(
            query_title_tokens, _normalize_tokens(record.track_name)
        )
        if title_similarity < 0.5:
            continue

        artist_similarity = 0.0
        if query_artist_tokens:
            artist_similarity, _ = _similarity(
                query_artist_tokens, _normalize_tokens(record.artist_name)
            )

        duration_difference: float | None = None
        if query_duration is not None and record.duration is not None:
            duration_difference = abs(query_duration - record.duration)

        artist_related = not query_artist_tokens or artist_similarity >= 0.5
        exact_and_close = (
            title_similarity >= 0.999
            and duration_difference is not None
            and duration_difference <= 2.0
        )
        if not artist_related and not exact_and_close:
            continue

        album_similarity = 0.0
        if query_album_tokens:
            album_similarity, _ = _similarity(
                query_album_tokens, _normalize_tokens(record.album_name)
            )

        kind_bonus = {"synced": 1.5, "plain": 0.4, "instrumental": -0.5}[kind]

        duration_bonus = 0.0
        if duration_difference is not None:
            if duration_difference <= 2.0:
                duration_bonus = 3.0
            elif duration_difference <= 5.0:
                duration_bonus = 1.2
            elif duration_difference <= 15.0:
                duration_bonus = 0.2
            else:
                duration_bonus = -min(2.0, duration_difference / 30.0)

        score = (
            title_similarity * 4.0
            + artist_similarity * 2.5
            + album_similarity * 0.5
            + kind_bonus
            + duration_bonus
        )
        if score > best_score:
            best_score = score
            best_record = record

    return best_record


def parse_retry_after(value: str | None) -> float | None:
    """Parse a Retry-After header (delay seconds or HTTP date) into seconds."""

    if value is None:
        return None
    text = value.strip()
    if not text:
        return None

    try:
        return max(0.0, float(text))
    except ValueError:
        pass

    try:
        parsed = parsedate_to_datetime(text)
    except (TypeError, ValueError, OverflowError):
        return None
    if parsed is None:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return max(0.0, (parsed - datetime.now(timezone.utc)).total_seconds())


def _header(headers: Mapping[str, str], name: str) -> str | None:
    wanted = name.casefold()
    for key, value in headers.items():
        if str(key).casefold() == wanted:
            return str(value)
    return None


def _error_message(body: bytes) -> str:
    try:
        payload = json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        payload = None
    if isinstance(payload, Mapping):
        message = payload.get("message")
        if isinstance(message, str) and message.strip():
            return message.strip()[:300]

    text = body.decode("utf-8", errors="replace").strip()
    if text and len(text) <= 200 and "<" not in text:
        return text
    return ""


class LyricsClient:
    """Blocking LRCLIB client with injectable transport/sleep for tests."""

    def __init__(
        self,
        *,
        base_url: str = LRCLIB_BASE_URL,
        user_agent: str = USER_AGENT,
        timeout: float = DEFAULT_TIMEOUT,
        transport: HttpTransport | None = None,
        sleep: Callable[[float], None] = time.sleep,
        fallback_delay: float = FALLBACK_DELAY_SECONDS,
        monotonic: Callable[[], float] = time.monotonic,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._user_agent = user_agent
        self._timeout = timeout
        self._transport: HttpTransport = transport if transport is not None else UrllibTransport()
        self._sleep = sleep
        self._fallback_delay = fallback_delay
        self._monotonic = monotonic
        # After a 429/503 with Retry-After, further lookups on this client are
        # rejected locally until the cooldown expires instead of hammering the
        # API.  A new client (for example a fresh CLI invocation) starts clean.
        self._cooldown_until: float | None = None
        self._cooldown_status: int | None = None

    @property
    def user_agent(self) -> str:
        return self._user_agent

    def fetch(self, query: LyricsQuery) -> LyricsResult | None:
        """Look up lyrics: ``/api/get`` first, then ``/api/search`` fallback.

        Returns ``None`` only when no usable record was found.  Network errors,
        API errors and rate limiting are raised as :class:`LyricsError`
        subclasses.  No automatic retries are made.
        """

        title = query.title.strip()
        artist = query.artist.strip()
        album = query.album.strip()
        if not title:
            raise ValueError("track title is empty")

        if self._cooldown_until is not None:
            remaining = self._cooldown_until - self._monotonic()
            if remaining > 0:
                raise LyricsRateLimitedError(
                    remaining, status_code=self._cooldown_status
                )
            self._cooldown_until = None
            self._cooldown_status = None

        if artist:
            params: dict[str, str | int] = {
                "track_name": title,
                "artist_name": artist,
            }
            if album:
                params["album_name"] = album
            duration = normalize_duration(query.duration)
            if duration is not None:
                params["duration"] = duration

            payload = self._get_json("/api/get", params, not_found_ok=True)
            if payload is not None:
                record = self._record_from_payload(payload, source="get")
                result = LyricsResult.from_record(record)
                if result.kind != "empty":
                    return result
            # Space the fallback request out as requested by the API docs.
            self._sleep(self._fallback_delay)

        # First fallback: structured search (track name + artist if known).
        structured_params: dict[str, str] = {"track_name": title}
        if artist:
            structured_params["artist_name"] = artist
        records = self._search(structured_params)
        best = select_best_record(records, query)
        if best is not None:
            return LyricsResult.from_record(best)

        # Second fallback: a free-text query can still find records whose
        # title differs slightly (remixes, translations, punctuation, ...).
        self._sleep(self._fallback_delay)
        free_text = f"{artist} {title}".strip() or title
        records = self._search({"q": free_text})
        best = select_best_record(records, query)
        if best is not None:
            return LyricsResult.from_record(best)

        return None

    def _headers(self) -> dict[str, str]:
        return {
            "User-Agent": self._user_agent,
            "Accept": "application/json",
        }

    def _get_json(
        self, path: str, params: Mapping[str, str | int], *, not_found_ok: bool
    ) -> Any | None:
        query_string = urlencode(params)
        url = f"{self._base_url}{path}?{query_string}"

        try:
            response = self._transport.get(url, self._headers(), self._timeout)
        except LyricsError:
            raise
        except OSError as exc:
            raise LyricsNetworkError(f"Could not reach LRCLIB: {exc}") from exc

        body = response.body
        if len(body) > MAX_RESPONSE_BYTES:
            raise LyricsAPIError("LRCLIB returned a response that was too large")

        if response.status == 404:
            if not_found_ok:
                return None
            raise LyricsAPIError("LRCLIB returned HTTP 404")

        if response.status in (429, 503):
            retry_after = parse_retry_after(_header(response.headers, "Retry-After"))
            cooldown = (
                retry_after
                if retry_after is not None
                else DEFAULT_RATE_LIMIT_COOLDOWN
            )
            self._cooldown_until = self._monotonic() + cooldown
            self._cooldown_status = response.status
            raise LyricsRateLimitedError(retry_after, status_code=response.status)

        if response.status != 200:
            message = _error_message(body)
            detail = f": {message}" if message else ""
            raise LyricsAPIError(f"LRCLIB returned HTTP {response.status}{detail}")

        content_type = _header(response.headers, "Content-Type") or ""
        if "json" not in content_type.casefold():
            raise LyricsAPIError("LRCLIB returned a non-JSON response")

        try:
            return json.loads(body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise LyricsAPIError("LRCLIB returned invalid JSON") from exc

    def _search(self, params: Mapping[str, str]) -> list[LyricsRecord]:
        payload = self._get_json("/api/search", params, not_found_ok=True)
        if payload is None:
            return []
        if not isinstance(payload, list):
            raise LyricsAPIError("LRCLIB search returned an unexpected response")
        return [self._record_from_payload(item, source="search") for item in payload]

    @staticmethod
    def _record_from_payload(payload: Any, *, source: str) -> LyricsRecord:
        try:
            return LyricsRecord.from_api(payload, source=source)
        except ValueError as exc:
            raise LyricsAPIError(f"LRCLIB returned an invalid record: {exc}") from exc
