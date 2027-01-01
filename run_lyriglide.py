"""Entry point for the PyInstaller Windows build (Lyriglide.exe)."""

from __future__ import annotations

import sys

from lyriglide.cli import main


if __name__ == "__main__":
    argv = sys.argv[1:] or ["gui"]
    raise SystemExit(main(argv))
