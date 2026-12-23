# Changelog

All notable changes.

## Unreleased

### Review: reliability fixes
The whole edition was reviewed and run on Python 2.7.3, libVLC 2.0.8 and
PIL 1.1.7.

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
- Timers: beeps on short interval steps; changes of the system clock no
  longer end or prolong running timers.

Files and start-up
- Damaged or unwritable library, state and settings files no longer stop
  the program: the damaged file is kept with ".broken" added.
- One file or folder with a name in an old encoding (cp1251) no longer
  hides the rest of its folder; the program and its settings may live in
  a folder with a Cyrillic name.
- A folder that could not be read during a scan does not lose its films
  and their watched marks.
- SIGTERM and Ctrl+C save the place in the film and stop players.
- "Restart now" works however the program was started.
- `--check-sound` and `--paths` work when the output goes to a pipe.
- Recipes: preparation and cooking times are kept by both editors; the
  converter keeps the original text file as `.old`.

### Music: larger album wall
- The album wall shows 4 albums a page by default (`MUSIC_ALBUMS_PER_PAGE`,
  also in Settings > Music; 0 = as many small tiles as fit). On a
  1024x600 screen that is a 2 x 2 page with covers about 190 px wide
  instead of 130; the title and artist sit on a dark strip across the
  foot of each cover. The page buttons are larger.

### Music: compact player panel, tags
- While a song plays, the right-hand panel shows only the main controls:
  a larger cover, title, album (tap to open it), tags, a seek bar (tap
  to jump), previous / pause / next and a small row with shuffle, repeat,
  sleep and "More".
- "More": add to or remove from favourites, tags, open the album,
  -15 / +15 seconds, stop, delete the track.
- Manual tags on a whole album or on one track (tap a tag to put it on
  or take it off, type a new one). Search on the music screen also finds
  albums by tag. Kept in `music_tags.json` in the data folder; music
  files are never changed.

### Timers: minute tiles and interval timers
- The timers screen has two parts. At the top, **minute tiles** (1, 2, 3,
  5 ... 120 min, `TIMERS`): a tap beeps and the tile turns into a
  countdown with Stop; at the end the signal sounds and the tile goes
  back. No pause, restart or "Done" card.
- Below, **interval timers**, by default Waffles 6:00 + 0:30 and Cutlets
  20:00 + 10:00 (`TIMER_INTERVALS`, in Settings as `6 | Waffles | 30`, the
  break in seconds). They loop until stopped, with a two-step bar and the
  round number; a beep on every step change. A fourth number limits the
  rounds: `5 | Cutlets | 10 | 2`.
- Timers from recipe steps appear as extra minute tiles while they run.
- Vanishing beeps fixed: every sound now goes through one worker thread,
  one sox process at a time, and a hung sox is killed after a few seconds
  (log line "Sound stuck ... stopped it").
- Running timers are restored after a restart only if they ended less
  than 10 minutes ago.
- The version and build are shown on the System screen, in the log at
  start and in `--version`.
- Removed: the custom time screen, pause, restart and "+1 min", and the
  `TIMER_ALARM_REPEATS` and `TIMER_QUICK_LABELS` settings (harmless if
  still in an old settings file).

### Music: albums with covers
- The music screen is now a wall of album covers instead of a plain list.
  Every folder with tracks is an album; CD1/CD2 (Disc 1, also the Russian word for disc) folders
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
network streams, 9 languages, Settings screen, plugins.
