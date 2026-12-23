# -*- coding: utf-8 -*-
"""The dornix-dashboard command.

    dornix-dashboard                       normal start
    dornix-dashboard --windowed            in a window instead of fullscreen
    dornix-dashboard --size 1366x768       lay out for this size
    dornix-dashboard --config my.py        use another settings file
    dornix-dashboard --paths               show every file and folder it uses
    dornix-dashboard --init-config         write a settings file to edit
    dornix-dashboard --import OLD_FOLDER   take settings from a pre-3.0 folder
    dornix-dashboard --install-autostart   start with the desktop session
    dornix-dashboard --install-menu-entry  add it to the applications menu
    dornix-dashboard --check-weather       diagnose the weather (and network)
    dornix-dashboard --check-sound         play a test tone, diagnose sound

The same works as "python2 -m dornix_dashboard ..." and, in a source
checkout, as "python2 run.py ...".

Besides launching the app this prepares the environment: it creates the
program's own folders on first run, moves files that older versions kept
elsewhere, adds new settings to the personal settings file (commented
out) and asks the OS to keep the screen on (see core/keepawake.py).
"""

from __future__ import absolute_import, division, print_function, unicode_literals

import argparse
import os
import sys

from dornix_dashboard import BUILD, __version__
from dornix_dashboard.core.compat import PY2, ensure_utf8_locale, print_any_text, string_types, to_native


def parse_args(argv=None):
    parser = argparse.ArgumentParser(
        prog="dornix-dashboard",
        description="Fullscreen touch-friendly home dashboard.",
    )
    parser.add_argument("--version", action="version", version="%(prog)s " + __version__ + " (build " + BUILD + ")")
    parser.add_argument("--config", metavar="PATH", help="personal settings file to load")
    parser.add_argument(
        "--windowed", action="store_true", help="run in a window instead of fullscreen"
    )
    parser.add_argument("--size", metavar="WxH", help="window / layout size, e.g. 1366x768")
    parser.add_argument(
        "--paths",
        "--print-config",
        dest="print_config",
        action="store_true",
        help="print every file and folder the program uses, then exit",
    )
    parser.add_argument(
        "--init-config",
        action="store_true",
        help="write a settings file with every setting commented out, then exit",
    )
    parser.add_argument(
        "--import",
        dest="import_from",
        metavar="OLD",
        help="copy settings and data from a pre-3.0 folder (or settings file), then exit",
    )
    parser.add_argument(
        "--force", action="store_true", help="with --init-config / --import: replace the file"
    )
    parser.add_argument(
        "--no-config-upgrade",
        action="store_true",
        help="do not add new settings to the personal settings file",
    )
    parser.add_argument(
        "--check-weather",
        action="store_true",
        help="find out why the weather does not show (prints, changes nothing)",
    )
    parser.add_argument(
        "--check-sound",
        action="store_true",
        help="play a 3-second tone and report what the sound system says",
    )
    parser.add_argument(
        "--install-autostart",
        action="store_true",
        help="start the dashboard when you log in (this Python, this settings file)",
    )
    parser.add_argument("--remove-autostart", action="store_true", help="stop starting it at login")
    parser.add_argument(
        "--install-menu-entry", action="store_true", help="add it to the applications menu"
    )
    parser.add_argument(
        "--remove-menu-entry", action="store_true", help="remove it from the applications menu"
    )
    return parser.parse_args(argv)


def ensure_directories(config):
    """Only the program's own folders. Media folders are never created:
    on an unmounted network share that would put empty folders on the
    local disk."""
    for path in (
        config.DATA_DIR,
        config.STATE_DIR,
        config.THUMBS_DIR,
        config.FLAG_DIR,
        config.ANNOUNCES_DIR,
        config.RECIPES_DIR,
    ):
        if path and not os.path.exists(path):
            try:
                os.makedirs(path)
            except Exception as exc:
                sys.stderr.write("Could not create %s: %s\n" % (path, exc))


def path_rows(config):
    """(label, path) for every place the program reads or writes."""
    from dornix_dashboard.core import autostart

    return [
        ("Settings file", config.PERSONAL_CONFIG or "(none, defaults)"),
        ("Settings dir", config.CONFIG_DIR),
        ("Data", config.DATA_DIR),
        ("State", config.STATE_DIR),
        ("Cache", config.CACHE_DIR),
        ("Database", config.DATABASE_FILE),
        ("Thumbnails", config.THUMBS_DIR),
        ("Log", config.LOG_FILE or "(off)"),
        ("Recipes", config.RECIPES_DIR),
        ("Announcements", config.ANNOUNCES_DIR),
        ("Plugins", config.PLUGINS_DIR or os.path.join(config.DATA_DIR, "plugins")),
        ("Runtime flags", config.FLAG_DIR),
        ("Autostart", autostart.target()),
        ("Menu entry", autostart.menu_target() or "(not on this system)"),
        ("Program", config.BASE_DIR),
        ("Films", config.MOVIES_DIR),
        ("Series", config.SERIES_DIR),
        ("Music", config.MUSIC_DIR),
    ]


def print_config(config):
    for label, value in path_rows(config):
        exists = ""
        if isinstance(value, string_types) and os.path.isabs(value):
            exists = "" if os.path.exists(value) else "   [missing]"
        print("%-14s %s%s" % (label, value, exists))
    weather = (
        "on"
        if config.WEATHER_ENABLED
        else "off (set WEATHER_CITY or WEATHER_COORDS; OWM also needs OWM_API_KEY)"
    )
    print("%-14s %s" % ("Weather", weather))


def _desktop_commands(args):
    from dornix_dashboard.core import autostart

    if args.install_autostart:
        path = autostart.install()
        print("Autostart installed: %s" % path)
        print("Command: %s" % " ".join(autostart.command()))
    if args.remove_autostart:
        path = autostart.remove()
        print("Autostart removed: %s" % path if path else "Autostart was not installed")
    if args.install_menu_entry:
        path = autostart.install_menu_entry()
        print("Menu entry installed: %s" % path if path else "No applications menu on this system")
    if args.remove_menu_entry:
        path = autostart.remove_menu_entry()
        print("Menu entry removed: %s" % path if path else "Menu entry was not installed")
    return 0


def prepare_settings(config, log, upgrade=True):
    """First start: write a settings file to edit. Later starts: add the
    settings a newer version introduced, commented out."""
    from dornix_dashboard.core import config_upgrade

    if not config.PERSONAL_CONFIG and not os.environ.get("DASHBOARD_CONFIG"):
        try:
            created = config_upgrade.create()
            if created:
                log.info("Wrote a settings file to edit: %s", created)
        except EnvironmentError as exc:
            log.warning("Could not write a settings file: %s", exc)
    elif upgrade and getattr(config, "CONFIG_AUTO_UPGRADE", True):
        config_upgrade.upgrade()


def remember_launcher():
    """Note the dornix-dashboard command that started us, for autostart and
    the menu entry (kept across the Python 2 locale restart)."""
    script = sys.argv[0] if sys.argv else ""
    if os.path.basename(script).startswith("dornix-dashboard") and os.path.isfile(script):
        os.environ.setdefault(str("DASHBOARD_LAUNCHER"), to_native(os.path.abspath(script)))


def handle_signals(app):
    """End cleanly on SIGTERM (logout, shutdown, kill), a closed terminal
    or Ctrl+C: the position in a film and the timers are saved. The handler
    only leaves a note; the Tk thread acts on it within half a second."""
    import signal

    def handler(_number, _frame):
        app.stop_requested = True

    for name in ("SIGTERM", "SIGHUP", "SIGINT"):
        number = getattr(signal, name, None)
        try:
            if number is not None and signal.getsignal(number) != signal.SIG_IGN:
                signal.signal(number, handler)
        except (ValueError, RuntimeError):
            pass  # not the main thread, or not on this system


def main(argv=None):
    remember_launcher()
    if PY2:
        # Python 2 needs a UTF-8 locale for non-English file names.
        ensure_utf8_locale(module="dornix_dashboard", argv=argv)
        print_any_text()
    args = parse_args(argv)
    if args.config:
        os.environ[str("DASHBOARD_CONFIG")] = to_native(os.path.abspath(args.config))

    from dornix_dashboard import config

    if args.windowed:
        config.FULLSCREEN = False
    if args.size:
        config.WINDOW_SIZE = args.size
        config.SCREEN_SIZE = args.size

    if args.print_config:
        print_config(config)
        return 0
    if args.check_weather:
        from dornix_dashboard import weather_check

        return weather_check.main()
    if args.check_sound:
        from dornix_dashboard import sound_check

        return sound_check.parent()
    if args.init_config:
        from dornix_dashboard.core import config_upgrade

        path = config_upgrade.create(force=args.force)
        if path:
            print("Settings file written: %s" % path)
            return 0
        print(
            "%s exists already (use --force to replace it)"
            % os.path.join(config.CONFIG_DIR, "config.py")
        )
        return 1
    if args.import_from:
        from dornix_dashboard.core import migrate

        return migrate.import_from(args.import_from, force=args.force)
    if (
        args.install_autostart
        or args.remove_autostart
        or args.install_menu_entry
        or args.remove_menu_entry
    ):
        return _desktop_commands(args)

    moved = config.migrate_files()
    ensure_directories(config)
    from dornix_dashboard.core.utils import enable_file_logging, get_logger

    if config.LOG_FILE:
        enable_file_logging(config.LOG_FILE)
    log = get_logger("Run")
    log.info(
        "dornix-dashboard %s (build %s), Python %s, from %s",
        __version__,
        BUILD,
        sys.version.split()[0],
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    )
    for old, new in moved:
        log.info("Moved %s -> %s", old, new)
    prepare_settings(config, log, upgrade=not args.no_config_upgrade)
    log.info("Settings: %s", config.PERSONAL_CONFIG or "defaults only")
    if getattr(config, "DISABLE_SCREEN_BLANKING", True):
        from dornix_dashboard.core import keepawake

        log.info("Keep screen on: %s", keepawake.start() or "not available")

    from dornix_dashboard.core import plugins

    plugins.load_user_plugins()

    try:
        from dornix_dashboard.ui.app import Dashboard
    except ImportError as exc:
        log.error(
            "Cannot start the interface: %s. Python needs Tk: on "
            "Debian/Ubuntu/Mint `sudo apt-get install python-tk`.",
            exc,
        )
        return 1

    app = Dashboard(log_path=config.LOG_FILE)
    try:
        app.config(cursor="arrow")
    except Exception:
        pass
    handle_signals(app)
    try:
        app.mainloop()
    except KeyboardInterrupt:
        app.shutdown(run_exit_command=False)
    finally:
        if getattr(config, "DISABLE_SCREEN_BLANKING", True):
            from dornix_dashboard.core import keepawake

            keepawake.stop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
