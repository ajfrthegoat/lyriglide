from __future__ import annotations

from lyriglide.player import choose_player


def test_playing_player_beats_paused_player() -> None:
    statuses = [("chromium.instance1", "Paused"), ("spotify", "Playing")]
    assert choose_player(statuses) == "spotify"


def test_paused_player_is_used_when_nothing_is_playing() -> None:
    statuses = [("chromium.instance1", "Stopped"), ("spotify", "Paused")]
    assert choose_player(statuses) == "spotify"


def test_stopped_and_unknown_players_are_ignored() -> None:
    statuses = [("chromium.instance1", "Stopped"), ("vlc", "NoPlayer")]
    assert choose_player(statuses) is None


def test_preferred_player_wins_within_same_status() -> None:
    statuses = [("chromium.instance1", "Playing"), ("spotify", "Playing")]
    assert choose_player(statuses, preferred="spotify") == "spotify"
    assert choose_player(statuses, preferred="chromium.instance1") == "chromium.instance1"


def test_playing_player_beats_preferred_paused_player() -> None:
    statuses = [("chromium.instance1", "Playing"), ("spotify", "Paused")]
    assert choose_player(statuses, preferred="spotify") == "chromium.instance1"


def test_first_candidate_wins_without_preference() -> None:
    statuses = [("chromium.instance1", "Paused"), ("spotify", "Paused")]
    assert choose_player(statuses) == "chromium.instance1"
