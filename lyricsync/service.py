"""Cache-aware lyrics lookup orchestration.

``LyricsService.fetch`` combines the disk cache with :class:`LyricsClient`.
It blocks while doing network I/O, so GUI code must invoke it from a worker
thread; the CLI can call it directly.
"""

from __future__ import annotations

from dataclasses import dataclass

from .cache import LyricsCache
from .lrclib import LyricsClient, LyricsQuery, LyricsResult

__all__ = ["LookupOutcome", "LyricsService"]


@dataclass(frozen=True, slots=True)
class LookupOutcome:
    """Result of a cache-aware lookup.

    ``result`` is ``None`` when LRCLIB has no usable lyrics for the query.
    ``from_cache`` is true only when the result came from the local cache.
    """

    result: LyricsResult | None
    from_cache: bool = False


class LyricsService:
    """Fetch lyrics with a local cache in front of the LRCLIB client."""

    def __init__(
        self, client: LyricsClient | None = None, cache: LyricsCache | None = None
    ) -> None:
        self.client = client if client is not None else LyricsClient()
        self.cache = cache if cache is not None else LyricsCache()

    def fetch(
        self,
        title: str,
        artist: str = "",
        album: str = "",
        duration: float | None = None,
        *,
        use_cache: bool = True,
    ) -> LookupOutcome:
        """Look up lyrics for already-cleaned metadata.

        With ``use_cache=False`` the read side is bypassed (a forced refresh),
        but a successful result still replaces the cached entry.  Missing
        lyrics and errors are never written to the cache.
        """

        title = title.strip()
        artist = artist.strip()
        album = album.strip()
        if not title:
            raise ValueError("track title is empty")

        if use_cache:
            cached_record = self.cache.get(title, artist, duration)
            if cached_record is not None:
                cached_result = LyricsResult.from_record(cached_record)
                if cached_result.kind != "empty":
                    return LookupOutcome(result=cached_result, from_cache=True)

        result = self.client.fetch(
            LyricsQuery(title=title, artist=artist, album=album, duration=duration)
        )
        if result is None or result.kind == "empty":
            return LookupOutcome(result=None, from_cache=False)

        # Cache failures are non-fatal: the network result is still returned.
        self.cache.put(title, artist, duration, result.record)
        return LookupOutcome(result=result, from_cache=False)
