# Dornix Dashboard for Python 2.7

**Give a netbook from 2012 a second life as a calm, always-on home
screen**: clock and weather, news, kitchen timers and recipes, radio,
your music and your films. One fullscreen app, no browser, no server,
no account, no cloud, and it runs on the Python 2.7 and VLC 2.0 that
old Ubuntu and Mint releases ship.

[![CI](https://github.com/mapletale/dornix-dashboard/actions/workflows/ci.yml/badge.svg?branch=py27)](https://github.com/mapletale/dornix-dashboard/actions/workflows/ci.yml?query=branch%3Apy27)
![Python 2.7.3+](https://img.shields.io/badge/python-2.7.3%E2%80%932.7.18-blue)
![libVLC 2.0.8+](https://img.shields.io/badge/libVLC-2.0.8%2B-orange)
![Platform Linux](https://img.shields.io/badge/platform-Linux-lightgrey)
![Licence MIT](https://img.shields.io/badge/licence-MIT-green)

![News, films, a recipe and kitchen timers on a 1024x600 screen](docs/screenshots/overview_en.png)

[Русская версия](README_RU.md) · [Install, update, uninstall](INSTALL.md) ·
[Guide](docs/GUIDE.md) · [Changelog](CHANGELOG.md) ·
[Python 3 edition](https://github.com/mapletale/dornix-dashboard)

## Why a Python 2.7 edition in 2026?

Because the hardware still works. Plenty of Atom netbooks and old
laptops run Ubuntu 12.04, Linux Mint 13 or a similar system that cannot
be upgraded: newer releases dropped the 32-bit CPU, the graphics driver
or simply the RAM budget. Those systems have Python 2.7.3, Tk and
libVLC 2.0.8, and that is enough for a good kitchen or living-room
screen.

This edition is tested against exactly those versions: the test suite
runs on a real Python 2.7.3 built from the Ubuntu 12.04 sources, every
libVLC call it makes exists in libVLC 2.0.8, and it works with the old
PIL 1.1.7 as well as Pillow. If your machine can run Python 3.9, use the
[Python 3 edition](https://github.com/mapletale/dornix-dashboard)
instead: it installs with pipx and has a few more features.

## Who it is for

- **People with an old netbook in a drawer.** It was written for an
  Acer Aspire One with an Atom N2600 and a 1024x600 screen, and it stays
  fast there: one Python process, Tk for the interface, libVLC for
  playback with hardware-friendly decoding presets.
- **Kitchens.** Recipes with tick boxes and batch scaling, a time in a
  recipe step starts a timer with one tap, several named timers ring
  until you tap them, and the shopping list fills itself from a recipe.
- **Families who want one simple screen**: big touch targets, a big
  clock when nobody is using it, a dim clock at night, nothing to sign
  up for.
- **Tinkerers** who like that the whole thing is plain Python in one
  folder under their home, with every setting in one commented file.

## What it does

| | |
|---|---|
| **Video library** | posters, genres, search, resume where you stopped, series by season, the next episode starts by itself; network streams like VLC's "Open Network Stream", so a stronger PC can stream to it |
| **Music and radio** | a wall of album covers (from cover.jpg or from the MP3/FLAC/M4A tags), tap to play, then pick a track; favourites, shuffle and repeat; radio tiles that reconnect when a stream drops |
| **Kitchen** | recipes (JSON cards, on-screen editor, x2/x3 scaling), named timers that survive a restart, a shopping list |
| **Every day** | clock, weather with hourly and daily forecast (Open-Meteo, no key needed, or OpenWeatherMap), RSS news, alarm clock with a radio that fades in, sleep timer |
| **On the wall** | idle screen with a big clock, night mode by hours or by sunset, keeps the screen awake, starts with the session |
| **For everyone** | 9 interface languages, layouts from 800x480 up, touch first; every common setting has a Settings screen |

![Video](docs/screenshots/en/02_video.png)

<details>
<summary>More screenshots</summary>

| | |
|---|---|
| ![News and weather](docs/screenshots/en/01_home.png) | ![Music](docs/screenshots/en/03_music.png) |
| ![Radio](docs/screenshots/en/04_radio.png) | ![Recipe](docs/screenshots/en/05_recipes.png) |
| ![Timers](docs/screenshots/en/06_timers.png) | ![Settings](docs/screenshots/en/07_settings.png) |
| ![An album](docs/screenshots/en/08_music_album.png) | |

The screenshots use made-up demo data and are made by
`tools/screenshots.py` at 1024x600 on Python 2.7.
</details>

## Quick start

```bash
sudo apt-get install python2.7 python-tk vlc python-imaging   # system packages, once
wget -O dornix-dashboard-py27.tar.gz https://github.com/mapletale/dornix-dashboard/archive/refs/heads/py27.tar.gz
tar xzf dornix-dashboard-py27.tar.gz && cd dornix-dashboard-py27
./install.sh --menu            # the program into ~/.local, commands into ~/.local/bin
dornix-dashboard --windowed     # try it in a window; without --windowed it is fullscreen
```

The installer needs only Python 2.7 and `sh`: no pip, no setuptools, no
network, no sudo, and nothing is written outside your home folder. If
`wget` fails on GitHub's TLS (common on 12.04), download the archive on
another computer and copy it over. Other routes (`setup.py --user`,
`pip --user`, running from the folder), updating and removing it
completely are in **[INSTALL.md](INSTALL.md)**.

Then open **Settings** and pick your video and music folders, your city
for the weather, your radio stations and the language. Or edit
`~/.config/dornix-dashboard/config.py`, which the first start writes with
every setting listed and explained.

```bash
dornix-dashboard --paths               # every file and folder it uses
dornix-dashboard --install-autostart   # start it when you log in
dornix-dashboard --check-weather       # diagnose the weather connection
dornix-dashboard --check-sound         # diagnose VLC and the sound server
dornix-dashboard-selftest              # check an installation without a display
```

Coming from a copy that you unpacked into a folder and started with
`python run.py`? `install.sh` looks for its `config_local.py` in the
usual places and copies your settings and data over; for another folder
use `./install.sh --import ~/that-folder`. The old folder is never changed.

## Why not pipx?

pipx is a Python 3 program that builds Python 3 environments, so it
cannot install a Python 2.7 program. `install.sh` does the same job for
this edition: the program in its own folder under your home, commands in
`~/.local/bin`, and `uninstall.sh` that removes all of it (with
`--purge`, your settings and data too). There is no `pyproject.toml` on
purpose; the tools that read it do not exist for Python 2.7.3, while a
plain `setup.py` works everywhere.

## Requirements

| Component | Tested with | Needed for |
|---|---|---|
| Python 2.7 with Tk (`python-tk`) | 2.7.3 and 2.7.18 | everything |
| VLC / libVLC | 2.0.8 | sound and video |
| PIL (`python-imaging`) or Pillow < 7 | PIL 1.1.7 API, Pillow 6.2 | posters, photos, covers (optional) |
| sox, xbindkeys, curl, ffprobe | any | timer sounds, global shortcuts, HTTPS fallback, durations (optional) |

The VLC binding (python-vlc 3.0.20123, LGPL 2.1) ships inside the
package and works with libVLC 2.0.8. Optional tools are detected at
runtime; the System screen shows what is missing.

## Configuration in one minute

- **Settings screen**: every setting people usually change, saved to
  your personal file.
- **Personal file**: `~/.config/dornix-dashboard/config.py`. Only what you
  change matters; it is plain Python.
- **Updates never break it**: settings added by a newer version are
  appended to your file commented out, and a backup is kept.
- **Data and state** follow the XDG layout:
  `~/.local/share/dornix-dashboard` (recipes, favourites, plugins),
  `~/.local/state/dornix-dashboard` (library database, timers, log),
  `~/.cache/dornix-dashboard` (thumbnails).

The full list of settings, the media folder layout, recipes, plugins,
network streams, shortcuts and troubleshooting are in the
**[Guide](docs/GUIDE.md)**.

## Two editions

| | This project | [dornix-dashboard](https://github.com/mapletale/dornix-dashboard) |
|---|---|---|
| Python | 2.7.3 to 2.7.18 | 3.9 or newer |
| Install | `./install.sh`, `setup.py --user` or `pip --user` | `pipx install` (or pip) |
| libVLC | 2.0.8 or newer | 3.x |
| Platforms | Linux | Linux, Windows, macOS |
| Extras | the core features | plus Jellyfin and Plex, calendar, MPRIS media keys |

Both share the same settings file format and folders, so moving to the
Python 3 edition later keeps your configuration.

## Contributing

Bug reports from real old hardware are especially welcome, as are
translations; see [CONTRIBUTING.md](CONTRIBUTING.md). The tests run
headless with stand-ins for Tk and VLC:
`pip install --user -r requirements-dev.txt && python2.7 -m pytest`.
Code must stay compatible with Python 2.7.3 and libVLC 2.0.8.

## Licence

MIT, see [LICENSE](LICENSE). The bundled python-vlc binding is LGPL 2.1
(`src/dornix_dashboard/core/vendor/LICENSE-python-vlc.txt`).
