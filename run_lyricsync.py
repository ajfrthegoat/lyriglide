"""Entry point for the PyInstaller Windows build (LyricSync.exe)."""

from __future__ import annotations

import sys

from lyricsync.cli import main


if __name__ == "__main__":
    argv = sys.argv[1:] or ["gui"]
    raise SystemExit(main(argv))
