"""Command-line entry points for Lyriglide."""

from __future__ import annotations

import argparse
import math
import sys
from collections.abc import Sequence

from . import APP_NAME, __version__
from .lrclib import (
    LyricsAPIError,
    LyricsNetworkError,
    LyricsRateLimitedError,
    LyricsResult,
)
from .lrc import format_timestamp
from .player import (
    BackendUnavailableError,
    PlayerError,
    PlayerSnapshot,
    list_players,
    query_status,
    read_current,
)
from .service import LookupOutcome, LyricsService
from .titles import clean_track


def _format_clock(seconds: float | None, *, nearest: bool = False) -> str:
    if seconds is None:
        return "?:??"
    total = max(0, int(round(seconds)) if nearest else int(seconds))
    minutes, remainder = divmod(total, 60)
    hours, minutes = divmod(minutes, 60)
    if hours:
        return f"{hours}:{minutes:02d}:{remainder:02d}"
    return f"{minutes}:{remainder:02d}"


def _format_seconds(seconds: float | None) -> str:
    return "unknown" if seconds is None else f"{seconds:.1f} s"


def _print_now_playing(snapshot: PlayerSnapshot) -> None:
    cleaned = clean_track(snapshot.title, snapshot.artist)
    artist = cleaned.artist or "(unknown)"

    print(f"Now playing: {cleaned.title} - {artist}")
    print(f"  Player:   {snapshot.player} ({snapshot.status})")
    print(f"  Track:    {cleaned.title}")
    print(f"  Artist:   {artist}")
    print(f"  Album:    {snapshot.album or '(unknown)'}")
    print(
        f"  Duration: {_format_clock(snapshot.duration, nearest=True)} "
        f"({_format_seconds(snapshot.duration)})"
    )
    print(
        f"  Position: {_format_clock(snapshot.position)} "
        f"({_format_seconds(snapshot.position)})"
    )

    raw_title = snapshot.title or "(empty)"
    raw_artist = snapshot.artist or "(empty)"
    if raw_title != cleaned.title or raw_artist != cleaned.artist:
        print(f"  Raw:      title={raw_title!r}, artist={raw_artist!r}")


def _print_no_active_player() -> None:
    try:
        players = list_players()
    except PlayerError as exc:
        print(f"Lyriglide: {exc}", file=sys.stderr)
        return

    if not players:
        if sys.platform.startswith("win"):
            print(
                "No Windows media sessions found. Start Spotify, or play a "
                "song/video in a browser such as Edge, Chrome or Firefox.",
                file=sys.stderr,
            )
        else:
            print(
                "No MPRIS media players found. Start Spotify, or play a video/song "
                "in a browser with MPRIS support (Chromium, Chrome, Firefox).",
                file=sys.stderr,
            )
        return

    details: list[str] = []
    for player in players:
        try:
            status = query_status(player)
        except PlayerError:
            status = "unavailable"
        details.append(f"{player} ({status})")
    print(
        "No player is currently playing or paused. Players seen: "
        + ", ".join(details)
        + ". Start playback and try again.",
        file=sys.stderr,
    )


def _cmd_now_playing() -> int:
    try:
        snapshot = read_current()
    except BackendUnavailableError as exc:
        print(f"Lyriglide: {exc}", file=sys.stderr)
        return 1
    except PlayerError as exc:
        print(f"Lyriglide: could not read player state: {exc}", file=sys.stderr)
        return 1

    if snapshot is None:
        _print_no_active_player()
        return 1

    _print_now_playing(snapshot)
    return 0


def _lookup_label(title: str, artist: str) -> str:
    if artist:
        return f"{title} - {artist}"
    return f"{title} (artist unknown)"


def _no_lyrics_message(title: str, artist: str) -> str:
    quoted_title = f'"{title}"'
    if artist:
        return f"No lyrics found on LRCLIB for {quoted_title} by \"{artist}\"."
    return f"No lyrics found on LRCLIB for {quoted_title}."


def _print_lyrics_result(title: str, artist: str, outcome: LookupOutcome) -> None:
    result: LyricsResult | None = outcome.result
    if result is None:
        print(_no_lyrics_message(title, artist), file=sys.stderr)
        return

    record = result.record
    match = (
        f"{record.artist_name} - {record.track_name}"
        if record.artist_name
        else record.track_name
    )
    if record.id is not None:
        match = f"#{record.id} - {match}"

    kind_label = {
        "synced": "Synced",
        "plain": "Plain (unsynced)",
        "instrumental": "Instrumental (no lyrics)",
    }[result.kind]
    source_state = "cache hit" if outcome.from_cache else "network request"

    print(f"Lyrics for: {_lookup_label(title, artist)}")
    print(f"  LRCLIB:  {match}")
    print(f"  Source:  /api/{record.source} ({source_state})")
    print(f"  Type:    {kind_label}")

    if result.kind == "instrumental":
        print()
        print("LRCLIB marks this recording as instrumental, so there are no lyrics to show.")
        return

    print()
    if result.kind == "synced":
        for line in result.synced_lines:
            print(f"[{format_timestamp(line.time)}] {line.text}")
    else:
        for line in result.plain_lines:
            print(line)


def _cmd_demo() -> int:
    try:
        from .gui import run_demo
    except ImportError as exc:
        print(
            f"Lyriglide: could not start the lyric demo (PySide6/Qt is unavailable: {exc})",
            file=sys.stderr,
        )
        return 1
    return run_demo()


def _cmd_gui() -> int:
    try:
        from .gui import run_live
    except ImportError as exc:
        print(
            f"Lyriglide: could not start the lyric window (PySide6/Qt is unavailable: {exc})",
            file=sys.stderr,
        )
        return 1
    return run_live()


def _cmd_lyrics(args: argparse.Namespace) -> int:
    if args.title is not None:
        # Overrides simulate raw player metadata, so run the same cleaning.
        cleaned = clean_track(args.title, args.artist or "")
        album = (args.album or "").strip()
        duration = args.duration
    else:
        try:
            snapshot = read_current()
        except BackendUnavailableError as exc:
            print(f"Lyriglide: {exc}", file=sys.stderr)
            return 1
        except PlayerError as exc:
            print(f"Lyriglide: could not read player state: {exc}", file=sys.stderr)
            return 1

        if snapshot is None:
            _print_no_active_player()
            return 1

        cleaned = clean_track(snapshot.title, snapshot.artist)
        album = snapshot.album
        duration = snapshot.duration

    title = cleaned.title
    artist = cleaned.artist
    service = LyricsService()

    try:
        outcome = service.fetch(
            title,
            artist,
            album,
            duration,
            use_cache=not args.no_cache,
        )
    except LyricsRateLimitedError as exc:
        print(f"Lyriglide: {exc}.", file=sys.stderr)
        return 1
    except LyricsNetworkError as exc:
        print(f"Lyriglide: {exc}", file=sys.stderr)
        return 1
    except LyricsAPIError as exc:
        print(f"Lyriglide: LRCLIB request failed: {exc}", file=sys.stderr)
        return 1

    _print_lyrics_result(title, artist, outcome)
    return 0 if outcome.result is not None else 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="lyriglide",
        description=f"{APP_NAME} {__version__} - synced lyrics for the song playing on your desktop.",
    )
    parser.add_argument(
        "--demo",
        action="store_true",
        help=(
            "open the lyric window with fake lines advancing every 2 seconds "
            "(does not touch playerctl, LRCLIB or the cache)"
        ),
    )
    subparsers = parser.add_subparsers(dest="command", metavar="COMMAND")
    subparsers.add_parser(
        "gui",
        help="open the lyric window and follow the current player",
    )
    subparsers.add_parser(
        "now-playing",
        help="print the song and metadata reported by the current media player",
    )
    lyrics_parser = subparsers.add_parser(
        "lyrics",
        help="fetch and print lyrics for the current song or a specified track",
        description=(
            "Look up lyrics on LRCLIB. By default the current player track is used; "
            "use --title to query another track without reading the player. "
            "Override values are cleaned like raw player metadata."
        ),
    )
    lyrics_parser.add_argument(
        "--title",
        help="raw track title; skips the player lookup (cleaned before querying)",
    )
    lyrics_parser.add_argument("--artist", help="raw artist/channel for --title")
    lyrics_parser.add_argument("--album", help="album for --title (optional)")
    lyrics_parser.add_argument(
        "--duration",
        type=float,
        help="duration in seconds for --title (optional, improves /api/get matching)",
    )
    lyrics_parser.add_argument(
        "--no-cache",
        action="store_true",
        help="ignore cached lyrics and fetch fresh from LRCLIB (updates the cache)",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.demo:
        if args.command is not None:
            parser.error("--demo cannot be combined with a command")
        return _cmd_demo()

    if args.command == "gui":
        return _cmd_gui()

    if args.command == "lyrics":
        if args.title is None and any(
            value is not None
            for value in (args.artist, args.album, args.duration)
        ):
            parser.error("--artist, --album and --duration require --title")
        if args.title is not None and not args.title.strip():
            parser.error("--title must not be empty")
        if args.duration is not None and (
            not math.isfinite(args.duration) or args.duration <= 0
        ):
            parser.error("--duration must be a positive number of seconds")
        return _cmd_lyrics(args)

    if args.command == "now-playing":
        return _cmd_now_playing()

    parser.print_help()
    return 0
