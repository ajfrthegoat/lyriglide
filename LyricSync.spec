# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for the one-folder, windowed Windows build."""

import importlib.util
from pathlib import Path

from PyInstaller.utils.hooks.qt import pyside6_library_info

project_root = Path(SPECPATH).resolve()

# Bundle the application QML view and icon exactly where lyricsync.gui expects
# them (lyricsync/ui next to the frozen package modules).
datas = [
    (str(project_root / "lyricsync" / "ui"), "lyricsync/ui"),
]
binaries = []

hiddenimports = [
    "PySide6.QtCore",
    "PySide6.QtGui",
    "PySide6.QtQml",
    "PySide6.QtQuick",
    "PySide6.QtMultimedia",
    "PySide6.QtMultimediaWidgets",
    "shiboken6",
    "lyricsync.winplayer",
]

# On Windows the pywinrt projection packages provide the System Media
# Transport Controls backend. winrt-runtime's PyInstaller hook also collects
# every installed projection table and hidden import automatically.
if importlib.util.find_spec("winrt") is not None:
    hiddenimports += [
        "winrt.windows.media.control",
        "winrt.windows.media",
        "winrt.windows.foundation",
        "winrt.windows.foundation.collections",
        "winrt.windows.storage.streams",
    ]

# Collect the Qt QML runtime modules imported by LyricsView.qml, including
# QtQuick.Effects (MultiEffect) and its native plugin.
qml_binaries, qml_datas = pyside6_library_info.collect_qtqml_files()
binaries += qml_binaries
datas += qml_datas

# Collect Qt multimedia backend plugins. On Windows this includes Qt's Windows
# Media Foundation plugin and the FFmpeg backend plugin when present.
for plugin_type in (
    "multimedia",
    "mediaservice",
    "audio",
    "video/gstvideorenderer",
    "video/videonode",
):
    try:
        binaries += pyside6_library_info.collect_plugins(plugin_type)
    except Exception:
        # Older/newer Qt builds use only a subset of these plugin directories.
        pass


a = Analysis(
    [str(project_root / "run_lyricsync.py")],
    pathex=[str(project_root)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="LyricSync",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=str(project_root / "lyricsync" / "ui" / "lyricsync.ico"),
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="LyricSync",
)
