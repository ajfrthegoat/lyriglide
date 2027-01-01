"""Windows 10/11 media backend using System Media Transport Controls.

The Windows Runtime APIs are provided by the PyWinRT packages
(``winrt-Windows.Media.Control`` and its dependencies).  They are imported
lazily inside the functions so Linux machines never need the Windows-only
packages, and every WinRT call is made from the worker thread used by the
controller (or the CLI main thread), never from the Qt GUI thread.

SMTC exposes one session per media app (Spotify, a browser playing YouTube or
YouTube Music, a native player, ...).  As with the Linux backend, a playing
session is preferred over a paused one, and stopped/closed sessions are
ignored.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from datetime import datetime, timezone
from typing import Any

from .player import (
    STATUS_PAUSED,
    STATUS_PLAYING,
    STATUS_STOPPED,
    BackendUnavailableError,
    PlayerError,
    PlayerSnapshot,
    PlayerUnavailableError,
)

__all__ = [
    "WindowsMediaError",
    "list_players",
    "query_status",
    "read_current",
]


class WindowsMediaError(PlayerError):
    """A Windows System Media Transport Controls call failed."""


def _load_winrt() -> tuple[Any, Any]:
    """Return the SMTC session manager and playback status enum."""

    try:
        from winrt.windows.media.control import (
            GlobalSystemMediaTransportControlsSessionManager as SessionManager,
            GlobalSystemMediaTransportControlsSessionPlaybackStatus as PlaybackStatus,
        )
    except ImportError as exc:
        raise BackendUnavailableError(
            "Windows media support (pywinrt) is not installed. Run install.bat "
            "or install the packages in requirements.txt in the virtual "
            "environment."
        ) from exc
    except OSError as exc:
        raise BackendUnavailableError(
            f"Windows media support (pywinrt) could not be loaded: {exc}"
        ) from exc
    return SessionManager, PlaybackStatus


def _clean_text(value: Any) -> str:
    if value is None:
        return ""
    return " ".join(str(value).replace("\x00", " ").split())


def _enum_int(value: Any) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _map_playback_status(raw_status: Any, status_enum: Any) -> str:
    value = _enum_int(raw_status)
    playing = _enum_int(getattr(status_enum, "PLAYING", 4))
    paused = _enum_int(getattr(status_enum, "PAUSED", 5))
    if value is not None and value == playing:
        return STATUS_PLAYING
    if value is not None and value == paused:
        return STATUS_PAUSED
    return STATUS_STOPPED


def _as_seconds(value: Any) -> float | None:
    if value is None:
        return None
    if hasattr(value, "total_seconds"):
        try:
            seconds = float(value.total_seconds())
        except (TypeError, ValueError, OverflowError):
            return None
    else:
        try:
            seconds = float(value)
        except (TypeError, ValueError):
            return None
    if not math.isfinite(seconds) or seconds < 0:
        return None
    return seconds


def _duration_seconds(timeline: Any) -> float | None:
    if timeline is None:
        return None
    end = _as_seconds(getattr(timeline, "end_time", None))
    if end is None or end <= 0:
        return None
    start = _as_seconds(getattr(timeline, "start_time", None)) or 0.0
    duration = end - start if end > start else end
    return duration if math.isfinite(duration) and duration > 0 else None


def _position_seconds(
    timeline: Any,
    playing: bool,
    *,
    now: datetime | None = None,
) -> float | None:
    """Return the timeline position, extrapolated while something is playing.

    Windows records ``last_updated_time`` when the timeline snapshot was
    published.  For a playing session the current position is that snapshot
    plus the elapsed wall-clock time, clamped to the track duration.
    """

    if timeline is None:
        return None
    base = _as_seconds(getattr(timeline, "position", None))
    if base is None:
        return None

    if playing:
        updated = getattr(timeline, "last_updated_time", None)
        if isinstance(updated, datetime):
            if updated.tzinfo is None:
                updated = updated.replace(tzinfo=timezone.utc)
            current = now if now is not None else datetime.now(timezone.utc)
            if current.tzinfo is None:
                current = current.replace(tzinfo=timezone.utc)
            elapsed = (current - updated).total_seconds()
            # Ignore bogus clock values such as the 1601 default timestamp.
            if 0.0 < elapsed <= 3600.0:
                base += elapsed

    duration = _duration_seconds(timeline)
    if duration is not None:
        base = min(base, duration)
    return max(0.0, base)


def _session_name(session: Any) -> str:
    try:
        name = _clean_text(session.source_app_user_model_id)
    except Exception:  # noqa: BLE001 - a session may be closing
        name = ""
    return name or "Windows media session"


def _session_playback_status(session: Any, status_enum: Any) -> str:
    info = session.get_playback_info()
    if info is None:
        return STATUS_STOPPED
    return _map_playback_status(info.playback_status, status_enum)


def _same_session(first: Any, second: Any) -> bool:
    if first is second:
        return True
    try:
        return bool(first == second)
    except Exception:  # noqa: BLE001
        return False


def _ordered_sessions(manager: Any) -> list[Any]:
    sessions: list[Any] = []
    try:
        for session in manager.get_sessions():
            if session is not None and not any(
                _same_session(session, existing) for existing in sessions
            ):
                sessions.append(session)
    except Exception:  # noqa: BLE001 - fall back to the current session
        pass
    try:
        current = manager.get_current_session()
    except Exception:  # noqa: BLE001
        current = None
    if current is not None and not any(
        _same_session(current, existing) for existing in sessions
    ):
        sessions.insert(0, current)
    return sessions


def _request_manager(manager_factory: Callable[[], Any]) -> Any:
    try:
        operation = manager_factory()
    except Exception as exc:  # noqa: BLE001
        raise WindowsMediaError(
            f"could not request Windows media sessions: {exc}"
        ) from exc
    try:
        return _resolve_operation(operation)
    except Exception as exc:  # noqa: BLE001
        raise WindowsMediaError(
            f"could not open Windows media sessions: {exc}"
        ) from exc


def _resolve_operation(operation: Any) -> Any:
    """Wait for a WinRT async operation from a worker/CLI thread.

    ``IAsyncOperation.get()`` blocks until completion and is valid on threads
    in the multithreaded apartment (worker threads and normal CLI threads).
    The Qt GUI thread never calls this; polling happens on the controller's
    ThreadPoolExecutor worker.
    """

    if operation is None:
        return None
    try:
        return operation.get()
    except RuntimeError as exc:
        raise WindowsMediaError(
            "cannot wait for Windows media on this thread; run this from a "
            "worker thread or command line"
        ) from exc


def _read_session(
    session: Any,
    name: str,
    fallback_status: str,
    status_enum: Any,
    now_fn: Callable[[], datetime],
) -> PlayerSnapshot:
    try:
        properties = _resolve_operation(session.try_get_media_properties_async())
    except WindowsMediaError:
        raise
    except Exception as exc:  # noqa: BLE001
        raise PlayerUnavailableError(f"could not read media properties: {exc}") from exc
    if properties is None:
        raise PlayerUnavailableError("the media session returned no metadata")

    title = _clean_text(getattr(properties, "title", ""))
    artist = _clean_text(getattr(properties, "artist", ""))
    album = _clean_text(getattr(properties, "album_title", ""))

    try:
        status = _session_playback_status(session, status_enum)
    except Exception:  # noqa: BLE001
        status = fallback_status
    if status not in (STATUS_PLAYING, STATUS_PAUSED):
        status = fallback_status

    try:
        timeline = session.get_timeline_properties()
    except Exception:  # noqa: BLE001
        timeline = None
    duration = _duration_seconds(timeline)
    position = _position_seconds(
        timeline,
        status == STATUS_PLAYING,
        now=now_fn(),
    )
    return PlayerSnapshot(
        player=name,
        status=status,
        title=title,
        artist=artist,
        album=album,
        duration=duration,
        position=position,
    )


def read_current(
    preferred: str | None = None,
    *,
    manager_factory: Callable[[], Any] | None = None,
    status_enum: Any | None = None,
    now_fn: Callable[[], datetime] | None = None,
) -> PlayerSnapshot | None:
    """Return a snapshot of the best Windows media session, or ``None``.

    Playing sessions win over paused sessions; ``preferred`` keeps selection
    stable between polls.  If the chosen session disappears or refuses
    metadata, the next candidate is tried.
    """

    if manager_factory is None or status_enum is None:
        session_manager, playback_status = _load_winrt()
        if manager_factory is None:
            manager_factory = session_manager.request_async
        if status_enum is None:
            status_enum = playback_status

    manager = _request_manager(manager_factory)
    if manager is None:
        return None

    candidates: list[tuple[tuple[int, int, int], Any, str, str]] = []
    for index, session in enumerate(_ordered_sessions(manager)):
        try:
            status = _session_playback_status(session, status_enum)
        except Exception:  # noqa: BLE001 - session closed while reading
            continue
        if status not in (STATUS_PLAYING, STATUS_PAUSED):
            continue
        name = _session_name(session)
        key = (
            0 if status == STATUS_PLAYING else 1,
            0 if preferred is not None and name == preferred else 1,
            index,
        )
        candidates.append((key, session, name, status))

    candidates.sort(key=lambda item: item[0])
    clock = now_fn or (lambda: datetime.now(timezone.utc))
    for _, session, name, status in candidates:
        try:
            return _read_session(session, name, status, status_enum, clock)
        except WindowsMediaError:
            raise
        except Exception:  # noqa: BLE001 - try the next session
            continue
    return None


def list_players(
    *,
    manager_factory: Callable[[], Any] | None = None,
) -> list[str]:
    """Return unique Windows media session app identifiers."""

    if manager_factory is None:
        session_manager, _ = _load_winrt()
        manager_factory = session_manager.request_async
    manager = _request_manager(manager_factory)
    if manager is None:
        return []

    names: list[str] = []
    seen: set[str] = set()
    for session in _ordered_sessions(manager):
        name = _session_name(session)
        if name not in seen:
            seen.add(name)
            names.append(name)
    return names


def query_status(
    player: str,
    *,
    manager_factory: Callable[[], Any] | None = None,
    status_enum: Any | None = None,
) -> str:
    """Return ``Playing``, ``Paused`` or ``Stopped`` for one SMTC session."""

    if manager_factory is None or status_enum is None:
        session_manager, playback_status = _load_winrt()
        if manager_factory is None:
            manager_factory = session_manager.request_async
        if status_enum is None:
            status_enum = playback_status
    manager = _request_manager(manager_factory)
    if manager is None:
        raise PlayerUnavailableError(f"{player} is not available")

    for session in _ordered_sessions(manager):
        if _session_name(session) != player:
            continue
        try:
            return _session_playback_status(session, status_enum)
        except Exception as exc:  # noqa: BLE001
            raise PlayerUnavailableError(
                f"could not read status for {player}: {exc}"
            ) from exc
    raise PlayerUnavailableError(f"{player} is not available")
