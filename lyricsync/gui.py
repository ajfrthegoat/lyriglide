"""Qt Quick bootstrap for the LyricSync lyric window."""

from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtCore import QCoreApplication, QObject, QUrl
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlApplicationEngine

from . import APP_NAME
from .demo import DemoController

__all__ = ["QML_PATH", "create_engine", "run_demo", "run_live"]

QML_PATH = Path(__file__).resolve().parent / "ui" / "LyricsView.qml"


def create_engine(
    controller: QObject, qml_path: Path | None = None
) -> QQmlApplicationEngine:
    """Load the lyric view and expose ``controller`` to QML as ``lyricView``."""

    engine = QQmlApplicationEngine()
    engine.rootContext().setContextProperty("lyricView", controller)
    engine.load(QUrl.fromLocalFile(str(qml_path if qml_path is not None else QML_PATH)))
    return engine


def run_demo() -> int:
    """Open the lyric window in self-contained demo mode."""

    existing = QCoreApplication.instance()
    if existing is None:
        QCoreApplication.setApplicationName(APP_NAME)
        app = QGuiApplication(sys.argv[:1])
        app.setApplicationDisplayName(f"{APP_NAME} — Demo")
    elif isinstance(existing, QGuiApplication):
        app = existing
    else:
        print(
            "LyricSync: the lyric demo requires a QGuiApplication.",
            file=sys.stderr,
        )
        return 1

    # Keep both objects alive for the whole event loop.  No playerctl,
    # LRCLIB or cache object is created on this path.
    controller = DemoController()
    engine = create_engine(controller)
    if not engine.rootObjects():
        print("LyricSync: failed to load the lyric view.", file=sys.stderr)
        return 1
    return app.exec()


def run_live() -> int:
    """Open the lyric window following the real media player."""

    existing = QCoreApplication.instance()
    if existing is None:
        QCoreApplication.setApplicationName(APP_NAME)
        app = QGuiApplication(sys.argv[:1])
        app.setApplicationDisplayName(APP_NAME)
    elif isinstance(existing, QGuiApplication):
        app = existing
    else:
        print(
            "LyricSync: the lyric window requires a QGuiApplication.",
            file=sys.stderr,
        )
        return 1

    # Imported lazily so --demo never constructs a live controller, service
    # or cache.  Polling and network work run on worker threads.
    from .controller import LiveController
    from .service import LyricsService

    controller = LiveController(service=LyricsService())
    engine = create_engine(controller)
    if not engine.rootObjects():
        controller.stop()
        print("LyricSync: failed to load the lyric view.", file=sys.stderr)
        return 1
    controller.start()
    try:
        return app.exec()
    finally:
        controller.stop()
