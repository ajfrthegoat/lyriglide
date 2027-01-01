from __future__ import annotations

import os
import sys
import threading
import time

import pytest
from PySide6.QtCore import QCoreApplication
from PySide6.QtGui import QGuiApplication
from PySide6.QtTest import QTest

from lyriglide.controller import (
    LiveController,
    PlaybackClock,
    active_line_index,
    format_offset,
)
from lyriglide.lrc import LyricLine
from lyriglide.lrclib import (
    LyricsNetworkError,
    LyricsRateLimitedError,
    LyricsRecord,
    LyricsResult,
)
from lyriglide.player import PlayerSnapshot, PlayerctlNotFoundError
from lyriglide.service import LookupOutcome


@pytest.fixture(scope="session")
def qt_app():
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    app = QGuiApplication.instance()
    if app is None:
        app = QGuiApplication(sys.argv[:1])
    yield app


def wait_until(predicate, timeout_ms: int = 3000) -> bool:
    deadline = time.monotonic() + timeout_ms / 1000
    while time.monotonic() < deadline:
        if predicate():
            return True
        QTest.qWait(10)
    return bool(predicate())


def snapshot(
    *,
    title: str = "505",
    artist: str = "Arctic Monkeys",
    status: str = "Playing",
    position: float | None = 0.0,
    duration: float | None = 253.0,
    album: str = "Favourite Worst Nightmare",
) -> PlayerSnapshot:
    return PlayerSnapshot(
        player="spotify",
        status=status,
        title=title,
        artist=artist,
        album=album,
        duration=duration,
        position=position,
    )


def make_synced(
    title: str = "505",
    artist: str = "Arctic Monkeys",
    texts: tuple[str, ...] = ("One", "Two", "Three"),
    plain_texts: tuple[str, ...] | None = None,
) -> LyricsResult:
    synced = "\n".join(
        f"[00:{index * 4 + 1:02d}.00]{text}" for index, text in enumerate(texts)
    )
    plain = "\n".join(plain_texts) if plain_texts is not None else None
    record = LyricsRecord.from_cache_dict(
        {
            "id": 1,
            "trackName": title,
            "artistName": artist,
            "albumName": "Album",
            "duration": 253,
            "instrumental": False,
            "syncedLyrics": synced,
            "plainLyrics": plain,
            "source": "get",
        }
    )
    return LyricsResult.from_record(record)


def make_plain(
    title: str = "505",
    artist: str = "Arctic Monkeys",
    lines: tuple[str, ...] = ("Plain one", "Plain two"),
) -> LyricsResult:
    record = LyricsRecord.from_cache_dict(
        {
            "id": 2,
            "trackName": title,
            "artistName": artist,
            "albumName": "Album",
            "duration": 253,
            "instrumental": False,
            "syncedLyrics": None,
            "plainLyrics": "\n".join(lines),
            "source": "search",
        }
    )
    return LyricsResult.from_record(record)


def make_instrumental(title: str = "505", artist: str = "Arctic Monkeys") -> LyricsResult:
    record = LyricsRecord.from_cache_dict(
        {
            "id": 3,
            "trackName": title,
            "artistName": artist,
            "albumName": "Album",
            "duration": 253,
            "instrumental": True,
            "syncedLyrics": None,
            "plainLyrics": None,
            "source": "get",
        }
    )
    return LyricsResult.from_record(record)


class StubService:
    def __init__(self, handler=None, results=None, error=None) -> None:
        self.handler = handler
        self.results = results or {}
        self.error = error
        self.queries: list[tuple[str, str, str, float | None]] = []
        self.threads: list[int] = []
        self._lock = threading.Lock()

    def fetch(self, title, artist="", album="", duration=None):
        with self._lock:
            self.queries.append((title, artist, album, duration))
            self.threads.append(threading.get_ident())
        if self.handler is not None:
            return self.handler(title, artist, album, duration)
        if self.error is not None:
            raise self.error
        if title in self.results:
            value = self.results[title]
            if isinstance(value, Exception):
                raise value
            return LookupOutcome(result=value, from_cache=True)
        return LookupOutcome(result=None, from_cache=False)


def make_controller(service: StubService, **kwargs) -> LiveController:
    reader = kwargs.pop("reader", lambda: None)
    clock = kwargs.pop("clock", lambda: 0.0)
    return LiveController(
        service=service,
        reader=reader,
        clock=clock,
        metadata_debounce_ms=kwargs.pop("metadata_debounce_ms", 25),
        poll_interval_ms=kwargs.pop("poll_interval_ms", 20),
        tick_interval_ms=kwargs.pop("tick_interval_ms", 10),
        **kwargs,
    )


def load_synced(controller: LiveController, snap: PlayerSnapshot | None = None) -> None:
    controller.handle_snapshot(snap or snapshot(), now=0.0)
    assert wait_until(lambda: controller.state == "synced")


# ----------------------------------------------------------------------
# Pure timing helpers


def test_active_line_index_uses_position_offset_and_clamps() -> None:
    lines = (
        LyricLine(1.0, "one"),
        LyricLine(5.0, "two"),
        LyricLine(9.0, "three"),
    )
    assert active_line_index(lines, 0.0) == 0
    assert active_line_index(lines, 1.0) == 0
    assert active_line_index(lines, 4.99) == 0
    assert active_line_index(lines, 5.0) == 1
    assert active_line_index(lines, 9.0) == 2
    assert active_line_index(lines, 20.0) == 2
    assert active_line_index(lines, 4.8, offset=0.5) == 1
    assert active_line_index(lines, 5.0, offset=-0.5) == 0
    assert active_line_index((), 0.0) == -1


def test_playback_clock_advances_pauses_and_handles_seek() -> None:
    clock = PlaybackClock()
    clock.update(10.0, "Playing", 100.0)
    assert clock.current_position(102.0) == pytest.approx(12.0)

    clock.update(None, "Playing", 102.0)
    assert clock.current_position(104.0) == pytest.approx(14.0)

    clock.update(12.0, "Paused", 104.0)
    assert clock.current_position(500.0) == pytest.approx(12.0)

    # A seek while paused moves the position immediately.
    clock.update(90.0, "Paused", 500.0)
    assert clock.current_position(500.0) == pytest.approx(90.0)

    clock.update(60.0, "Playing", 510.0)
    assert clock.current_position(512.0) == pytest.approx(62.0)


def test_format_offset() -> None:
    assert format_offset(0.0) == "0.0 s"
    assert format_offset(0.5) == "+0.5 s"
    assert format_offset(-0.5) == "-0.5 s"
    assert format_offset(1.0) == "+1.0 s"


# ----------------------------------------------------------------------
# Controller timing, pause, seek, offset and track changes


def test_synced_lyrics_follow_position_pause_seek_and_offset(qt_app) -> None:
    now = [0.0]
    service = StubService(results={"505": make_synced()})
    controller = make_controller(service, clock=lambda: now[0])
    try:
        controller.handle_snapshot(
            snapshot(
                title="Arctic Monkeys - 505 (Official Video)",
                artist="Arctic Monkeys - Topic",
                position=0.0,
            ),
            now=0.0,
        )
        assert wait_until(lambda: controller.state == "synced")
        assert controller.trackTitle == "505"
        assert controller.trackArtist == "Arctic Monkeys"
        assert controller.lines == ["One", "Two", "Three"]
        assert controller.activeIndex == 0
        assert controller.timingAvailable is True
        assert controller.plainMode is False
        assert controller.badgeText == "PLAYING"
        assert service.queries == [
            (
                "505",
                "Arctic Monkeys",
                "Favourite Worst Nightmare",
                253.0,
            )
        ]

        # The active line advances with elapsed playback time.
        now[0] = 5.5
        controller.refresh_active_line()
        assert controller.activeIndex == 1
        now[0] = 4.8
        controller.refresh_active_line()
        assert controller.activeIndex == 0

        # Timing buttons step by 0.5 s and update the line immediately.
        controller.stepOffset(0.5)
        assert controller.offsetSeconds == 0.5
        assert controller.offsetLabel == "+0.5 s"
        assert controller.activeIndex == 1
        assert controller.timingAvailable is True

        controller.stepOffset(-0.5)
        assert controller.offsetSeconds == 0.0
        assert controller.activeIndex == 0

        now[0] = 5.5
        controller.refresh_active_line()
        assert controller.activeIndex == 1

        # Pause freezes the clock at the snapshot position.
        controller.handle_snapshot(
            snapshot(status="Paused", position=5.5), now=5.5
        )
        assert controller.badgeText == "PAUSED"
        now[0] = 400.0
        controller.refresh_active_line()
        assert controller.activeIndex == 1

        # A seek while paused recomputes immediately.
        controller.handle_snapshot(
            snapshot(status="Paused", position=9.5), now=400.0
        )
        assert controller.activeIndex == 2

        # Seeking while playing also recomputes immediately.
        controller.handle_snapshot(
            snapshot(status="Playing", position=1.0), now=400.0
        )
        assert controller.badgeText == "PLAYING"
        assert controller.activeIndex == 0
    finally:
        controller.stop()


def test_track_change_resets_offset_and_refetches(qt_app) -> None:
    service = StubService(
        results={
            "505": make_synced(texts=("Old one", "Old two")),
            "New Song": make_synced(title="New Song", texts=("New one", "New two")),
        }
    )
    controller = make_controller(service)
    try:
        load_synced(controller, snapshot(title="505", artist="Arctic Monkeys"))
        controller.stepOffset(0.5)
        assert controller.offsetSeconds == 0.5

        controller.handle_snapshot(
            snapshot(title="New Song", artist="Other Artist"), now=0.0
        )
        # Debounce delays the lookup; old lyrics are not replaced immediately.
        assert len(service.queries) == 1
        assert wait_until(
            lambda: controller.state == "synced"
            and controller.trackTitle == "New Song"
        )
        assert controller.lines == ["New one", "New two"]
        assert controller.offsetSeconds == 0.0
        assert controller.offsetLabel == "0.0 s"
        assert [query[0] for query in service.queries] == ["505", "New Song"]
        assert service.queries[1][1] == "Other Artist"
    finally:
        controller.stop()


def test_debounce_ignores_half_updated_browser_metadata(qt_app) -> None:
    service = StubService(
        handler=lambda title, artist, album, duration: LookupOutcome(
            result=make_synced(title=title, artist=artist),
            from_cache=False,
        )
    )
    controller = make_controller(service)
    try:
        load_synced(controller, snapshot(title="505", artist="Old Artist"))

        # Browser players can briefly pair the new title with the old artist.
        controller.handle_snapshot(
            snapshot(title="New Song", artist="Old Artist"), now=0.0
        )
        QTest.qWait(5)
        controller.handle_snapshot(
            snapshot(title="New Song", artist="New Artist"), now=0.0
        )
        assert wait_until(
            lambda: controller.state == "synced"
            and controller.trackTitle == "New Song"
        )
        assert [(q[0], q[1]) for q in service.queries] == [
            ("505", "Old Artist"),
            ("New Song", "New Artist"),
        ]
    finally:
        controller.stop()


def test_transient_metadata_change_reverting_to_same_track_does_not_refetch(
    qt_app,
) -> None:
    service = StubService(results={"505": make_synced()})
    controller = make_controller(service)
    try:
        load_synced(controller)
        controller.handle_snapshot(
            snapshot(title="Half Updated", artist="Arctic Monkeys"), now=0.0
        )
        QTest.qWait(5)
        controller.handle_snapshot(
            snapshot(title="505", artist="Arctic Monkeys"), now=0.0
        )
        QTest.qWait(80)
        assert len(service.queries) == 1
        assert controller.state == "synced"
        assert controller.lines == ["One", "Two", "Three"]
    finally:
        controller.stop()


def test_stale_response_from_previous_track_is_discarded(qt_app) -> None:
    first_started = threading.Event()
    release_first = threading.Event()
    first_done = threading.Event()

    def handler(title, artist, album, duration):
        if title == "First":
            first_started.set()
            release_first.wait(timeout=3)
            first_done.set()
            return LookupOutcome(
                result=make_synced(title="First", texts=("Stale line",)),
                from_cache=False,
            )
        return LookupOutcome(
            result=make_synced(title=title, texts=("Fresh line",)),
            from_cache=False,
        )

    service = StubService(handler=handler)
    controller = make_controller(service)
    try:
        controller.handle_snapshot(
            snapshot(title="First", artist="Artist A"), now=0.0
        )
        assert wait_until(first_started.is_set)

        controller.handle_snapshot(
            snapshot(title="Second", artist="Artist B"), now=0.0
        )
        assert wait_until(
            lambda: controller.state == "synced"
            and controller.trackTitle == "Second"
        )
        assert controller.lines == ["Fresh line"]

        release_first.set()
        assert wait_until(first_done.is_set)
        QTest.qWait(100)
        assert controller.state == "synced"
        assert controller.trackTitle == "Second"
        assert controller.lines == ["Fresh line"]
    finally:
        release_first.set()
        controller.stop()


# ----------------------------------------------------------------------
# Plain lyrics, result states and threading


def test_plain_only_result_uses_plain_presentation_and_disables_timing(qt_app) -> None:
    service = StubService(results={"505": make_plain()})
    controller = make_controller(service)
    try:
        controller.handle_snapshot(snapshot(), now=0.0)
        assert wait_until(lambda: controller.state == "plain")
        assert controller.plainMode is True
        assert controller.canTogglePlain is False
        assert controller.timingAvailable is False
        assert controller.lines == ["Plain one", "Plain two"]
        assert controller.activeIndex == -1
        controller.stepOffset(0.5)
        assert controller.offsetSeconds == 0.0
    finally:
        controller.stop()


def test_plain_mode_toggle_keeps_all_lines_sharp_and_disables_timing(qt_app) -> None:
    service = StubService(
        results={
            "505": make_synced(
                texts=("Synced one", "Synced two"),
                plain_texts=("Plain one", "Plain two"),
            )
        }
    )
    controller = make_controller(service)
    try:
        load_synced(controller)
        assert controller.timingAvailable is True
        assert controller.canTogglePlain is True
        controller.stepOffset(0.5)
        assert controller.offsetSeconds == 0.5

        controller.togglePlainMode()
        assert controller.plainMode is True
        assert controller.lines == ["Plain one", "Plain two"]
        assert controller.activeIndex == -1
        assert controller.timingAvailable is False
        assert controller.canTogglePlain is True
        controller.stepOffset(0.5)
        assert controller.offsetSeconds == 0.5

        controller.togglePlainMode()
        assert controller.plainMode is False
        assert controller.lines == ["Synced one", "Synced two"]
        assert controller.timingAvailable is True
        assert controller.offsetSeconds == 0.5
        assert controller.activeIndex == 0
    finally:
        controller.stop()


@pytest.mark.parametrize(
    ("result", "expected_state", "message_part"),
    [
        (None, "not-found", "No lyrics found on LRCLIB"),
        (make_instrumental(), "instrumental", "instrumental"),
    ],
)
def test_not_found_and_instrumental_states(
    qt_app, result, expected_state, message_part
) -> None:
    service = StubService(results={"505": result})
    controller = make_controller(service)
    try:
        controller.handle_snapshot(snapshot(), now=0.0)
        assert wait_until(lambda: controller.state == expected_state)
        assert controller.lines == []
        assert controller.activeIndex == -1
        assert controller.timingAvailable is False
        assert message_part in controller.message
    finally:
        controller.stop()


@pytest.mark.parametrize(
    ("error", "message_part"),
    [
        (LyricsNetworkError("Could not reach LRCLIB: offline"), "offline"),
        (LyricsRateLimitedError(3.0), "rate limiting"),
    ],
)
def test_lookup_errors_show_friendly_error_state(qt_app, error, message_part) -> None:
    service = StubService(results={"505": error})
    controller = make_controller(service)
    try:
        controller.handle_snapshot(snapshot(), now=0.0)
        assert wait_until(lambda: controller.state == "error")
        assert controller.trackTitle == "505"
        assert controller.lines == []
        assert controller.activeIndex == -1
        assert controller.timingAvailable is False
        assert controller.badgeText == "ERROR"
        assert message_part in controller.message
        assert "Traceback" not in controller.message
    finally:
        controller.stop()


def test_polling_reads_player_on_worker_thread(qt_app) -> None:
    reader_threads: list[int] = []
    calls: list[int] = []

    def reader():
        reader_threads.append(threading.get_ident())
        calls.append(1)
        return snapshot()

    service = StubService(results={"505": make_synced()})
    controller = make_controller(service, reader=reader, poll_interval_ms=15)
    try:
        controller.start()
        assert wait_until(lambda: controller.state == "synced")
        assert len(calls) >= 1
        assert reader_threads[0] != threading.get_ident()
        assert service.threads and service.threads[0] != threading.get_ident()
    finally:
        controller.stop()


def test_no_player_and_playerctl_errors_show_clear_messages(qt_app) -> None:
    service = StubService()
    controller = make_controller(service)
    try:
        controller.handle_snapshot(None, now=0.0)
        assert controller.state == "idle"
        assert controller.badgeText == "NO PLAYER"
        assert controller.lines == []
        assert "No music playing" in controller.message
    finally:
        controller.stop()

    def failing_reader():
        raise PlayerctlNotFoundError("playerctl is not installed.")

    controller = make_controller(service, reader=failing_reader, poll_interval_ms=10)
    try:
        controller.start()
        assert wait_until(lambda: controller.state == "error")
        assert controller.badgeText == "ERROR"
        assert "playerctl is not installed" in controller.message
        assert controller.lines == []
    finally:
        controller.stop()


def test_qml_live_view_loads_and_exposes_stage4_controls(qt_app) -> None:
    from pathlib import Path

    from lyriglide.gui import QML_PATH, create_engine

    qml = Path(QML_PATH).read_text(encoding="utf-8")
    assert "title: lyricView.windowTitle" in qml
    assert "lyricView.stepOffset(-0.5)" in qml
    assert "lyricView.stepOffset(0.5)" in qml
    assert "lyricView.offsetLabel" in qml
    assert "lyricView.timingAvailable" in qml
    assert "lyricView.togglePlainMode()" in qml
    assert "lyricView.canTogglePlain" in qml
    assert "lyricView.plainMode" in qml
    assert "lyricView.message" in qml

    service = StubService(results={"505": make_synced()})
    controller = make_controller(service)
    engine = create_engine(controller)
    assert engine.rootObjects(), "LyricsView.qml failed to load with LiveController"
    win = engine.rootObjects()[0]
    try:
        assert win.title() == "Lyriglide"
        load_synced(controller)
        QTest.qWait(80)
        assert win.property("activeIndex") == 0
        assert win.property("title") == "Lyriglide"
    finally:
        del win
        del engine
        controller.stop()


def test_gui_command_starts_live_window(monkeypatch) -> None:
    import lyriglide.cli as cli
    import lyriglide.gui as gui

    calls: list[str] = []
    monkeypatch.setattr(gui, "run_live", lambda: calls.append("gui") or 0)
    assert cli.main(["gui"]) == 0
    assert calls == ["gui"]
