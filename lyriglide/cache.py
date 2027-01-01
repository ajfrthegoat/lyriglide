"""Local on-disk cache for successful LRCLIB lookups.

Files live under ``$LYRIGLIDE_CACHE_DIR`` if set, otherwise
``$XDG_CACHE_HOME/lyriglide`` (or ``~/.cache/lyriglide``).  The cache key is a
hash of the normalized cleaned title, artist and rounded duration (album is
not part of the key, so the same track found through different players shares
one entry).  Writes are atomic; corrupt or unreadable entries are treated as
cache misses and never crash a lookup.
"""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
import unicodedata
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .lrclib import LyricsRecord, normalize_duration

__all__ = ["LyricsCache", "cache_key", "default_cache_root"]

SCHEMA_VERSION = 1


def default_cache_root() -> Path:
    override = os.environ.get("LYRIGLIDE_CACHE_DIR", "").strip()
    if override:
        return Path(override).expanduser()
    xdg_cache = os.environ.get("XDG_CACHE_HOME", "").strip()
    base = Path(xdg_cache).expanduser() if xdg_cache else Path.home() / ".cache"
    return base / "lyriglide"


def _normalize_component(value: str) -> str:
    normalized = unicodedata.normalize("NFKC", value).casefold()
    return " ".join(normalized.split())


def cache_key(title: str, artist: str = "", duration: float | None = None) -> str:
    """Return a stable SHA-256 key for a cleaned lookup query."""

    payload = {
        "artist": _normalize_component(artist),
        "duration": normalize_duration(duration),
        "title": _normalize_component(title),
    }
    canonical = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


class LyricsCache:
    """Small JSON file cache for :class:`LyricsRecord` objects."""

    def __init__(self, root: Path | str | None = None) -> None:
        self.root = Path(root).expanduser() if root is not None else default_cache_root()

    @property
    def directory(self) -> Path:
        return self.root / f"v{SCHEMA_VERSION}" / "lyrics"

    def _entry_path(self, title: str, artist: str, duration: float | None) -> Path:
        return self.directory / f"{cache_key(title, artist, duration)}.json"

    def get(
        self, title: str, artist: str = "", duration: float | None = None
    ) -> LyricsRecord | None:
        """Return a cached record, or ``None`` for a miss/corrupt entry."""

        path = self._entry_path(title, artist, duration)
        try:
            raw = path.read_text(encoding="utf-8")
            payload: Any = json.loads(raw)
        except (OSError, UnicodeDecodeError, json.JSONDecodeError):
            return None

        if not isinstance(payload, dict):
            return None
        if payload.get("version") != SCHEMA_VERSION:
            return None
        record_payload = payload.get("record")
        try:
            return LyricsRecord.from_cache_dict(record_payload)
        except ValueError:
            return None

    def put(
        self,
        title: str,
        artist: str,
        duration: float | None,
        record: LyricsRecord,
    ) -> bool:
        """Store a record atomically.  Returns ``False`` if writing failed."""

        path = self._entry_path(title, artist, duration)
        payload = {
            "version": SCHEMA_VERSION,
            "cachedAt": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "query": {
                "title": title,
                "artist": artist,
                "duration": normalize_duration(duration),
            },
            "record": record.to_cache_dict(),
        }

        temp_path: str | None = None
        try:
            self.directory.mkdir(parents=True, exist_ok=True)
            descriptor, temp_path = tempfile.mkstemp(
                prefix=".tmp-", suffix=".json", dir=self.directory
            )
            with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
                json.dump(payload, handle, ensure_ascii=False, indent=2)
                handle.write("\n")
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temp_path, path)
            temp_path = None
            return True
        except OSError:
            return False
        finally:
            if temp_path is not None:
                try:
                    os.unlink(temp_path)
                except OSError:
                    pass
