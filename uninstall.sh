#!/bin/sh
# Remove dornix-dashboard (Python 2.7 edition) installed by install.sh.
#
#   uninstall.sh            remove the program, its commands and its menu
#                           and autostart entries; keep your settings and data
#   uninstall.sh --purge    also delete settings, data, state, cache and log
#   uninstall.sh --prefix DIR   when install.sh was run with --prefix DIR
#
# Installed copies live in ~/.local/lib/dornix-dashboard/uninstall.sh, so
# this works after the unpacked folder is gone. A pip or setup.py
# installation is removed differently: see INSTALL.md.

set -eu

PREFIX="$HOME/.local"
PURGE=0
YES=0
while [ $# -gt 0 ]; do
    case "$1" in
        --purge) PURGE=1; shift ;;
        --yes|-y) YES=1; shift ;;
        --prefix) PREFIX="$2"; shift 2 ;;
        --prefix=*) PREFIX="${1#*=}"; shift ;;
        -h|--help) sed -n '2,11p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
        *) echo "Unknown option: $1" >&2; exit 2 ;;
    esac
done

case "$PREFIX" in /*) ;; *) PREFIX="$(pwd)/$PREFIX" ;; esac

xdg() {
    # $1 = variable value, $2 = default; relative values are ignored (XDG spec)
    case "$1" in /*) printf '%s' "$1" ;; *) printf '%s' "$2" ;; esac
}
CONFIG_HOME=$(xdg "${XDG_CONFIG_HOME:-}" "$HOME/.config")
DATA_HOME=$(xdg "${XDG_DATA_HOME:-}" "$HOME/.local/share")
STATE_HOME=$(xdg "${XDG_STATE_HOME:-}" "$HOME/.local/state")
CACHE_HOME=$(xdg "${XDG_CACHE_HOME:-}" "$HOME/.cache")

LIB="$PREFIX/lib/dornix-dashboard"
BIN="$PREFIX/bin"

remove() {
    if [ -e "$1" ] || [ -L "$1" ]; then
        rm -rf "$1"
        printf 'removed  %s\n' "$1"
    fi
}

# Stop a running copy so nothing is written while it is being removed.
# Only Python processes match ("python2.7 .../bin/dornix-dashboard ..." and
# "python2.7 -m dornix_dashboard ..."), so a shell or an editor whose command
# line merely mentions the program is left alone.
pkill -f '^[^ ]*python[^ ]* (.* )?(-m dornix_dashboard|[^ ]*/bin/dornix-dashboard)( |$)' 2>/dev/null || true

remove "$CONFIG_HOME/autostart/dornix-dashboard.desktop"
remove "$DATA_HOME/applications/dornix-dashboard.desktop"
# Entries written by versions before 3.0 (then called Smart Dashboard).
remove "$CONFIG_HOME/autostart/smart-dashboard.desktop"
remove "$DATA_HOME/applications/smart-dashboard.desktop"
for name in dornix-dashboard dornix-dashboard-recipes dornix-dashboard-convert-recipes \
            dornix-dashboard-selftest; do
    # Only our own launchers (a pip installation has its own; see INSTALL.md).
    if [ -f "$BIN/$name" ] && grep -q "dornix-dashboard's install.sh" "$BIN/$name" 2>/dev/null; then
        remove "$BIN/$name"
    fi
done
remove "${XDG_RUNTIME_DIR:-/nonexistent}/dornix-dashboard"
remove "${TMPDIR:-/tmp}/dornix-dashboard-$(id -un 2>/dev/null || echo user)"
remove "$HOME/.dashboard_xbindkeysrc"

if [ "$PURGE" = 1 ]; then
    if [ "$YES" != 1 ]; then
        printf 'Delete your settings, recipes, favourites, library and log too? [y/N] '
        read -r answer
        case "$answer" in y|Y|yes|YES|д|Д|да|Да) ;; *) PURGE=0 ;; esac
    fi
fi
if [ "$PURGE" = 1 ]; then
    remove "$CONFIG_HOME/dornix-dashboard"
    remove "$DATA_HOME/dornix-dashboard"
    remove "$STATE_HOME/dornix-dashboard"
    remove "$CACHE_HOME/dornix-dashboard"
else
    printf '\nKept your settings and data (uninstall.sh --purge deletes them):\n'
    for folder in "$CONFIG_HOME/dornix-dashboard" "$DATA_HOME/dornix-dashboard" \
                  "$STATE_HOME/dornix-dashboard" "$CACHE_HOME/dornix-dashboard"; do
        [ -e "$folder" ] && printf '  %s\n' "$folder"
    done
fi

# Last: this script lives in $LIB.
remove "$LIB"
rmdir "$PREFIX/lib" 2>/dev/null || true
printf '\ndornix-dashboard is removed.\n'
