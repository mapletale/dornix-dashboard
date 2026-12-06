# Dornix Dashboard

**Turn an old laptop, a netbook or a small touch screen into a calm,
always-on home screen**: clock and weather, news, kitchen timers and
recipes, radio, your music and your films. One fullscreen app, no
browser, no server, no account, no cloud.

[![CI](https://github.com/mapletale/dornix-dashboard/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/mapletale/dornix-dashboard/actions/workflows/ci.yml)
![Python 3.9+](https://img.shields.io/badge/python-3.9%2B-blue)
![Platforms](https://img.shields.io/badge/platform-Linux%20%7C%20Windows%20%7C%20macOS-lightgrey)
![Licence MIT](https://img.shields.io/badge/licence-MIT-green)

![News, films, a recipe and kitchen timers on a 1024x600 screen](docs/screenshots/overview_en.png)

[Русская версия](README_RU.md) · [Install, update, uninstall](INSTALL.md) ·
[Guide](docs/GUIDE.md) · [Changelog](CHANGELOG.md) ·
[Python 2.7 edition for very old systems](https://github.com/mapletale/dornix-dashboard/tree/py27)

## Who it is for

- **People with an old computer in a drawer.** It was written for an
  Acer netbook with an Atom CPU and a 1024x600 screen, and it stays fast
  there: one Python process, Tk for the interface, libVLC for playback.
- **Kitchens.** Recipes with tick boxes and batch scaling, a time in a
  recipe step starts a timer with one tap, several named timers ring
  until you tap them, and the shopping list fills itself from a recipe.
- **Families who want one simple screen**, not a smart-home project:
  big touch targets, a big clock when nobody is using it, a dim clock at
  night, and nothing to sign up for.
- **Privacy-minded tinkerers.** Your films and music stay on your disk
  or NAS; the only network traffic is the weather, the news feeds and the
  radio you choose. Everything is configurable, and weather, calendar and
  media-server sources are plugins.

It is not a replacement for Kodi or Home Assistant. It is the screen on
the kitchen wall that just works.

## What it does

| | |
|---|---|
| **Video library** | posters, genres, search, resume where you stopped, series by season, the next episode starts by itself; Jellyfin and Plex as optional sources; network streams like VLC's "Open Network Stream" |
| **Music and radio** | folders are playlists, favourites, shuffle and repeat; radio tiles that reconnect when a stream drops; media keys via MPRIS on Linux |
| **Kitchen** | recipes (JSON cards, on-screen editor, x2/x3 scaling), named timers that survive a restart, a shopping list |
| **Every day** | clock, weather with hourly and daily forecast and air quality (Open-Meteo, no key needed), RSS news, iCalendar agenda, alarm clock with a radio that fades in, sleep timer |
| **On the wall** | idle screen with a big clock (over your photos if you like), night mode by hours or by sunset, keeps the screen awake, starts with the session |
| **For everyone** | 9 interface languages, layouts from 800x480 to 4K, portrait or landscape, touch first; every common setting has a Settings screen |

![Video](docs/screenshots/en/02_video.png)

<details>
<summary>More screenshots</summary>

| | |
|---|---|
| ![News and weather](docs/screenshots/en/01_home.png) | ![Music](docs/screenshots/en/03_music.png) |
| ![Radio](docs/screenshots/en/04_radio.png) | ![Recipe](docs/screenshots/en/05_recipes.png) |
| ![Timers](docs/screenshots/en/06_timers.png) | ![Settings](docs/screenshots/en/07_settings.png) |

The screenshots use made-up demo data and are made by
`tools/screenshots.py` at 1024x600.
</details>

## Quick start

You need Python 3.9 or newer with Tk, and the VLC player for sound and
video. On Debian, Ubuntu or Mint:

```bash
sudo apt install python3-tk vlc pipx
pipx install git+https://github.com/mapletale/dornix-dashboard.git
dornix-dashboard --windowed      # try it in a window; without --windowed it is fullscreen
```

That is all: no sudo for the program itself, and nothing is written
outside your home folder. Fedora, Windows and macOS, installing with
pip or from a downloaded copy, updating, and removing it completely are
in **[INSTALL.md](INSTALL.md)**.

Then open **Settings** (bottom of the menu) and pick your video and music
folders, your city for the weather, your radio stations and the
language. Or edit `~/.config/dornix-dashboard/config.py`, which the first
start writes with every setting listed and explained.

```bash
dornix-dashboard --paths               # every file and folder it uses
dornix-dashboard --install-autostart   # start it when you log in
dornix-dashboard --install-menu-entry  # add it to the applications menu
dornix-dashboard-selftest              # check an installation without a display
```

Coming from a version that you unpacked into a folder and started with
`python run.py`? `dornix-dashboard --import ~/that-folder` copies your
`config_local.py` (and old data) over; the folder itself is not touched.

## Requirements

| Component | Needed for | Debian / Ubuntu / Mint | Windows / macOS |
|---|---|---|---|
| Python 3.9+ with Tk | everything | `sudo apt install python3-tk` | python.org installers include Tk |
| VLC player 3.x | sound and video | `sudo apt install vlc` | [videolan.org](https://www.videolan.org/vlc/) |
| Pillow | posters, photos, covers | `pipx inject dornix-dashboard Pillow` | same |
| ffmpeg, sox, xbindkeys, wpctl/pactl/amixer | durations, timer sounds, global shortcuts, volume buttons | `sudo apt install ffmpeg sox xbindkeys` | optional |

Everything except Python, Tk and VLC is optional and detected at
runtime; the System screen shows what is missing and how to add it. The
VLC binding (python-vlc, LGPL 2.1) ships inside the package.

## Configuration in one minute

- **Settings screen**: every setting people usually change, with checks;
  saved to your personal file.
- **Personal file**: `~/.config/dornix-dashboard/config.py` (Windows
  `%APPDATA%\dornix-dashboard\config.py`). Only what you change matters;
  it is plain Python, so `RSS_FEEDS.append("https://...")` works.
- **Updates never break it**: settings added by a newer version are
  appended to your file commented out, with a backup kept.
- **Your data and the program's state** follow the XDG layout:
  `~/.local/share/dornix-dashboard` (recipes, favourites, plugins),
  `~/.local/state/dornix-dashboard` (library database, timers, log),
  `~/.cache/dornix-dashboard` (thumbnails).

The full list of settings, the media folder layout, recipes, plugins,
network streams, shortcuts and troubleshooting are in the
**[Guide](docs/GUIDE.md)**.

## Two editions

| | This project | [dornix-dashboard-py27](https://github.com/mapletale/dornix-dashboard/tree/py27) |
|---|---|---|
| Python | 3.9 or newer | 2.7.3 to 2.7.18 |
| Install | `pipx install` (or pip) | `./install.sh`, `setup.py --user` or `pip --user` |
| libVLC | 3.x | 2.0.8 or newer |
| Extras | Jellyfin and Plex, calendar, MPRIS media keys | the core features |

Use the Python 2.7 edition only for a machine that cannot run Python 3,
such as Ubuntu 12.04 or Linux Mint 13 on an old netbook.

## Contributing

Bug reports, translations and pull requests are welcome; see
[CONTRIBUTING.md](CONTRIBUTING.md). The test suite runs headless (stand-ins
for Tk and VLC), so `pip install -e ".[dev]" && pytest` is all it takes.

## Licence

MIT, see [LICENSE](LICENSE). The bundled python-vlc binding is LGPL 2.1
(`src/dornix_dashboard/core/vendor/LICENSE-python-vlc.txt`).
