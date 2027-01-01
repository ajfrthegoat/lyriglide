from __future__ import annotations

from datetime import datetime, timedelta, timezone
from enum import IntEnum

import pytest

import lyricsync.player as player
import lyricsync.winplayer as winplayer
from lyricsync.player import BackendUnavailableError


class FakePlaybackStatus(IntEnum):
    CLOSED = 0
    OPENED = 1
    CHANGING = 2
    STOPPED = 3
    PLAYING = 4
    PAUSED = 5


class FakeAsync:
    def __init__(self, value=None, error=None):
        self._value = value
        self._error = error

    def get(self):
        if self._error is not None:
            raise self._error
        return self._value


class FakePlaybackInfo:
    def __init__(self, status: FakePlaybackStatus):
        self.playback_status = status


class FakeProperties:
    def __init__(
        self,
        *,
        title: str = "",
        artist: str = "",
        album: str = "",
        error=None,
    ) -> None:
        self.title = title
        self.artist = artist
        self.album_title = album
        self._error = error


class FakeTimeline:
    def __init__(
        self,
        *,
        position: timedelta | None = None,
        end_time: timedelta | None = None,
        start_time: timedelta = timedelta(0),
        last_updated_time: datetime | None = None,
    ) -> None:
        self.position = position
        self.end_time = end_time
        self.start_time = start_time
        self.last_updated_time = last_updated_time


class FakeSession:
    def __init__(
        self,
        name: str,
        *,
        status: FakePlaybackStatus,
        title: str = "",
        artist: str = "",
        album: str = "",
        timeline: FakeTimeline | None = None,
        properties_error=None,
    ) -> None:
        self.source_app_user_model_id = name
        self._status = status
        self._properties = FakeProperties(
            title=title, artist=artist, album=album, error=properties_error
        )
        self._timeline = timeline

    def get_playback_info(self):
        return FakePlaybackInfo(self._status)

    def try_get_media_properties_async(self):
        if self._properties._error is not None:
            return FakeAsync(error=self._properties._error)
        return FakeAsync(self._properties)

    def get_timeline_properties(self):
        if self._timeline is None:
            raise RuntimeError("no timeline")
        return self._timeline


class FakeManager:
    def __init__(self, sessions, current=None):
        self._sessions = list(sessions)
        self._current = current

    def get_sessions(self):
        return list(self._sessions)

    def get_current_session(self):
        return self._current


def make_manager_factory(manager):
    return lambda: FakeAsync(manager)


def read(manager, **kwargs):
    return winplayer.read_current(
        manager_factory=make_manager_factory(manager),
        status_enum=FakePlaybackStatus,
        **kwargs,
    )


def test_playing_session_beats_paused_and_extrapolates_position() -> None:
    updated = datetime(2026, 1, 1, 12, 0, 0, tzinfo=timezone.utc)
    now = updated + timedelta(seconds=5)
    playing = FakeSession(
        "Spotify.exe",
        status=FakePlaybackStatus.PLAYING,
        title="Arctic Monkeys - 505 (Official Video)",
        artist="Arctic Monkeys - Topic",
        album="Favourite Worst Nightmare",
        timeline=FakeTimeline(
            position=timedelta(seconds=10),
            end_time=timedelta(seconds=253),
            last_updated_time=updated,
        ),
    )
    paused = FakeSession(
        "Chrome.exe",
        status=FakePlaybackStatus.PAUSED,
        title="Other",
        artist="Someone",
        timeline=FakeTimeline(
            position=timedelta(seconds=40),
            end_time=timedelta(seconds=200),
            last_updated_time=updated,
        ),
    )
    snap = read(
        FakeManager([paused, playing], current=paused),
        now_fn=lambda: now,
    )
    assert snap is not None
    assert snap.player == "Spotify.exe"
    assert snap.status == "Playing"
    assert snap.title == "Arctic Monkeys - 505 (Official Video)"
    assert snap.artist == "Arctic Monkeys - Topic"
    assert snap.album == "Favourite Worst Nightmare"
    assert snap.duration == pytest.approx(253.0)
    assert snap.position == pytest.approx(15.0)


def test_paused_session_does_not_extrapolate_and_honors_preferred_tie() -> None:
    updated = datetime(2026, 1, 1, 12, 0, 0, tzinfo=timezone.utc)
    later = updated + timedelta(minutes=20)
    first = FakeSession(
        "AppA.exe",
        status=FakePlaybackStatus.PAUSED,
        title="One",
        artist="Artist",
        timeline=FakeTimeline(
            position=timedelta(seconds=78.5),
            end_time=timedelta(seconds=200),
            last_updated_time=updated,
        ),
    )
    second = FakeSession(
        "AppB.exe",
        status=FakePlaybackStatus.PAUSED,
        title="Two",
        artist="Artist",
        timeline=FakeTimeline(
            position=timedelta(seconds=30),
            end_time=timedelta(seconds=180),
            last_updated_time=updated,
        ),
    )
    snap = read(
        FakeManager([first, second]),
        preferred="AppB.exe",
        now_fn=lambda: later,
    )
    assert snap is not None
    assert snap.player == "AppB.exe"
    assert snap.title == "Two"
    assert snap.position == pytest.approx(30.0)
    assert snap.duration == pytest.approx(180.0)


def test_stopped_sessions_are_ignored_and_bad_metadata_falls_through() -> None:
    stopped = FakeSession(
        "Closed.exe",
        status=FakePlaybackStatus.STOPPED,
        title="Ignored",
    )
    assert read(FakeManager([stopped])) is None

    broken_playing = FakeSession(
        "Broken.exe",
        status=FakePlaybackStatus.PLAYING,
        title="Broken",
        properties_error=OSError("session closed"),
    )
    paused = FakeSession(
        "Paused.exe",
        status=FakePlaybackStatus.PAUSED,
        title="Fallback",
        artist="Artist",
        timeline=FakeTimeline(
            position=timedelta(seconds=3),
            end_time=timedelta(seconds=100),
            start_time=timedelta(0),
        ),
    )
    snap = read(FakeManager([broken_playing, paused]))
    assert snap is not None
    assert snap.player == "Paused.exe"
    assert snap.title == "Fallback"
    assert snap.duration == pytest.approx(100.0)
    assert snap.position == pytest.approx(3.0)


def test_missing_or_invalid_timeline_returns_no_duration_or_position() -> None:
    session = FakeSession(
        "Player.exe",
        status=FakePlaybackStatus.PLAYING,
        title="Song",
        artist="Artist",
    )
    snap = read(FakeManager([session]))
    assert snap is not None
    assert snap.duration is None
    assert snap.position is None

    bogus = FakeSession(
        "Player.exe",
        status=FakePlaybackStatus.PLAYING,
        title="Song",
        timeline=FakeTimeline(
            position=timedelta(seconds=10),
            end_time=timedelta(seconds=60),
            # Windows default / untouched timestamp: must not add elapsed time.
            last_updated_time=datetime(1601, 1, 1, tzinfo=timezone.utc),
        ),
    )
    snap = read(
        FakeManager([bogus]),
        now_fn=lambda: datetime(2026, 1, 1, tzinfo=timezone.utc),
    )
    assert snap is not None
    assert snap.position == pytest.approx(10.0)


def test_position_is_clamped_to_duration_and_handles_naive_timestamps() -> None:
    timeline = FakeTimeline(
        position=timedelta(seconds=59),
        end_time=timedelta(seconds=60),
        last_updated_time=datetime(2026, 1, 1, 12, 0, 0),
    )
    position = winplayer._position_seconds(
        timeline,
        True,
        now=datetime(2026, 1, 1, 12, 0, 10, tzinfo=timezone.utc),
    )
    assert position == pytest.approx(60.0)


def test_list_players_and_query_status_use_smtc_sessions() -> None:
    playing = FakeSession(
        "Spotify.exe", status=FakePlaybackStatus.PLAYING, title="Song"
    )
    paused = FakeSession(
        "Chrome.exe", status=FakePlaybackStatus.PAUSED, title="Song"
    )
    factory = make_manager_factory(FakeManager([playing, paused]))
    assert winplayer.list_players(manager_factory=factory) == [
        "Spotify.exe",
        "Chrome.exe",
    ]
    assert (
        winplayer.query_status(
            "Spotify.exe",
            manager_factory=factory,
            status_enum=FakePlaybackStatus,
        )
        == "Playing"
    )
    assert (
        winplayer.query_status(
            "Chrome.exe",
            manager_factory=factory,
            status_enum=FakePlaybackStatus,
        )
        == "Paused"
    )
    with pytest.raises(winplayer.PlayerUnavailableError):
        winplayer.query_status(
            "Missing.exe",
            manager_factory=factory,
            status_enum=FakePlaybackStatus,
        )


def test_missing_pywinrt_raises_friendly_backend_error(monkeypatch) -> None:
    import builtins

    real_import = builtins.__import__

    def fake_import(name, *args, **kwargs):
        if name.startswith("winrt"):
            raise ModuleNotFoundError("No module named 'winrt'")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", fake_import)
    with pytest.raises(BackendUnavailableError) as info:
        winplayer._load_winrt()
    assert "pywinrt" in str(info.value)
    assert "requirements.txt" in str(info.value)


def test_player_facade_dispatches_to_windows_backend(monkeypatch) -> None:
    snapshot = player.PlayerSnapshot(
        player="Spotify.exe",
        status="Playing",
        title="505",
        artist="Arctic Monkeys",
    )
    calls: list[object] = []
    monkeypatch.setattr(player, "_is_windows", lambda: True)
    monkeypatch.setattr(
        winplayer,
        "read_current",
        lambda preferred=None: calls.append(preferred) or snapshot,
    )
    monkeypatch.setattr(winplayer, "list_players", lambda: ["Spotify.exe"])
    monkeypatch.setattr(
        winplayer, "query_status", lambda name: calls.append(name) or "Playing"
    )

    assert player.read_current(preferred="Spotify.exe") is snapshot
    assert player.list_players() == ["Spotify.exe"]
    assert player.query_status("Spotify.exe") == "Playing"
    assert calls == ["Spotify.exe", "Spotify.exe"]
