#!/usr/bin/env bash
# Install Lyriglide on Linux: create .venv, install Python dependencies,
# check system packages, and create app-menu and desktop launchers.
set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" >/dev/null 2>&1 && pwd -P)"
VENV_DIR="$SCRIPT_DIR/.venv"
VENV_PYTHON="$VENV_DIR/bin/python"
PYTHON_COMMAND="${PYTHON:-python3}"

info() { printf '%s\n' "$*"; }
warn() { printf 'Warning: %s\n' "$*" >&2; }
fail() { printf 'Error: %s\n' "$*" >&2; exit 1; }

if ! command -v "$PYTHON_COMMAND" >/dev/null 2>&1; then
    fail "Python 3 was not found. Install Python 3.10 or newer and try again."
fi
if ! "$PYTHON_COMMAND" -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)'; then
    fail "Python 3.10 or newer is required (found $("$PYTHON_COMMAND" --version 2>&1))."
fi

# ---------------------------------------------------------------------------
# System package checks (Linux media bridge and Qt runtime libraries)

missing_packages=()
if ! command -v playerctl >/dev/null 2>&1; then
    missing_packages+=(playerctl)
fi

missing_libs=()
if command -v ldconfig >/dev/null 2>&1; then
    for lib in libGL.so.1 libEGL.so.1 libxkbcommon.so.0 libfontconfig.so.1; do
        if ! ldconfig -p 2>/dev/null | grep -Fq "$lib"; then
            missing_libs+=("$lib")
        fi
    done
fi

if [ "${#missing_packages[@]}" -gt 0 ] || [ "${#missing_libs[@]}" -gt 0 ]; then
    info "System package check:"
    if [ "${#missing_packages[@]}" -gt 0 ]; then
        warn "playerctl was not found. Live lyrics need it to read MPRIS players."
    fi
    if [ "${#missing_libs[@]}" -gt 0 ]; then
        warn "Some Qt runtime libraries were not found: ${missing_libs[*]}"
    fi

    install_hint=""
    if command -v apt-get >/dev/null 2>&1; then
        install_hint="sudo apt-get install -y playerctl libgl1 libegl1 libxkbcommon0 libfontconfig1 libdbus-1-3"
    elif command -v dnf >/dev/null 2>&1; then
        install_hint="sudo dnf install -y playerctl mesa-libGL mesa-libEGL libxkbcommon fontconfig dbus-libs"
    elif command -v pacman >/dev/null 2>&1; then
        install_hint="sudo pacman -S --needed playerctl mesa libxkbcommon fontconfig dbus"
    elif command -v zypper >/dev/null 2>&1; then
        install_hint="sudo zypper install -y playerctl libGL1 libEGL1 libxkbcommon0 fontconfig libdbus-1-3"
    fi
    if [ -n "$install_hint" ]; then
        info "Suggested command for missing system packages:"
        info "  $install_hint"
    else
        info "Install playerctl and the Qt X11/OpenGL runtime libraries with your package manager."
    fi
    info "Continuing with the Lyriglide installation; --demo works without playerctl."
else
    info "System package check: playerctl and common Qt runtime libraries found."
fi

# ---------------------------------------------------------------------------
# Python virtual environment and dependencies

if [ ! -x "$VENV_PYTHON" ]; then
    if [ -d "$VENV_DIR" ]; then
        info "Removing incomplete virtual environment at $VENV_DIR ..."
        rm -rf "$VENV_DIR"
    fi
    info "Creating virtual environment in $VENV_DIR ..."
    "$PYTHON_COMMAND" -m venv "$VENV_DIR"
fi

info "Installing Python dependencies ..."
"$VENV_PYTHON" -m pip install --disable-pip-version-check --upgrade pip
"$VENV_PYTHON" -m pip install --disable-pip-version-check -r "$SCRIPT_DIR/requirements.txt"

# ---------------------------------------------------------------------------
# App menu and desktop launchers

APP_DIR="$HOME/.local/share/applications"
ICON_DIR="$HOME/.local/share/icons/hicolor/scalable/apps"
ICON_SOURCE="$SCRIPT_DIR/lyriglide/ui/lyriglide.svg"
ICON_DEST="$ICON_DIR/lyriglide.svg"

mkdir -p "$APP_DIR" "$ICON_DIR"
cp "$ICON_SOURCE" "$ICON_DEST"

if command -v xdg-user-dir >/dev/null 2>&1; then
    DESKTOP_DIR="$(xdg-user-dir DESKTOP 2>/dev/null || true)"
else
    DESKTOP_DIR=""
fi
if [ -z "$DESKTOP_DIR" ] || [ "$DESKTOP_DIR" = "$HOME" ]; then
    DESKTOP_DIR="$HOME/Desktop"
fi
mkdir -p "$DESKTOP_DIR"

desktop_quote() {
    printf '%s' "$1" | sed -e 's/[\\"`$]/\\&/g'
}

EXEC_PYTHON="$(desktop_quote "$VENV_PYTHON")"

write_launcher() {
    local target="$1"
    cat > "$target" <<EOF
[Desktop Entry]
Type=Application
Version=1.0
Name=Lyriglide
Comment=Show synced lyrics for the song playing on your desktop
Exec="$EXEC_PYTHON" -m lyriglide gui
Path=$SCRIPT_DIR
Icon=$ICON_DEST
Terminal=false
Categories=AudioVideo;Audio;Player;
StartupNotify=true
StartupWMClass=Lyriglide
EOF
    chmod +x "$target"
    if command -v gio >/dev/null 2>&1; then
        gio set "$target" metadata::trusted true >/dev/null 2>&1 || true
    fi
}

write_launcher "$APP_DIR/Lyriglide.desktop"
write_launcher "$DESKTOP_DIR/Lyriglide.desktop"

if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database "$APP_DIR" >/dev/null 2>&1 || true
fi
if command -v gtk-update-icon-cache >/dev/null 2>&1; then
    gtk-update-icon-cache -q -t "$HOME/.local/share/icons/hicolor" >/dev/null 2>&1 || true
fi

info ""
info "Lyriglide is installed."
info "  App menu launcher: $APP_DIR/Lyriglide.desktop"
info "  Desktop launcher:  $DESKTOP_DIR/Lyriglide.desktop"
info "Launch it from your app menu or desktop, or run:"
info "  \"$VENV_PYTHON\" -m lyriglide gui"
info "Try the demo with:"
info "  \"$VENV_PYTHON\" -m lyriglide --demo"
