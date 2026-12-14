# Changelog

All notable changes. The detailed history before 3.0 is in Russian in
[CHANGELOG_RU.md](CHANGELOG_RU.md).

## Unreleased

### Music: albums with covers
- The music screen is now a wall of album covers instead of a plain list.
  Every folder with tracks is an album; CD1/CD2 (Disc 1, Диск 1) folders
  are joined to their album. The artist and year come from the folder
  names ("Artist/1979 - Album", "Artist - Album (1979) [FLAC]"), and
  track numbers and underscores are taken off the track titles.
- Covers: cover.jpg, folder.jpg, front.png and the like in the album
  folder (or its Scans/Covers or disc folders); without one, the picture
  stored inside MP3 (ID3 v2.2-2.4), FLAC or M4A files is used, read with
  the standard library only. Every cover is cut to a square and scaled
  once, then cached; an album without any gets a coloured tile with its
  initials.
- A tap on a cover plays the album and opens its track list
  (`MUSIC_ALBUM_TAP = "open"` only opens it); one tap on a track plays it.
  Next, previous, repeat and shuffle stay on the album that plays while
  another one is browsed. "All tracks" and "Favourites" have pages of
  their own; loose tracks are under "Unsorted".
- The wall is sorted A-Z or newest first (button, or `MUSIC_ALBUM_SORT`),
  pages with the arrows or the mouse wheel, and search finds albums by
  title, artist or the name of a track in them.
- The player shows the cover of what plays; a tap on it opens that album.
  "Previous" first goes back to the start of the song.

## 3.0.0 - 2026-12-06

The project is now called **Dornix Dashboard** (it was Smart Dashboard).
The folders of older versions (`~/.local/share/smart-dashboard` and the
like) are renamed to `dornix-dashboard` on the first start, and an old
`smart-dashboard.desktop` autostart or menu entry is replaced when you
install the new one.

First release as an installable project (Python 2.7 edition).

### Packaging and installation
- The code is now one package, `dornix_dashboard` (in `src/`), instead of
  top-level `config`, `core`, `services` and `ui` modules, so installing
  it can no longer clash with other programs.
- New commands: `dornix-dashboard`, `dornix-dashboard-recipes`,
  `dornix-dashboard-convert-recipes`, `dornix-dashboard-selftest`; also
  `python -m dornix_dashboard`. `run.py` still starts a source checkout.
- Installs without sudo on Python 2.7.3 and later: `./install.sh` (needs
  neither pip nor setuptools), `python2 setup.py install --user` (works
  with plain distutils) or `pip install --user .`; `uninstall.sh` removes
  it. Checked on Python 2.7.3 and 2.7.18.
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
- A Python 2 restart under a UTF-8 locale now also works for the
  installed command (it restarts `python -m dornix_dashboard`).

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
network streams, 9 languages, Settings screen, plugins. See
[CHANGELOG_RU.md](CHANGELOG_RU.md).
