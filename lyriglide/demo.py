"""Fake lyric data and controller for ``lyriglide --demo``.

Demo mode is deliberately self-contained: it never imports or calls playerctl,
LRCLIB or the disk cache.  A timer advances the active line every two seconds
so the QML lyric view can be reviewed without a media player or network.
"""

from __future__ import annotations

from PySide6.QtCore import Property, QObject, Qt, QTimer, Signal, Slot

__all__ = [
    "DEMO_ARTIST",
    "DEMO_BADGE",
    "DEMO_INTERVAL_MS",
    "DEMO_LINES",
    "DEMO_TITLE",
    "DemoController",
]

DEMO_TITLE = "Demo Song"
DEMO_ARTIST = "Lyriglide Demo"
DEMO_BADGE = "DEMO"
DEMO_INTERVAL_MS = 2000

# Placeholder lyrics, including one deliberately long line that wraps onto
# several rows at the default window size.
DEMO_LINES: tuple[str, ...] = (
    "Lights go down across the city",
    "Every window hums a quiet tune",
    "Static settles into something pretty",
    "We are drifting like a paper moon",
    "Hold the moment, let it linger",
    "Count the heartbeats in the dark",
    "Every shadow learns to sing along",
    "Chasing echoes till the morning comes",
    (
        "These are only placeholder words, a long and winding line that keeps "
        "on going so you can see how Lyriglide wraps a very long lyric without "
        "letting it collide with the lines above or below it."
    ),
    "La la la, let the night unfold",
    "Turning slowly like a midnight tide",
    "Every color finds a place to glow",
    "Stay a little longer by my side",
    "Hold the moment, let it linger",
    "Count the heartbeats in the dark",
    "Chasing echoes till the morning comes",
    "Lights go down across the city",
    "Every window hums a quiet tune",
)


class DemoController(QObject):
    """QML-facing model that advances fake lyric lines every 2 seconds."""

    linesChanged = Signal()
    activeIndexChanged = Signal()
    trackChanged = Signal()
    badgeChanged = Signal()
    messageChanged = Signal()
    modeChanged = Signal()
    offsetChanged = Signal()
    windowTitleChanged = Signal()

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._lines = list(DEMO_LINES)
        self._active_index = 0
        self._timer = QTimer(self)
        self._timer.setInterval(DEMO_INTERVAL_MS)
        self._timer.setTimerType(Qt.TimerType.PreciseTimer)
        self._timer.timeout.connect(self.advance)
        self._timer.start()

    @Property("QStringList", notify=linesChanged)
    def lines(self) -> list[str]:
        return list(self._lines)

    @Property(int, notify=activeIndexChanged)
    def activeIndex(self) -> int:
        return self._active_index

    @Property(str, notify=trackChanged)
    def trackTitle(self) -> str:
        return DEMO_TITLE

    @Property(str, notify=trackChanged)
    def trackArtist(self) -> str:
        return DEMO_ARTIST

    @Property(str, notify=badgeChanged)
    def badgeText(self) -> str:
        return DEMO_BADGE

    @Property(str, notify=messageChanged)
    def message(self) -> str:
        return ""

    @Property(bool, notify=modeChanged)
    def plainMode(self) -> bool:
        return False

    @Property(bool, notify=modeChanged)
    def canTogglePlain(self) -> bool:
        return False

    @Property(bool, notify=modeChanged)
    def timingAvailable(self) -> bool:
        return False

    @Property(float, notify=offsetChanged)
    def offsetSeconds(self) -> float:
        return 0.0

    @Property(str, notify=offsetChanged)
    def offsetLabel(self) -> str:
        return "0.0 s"

    @Property(str, notify=windowTitleChanged)
    def windowTitle(self) -> str:
        return "Lyriglide — Demo"

    @Slot()
    def advance(self) -> None:
        if not self._lines:
            return
        self._active_index = (self._active_index + 1) % len(self._lines)
        self.activeIndexChanged.emit()

    @Slot(float)
    def stepOffset(self, delta: float) -> None:
        """Demo lines are not timed, so timing controls are no-ops."""

    @Slot()
    def togglePlainMode(self) -> None:
        """Demo mode has no plain-lyrics presentation to toggle."""

    @Slot()
    def refresh_active_line(self) -> None:
        """Demo mode drives its own active line with a timer."""
