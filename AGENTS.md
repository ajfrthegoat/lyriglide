# AGENTS.md

Guidance for anyone (human or AI) changing Lyriglide.

## What this is

Lyriglide is a desktop app that shows the lyrics for whatever song is currently
playing. On Linux it reads MPRIS metadata through `playerctl`; on Windows
10/11 (experimental) it reads System Media Transport Controls through the
PyWinRT packages. It fetches lyrics from [LRCLIB](https://lrclib.net) and
renders synced lyrics with Qt Quick (QML). The Python package is `lyriglide`;
on Linux the app is run from the repository root with
`.venv/bin/python -m lyriglide`. Packaging/install scripts are `install.sh`,
`install.bat`, `build_exe.bat` and `Lyriglide.spec`.

## Stage-gated workflow (important)

This project is built and reviewed in four stages. **Stop at the end of the
current stage, give the user exact test instructions, and wait for their OK
before starting the next stage.** Do not implement ahead.

| Stage | Scope | Status |
| --- | --- | --- |
| 1 | Scaffold, read the current song with playerctl, title cleaning, tests | Complete |
| 2 | LRCLIB client (`/api/get` then `/api/search`), local cache, LRC parsing, CLI output | Complete |
| 3 | Qt Quick lyric UI and animation in `--demo` mode (fake lines every 2 s) | Complete |
| 4 | Connect UI to the real player, timing controls, plain lyrics, final docs | Complete |

## Setup and commands

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements-dev.txt

.venv/bin/python -m pytest -q
.venv/bin/python -m lyriglide now-playing
.venv/bin/python -m lyriglide lyrics
.venv/bin/python -m lyriglide lyrics --no-cache
.venv/bin/python -m lyriglide lyrics --title "505 (Live)" --artist "Arctic Monkeys" --duration 253
.venv/bin/python -m lyriglide gui
.venv/bin/python -m lyriglide --demo
.venv/bin/pyside6-qmllint lyriglide/ui/LyricsView.qml
```

`requirements.txt` pins PySide6 and conditionally (on `win32`) the PyWinRT
packages `winrt-Windows.Media.Control`, `winrt-Windows.Media`,
`winrt-Windows.Foundation` and `winrt-Windows.Storage.Streams`;
`requirements-dev.txt` adds pytest. The app is not installed as a wheel, so
always run it from the repository root. `install.sh` creates `.venv`, checks
system packages and creates app-menu/desktop launchers on Linux; `install.bat`
creates `.venv`, installs dependencies and creates a no-console desktop
shortcut on Windows. `.gitattributes` enforces CRLF for `.bat` and LF for
`.sh`; `.gitignore` excludes `.venv`, Python/test caches and build output.

## Files

- `lyriglide/__init__.py` — app name and version.
- `lyriglide/__main__.py`, `lyriglide/cli.py` — argument parsing and command entry points.
- `lyriglide/player.py` — shared player snapshot/selection/errors plus the Linux `playerctl` backend and platform dispatch.
- `lyriglide/winplayer.py` — Windows 10/11 SMTC backend using lazy PyWinRT imports (`winrt.windows.media.control`), with timeline position extrapolation and testable manager injection.
- `install.sh`, `install.bat` — Linux/Windows installers (venv, dependencies, launchers/shortcut).
- `build_exe.bat`, `Lyriglide.spec`, `run_lyriglide.py` — one-folder windowed Windows PyInstaller build.
- `lyriglide/ui/lyriglide.svg`, `lyriglide/ui/lyriglide.ico` — app icons for Linux launchers and Windows shortcut/exe.
- `lyriglide/titles.py` — pure title/artist cleaning logic for messy browser metadata.
- `lyriglide/lrc.py` — pure LRC parser, plain-lyrics splitter and timestamp formatter.
- `lyriglide/lrclib.py` — LRCLIB models, HTTP transport/client, ranking, error/retry-after handling.
- `lyriglide/cache.py` — atomic JSON disk cache keyed by normalized title/artist/duration.
- `lyriglide/service.py` — cache-aware lookup orchestration (`LyricsService.fetch`).
- `lyriglide/demo.py` — fake demo lines and `DemoController` QML model (timer every 2 s).
- `lyriglide/controller.py` — `LiveController`, pure `PlaybackClock`/`active_line_index`, worker-thread polling and fetching, debounce/stale-response guards, offset/plain mode.
- `lyriglide/gui.py` — `QGuiApplication`/`QQmlApplicationEngine` bootstrap, `run_demo` and `run_live`.
- `lyriglide/ui/LyricsView.qml` — dark animated lyric window using `MultiEffect` blur, manual scroll, message states, timing buttons and plain-lyrics presentation.
- `tests/test_titles.py` — title-cleaning tests.
- `tests/test_player.py` — pure player-selection tests.
- `tests/test_winplayer.py` — Windows SMTC backend tests with mocked WinRT sessions/async operations (selection, metadata, timeline extrapolation, backend unavailable, platform dispatch).
- `tests/test_lrc.py` — lyric timestamp parsing, plain splitting and timestamp formatting tests.
- `tests/test_lrclib.py` — fake-transport client tests, fallback, rate limiting, ranking and record parsing.
- `tests/test_cache.py` — cache roundtrip, key normalization, corruption and failure tests.
- `tests/test_service.py` — cache-aware fetch flow tests.
- `tests/test_demo.py` — demo controller, `--demo` isolation, and QML offscreen behaviour tests.
- `tests/test_controller.py` — active-line/offset/pause/seek/track-change/debounce/stale-response, plain mode, result states, worker-threading and QML live tests.
- `README.md` — user-facing setup, usage and troubleshooting.
- `AGENTS.md` — this file.

## Known problems and verification notes

Verified from the current working tree:

- `.venv/bin/python -m pytest -q` passes: **210 tests**.
- `.venv/bin/pyside6-qmllint lyriglide/ui/LyricsView.qml` exits 0, but reports
  22 expected `Unqualified access` warnings for the `lyricView` context
  property (lines 15, 32, 101, 126, 135, 157, 191, 203, 272×2, 273, 365, 382,
  391, 392, 401, 418, 424, 428, 437, 445 and 457).
- **Offscreen rendering limitation:** under `QT_QPA_PLATFORM=offscreen` with
  `QQuickWindow.grabWindow()`, the header/footer render but lyric lines appear
  blank in this environment. On X11 the demo renders the centered active line,
  blur/fade and wrapped long line correctly. Tests therefore check QML
  properties, geometry and scrolling logic offscreen, not pixels.
- **QML teardown warnings:** ad-hoc scripts that let the controller be garbage
  collected before the window/engine log `TypeError: Cannot read property '...'
  of null` from QML bindings. `run_demo()`/`run_live()` keep controller and
  engine alive for the event loop and exit cleanly in a normal run; tests delete
  the window and engine before controller teardown.
- **Automated coverage gaps:** drag scrolling, runtime `blurEnabled` being false
  during manual scroll (the test only checks the QML source text), wrapped-line
  visual overlap, animation smoothness and window-close behavior are not
  automated. Live GUI runs against a real player/display have not been automated;
  Stage 4 tests use injected reader/service stubs and an offscreen Qt platform.
- **Live GUI requires a display and `playerctl`:** the polling worker turns
  missing `playerctl`, no active player, not-found, instrumental, network and
  rate-limit errors into window messages rather than tracebacks, but only a real
  desktop session exercises the actual X11 window and MPRIS players.
- **Windows status (experimental):** the SMTC backend is verified with mocked
  WinRT objects on Linux; it has **not been tested on a real Windows 10/11 PC**.
  `install.bat`, `build_exe.bat`, the PowerShell desktop shortcut and real
  PyWinRT/SMTC playback are untested on Windows. The PyInstaller spec includes
  the `lyriglide.winplayer` hidden import and conditionally the winrt namespace
  hidden imports/tables; `build_exe.bat` verifies the bundled winrt media table.
- **Platform note:** Windows pywinrt requires 64-bit CPython 3.11+; Linux
  supports Python 3.10+.
- **Git state:** branch `master` has no commits yet. Do not rely on git history
  to inspect earlier work. Before publishing, confirm no personal paths or
  secrets remain; `install.sh` generates desktop files instead of tracking a
  machine-specific `Lyriglide.desktop`.

## Current behaviour (all stages)

### Player (`player.py`, `winplayer.py`)

- Linux: lists players with `playerctl -l`, queries each status, and chooses a
  `Playing` player over a `Paused` one. A `preferred` player breaks ties within
  the same status and keeps selection stable. Stopped/unknown players are
  ignored. If a selected player disappears, the next candidate is tried. Every
  subprocess call has a 2 second timeout.
- Linux metadata comes from one `playerctl metadata --format` call with unit
  separators (`\x1f`). `mpris:length` is microseconds and is converted to
  seconds; position comes from `playerctl position`. Missing values become
  `None`, never fake zeroes.
- Windows (experimental): `winplayer.py` lazily imports
  `winrt.windows.media.control` (PyWinRT 4 packages), requests the
  `GlobalSystemMediaTransportControlsSessionManager`, ranks sessions with
  Playing over Paused, reads media properties and timeline properties
  (`position` is extrapolated by elapsed time since `last_updated_time` while
  playing and clamped to duration), and returns the same `PlayerSnapshot`.
  `player.py` dispatches `read_current`, `list_players` and `query_status` on
  `sys.platform.startswith("win")`. Missing pywinrt raises
  `BackendUnavailableError` with install instructions; all failures are
  `PlayerError` subclasses so the CLI/controller show friendly messages.

### Title cleaning (`titles.py`)

- Removes presentation-only bracketed tags (`(Official Video)`, `[Lyrics]`,
  `[HD]`, `(Official Audio)`, etc.) and unbracketed trailing noise
  (` - Official Video`, `| Lyrics`, remaster suffixes). Preserves meaningful
  version tags such as `(Live)`, `(Acoustic)`, `(Remix)`, `(feat. ...)` and
  parenthesised song titles like `(Don't Fear) The Reaper`.
- A spaced dash (` - `, ` – `, ` — `) is treated as `Artist - Song` when the
  artist is empty or generic, matches the left side (ignoring case,
  punctuation, leading `The`, and channel decorations such as `VEVO` /
  `Official`), or looks like a channel name (ends in `Topic`, `VEVO`,
  `Official`, `Records`, etc.). `505 - Live` with a known artist is kept as a
  title, not split. `- Topic` is stripped from artist names; generic values
  like `YouTube Music` become `""`.
- The CLI prints the cleaned song and includes raw title/artist when cleaning
  changed either of them.

### LRCLIB lookup (`lrclib.py`, `service.py`)

- `LyricsClient.fetch(query)` is blocking; CLI may call it directly, **GUI code
  must run `LyricsService.fetch` from a worker thread** (`LiveController` does
  this through its executor).
- Flow: if artist is known, `GET /api/get` with `track_name`, `artist_name`,
  optional `album_name`, and optional rounded `duration` (1–3600 seconds only).
  If 404/no usable record, wait `FALLBACK_DELAY_SECONDS` (0.25 s), then
  `GET /api/search` with `track_name` + `artist_name`; if still nothing, wait
  again and search with `q="<artist> <title>"`. With no artist, `/api/get` is
  skipped and the structured search is by `track_name` only. Requests are
  sequential. A successful `/api/get` makes no further requests.
- User-Agent is `Lyriglide/0.1.0` (`LyricsClient.user_agent`), plus
  `Accept: application/json`. Base URL is `https://lrclib.net`.
- Ranking (`select_best_record`): title similarity gate (>= 0.5), artist
  relatedness gate unless the title is exact and duration is within 2 s, then a
  weighted score favouring exact title/artist, synced over plain, matching
  album, and especially duration within ±2 s. Instrumental records are kept
  when they are the best available candidate. Ties keep API order.
- Rate limiting: 429/503 raise `LyricsRateLimitedError` with parsed
  `retry_after` (seconds or HTTP date). The client records a local cooldown
  (Retry-After, or 5 s fallback) and raises immediately for further `fetch`
  calls until it expires; it never retries by itself.
- Network/API errors are `LyricsNetworkError` / `LyricsAPIError`; there are no
  tracebacks in the CLI. 404 is only a "no result" for the current request.
- `LyricsRecord` is the cache/display subset of an API record (id, names,
  duration, instrumental, synced/plain text, source `get`/`search`).
  `LyricsResult.from_record` parses `synced_lines`, `plain_lines` (derived from
  synced lines when LRCLIB has only synced text) and exposes `kind`
  (`synced`/`plain`/`instrumental`/`empty`).

### Cache (`cache.py`)

- Root: `LYRIGLIDE_CACHE_DIR` if set, else `$XDG_CACHE_HOME/lyriglide`, else
  `~/.cache/lyriglide`. Files: `<root>/v1/lyrics/<sha256>.json`.
- Key: normalized cleaned title, artist and rounded duration (NFKC, casefold,
  whitespace collapsed); album is not part of the key. Invalid/out-of-range
  durations normalize to `None` in the key, matching `/api/get`.
- Stores schema version, cachedAt, query and record. Writes use a temp file +
  `os.replace`; failures return `False` and never break a lookup. Corrupt JSON,
  wrong schema, invalid records or unreadable files are cache misses.
- Only successful synced/plain/instrumental results are cached. Not-found and
  errors are never cached. `--no-cache` (`use_cache=False`) bypasses reads but
  still updates the cache with a fresh successful result.

### CLI (`cli.py`)

- `now-playing`: unchanged from Stage 1.
- `lyrics`: by default reads and cleans the current player track; `--title`
  (with optional `--artist`, `--album`, `--duration`) skips playerctl and
  cleans the override values like raw metadata. `--artist`/`--album`/
  `--duration` require `--title`; duration must be finite and positive.
- Output: lookup label, LRCLIB id/match, source endpoint + `cache hit`/`network
  request`, type, then timestamped synced lines (`[mm:ss.xx] text`) or plain
  lines. Not found prints to stderr and exits 1; instrumental prints a message
  and exits 0; network/API/rate-limit errors print friendly messages and exit 1.
- CLI output stays well under typical terminal widths; do not print tracebacks.
- `gui` imports `lyriglide.gui.run_live` and opens the live lyric window.
  `run_live()` creates `LyricsService` and `LiveController` lazily (only on this
  path), starts polling/timers, and stops the controller when the event loop
  exits. QML load failure prints a friendly message and returns 1.
- `--demo` (top-level, cannot be combined with a subcommand) imports
  `lyriglide.gui.run_demo` and opens the Qt Quick lyric window. It must never
  invoke playerctl, LRCLIB, or read/write the cache. Tests cover this using
  stubs and a temp `LYRIGLIDE_CACHE_DIR`.

### Live controller (`controller.py`)

- `LiveController` is the QML `lyricView` context object in live mode. It
  exposes `lines`, `activeIndex`, `trackTitle`, `trackArtist`, `badgeText`,
  `message`, `state` (`idle`/`loading`/`synced`/`plain`/`instrumental`/
  `not-found`/`error`), `plainMode`, `canTogglePlain`, `timingAvailable`,
  `offsetSeconds`, `offsetLabel`, `windowTitle`; slots `stepOffset(delta)`
  (buttons call ±0.5 s), `togglePlainMode()`, `refresh_active_line()`,
  `poll_now()`, `start()`, `stop()`.
- `start()` starts three GUI-thread timers: player poll (`POLL_INTERVAL_MS`
  500 ms), active-line refresh (`TICK_INTERVAL_MS` 100 ms) and metadata
  debounce (`METADATA_DEBOUNCE_MS` 600 ms). `read_current` and
  `LyricsService.fetch` run on a `ThreadPoolExecutor`; results return through
  queued Qt signals, so the GUI thread never blocks on playerctl or network.
- Pure helpers: `PlaybackClock` (position anchor + monotonic timestamp; playing
  advances, pause freezes, seek/update resets anchor), `active_line_index`
  (last line with `time <= position + offset`, clamped to first/last; first
  line before the first timestamp, empty -> -1), `format_offset` (`+0.5 s`,
  `-0.5 s`, `0.0 s`). Positive offset advances lyrics; negative delays them.
- Metadata is cleaned with `clean_track`; track identity is
  `(cleaned title, cleaned artist)`. A new identity starts/restarts the
  debounce timer; repeated polls of the same pending identity update the
  pending snapshot without restarting the timer; reverting to the active
  identity before timeout cancels the pending change with no refetch. On
  commit: offset resets to 0, old result/lines clear, state becomes `loading`,
  generation increments, and a fetch is submitted with that generation. A
  late response from an older generation is discarded.
- Track changes freeze the old active-line clock during the debounce window;
  after commit the clock uses the latest pending snapshot (position/status/
  observed time). Status changes for the same track update the clock and badge;
  pause holds the active line; seek snapshots and offset steps recompute the
  active line immediately; tick refresh emits `activeIndexChanged` only when
  the line changes.
- Results map to window states: `synced` (lines = synced line texts, timing
  enabled, optional plain toggle), `plain` (lines = `LyricsResult.plain_lines`,
  `plainMode = true`, `activeIndex = -1`, no toggle, timing disabled),
  `instrumental`, `not-found` (clear message with title/artist), `error`
  (friendly rate-limit/network/API message, no traceback), `idle` (no player
  or empty title). Badge shows `LOADING`, `ERROR`, `NO PLAYER`/player status
  when idle, or `PLAYING`/`PAUSED` for lyric results.
- For synced results with both views, `togglePlainMode()` switches lines
  between synced texts and `plain_lines` while preserving offset; plain mode
  keeps `activeIndex = -1` and `timingAvailable = false`, disables timing
  steps, and QML renders every delegate sharp/equal-sized (`plainStyle`).
- `tests/test_controller.py` covers pure clock/index helpers, active-line
  timing, pause/seek, ±0.5 s offset, track-change offset reset/refetch,
  half-updated metadata debounce, transient revert, stale-response discard,
  plain-only and toggle plain modes, not-found/instrumental/error/idle states,
  playerctl errors, worker-thread polling/fetching, QML live loading, and the
  `gui` CLI dispatch.

### Demo mode and QML (`demo.py`, `gui.py`, `ui/LyricsView.qml`)

- `DemoController` exposes the same QML surface as `LiveController` for its
  subset: `lines`, `activeIndex`, `trackTitle`, `trackArtist`, `badgeText`,
  `message` (empty), `plainMode`/`canTogglePlain`/`timingAvailable` (false),
  `offsetSeconds`/`offsetLabel` (`0.0 s`), `windowTitle`
  (`Lyriglide — Demo`), and no-op slots `stepOffset`, `togglePlainMode`,
  `refresh_active_line`. A `QTimer` at `DEMO_INTERVAL_MS` (2000 ms) advances
  `activeIndex` with wraparound. `DEMO_LINES` includes a long wrapping
  placeholder line. `advance()` is a public slot for tests.
- `gui.create_engine(controller)` loads `lyriglide/ui/LyricsView.qml` from the
  package directory and exposes the controller as context property `lyricView`.
  `run_demo()` and `run_live()` create a `QGuiApplication` if needed, keep
  controller/engine alive for the event loop, and return 1 with a clear message
  if QML fails to load. `gui.py` imports Qt only when a GUI command runs; live
  controller/service imports happen lazily inside `run_live()` so `--demo`
  never touches them.
- `LyricsView.qml` uses `pragma ComponentBehavior: Bound`, imports `QtQuick`,
  `QtQuick.Window`, `QtQuick.Effects`, and renders a dark 1000×760 window
  (minimum 560×480) with a header (title/artist, badge), clipped lyric
  viewport, centered state message when there are no lines, and footer with
  −0.5 s / offset / +0.5 s controls, optional Plain/Synced toggle and hint.
  Window title binds to `lyricView.windowTitle`.
- Lines are a `Repeater` inside a centred `Column` (max width 820, 40 px side
  margins); each delegate height is `lineText.implicitHeight + 40` so wrapped
  long lines never overlap. `contentY` moves the column; the active line is
  centred when `contentY == delegate.y + delegate.height / 2` (column starts
  at `viewport.height / 2`), with enough virtual space to centre the first and
  last lines.
- Each line is a hidden wrapping `Text` fed to a `MultiEffect` (`blurMax: 18`).
  Distance from `activeIndex` drives scale (active 1.13, distant down to 0.93),
  opacity (active 1.0, distant down to 0.16) and blur (active 0, distant up to
  0.92). `Behavior` `NumberAnimation`s (400 ms `InOutQuad`) animate opacity,
  scale and blur. `blurEnabled` is true only when the delegate intersects the
  viewport, `manualScrolling` is false, and the view is not in `plainMode`.
  In plain mode every line has scale 1.0, opacity 1.0, blur 0.0 and no blur
  pass; when `activeIndex < 0` (plain/empty), the column starts near the top
  (`columnTop = 44`) instead of around the viewport centre.
- Active-line changes start a 400 ms `InOutQuad` `NumberAnimation` of `contentY`
  to the new line's centre (snap without animation on initial load/layout).
- Dragging is handled by `DragHandler` (vertical only, `target: null`); wheel
  and touchpad by `WheelHandler`. Both set `manualScrolling = true`, stop the
  follow animation, and restart a 3000 ms `idleTimer`; dragging stops the timer
  while active and restarts it on release. Wheel delta uses `pixelDelta.y` when
  non-zero, otherwise `angleDelta.y / 2`; scroll is clamped to
  `[0, lyricColumn.height]`. While manual, blur is disabled and active-line
  changes do not move the view. On idle timeout, `manualScrolling` becomes
  false and the view glides back to the current active line over 400 ms.
- Footer shows timing controls (±0.5 s buttons + offset label) enabled only
  when `lyricView.timingAvailable` is true (synced, not plain); `stepOffset`
  calls are no-ops otherwise. The Plain/Synced toggle is visible only when
  `canTogglePlain` (synced results with a plain view); it calls
  `togglePlainMode()`. Footer hint switches for manual scrolling and plain
  mode; edge fade rectangles have `enabled: false` so they do not intercept
  input.
- `Connections` also resets scroll/follow on `plainModeChanged`; `activeIndex`
  changes and `lines` changes drive centering/glide as in Stage 3. A centered
  `stateMessage` Text displays `lyricView.message` when `lines` is empty
  (loading, not-found, instrumental, error, idle).
- QML lint warnings about unqualified `lyricView` context-property access are
  expected; `pyside6-qmllint` exits 0.
- `tests/test_demo.py` and `tests/test_controller.py` set
  `QT_QPA_PLATFORM=offscreen` in session-scoped `QGuiApplication` fixtures,
  load QML with `create_engine`, verify static QML requirements (MultiEffect,
  blurEnabled condition, Behaviors, timers, Stage 4 controls/message), check
  centring/glide, wheel-driven manual scroll + 3 s resume, DemoController
  timing, `--demo` CLI isolation and live-controller QML loading. Keep QML
  tests display-independent.

## Design rules (implemented)

- **Off the GUI thread:** playerctl polling and `LyricsService.fetch` run in a
  `ThreadPoolExecutor`; queued Qt signals deliver results to the GUI thread.
  Each fetch carries a generation id; stale results after a track change are
  ignored and never overwrite current lyrics.
- **Controller state:** track identity changes trigger a new fetch; offset
  changes and seeks recompute the active line immediately; pause freezes the
  clock. Offset resets on song change. Browser metadata changes are debounced
  (600 ms) so a half-updated title does not trigger a wrong fetch.
- **QML:** uses `MultiEffect` from `QtQuick.Effects` for blur. Blur runs only
  on delegates that intersect the viewport, are not manually scrolling and are
  not in plain mode. Style (size, opacity, blur) depends on distance from the
  active line and uses `Behavior` animations so there are no jumps. The column
  moves with a 400 ms ease-in-out glide to keep the active line centred.
- **Manual scrolling:** dragging/wheeling removes blur, stops auto-follow, and
  after 3 seconds of no interaction glides back to the active line and resumes
  following.
- **Plain lyrics:** use `LyricsResult.plain_lines` (or synced line texts via
  `LyricsResult` fallback) sharp and equally sized; timing controls are
  disabled because there is nothing to sync. Synced results can toggle between
  synced and plain views; plain-only results open in plain mode.
- **Timing buttons:** step the lyric offset by 0.5 s and update the active line
  immediately; offset is displayed as `0.0 s`, `+0.5 s`, `-0.5 s`, etc.
- **Demo mode:** `--demo` must not touch playerctl, LRCLIB or the cache. It
  shows fake placeholder lines (including a long wrapping line) that advance
  every 2 seconds; timing/plain controls are disabled/no-ops.
- **Testing:** tests must not depend on a live player or network. Use
  `FakeTransport`, `StubClient`/`StubService`, injected reader/clock, `tmp_path`
  and `monkeypatch`. Required suites include title cleaning, LRC timestamp
  parsing and Stage 4 active-line/offset/state logic.

## Conventions

- Python 3.10+ syntax (`from __future__ import annotations`, dataclasses with
  slots, modern typing). Match the existing style: small pure helpers, explicit
  error types, user-facing messages without tracebacks.
- Keep QML and Python responsibilities separate: Python owns player state,
  fetching, caching and the active-line index; QML owns layout and animation.
- Update this file and `README.md` at each stage boundary.
