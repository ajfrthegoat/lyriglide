# Lyriglide
## Support Lyriglide
If you like it, you can tip me by UPI.
8088977692@fam <img src="myupi.png" alt="UPI QR code" width="250">

Lyriglide is a desktop app that shows animated, synced lyrics for whichever
song is currently playing. It reads the active media player's title, artist,
album, duration, position and play/pause state; cleans messy browser metadata
such as `Artist - Song (Official Video)`; looks up lyrics on
[LRCLIB](https://lrclib.net); caches successful results locally; and renders
the lyrics in a dark Qt Quick window.

- On **Linux**, Lyriglide uses `playerctl`/MPRIS (Spotify, Chrome, Chromium,
  Firefox, YouTube Music, VLC and other MPRIS-capable players).
- On **Windows 10/11**, Lyriglide uses the Windows System Media Transport
  Controls (SMTC) API through the PyWinRT packages.
- The lyric column centers the current line, keeps it bright and sharp, and
  fades/blurs the surrounding lines. Long lines wrap without overlapping.
  Changes glide smoothly over about 400 ms.
- Synced lyrics have **−0.5 s** and **+0.5 s** timing buttons. Plain lyrics
  open in an equal-sized, sharp view, and synced results that also include
  plain lyrics can toggle between views.
- Dragging or scrolling the lyrics disables blur and pauses auto-follow; the
  view glides back to the current line 3 seconds after the last input.
- `--demo` shows fake lyrics advancing every 2 seconds and never touches the
  player, LRCLIB or the cache.

> **Windows is tested and working on Windows with Python 3.14** The Windows SMTC backend, `install.bat`
> and `build_exe.bat` been tested on a real Windows 10/11 PC.
> Linux is the tested platform. Please report anything that fails on Windows.

## Install on Linux

Requirements:

- A Linux desktop with Python 3.10 or newer (`python3` and the `venv` module).
- [`playerctl`](https://github.com/altdesktop/playerctl) for reading MPRIS
  players.
- Internet access for the first lyrics lookup.

Clone the repository and run the installer:

```bash
git clone https://github.com/arhamvalomc22-tech/lyriglide
cd lyriglide
./install.sh
```

If the script is not executable yet, copy-paste:

```bash
bash install.sh
```

What `install.sh` does:

1. Checks `playerctl` and common Qt runtime libraries, printing the package
   command for your distribution if anything is missing.
2. Creates `.venv` in the Lyriglide folder if needed.
3. Installs `PySide6` into `.venv` from `requirements.txt`.
4. Copies the app icon to `~/.local/share/icons/hicolor/scalable/apps/`.
5. Creates launchers in the app menu
   (`~/.local/share/applications/Lyriglide.desktop`) and on your desktop
   (`~/Desktop/Lyriglide.desktop`, or the XDG desktop folder).
6. Quotes the project path correctly, so it works from any folder, including
   paths with spaces.

Start **Lyriglide** from the app menu or desktop icon, or run it from the
project folder:

```bash
./.venv/bin/python -m lyriglide gui
```

Try the self-contained demo:

```bash
./.venv/bin/python -m lyriglide --demo
```

If a system package is missing, install it using the command the script
printed. For example, on Debian/Ubuntu:

```bash
sudo apt-get install -y playerctl libgl1 libegl1 libxkbcommon0 libfontconfig1 libdbus-1-3
```

On Fedora:

```bash
sudo dnf install -y playerctl mesa-libGL mesa-libEGL libxkbcommon fontconfig dbus-libs
```

On Arch:

```bash
sudo pacman -S --needed playerctl mesa libxkbcommon fontconfig dbus
```

Manual installation without `install.sh`:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
sudo apt-get install playerctl   # or your distribution's package manager
.venv/bin/python -m lyriglide gui
```

## Install on Windows

> Windows is tested and working on Windows with Python 3.14
> Linux side is tested; Windows version is working, and has been tested on a windows OS pc

Requirements:

- Windows 10 version 1809 or newer, or Windows 11.
- 64-bit Python **3.11 or newer** from
  [python.org/downloads](https://www.python.org/downloads/) (PyWinRT requires
  Python 3.11+). During setup, tick **Add python.exe to PATH**.
- Internet access to install packages and fetch lyrics.

Clone the repository, then run the installer. In **Command Prompt** or **PowerShell**:

```bat
git clone https://github.com/arhamvalomc22-tech/lyriglide
cd lyriglide
install.bat
```

What `install.bat` does:

1. Finds Python 3.11+ (`py -3` or `python`) and creates `.venv`.
2. Installs the packages in `requirements.txt`, including PySide6 and the
   PyWinRT packages (`winrt-Windows.Media.Control`, `winrt-Windows.Media`,
   `winrt-Windows.Foundation`, `winrt-Windows.Storage.Streams`).
3. Checks that `winrt.windows.media.control` imports.
4. Creates a **Lyriglide** shortcut on your Desktop that launches
   `.venv\Scripts\pythonw.exe -m lyriglide gui` from the project folder, so no
   console window appears.
5. Works from any folder and with project paths containing spaces.

Start Lyriglide by double-clicking the **Lyriglide** desktop shortcut. From a
terminal in the project folder:

```bat
.venv\Scripts\python.exe -m lyriglide gui
.venv\Scripts\python.exe -m lyriglide now-playing
.venv\Scripts\python.exe -m lyriglide --demo
```

The live window follows Windows media sessions from Spotify, Edge, Chrome,
Firefox and other apps that report to Windows media controls. Pause/play,
seeking and track changes are read from System Media Transport Controls, and
Lyriglide shows the cleaned track header and synced/plain lyrics just like on
Linux.

### Windows standalone executable
To build a one-folder, windowed `Lyriglide.exe` with its own icon and no
console window:

```bat
build_exe.bat
```

The result is:

```text
dist\Lyriglide\Lyriglide.exe
dist\Lyriglide\_internal\...
```

Keep the whole `dist\Lyriglide` folder together. The build bundles the QML
lyric view, the `QtQuick.Effects` MultiEffect plugin, Qt multimedia plugins and
the PyWinRT Windows media packages. Run `dist\Lyriglide\Lyriglide.exe` for the
live window or `dist\Lyriglide\Lyriglide.exe --demo` for the demo. Keep the
entire folder when copying it to another PC.

## Using Lyriglide

### Live lyric window

Play or pause a song in a supported player, then open the live window:

```bash
# Linux
./.venv/bin/python -m lyriglide gui
```

```bat
rem Windows
.venv\Scripts\python.exe -m lyriglide gui
```

The header shows the cleaned track title and artist, plus `PLAYING`, `PAUSED`,
`LOADING`, `ERROR` or `NO PLAYER`. Synced lyrics follow the player position:
pausing freezes the active line, seeking moves it immediately, and changing
tracks resets the timing offset and fetches the new song's lyrics.

The footer contains:

- **−0.5 s**, an offset readout and **+0.5 s** for synced lyrics. A positive
  offset advances the lyrics; a negative offset delays them.
- **Plain lyrics** / **Synced lyrics** when both views are available.
- Timing controls are disabled for plain lyrics and while loading or showing
  an error.

The live controller polls the player and fetches lyrics on worker threads, so
the window never blocks on player or network I/O. Browser metadata changes are
debounced (600 ms) so a half-updated title does not trigger a wrong lookup.

### Demo mode

```bash
./.venv/bin/python -m lyriglide --demo
```

Demo mode shows placeholder lyrics, including a long wrapping line, advancing
every 2 seconds. It never invokes `playerctl`, Windows media APIs, LRCLIB or
the cache. `--demo` cannot be combined with a subcommand.

### Command line

Print the current song:

```bash
./.venv/bin/python -m lyriglide now-playing
```

Fetch and print lyrics for the current song:

```bash
./.venv/bin/python -m lyriglide lyrics
```

Query a track without a player:

```bash
./.venv/bin/python -m lyriglide lyrics \
  --title "Arctic Monkeys - 505 (Official Video) [Lyrics]" \
  --artist "Arctic Monkeys - Topic" \
  --duration 253.587
```

Useful options:

- `--no-cache` ignores the cached lyrics and fetches fresh results from LRCLIB.
- `--title` with optional `--artist`, `--album` and `--duration` simulates raw
  player metadata without reading the active player.
- `--demo` is a top-level flag for the self-contained demo window.

Output shows the LRCLIB match, whether the result came from `/api/get` or
`/api/search`, whether it was a network request or cache hit, and either
timestamped synced lines or plain lines. Instrumental tracks print a clear
message; not-found and errors print friendly messages and exit non-zero.

### Title cleaning

YouTube and YouTube Music often expose video titles and channel names rather
than clean track metadata. Lyriglide cleans them before a lookup:

| Raw metadata | Cleaned title | Cleaned artist |
| --- | --- | --- |
| `Arctic Monkeys - 505 (Official Video) [Lyrics]` / `Arctic Monkeys - Topic` | `505` | `Arctic Monkeys` |
| `Taylor Swift - Blank Space (Official Music Video)` / `TaylorSwiftVEVO` | `Blank Space` | `Taylor Swift` |
| `505 [Official Audio]` / `Arctic Monkeys - Topic` | `505` | `Arctic Monkeys` |
| `505 (Live)` / `Arctic Monkeys` | `505 (Live)` | `Arctic Monkeys` |
| `505 - Live` / `Arctic Monkeys` | `505 - Live` | `Arctic Monkeys` |

Tags such as `(Official Video)`, `[Lyrics]`, `[HD]`, `(Official Audio)` and
remaster suffixes are removed. Meaningful version tags like `(Live)`,
`(Acoustic)`, `(Remix)` and `(feat. ...)` are kept.

### Lyrics lookup and cache

Lyriglide sends `User-Agent: Lyriglide/0.1.0` to LRCLIB:

1. If the artist is known, `GET /api/get` is tried first with the track,
   artist, optional album and rounded duration (1–3600 seconds).
2. If that returns no usable record, it waits 250 ms and falls back to
   `GET /api/search` with track and artist, then a free-text search.
3. Results are ranked by title/artist/album similarity, synced over plain, and
   especially duration within ±2 seconds. Unrelated results are rejected.
4. HTTP 429/503 rate limits are reported clearly, including `Retry-After`, and
   further requests wait for the cooldown instead of retrying immediately.

Successful synced, plain and instrumental results are cached as JSON:

```text
$XDG_CACHE_HOME/lyriglide/v1/lyrics/<hash>.json
```

or `~/.cache/lyriglide/v1/lyrics/<hash>.json` when `XDG_CACHE_HOME` is unset.
Set `LYRIGLIDE_CACHE_DIR=/some/path` to use another cache directory. Not-found
and error responses are never cached. Cache writes are atomic; corrupt entries
are treated as misses.

## Common problems

- **“playerctl is not installed”** (Linux) — install it with your
  distribution's package manager, for example `sudo apt install playerctl`,
  then try again.
- **“No MPRIS media players found”** (Linux) — make sure the player is running
  and exposing MPRIS. Check `playerctl -l` in a terminal. Chromium/Chrome
  usually expose MPRIS automatically; Firefox needs an MPRIS/playerctl-compatible
  setup.
- **“No Windows media sessions found”** (Windows) — start or pause a song in
  Spotify, Edge, Chrome, Firefox or another app that appears in Windows media
  controls (try the media keys or the volume flyout). Keep playback active
  while opening Lyriglide.
- **“No music playing” in the live window** — start or pause a track; the
  window keeps polling and updates when a session appears. Make sure the
  player reports a title.
- **“No lyrics found on LRCLIB”** — the track may be missing from LRCLIB or
  the metadata may be too different from any record. Use `--title`/`--artist`
  to test a specific lookup. Plain lyrics and instrumentals are reported
  separately.
- **Lyrics are early or late** — use the **−0.5 s** / **+0.5 s** buttons in the
  live window. The offset resets to `0.0 s` when the track changes.
- **“Could not reach LRCLIB”** — check your internet connection. Cached songs
  continue to work offline.
- **“LRCLIB is rate limiting requests”** — wait the number of seconds shown in
  the message before trying again.
- **`Lyriglide: failed to load the lyric view`** — make sure the QML files are
  present (run from the project folder after installing dependencies). On
  Linux, if Qt reports a missing `xcb` platform plugin or display error, run
  from a desktop session and install the Qt runtime libraries listed above.
- **Linux launcher does nothing or is untrusted** — run `./install.sh` again;
  it creates both launchers and marks the desktop file trusted when `gio` is
  available. You can also launch from a terminal with
  `./.venv/bin/python -m lyriglide gui`.
- **Windows: Python not found or version too old** — install 64-bit Python
  3.11+ from python.org, tick “Add python.exe to PATH”, open a new terminal and
  run `install.bat` again.
- **Windows: pywinrt install/import fails** — confirm you are on Windows
  10/11 with 64-bit CPython 3.11+, make sure `.venv` was created by
  `install.bat`, and try deleting `.venv` then rerunning `install.bat`.
- **Windows desktop shortcut opens nothing / no console window** — the shortcut
  uses `pythonw.exe` so there is intentionally no console. Run
  `.venv\Scripts\python.exe -m lyriglide gui` from a terminal to see error
  messages, check the live window's message area, and recreate the shortcut by
  rerunning `install.bat`. Keep the project folder in place if the shortcut was
  created for that folder.
- **Windows build fails or `Lyriglide.exe` cannot find a Qt/winrt file** —
  make sure you copied the whole `dist\Lyriglide` folder, not just
  `Lyriglide.exe`, and rebuild with `build_exe.bat`. The script checks that the
  QML view, `QtQuick.Effects` MultiEffect plugin, Qt multimedia plugins and
  PyWinRT media backend were bundled.
- **Windows is tested and working on Windows with Python 3.14** — if live playback metadata is wrong or
  missing, please include your Windows version, player app, and the output of
  `python -m lyriglide now-playing` in a report.

## Development and tests

The app runs from the repository root; it is not installed as a wheel.

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-dev.txt
.venv/bin/python -m pytest -q
.venv/bin/pyside6-qmllint lyriglide/ui/LyricsView.qml
```

`requirements-dev.txt` adds pytest to the runtime requirements. Tests are
offline and do not need a live player, network access or display; QML tests use
Qt's offscreen platform. They cover title cleaning, player selection, the
Windows SMTC backend with mocked WinRT objects, LRC parsing, LRCLIB
lookup/ranking/rate limits with a fake transport, the disk cache, the
cache-aware service, demo mode isolation, live timing/pause/seek/offset/plain
modes, worker-thread polling/fetching, and the QML view's layout/animation
behaviour.

## Credits

Lyrics data is provided by [LRCLIB](https://lrclib.net), a free and open lyrics
database. Lyriglide is not affiliated with Spotify, YouTube, Microsoft, or
LRCLIB.
