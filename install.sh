#!/bin/sh
# Install dornix-dashboard (Python 2.7 edition) into your home folder.
#
#   ./install.sh                     install or update (no sudo, nothing outside ~)
#   ./install.sh --menu              ... and add it to the applications menu
#   ./install.sh --autostart         ... and start it when you log in
#   ./install.sh --import DIR        ... and copy settings from an old unpacked folder
#   ./install.sh --python /usr/bin/python2.7   use this Python
#   ./install.sh --prefix DIR        install under DIR instead of ~/.local
#
# Needs only Python 2.7 (2.7.3 or later) and a POSIX shell: no pip, no
# setuptools, no network. What it creates:
#
#   ~/.local/lib/dornix-dashboard/            the program (replaced on update)
#   ~/.local/bin/dornix-dashboard             the command, and three helpers:
#   ~/.local/bin/dornix-dashboard-recipes, -convert-recipes, -selftest
#
# Your settings and data live elsewhere (~/.config, ~/.local/share,
# ~/.local/state, ~/.cache; see INSTALL.md) and are never touched by an
# update. Remove the program with ~/.local/lib/dornix-dashboard/uninstall.sh.

set -eu

HERE=$(cd "$(dirname "$0")" && pwd)
PREFIX="$HOME/.local"
PYTHON=""
MENU=0
AUTOSTART=0
IMPORT=""

usage() {
    sed -n '2,21p' "$0" | sed 's/^# \{0,1\}//'
}

while [ $# -gt 0 ]; do
    case "$1" in
        --prefix) PREFIX="$2"; shift 2 ;;
        --prefix=*) PREFIX="${1#*=}"; shift ;;
        --python) PYTHON="$2"; shift 2 ;;
        --python=*) PYTHON="${1#*=}"; shift ;;
        --menu) MENU=1; shift ;;
        --autostart) AUTOSTART=1; shift ;;
        --import) IMPORT="$2"; shift 2 ;;
        --import=*) IMPORT="${1#*=}"; shift ;;
        -h|--help) usage; exit 0 ;;
        *) echo "Unknown option: $1 (see --help)" >&2; exit 2 ;;
    esac
done

# The launchers run from any folder: a relative --prefix or --python means
# relative to here.
case "$PREFIX" in /*) ;; *) PREFIX="$(pwd)/$PREFIX" ;; esac
case "$PYTHON" in ""|/*) ;; */*) PYTHON="$(pwd)/$PYTHON" ;; *) PYTHON=$(command -v "$PYTHON" || printf '%s' "$PYTHON") ;; esac

say() { printf '%s\n' "$*"; }

# --- Python 2.7 ------------------------------------------------------------
if [ -z "$PYTHON" ]; then
    for candidate in python2.7 python2 python; do
        if command -v "$candidate" >/dev/null 2>&1 &&
           "$candidate" -c 'import sys; sys.exit(sys.version_info[:2] != (2, 7))' 2>/dev/null; then
            PYTHON=$(command -v "$candidate")
            break
        fi
    done
fi
if [ -z "$PYTHON" ] || ! "$PYTHON" -c 'import sys; sys.exit(sys.version_info[:2] != (2, 7))' 2>/dev/null; then
    say "Python 2.7 was not found. Install it (sudo apt-get install python2.7) or"
    say "name it: ./install.sh --python /path/to/python2.7"
    exit 1
fi
say "Python:  $PYTHON ($("$PYTHON" -c 'import sys; print(sys.version.split()[0])'))"

# --- What the system should provide (warnings only) -------------------------
missing=""
"$PYTHON" -c 'import Tkinter' 2>/dev/null || missing="$missing python-tk"
"$PYTHON" -c 'import ctypes.util, sys; sys.exit(not ctypes.util.find_library("vlc"))' 2>/dev/null ||
    missing="$missing vlc"
"$PYTHON" -c 'from PIL import Image' 2>/dev/null || "$PYTHON" -c 'import Image' 2>/dev/null ||
    say "Note:    PIL/Pillow not found: posters are shown without resizing (optional:"
"$PYTHON" -c 'from PIL import Image' 2>/dev/null || "$PYTHON" -c 'import Image' 2>/dev/null ||
    say "         sudo apt-get install python-imaging python-imaging-tk)"
if [ -n "$missing" ]; then
    say "Needed:  the system packages$missing are missing. Install them with"
    say "         sudo apt-get install$missing"
    say "         (the dashboard is installed anyway and tells you again when it starts)."
fi

# --- Copy the program --------------------------------------------------------
LIB="$PREFIX/lib/dornix-dashboard"
BIN="$PREFIX/bin"
mkdir -p "$LIB" "$BIN"
rm -rf "$LIB/dornix_dashboard.new"
cp -R "$HERE/src/dornix_dashboard" "$LIB/dornix_dashboard.new"
find "$LIB/dornix_dashboard.new" -name '*.pyc' -exec rm -f {} + 2>/dev/null || true
find "$LIB/dornix_dashboard.new" -name '__pycache__' -type d -exec rm -rf {} + 2>/dev/null || true
"$PYTHON" -m compileall -q "$LIB/dornix_dashboard.new" >/dev/null 2>&1 || true
rm -rf "$LIB/dornix_dashboard.old"
if [ -d "$LIB/dornix_dashboard" ]; then
    mv "$LIB/dornix_dashboard" "$LIB/dornix_dashboard.old"
fi
mv "$LIB/dornix_dashboard.new" "$LIB/dornix_dashboard"
rm -rf "$LIB/dornix_dashboard.old"
cp "$HERE/uninstall.sh" "$LIB/uninstall.sh"
chmod +x "$LIB/uninstall.sh"
VERSION=$("$PYTHON" -c "import sys; sys.path.insert(0, sys.argv[1]); import dornix_dashboard; print(dornix_dashboard.__version__)" "$LIB")
say "Program: $LIB/dornix_dashboard ($VERSION)"

# --- Commands ----------------------------------------------------------------
write_launcher() {
    name="$1"
    module="$2"
    cat > "$BIN/$name.tmp" <<EOF
#!$PYTHON
# -*- coding: utf-8 -*-
# Written by dornix-dashboard's install.sh; run it again to update.
import os
import sys

sys.path.insert(0, "$LIB")
os.environ.setdefault("DASHBOARD_LAUNCHER", os.path.abspath(__file__))

from $module import main

sys.exit(main())
EOF
    chmod +x "$BIN/$name.tmp"
    mv "$BIN/$name.tmp" "$BIN/$name"
}
write_launcher dornix-dashboard dornix_dashboard.cli
write_launcher dornix-dashboard-recipes dornix_dashboard.tui_recipes
write_launcher dornix-dashboard-convert-recipes dornix_dashboard.convert_recipes
write_launcher dornix-dashboard-selftest dornix_dashboard.selftest
printf '%s\n' "$BIN/dornix-dashboard" "$BIN/dornix-dashboard-recipes" \
    "$BIN/dornix-dashboard-convert-recipes" "$BIN/dornix-dashboard-selftest" > "$LIB/commands.txt"
say "Command: $BIN/dornix-dashboard"

# --- Settings from an older version -------------------------------------------
CONFIG_HOME="${XDG_CONFIG_HOME:-$HOME/.config}"
case "$CONFIG_HOME" in /*) ;; *) CONFIG_HOME="$HOME/.config" ;; esac
if [ -z "$IMPORT" ] && [ ! -e "$CONFIG_HOME/dornix-dashboard/config.py" ]; then
    # Versions before 3.0 were unpacked into a folder and kept their
    # settings in config_local.py there. Look in the usual places.
    for old in "$HERE" "$HOME/smart_dashboard_py27" "$HOME/smart_dashboard" \
               "$HOME/smart-dashboard" "$HOME/dashboard"; do
        if [ -f "$old/config_local.py" ]; then
            IMPORT=$(cd "$old" && pwd)
            say "Found settings of an older version: $IMPORT/config_local.py"
            break
        fi
    done
fi
if [ -n "$IMPORT" ]; then
    "$BIN/dornix-dashboard" --import "$IMPORT" || true
fi

# --- Desktop entries -----------------------------------------------------------
if [ "$MENU" = 1 ]; then
    "$BIN/dornix-dashboard" --install-menu-entry
fi
if [ "$AUTOSTART" = 1 ]; then
    "$BIN/dornix-dashboard" --install-autostart
fi

case ":$PATH:" in
    *":$BIN:"*) ;;
    *)
        say ""
        say "$BIN is not on your PATH yet. Either start the program as"
        say "    $BIN/dornix-dashboard"
        say "or add this line to ~/.profile and log in again:"
        say "    PATH=\"\$HOME/.local/bin:\$PATH\""
        ;;
esac
say ""
say "Done. Check the installation with:  $BIN/dornix-dashboard-selftest"
say "See every file and folder it uses:  $BIN/dornix-dashboard --paths"
