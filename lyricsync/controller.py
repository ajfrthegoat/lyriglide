"""Live player controller for the LyricSync lyric window.

The GUI thread never blocks on ``playerctl`` or the network:

* a poll timer submits :func:`lyricsync.player.read_current` to a worker pool;
* metadata changes are debounced before a lookup starts, so half-updated
  browser titles do not trigger a fetch for the wrong song;
* :meth:`LyricsService.fetch` runs on a worker thread and every request carries
  a generation number so a late response for an old track is discarded;
* a pure :class:`PlaybackClock` drives the active line from player position and
  status, with pause freezing the clock and seeks updating it immediately.

A positive timing offset advances the lyrics (the active line moves forward);
a negative offset delays them.  Plain lyrics have no active line and disable
timing controls.
"""

from __future__ import annotations

import time
from bisect import bisect_right
from collections.abc import Callable, Sequence
from concurrent.futures import Executor, ThreadPoolExecutor
from dataclasses import dataclass
from typing import Any

from PySide6.QtCore import Property, QObject, Qt, QTimer, Signal, Slot

from . import APP_NAME
from .lrc import LyricLine
from .lrclib import (
    LyricsAPIError,
    LyricsNetworkError,
    LyricsRateLimitedError,
    LyricsResult,
)
from .player import (
    STATUS_PLAYING,
    BackendUnavailableError,
    PlayerError,
    PlayerSnapshot,
    read_current,
)
from .service import LookupOutcome
from .titles import clean_track

__all__ = [
    "METADATA_DEBOUNCE_MS",
    "POLL_INTERVAL_MS",
    "TICK_INTERVAL_MS",
    "TIMING_STEP_SECONDS",
    "LiveController",
    "PlaybackClock",
    "active_line_index",
    "format_offset",
]

TIMING_STEP_SECONDS = 0.5
# Browser players (especially YouTube/YouTube Music) briefly publish a title
# and artist that do not belong together.  Wait for the metadata to settle.
METADATA_DEBOUNCE_MS = 600
POLL_INTERVAL_MS = 500
TICK_INTERVAL_MS = 100

STATE_IDLE = "idle"
STATE_LOADING = "loading"
STATE_SYNCED = "synced"
STATE_PLAIN = "plain"
STATE_INSTRUMENTAL = "instrumental"
STATE_NOT_FOUND = "not-found"
STATE_ERROR = "error"


def active_line_index(
    lines: Sequence[LyricLine], position: float, offset: float = 0.0
) -> int:
    """Return the active line index for a playback position and offset.

    The last line whose timestamp is at or before ``position + offset`` is
    active.  Before the first timestamp the first line is selected so the view
    still has an anchor; after the last timestamp the final line stays active.
    """

    if not lines:
        return -1
    effective = max(0.0, float(position) + float(offset))
    times = [line.time for line in lines]
    index = bisect_right(times, effective + 1e-6) - 1
    if index < 0:
        return 0
    if index >= len(lines):
        return len(lines) - 1
    return index


def format_offset(offset: float) -> str:
    """Format a timing offset in seconds, for example ``+0.5 s``."""

    if abs(offset) < 0.05:
        return "0.0 s"
    return f"{offset:+.1f} s"


@dataclass(slots=True)
class PlaybackClock:
    """A monotonic clock anchored to the latest player position snapshot."""

    position: float = 0.0
    playing: bool = False
    updated_at: float = 0.0

    def reset(self, now: float) -> None:
        self.position = 0.0
        self.playing = False
        self.updated_at = now

    def update(self, position: float | None, status: str, now: float) -> None:
        if position is None:
            position = self.current_position(now)
        self.position = max(0.0, float(position))
        self.playing = status == STATUS_PLAYING
        self.updated_at = now

    def current_position(self, now: float) -> float:
        if not self.playing:
            return self.position
        return self.position + max(0.0, now - self.updated_at)


@dataclass(frozen=True, slots=True)
class _TrackRequest:
    title: str
    artist: str
    album: str
    duration: float | None
    position: float | None
    status: str
    observed_at: float

    @property
    def identity(self) -> tuple[str, str]:
        return (self.title, self.artist)


class LiveController(QObject):
    """QML-facing controller that follows the live media player."""

    linesChanged = Signal()
    activeIndexChanged = Signal()
    trackChanged = Signal()
    badgeChanged = Signal()
    messageChanged = Signal()
    stateChanged = Signal()
    plainModeChanged = Signal()
    canTogglePlainChanged = Signal()
    timingChanged = Signal()
    offsetChanged = Signal()
    windowTitleChanged = Signal()

    _pollFinished = Signal(object, object)
    _fetchFinished = Signal(int, object, object)

    def __init__(
        self,
        *,
        service: Any | None = None,
        reader: Callable[[], PlayerSnapshot | None] = read_current,
        clock: Callable[[], float] = time.monotonic,
        metadata_debounce_ms: int = METADATA_DEBOUNCE_MS,
        poll_interval_ms: int = POLL_INTERVAL_MS,
        tick_interval_ms: int = TICK_INTERVAL_MS,
        executor: Executor | None = None,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        if service is None:
            from .service import LyricsService

            service = LyricsService()
        self._service = service
        self._reader = reader
        self._clock_fn = clock
        self._playback = PlaybackClock()
        self._owns_executor = executor is None
        self._executor: Executor = (
            executor
            if executor is not None
            else ThreadPoolExecutor(max_workers=2, thread_name_prefix="lyricsync")
        )

        self._accept_results = True
        self._poll_in_flight = False
        self._generation = 0

        self._active_identity: tuple[str, str] | None = None
        self._pending_track: _TrackRequest | None = None
        self._player_status: str | None = None

        self._result: LyricsResult | None = None
        self._lines: list[str] = []
        self._active_index = -1
        self._plain_mode = False
        self._can_toggle_plain = False
        self._timing_available = False
        self._offset = 0.0
        self._state = STATE_IDLE
        self._message = (
            "No music playing. Start a song in Spotify, YouTube Music or YouTube."
        )
        self._badge = "NO PLAYER"
        self._track_title = ""
        self._track_artist = ""

        self._poll_timer = QTimer(self)
        self._poll_timer.setInterval(poll_interval_ms)
        self._poll_timer.timeout.connect(self._request_poll)

        self._tick_timer = QTimer(self)
        self._tick_timer.setInterval(tick_interval_ms)
        self._tick_timer.timeout.connect(self.refresh_active_line)

        self._debounce_timer = QTimer(self)
        self._debounce_timer.setSingleShot(True)
        self._debounce_timer.setInterval(metadata_debounce_ms)
        self._debounce_timer.timeout.connect(self._commit_pending_track)

        queued = Qt.ConnectionType.QueuedConnection
        self._pollFinished.connect(self._on_poll_finished, queued)
        self._fetchFinished.connect(self._on_fetch_finished, queued)

    # ------------------------------------------------------------------
    # QML properties

    @Property("QStringList", notify=linesChanged)
    def lines(self) -> list[str]:
        return list(self._lines)

    @Property(int, notify=activeIndexChanged)
    def activeIndex(self) -> int:
        return self._active_index

    @Property(str, notify=trackChanged)
    def trackTitle(self) -> str:
        return self._track_title

    @Property(str, notify=trackChanged)
    def trackArtist(self) -> str:
        return self._track_artist

    @Property(str, notify=badgeChanged)
    def badgeText(self) -> str:
        return self._badge

    @Property(str, notify=messageChanged)
    def message(self) -> str:
        return self._message

    @Property(str, notify=stateChanged)
    def state(self) -> str:
        return self._state

    @Property(bool, notify=plainModeChanged)
    def plainMode(self) -> bool:
        return self._plain_mode

    @Property(bool, notify=canTogglePlainChanged)
    def canTogglePlain(self) -> bool:
        return self._can_toggle_plain

    @Property(bool, notify=timingChanged)
    def timingAvailable(self) -> bool:
        return self._timing_available

    @Property(float, notify=offsetChanged)
    def offsetSeconds(self) -> float:
        return self._offset

    @Property(str, notify=offsetChanged)
    def offsetLabel(self) -> str:
        return format_offset(self._offset)

    @Property(str, notify=windowTitleChanged)
    def windowTitle(self) -> str:
        return APP_NAME

    # ------------------------------------------------------------------
    # Lifecycle and worker tasks

    @Slot()
    def start(self) -> None:
        if self._poll_timer.isActive():
            return
        self._accept_results = True
        self._tick_timer.start()
        self._poll_timer.start()
        self._request_poll()

    @Slot()
    def stop(self) -> None:
        self._accept_results = False
        self._poll_timer.stop()
        self._tick_timer.stop()
        self._debounce_timer.stop()
        self._poll_in_flight = False
        self._pending_track = None
        self._generation += 1
        if self._owns_executor:
            self._executor.shutdown(wait=False, cancel_futures=True)

    @Slot()
    def poll_now(self) -> None:
        """Ask the worker pool for an immediate player snapshot."""

        self._request_poll()

    def _request_poll(self) -> None:
        if self._poll_in_flight or not self._accept_results:
            return
        self._poll_in_flight = True
        try:
            self._executor.submit(self._poll_task)
        except RuntimeError:
            self._poll_in_flight = False

    def _poll_task(self) -> None:
        snapshot: PlayerSnapshot | None = None
        error: Exception | None = None
        try:
            snapshot = self._reader()
        except Exception as exc:  # noqa: BLE001 - forwarded to the GUI thread
            error = exc
        self._pollFinished.emit(snapshot, error)

    def _on_poll_finished(
        self, snapshot: PlayerSnapshot | None, error: Exception | None
    ) -> None:
        self._poll_in_flight = False
        if not self._accept_results:
            return
        if error is not None:
            self._handle_reader_error(error)
            return
        self.handle_snapshot(snapshot)

    def _handle_reader_error(self, error: Exception) -> None:
        self._player_status = None
        if isinstance(error, BackendUnavailableError):
            message = str(error)
        else:
            message = f"Could not read player state: {error}"
        self._enter_empty_state(STATE_ERROR, message)

    def _submit_fetch(
        self, generation: int, track: _TrackRequest
    ) -> None:
        try:
            self._executor.submit(self._fetch_task, generation, track)
        except RuntimeError:
            self._on_fetch_finished(
                generation, None, RuntimeError("lyrics worker is unavailable")
            )

    def _fetch_task(self, generation: int, track: _TrackRequest) -> None:
        outcome: LookupOutcome | None = None
        error: Exception | None = None
        try:
            outcome = self._service.fetch(
                track.title,
                track.artist,
                track.album,
                track.duration,
            )
        except Exception as exc:  # noqa: BLE001 - forwarded to the GUI thread
            error = exc
        self._fetchFinished.emit(generation, outcome, error)

    def _on_fetch_finished(
        self,
        generation: int,
        outcome: LookupOutcome | None,
        error: Exception | None,
    ) -> None:
        if not self._accept_results or generation != self._generation:
            return

        if error is not None:
            self._clear_lyrics()
            self._set_state(STATE_ERROR, self._format_error(error))
            return

        result = outcome.result if outcome is not None else None
        if result is None or result.kind == "empty":
            self._clear_lyrics()
            self._set_state(
                STATE_NOT_FOUND,
                self._no_lyrics_message(self._track_title, self._track_artist),
            )
            return

        self._result = result
        if result.kind == "synced":
            self._plain_mode = False
            self._lines = [line.text for line in result.synced_lines]
            self._active_index = -1
            self._update_flags()
            self.linesChanged.emit()
            self.activeIndexChanged.emit()
            self.plainModeChanged.emit()
            self._set_state(STATE_SYNCED, "")
            self.refresh_active_line()
        elif result.kind == "plain":
            self._plain_mode = True
            self._lines = list(result.plain_lines)
            self._active_index = -1
            self._update_flags()
            self.linesChanged.emit()
            self.activeIndexChanged.emit()
            self.plainModeChanged.emit()
            self._set_state(STATE_PLAIN, "")
        else:
            self._clear_lyrics()
            self._set_state(
                STATE_INSTRUMENTAL,
                "This track is instrumental — there are no lyrics to show.",
            )

    @staticmethod
    def _no_lyrics_message(title: str, artist: str) -> str:
        if artist:
            return f'No lyrics found on LRCLIB for "{title}" by "{artist}".'
        return f'No lyrics found on LRCLIB for "{title}".'

    @staticmethod
    def _format_error(error: Exception) -> str:
        if isinstance(error, LyricsRateLimitedError):
            return f"{error}."
        if isinstance(error, (LyricsNetworkError, LyricsAPIError)):
            return str(error)
        return f"Could not load lyrics: {error}"

    # ------------------------------------------------------------------
    # Player snapshots, metadata debounce and track changes

    def handle_snapshot(
        self, snapshot: PlayerSnapshot | None, now: float | None = None
    ) -> None:
        """Apply a player snapshot (normally delivered by the poll worker)."""

        if now is None:
            now = self._clock_fn()

        if snapshot is None:
            self._player_status = None
            self._enter_empty_state(
                STATE_IDLE,
                "No music playing. Start a song in Spotify, YouTube Music or YouTube.",
            )
            return

        self._player_status = snapshot.status
        cleaned = clean_track(snapshot.title, snapshot.artist)
        if not cleaned.title:
            self._clock_playing = False
            self._enter_empty_state(
                STATE_IDLE,
                "This player is not reporting a song title.",
            )
            return

        identity = (cleaned.title, cleaned.artist)
        if self._active_identity == identity:
            if self._pending_track is not None:
                self._debounce_timer.stop()
                self._pending_track = None
            self._playback.update(snapshot.position, snapshot.status, now)
            self._set_playing(snapshot.status == STATUS_PLAYING)
            self.refresh_active_line()
            return

        request = _TrackRequest(
            title=cleaned.title,
            artist=cleaned.artist,
            album=snapshot.album.strip(),
            duration=snapshot.duration,
            position=snapshot.position,
            status=snapshot.status,
            observed_at=now,
        )
        restart_timer = (
            self._pending_track is None
            or self._pending_track.identity != request.identity
        )
        self._pending_track = request
        # Keep the old lyrics frozen while waiting for the metadata to settle.
        self._set_playing(False)
        if restart_timer:
            self._debounce_timer.start()

    def _commit_pending_track(self) -> None:
        track = self._pending_track
        self._pending_track = None
        if track is None:
            return
        if track.identity == self._active_identity:
            return

        self._playback.update(track.position, track.status, track.observed_at)
        self._set_playing(track.status == STATUS_PLAYING)
        self._active_identity = track.identity
        self._generation += 1
        generation = self._generation

        self._result = None
        self._set_plain_mode(False)
        self._set_lines([])
        self._set_active_index(-1)
        self._set_offset(0.0)
        self._set_track(track.title, track.artist)
        self._update_flags()
        self._set_state(STATE_LOADING, "Looking up lyrics…")
        self._submit_fetch(generation, track)

    def _enter_empty_state(self, state: str, message: str) -> None:
        self._debounce_timer.stop()
        self._pending_track = None
        self._active_identity = None
        self._generation += 1
        self._playback.reset(self._clock_fn())
        self._set_playing(False)
        self._result = None
        self._set_plain_mode(False)
        self._set_lines([])
        self._set_active_index(-1)
        self._set_track("", "")
        self._set_offset(0.0)
        self._update_flags()
        self._set_state(state, message)

    def _clear_lyrics(self) -> None:
        self._result = None
        self._set_plain_mode(False)
        self._set_lines([])
        self._set_active_index(-1)
        self._update_flags()

    # ------------------------------------------------------------------
    # Active line, timing offset and plain mode

    @Slot()
    def refresh_active_line(self) -> None:
        if (
            self._state != STATE_SYNCED
            or self._result is None
            or self._plain_mode
        ):
            self._set_active_index(-1)
            return
        position = self._playback.current_position(self._clock_fn())
        index = active_line_index(
            self._result.synced_lines, position, self._offset
        )
        self._set_active_index(index)

    @Slot(float)
    def stepOffset(self, delta: float) -> None:
        if not self._timing_available:
            return
        self._set_offset(self._offset + delta)
        self.refresh_active_line()

    @Slot()
    def togglePlainMode(self) -> None:
        if not self._can_toggle_plain or self._result is None:
            return
        if self._plain_mode:
            self._set_plain_mode(False)
            self._set_lines([line.text for line in self._result.synced_lines])
            self.refresh_active_line()
        else:
            self._set_plain_mode(True)
            self._set_lines(list(self._result.plain_lines))
            self._set_active_index(-1)

    # ------------------------------------------------------------------
    # State helpers that emit only on actual changes

    def _set_lines(self, lines: list[str]) -> None:
        if lines != self._lines:
            self._lines = lines
            self.linesChanged.emit()

    def _set_active_index(self, index: int) -> None:
        if index != self._active_index:
            self._active_index = index
            self.activeIndexChanged.emit()

    def _set_track(self, title: str, artist: str) -> None:
        if title != self._track_title or artist != self._track_artist:
            self._track_title = title
            self._track_artist = artist
            self.trackChanged.emit()

    def _set_state(self, state: str, message: str) -> None:
        if state != self._state:
            self._state = state
            self.stateChanged.emit()
        if message != self._message:
            self._message = message
            self.messageChanged.emit()
        self._update_flags()
        self._update_badge()

    def _set_plain_mode(self, value: bool) -> None:
        if value != self._plain_mode:
            self._plain_mode = value
            self.plainModeChanged.emit()
        self._update_flags()

    def _set_offset(self, value: float) -> None:
        value = round(float(value), 3)
        if value != self._offset:
            self._offset = value
            self.offsetChanged.emit()

    def _set_playing(self, playing: bool) -> None:
        self._playback.playing = playing
        self._update_badge()

    def _update_flags(self) -> None:
        can_toggle = (
            self._result is not None
            and self._result.kind == "synced"
            and bool(self._result.synced_lines)
            and bool(self._result.plain_lines)
        )
        timing = (
            self._state == STATE_SYNCED
            and self._result is not None
            and not self._plain_mode
        )
        if can_toggle != self._can_toggle_plain:
            self._can_toggle_plain = can_toggle
            self.canTogglePlainChanged.emit()
        if timing != self._timing_available:
            self._timing_available = timing
            self.timingChanged.emit()

    def _update_badge(self) -> None:
        if self._state == STATE_LOADING:
            badge = "LOADING"
        elif self._state == STATE_ERROR:
            badge = "ERROR"
        elif self._state == STATE_IDLE:
            badge = (
                self._player_status.upper()
                if self._player_status is not None
                else "NO PLAYER"
            )
        else:
            badge = "PLAYING" if self._player_status == STATUS_PLAYING else "PAUSED"
        if badge != self._badge:
            self._badge = badge
            self.badgeChanged.emit()
