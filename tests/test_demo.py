from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest
from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtGui import QGuiApplication, QWheelEvent
from PySide6.QtTest import QTest

from lyriglide.demo import (
    DEMO_ARTIST,
    DEMO_BADGE,
    DEMO_INTERVAL_MS,
    DEMO_LINES,
    DEMO_TITLE,
    DemoController,
)


@pytest.fixture(scope="session")
def qt_app():
    # Tests must not open a real window or need a display.
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    app = QGuiApplication.instance()
    if app is None:
        app = QGuiApplication(sys.argv[:1])
    yield app


def make_view(controller: DemoController):
    from lyriglide.gui import create_engine

    engine = create_engine(controller)
    assert engine.rootObjects(), "LyricsView.qml failed to load"
    return engine, engine.rootObjects()[0]


def test_demo_lines_include_a_long_wrapping_line() -> None:
    assert len(DEMO_LINES) >= 8
    assert max(len(line) for line in DEMO_LINES) >= 140
    assert len(set(DEMO_LINES)) >= 8


def test_demo_controller_properties_advance_and_wrap(qt_app) -> None:
    controller = DemoController()
    try:
        assert controller.lines == list(DEMO_LINES)
        assert controller.activeIndex == 0
        assert controller.trackTitle == DEMO_TITLE
        assert controller.trackArtist == DEMO_ARTIST
        assert controller.badgeText == DEMO_BADGE
        assert DEMO_INTERVAL_MS == 2000
        assert controller._timer.isActive()
        assert controller._timer.interval() == DEMO_INTERVAL_MS

        changes: list[int] = []
        controller.activeIndexChanged.connect(lambda: changes.append(controller.activeIndex))

        controller.advance()
        assert controller.activeIndex == 1
        assert changes == [1]

        for _ in range(len(DEMO_LINES) - 2):
            controller.advance()
        assert controller.activeIndex == len(DEMO_LINES) - 1

        controller.advance()
        assert controller.activeIndex == 0
        assert changes[-1] == 0
    finally:
        controller._timer.stop()


def test_demo_controller_timer_triggers_advance(qt_app) -> None:
    controller = DemoController()
    try:
        controller._timer.setInterval(25)
        QTest.qWait(90)
        assert controller.activeIndex >= 1
    finally:
        controller._timer.stop()


def test_demo_cli_does_not_touch_player_network_or_cache(
    tmp_path, monkeypatch
) -> None:
    import lyriglide.cli as cli
    import lyriglide.gui as gui

    calls: list[str] = []

    def fail(*args, **kwargs):
        calls.append("forbidden")
        raise AssertionError("demo mode touched an external resource")

    monkeypatch.setattr(subprocess, "run", fail)
    monkeypatch.setattr(cli, "read_current", fail)
    monkeypatch.setattr(cli, "LyricsService", fail)
    monkeypatch.setattr(gui, "run_demo", lambda: calls.append("demo") or 0)

    cache_dir = tmp_path / "cache"
    monkeypatch.setenv("LYRIGLIDE_CACHE_DIR", str(cache_dir))

    assert cli.main(["--demo"]) == 0
    assert calls == ["demo"]
    assert not cache_dir.exists()


def test_demo_flag_cannot_be_combined_with_a_command() -> None:
    from lyriglide.cli import main

    with pytest.raises(SystemExit) as info:
        main(["--demo", "now-playing"])
    assert info.value.code == 2


def test_qml_view_uses_multieffect_blur_behaviors_and_glide() -> None:
    from lyriglide.gui import QML_PATH

    qml = Path(QML_PATH).read_text(encoding="utf-8")
    assert "import QtQuick.Effects" in qml
    assert "MultiEffect" in qml
    assert "blurEnabled: lineItem.inViewport && !window.manualScrolling" in qml
    assert "Behavior on blur" in qml
    assert "Behavior on scale" in qml
    assert "Behavior on opacity" in qml
    assert "duration: 400" in qml
    assert "interval: 3000" in qml


def test_demo_view_centers_active_line_and_glides_on_change(qt_app) -> None:
    controller = DemoController()
    controller._timer.stop()
    engine, win = make_view(controller)
    try:
        assert win.property("activeIndex") == 0
        QTest.qWait(80)
        first_position = win.property("contentY")
        assert first_position > 0

        controller.advance()
        assert win.property("activeIndex") == 1
        QTest.qWait(550)
        second_position = win.property("contentY")
        assert second_position > first_position + 40
        assert win.property("manualScrolling") is False
    finally:
        controller._timer.stop()
        del win
        del engine


def test_manual_wheel_removes_follow_and_resumes_after_idle(qt_app) -> None:
    controller = DemoController()
    controller._timer.stop()
    engine, win = make_view(controller)
    try:
        QTest.qWait(80)
        initial_position = win.property("contentY")

        pos = QPointF(500, 390)
        wheel = QWheelEvent(
            pos,
            pos,
            QPoint(0, 0),
            QPoint(0, -120),
            Qt.MouseButton.NoButton,
            Qt.KeyboardModifier.NoModifier,
            Qt.ScrollPhase.NoScrollPhase,
            False,
        )
        QGuiApplication.sendEvent(win, wheel)

        assert win.property("manualScrolling") is True
        scrolled_position = win.property("contentY")
        assert scrolled_position == pytest.approx(initial_position + 60, abs=2)

        # A new active line must not pull the view while the user browses.
        controller.advance()
        assert win.property("activeIndex") == 1
        QTest.qWait(250)
        assert win.property("manualScrolling") is True
        assert win.property("contentY") == pytest.approx(scrolled_position, abs=1)

        # 3 s after the last interaction the view glides back to the active
        # line and resumes following; wait for the 400 ms glide to finish.
        QTest.qWait(3400)
        assert win.property("manualScrolling") is False
        assert win.property("contentY") > scrolled_position + 10
    finally:
        controller._timer.stop()
        del win
        del engine
