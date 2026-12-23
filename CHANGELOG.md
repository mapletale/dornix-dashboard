# Changelog

All notable changes.

## Unreleased

### Review: reliability fixes
The whole program was reviewed; the edition for Python 2.7 got the same
fixes.

Films
- A film that breaks off (a share that went away, a damaged file) is no
  longer marked watched, does not start the next episode, keeps its place
  and says on screen what happened. The same for a file that cannot be
  opened.
- Resuming waits for a slow disk instead of starting from the beginning,
  and does not overwrite the saved place meanwhile.
- Window managers that allow one fullscreen window (i3 before 4.2) kept
  the film behind the dashboard. The dashboard now notices and steps out
  of fullscreen while films run.
- Newer versions of i3 take fullscreen away from the dashboard when a film
  starts: it now fills the screen again after every film.
- Stopping a film could hang the program under such window managers.
- Durations are read with the ffprobe of 2012 (0.8) as well.
- Media servers: a film whose connection breaks is not marked watched, one
  that does not open keeps its place on the server, Play works again after
  an error, "Watched" is never lost when you tap on, and an expired
  Jellyfin sign-in is renewed for changes too.

Sound
- Radio: a paused station no longer reconnects by itself; the "stream
  lost" notice only shows when the stream was lost.
- Music resumes where it was after the radio or an alarm took over. After
  five unplayable tracks in a row it stops instead of running through the
  library for ever.
- Alarms: a snoozed alarm keeps its station; a station that connects but
  sends nothing is backed up by beeps after 8 seconds; the Stop key stops
  the alarm instead of turning it into beeps; a film is closed (its place
  saved) so that the card with Stop can be seen; the idle and night
  screens no longer cover that card.
- Timers: changes of the system clock no longer end or prolong running
  timers; a sound program that hangs no longer silences later beeps.

Files and start-up
- Damaged or unwritable library, state and settings files no longer stop
  the program: the damaged file is kept with ".broken" added.
- One file or folder with a name in an old encoding (cp1251) no longer
  hides the rest of its folder.
- Calendar: one malformed entry no longer hides all the others.
- A folder that could not be read during a scan does not lose its films
  and their watched marks.
- SIGTERM and Ctrl+C save the place in the film and stop players.
- "Restart now" works however the program was started.
- Recipes: preparation and cooking times are kept by both editors; the
  converter keeps the original text file as `.old`.
- The names of the built-in music lists are translated.

## 3.0.0 - 2026-12-06

The project is now called **Dornix Dashboard** (it was Smart Dashboard).
The folders of older versions (`~/.local/share/smart-dashboard` and the
like) are renamed to `dornix-dashboard` on the first start, and an old
`smart-dashboard.desktop` autostart or menu entry is replaced when you
install the new one.

First release as an installable project (Python 3.9 or newer).

### Packaging and installation
- The code is now one package, `dornix_dashboard` (in `src/`), instead of
  top-level `config`, `core`, `services` and `ui` modules, so installing
  it can no longer clash with other programs.
- New commands: `dornix-dashboard`, `dornix-dashboard-recipes`,
  `dornix-dashboard-convert-recipes`, `dornix-dashboard-selftest`; also
  `python -m dornix_dashboard`. `run.py` still starts a source checkout.
- `pyproject.toml`: installs with `pipx install`, pip or from a wheel, without
  sudo and without writing outside the home folder.
- New options: `--paths` (every file and folder in use; `--print-config`
  still works), `--init-config`, `--import OLD_FOLDER`, `--version`,
  `--install-menu-entry` / `--remove-menu-entry`, `--check-weather`,
  `--check-sound` (the former `tools/weather_check.py` and
  `tools/sound_check.py`), `--no-config-upgrade`.
- Autostart and menu entries call the installed command, so they keep
  working after an update.

### Files and settings
- XDG layout: settings in `~/.config/dornix-dashboard`, your data in
  `~/.local/share/dornix-dashboard`, the library database, timers, history
  and log in `~/.local/state/dornix-dashboard`, thumbnails in
  `~/.cache/dornix-dashboard`. Files that earlier versions kept in
  `~/.local/share/dornix-dashboard` are moved on the first start; a file
  that cannot be moved keeps being used where it is. Setting `DATA_DIR`
  yourself keeps everything together there, as before.
- The first start writes a settings file listing every setting,
  commented out. Settings added by later versions are appended to it
  the same way on their first start (a backup is kept; nothing you wrote
  changes). `CONFIG_AUTO_UPGRADE = False` turns this off.
- `--import` copies a pre-3.0 `config_local.py` (and old `data/`,
  `library.db`) from the folder the old version was unpacked into.
- Relative paths in the settings file are relative to that file's folder.
- The xbindkeys file moved from `~/.dashboard_xbindkeysrc` to the state
  folder (the old one is removed).
- Plugins written for 2.x (`from core import plugins`) keep working.

### Fixes
- `selftest` failed one recipe check whenever example recipes were added
  to its temporary folder.
- Long radio station names ran off both sides of a narrow tile
  (1024x600); they now wrap.

### Project
- Tests for the new parts (paths, migration, settings upgrade, the
  command line, old plugins), CI on GitHub Actions, issue templates,
  screenshots made with `tools/screenshots.py`, README, INSTALL and a
  guide.

## 2.x - 2026-12

The versions that were unpacked into a folder and started with
`python run.py`: video library, music, radio, recipes, timers, alarms,
sleep timer, shopping list, weather, news, idle and night screens,
network streams, 9 languages, Settings screen, plugins.
