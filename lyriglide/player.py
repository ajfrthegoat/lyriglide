"""Read the active media player.

On Linux this module uses ``playerctl``/MPRIS; on Windows it delegates to the
System Media Transport Controls backend in :mod:`lyriglide.winplayer`.  It
performs small, bounded calls that can run from a worker thread while the UI
stays responsive.  Player selection prefers a player whose status is
``Playing``; paused players are used only when nothing is playing, and stopped
players are ignored.
"""

from __future__ import annotations

import re
import subprocess
import sys
from collections.abc import Sequence
from dataclasses import dataclass

__all__ = [
    "BackendUnavailableError",
    "PlayerError",
    "PlayerctlError",
    "PlayerctlNotFoundError",
    "PlayerUnavailableError",
    "PlayerSnapshot",
    "choose_player",
    "list_players",
    "query_status",
    "read_current",
    "read_player",
]

STATUS_PLAYING = "Playing"
STATUS_PAUSED = "Paused"
STATUS_STOPPED = "Stopped"
_KNOWN_STATUSES = (STATUS_PLAYING, STATUS_PAUSED, STATUS_STOPPED)

_FIELD_SEP = "\x1f"
_METADATA_FORMAT = _FIELD_SEP.join(
    ("{{title}}", "{{artist}}", "{{album}}", "{{mpris:length}}")
)
_WHITESPACE_RE = re.compile(r"\s+")
_TIMEOUT_SECONDS = 2.0


class PlayerError(RuntimeError):
    """Base class for media-backend failures."""


class BackendUnavailableError(PlayerError):
    """The platform media backend (playerctl or pywinrt) is unavailable."""


class PlayerctlError(PlayerError):
    """Base class for playerctl failures."""


class PlayerctlNotFoundError(BackendUnavailableError, PlayerctlError):
    """playerctl is not installed or not on PATH."""


class PlayerUnavailableError(PlayerError):
    """A player disappeared or rejected a media-backend command."""


def _is_windows() -> bool:
    return sys.platform.startswith("win")


def _windows_backend():
    from . import winplayer

    return winplayer


@dataclass(frozen=True, slots=True)
class PlayerSnapshot:
    """A single point-in-time reading of one media player."""

    player: str
    status: str
    title: str = ""
    artist: str = ""
    album: str = ""
    duration: float | None = None
    position: float | None = None


def _run_playerctl(args: Sequence[str], timeout: float = _TIMEOUT_SECONDS) -> subprocess.CompletedProcess[str]:
    try:
        return subprocess.run(
            ["playerctl", *args],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            check=False,
        )
    except FileNotFoundError as exc:
        raise PlayerctlNotFoundError(
            "playerctl is not installed. Install it with your package manager "
            "(for example: sudo apt install playerctl)."
        ) from exc
    except subprocess.TimeoutExpired as exc:
        raise PlayerUnavailableError("playerctl timed out") from exc
    except OSError as exc:
        raise PlayerctlError(f"could not run playerctl: {exc}") from exc


def _error_text(completed: subprocess.CompletedProcess[str]) -> str:
    return (completed.stderr or completed.stdout or "unknown playerctl error").strip()


def list_players() -> list[str]:
    """Return unique player names currently known to the platform backend.

    On Linux these are MPRIS names from ``playerctl -l``; on Windows they are
    System Media Transport Controls app identifiers.  ``playerctl -l`` exits
    non-zero when there are no players, which is a normal situation rather
    than an error.
    """

    if _is_windows():
        return _windows_backend().list_players()

    completed = _run_playerctl(["-l"])
    if completed.returncode != 0:
        return []

    players: list[str] = []
    seen: set[str] = set()
    for line in completed.stdout.splitlines():
        name = line.strip()
        if name and name not in seen:
            seen.add(name)
            players.append(name)
    return players


def query_status(player: str) -> str:
    """Return ``Playing``, ``Paused`` or ``Stopped`` for one player."""

    if _is_windows():
        return _windows_backend().query_status(player)

    completed = _run_playerctl(["-p", player, "status"])
    if completed.returncode != 0:
        raise PlayerUnavailableError(_error_text(completed))

    raw = completed.stdout.strip().splitlines()
    if not raw:
        raise PlayerUnavailableError(f"{player} returned an empty status")

    raw_status = raw[0].strip()
    for known in _KNOWN_STATUSES:
        if raw_status.casefold() == known.casefold():
            return known
    raise PlayerUnavailableError(f"{player} returned unknown status {raw_status!r}")


def choose_player(
    statuses: Sequence[tuple[str, str]], preferred: str | None = None
) -> str | None:
    """Choose a player from ``(name, status)`` pairs.

    Playing players always beat paused ones.  Within the same status the
    ``preferred`` player (generally the previously selected one) wins, which
    keeps the selection stable when several players are active.  Stopped or
    unknown-status players are never chosen.
    """

    best_name: str | None = None
    best_key: tuple[int, int] | None = None

    for index, (name, status) in enumerate(statuses):
        if status == STATUS_PLAYING:
            priority = 0
        elif status == STATUS_PAUSED:
            priority = 1
        else:
            continue
        key = (priority, 0 if name == preferred else 1)
        if best_key is None or key < best_key:
            best_key = key
            best_name = name

    return best_name


def _clean_field(value: str) -> str:
    return _WHITESPACE_RE.sub(" ", value.replace("\x00", " ")).strip()


def _parse_float(value: str) -> float | None:
    text = value.strip()
    if not text:
        return None
    try:
        number = float(text.splitlines()[0].strip())
    except (ValueError, IndexError):
        return None
    if number != number or number in (float("inf"), float("-inf")) or number < 0:
        return None
    return number


def _read_position(player: str) -> float | None:
    completed = _run_playerctl(["-p", player, "position"])
    if completed.returncode != 0:
        return None
    return _parse_float(completed.stdout)


def read_player(player: str, status: str | None = None) -> PlayerSnapshot:
    """Read metadata and position for one player.

    Raises :class:`PlayerUnavailableError` if the player cannot provide
    metadata anymore (for example, a browser tab that just closed).
    """

    current_status = status if status is not None else query_status(player)

    completed = _run_playerctl(["-p", player, "metadata", "--format", _METADATA_FORMAT])
    if completed.returncode != 0:
        raise PlayerUnavailableError(_error_text(completed))

    payload = completed.stdout.rstrip("\r\n")
    fields = payload.split(_FIELD_SEP) if payload else []
    fields += [""] * (4 - len(fields))
    title = _clean_field(fields[0])
    artist = _clean_field(fields[1])
    album = _clean_field(fields[2])
    length_microseconds = _parse_float(fields[3])
    duration = (
        length_microseconds / 1_000_000.0
        if length_microseconds is not None and length_microseconds > 0
        else None
    )

    position = _read_position(player)
    return PlayerSnapshot(
        player=player,
        status=current_status,
        title=title,
        artist=artist,
        album=album,
        duration=duration,
        position=position,
    )


def read_current(preferred: str | None = None) -> PlayerSnapshot | None:
    """Return a snapshot of the preferred active player, or ``None``.

    On Windows this uses the System Media Transport Controls backend.  On
    Linux all currently non-stopped MPRIS players are ranked with
    :func:`choose_player`; if the selected player vanishes between calls, the
    next candidate is tried.
    """

    if _is_windows():
        return _windows_backend().read_current(preferred=preferred)

    candidates: list[tuple[str, str]] = []
    for player in list_players():
        try:
            status = query_status(player)
        except PlayerctlError:
            continue
        if status in (STATUS_PLAYING, STATUS_PAUSED):
            candidates.append((player, status))

    while candidates:
        chosen = choose_player(candidates, preferred=preferred)
        if chosen is None:
            return None
        status = dict(candidates)[chosen]
        try:
            return read_player(chosen, status=status)
        except PlayerctlError:
            candidates = [(name, value) for name, value in candidates if name != chosen]

    return None
