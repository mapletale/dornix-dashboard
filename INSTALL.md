# Installing, updating and removing Dornix Dashboard

[Русская версия](INSTALL_RU.md)

Dornix Dashboard installs like any other command-line program: into your
home folder, without sudo. Only the system parts it uses (Tk and the VLC
player) come from your distribution's packages.

- [1. What the system needs](#1-what-the-system-needs)
- [2. Install with pipx (recommended)](#2-install-with-pipx-recommended)
- [3. Other ways to install](#3-other-ways-to-install)
- [4. First start and settings from an older version](#4-first-start-and-settings-from-an-older-version)
- [5. Update](#5-update)
- [6. Uninstall completely](#6-uninstall-completely)
- [Where everything lives](#where-everything-lives)

## 1. What the system needs

| | Debian, Ubuntu, Mint, Raspberry Pi OS | Fedora | Windows | macOS |
|---|---|---|---|---|
| Python 3.9+ with Tk | `sudo apt install python3 python3-tk` | `sudo dnf install python3-tkinter` | [python.org](https://www.python.org/downloads/) (Tk included) | python.org installer, or `brew install python-tk` |
| VLC player 3.x | `sudo apt install vlc` | `sudo dnf install vlc` (RPM Fusion on older Fedora) | [videolan.org](https://www.videolan.org/vlc/), same 64-bit as Python | videolan.org |
| pipx | `sudo apt install pipx` | `sudo dnf install pipx` | `py -m pip install --user pipx` | `brew install pipx` |
| optional | `sudo apt install ffmpeg sox xbindkeys` | `sudo dnf install ffmpeg sox xbindkeys` | | `brew install ffmpeg sox` |

These are the only steps that use sudo, and only because they install
system packages. If you cannot use sudo, ask whoever administers the
machine for `python3-tk` and `vlc`; the dashboard itself never needs it.

After installing pipx once, run `pipx ensurepath` and open a new terminal
so that `~/.local/bin` is on your `PATH`.

## 2. Install with pipx (recommended)

pipx puts the program into its own virtual environment under your home
folder and the commands into `~/.local/bin`. It never touches the
system's Python.

From GitHub:

```bash
pipx install git+https://github.com/mapletale/dornix-dashboard.git
```

From a downloaded copy (a release `.zip`/`.tar.gz`, or a `git clone`):

```bash
cd dornix-dashboard
pipx install .
```

With the optional extras (posters and photos, calendar, media keys):

```bash
pipx install ".[all]"                    # from a downloaded copy
pipx inject dornix-dashboard Pillow        # or add one later
```

Check it:

```bash
dornix-dashboard --version
dornix-dashboard-selftest     # runs the logic checks; needs no display
dornix-dashboard --windowed   # first start, in a window
```

The commands it installs:

| Command | What it does |
|---|---|
| `dornix-dashboard` | the dashboard (`--help` lists the options) |
| `dornix-dashboard-recipes` | text-mode recipe editor, handy over SSH |
| `dornix-dashboard-convert-recipes` | turns old plain-text recipes into JSON |
| `dornix-dashboard-selftest` | checks an installation without a display |

Optional desktop integration (both are files in your home folder):

```bash
dornix-dashboard --install-menu-entry   # applications menu
dornix-dashboard --install-autostart    # start when you log in
```

## 3. Other ways to install

**pip into a virtual environment** (no pipx):

```bash
python3 -m venv ~/.local/share/dornix-dashboard-venv
~/.local/share/dornix-dashboard-venv/bin/pip install "dornix-dashboard[images] @ git+https://github.com/mapletale/dornix-dashboard.git"
~/.local/share/dornix-dashboard-venv/bin/dornix-dashboard
```

On Linux create the venv from the system Python (the one that has Tk).

**pip --user** works where the distribution allows it (on newer Debian
and Ubuntu it refuses with "externally-managed-environment"; use pipx):

```bash
python3 -m pip install --user .
```

**Without installing** (to try it, or for development):

```bash
git clone https://github.com/mapletale/dornix-dashboard.git
cd dornix-dashboard
python3 run.py --windowed
```

`run.py` reads the same settings and keeps the same files as an installed
copy; it also still reads a `config_local.py` next to it, the layout of
versions before 3.0.

**Windows**: install Python from python.org (tick "Add to PATH") and VLC
(64-bit), then in a terminal `py -m pip install --user pipx`,
`py -m pipx ensurepath`, open a new terminal and `pipx install .` in the
unpacked folder. If VLC is not installed, unpack VLC's "zip" build into
`%LOCALAPPDATA%\dornix-dashboard\vlc` so that `vlc\libvlc.dll` exists.

## 4. First start and settings from an older version

The first start creates your settings file,
`~/.config/dornix-dashboard/config.py`, with every setting listed,
explained and commented out. Change it on the **Settings** screen or in
any editor; only the lines without `#` count.

**Coming from a version before 3.0** (unpacked into a folder and started
with `python run.py`, settings in `config_local.py`):

```bash
dornix-dashboard --import ~/smart_dashboard
```

This copies `config_local.py` to `~/.config/dornix-dashboard/config.py`
(turning paths that were relative to the old folder into full paths) and
copies old `data/` and `library.db` from that folder. It changes nothing
in the old folder; delete it yourself once the new version works. If
there is a settings file already, `--import` stops and says so;
`--import ... --force` replaces it and keeps the previous one as
`config.py.bak`.

Versions before 3.0 were called Smart Dashboard. Their folders
(`~/.config/smart-dashboard`, `~/.local/share/smart-dashboard` and so on)
are renamed to `dornix-dashboard` on the first start, and the files they
kept in `~/.local/share/smart-dashboard`
(the library database, timers, history, thumbnails, the log) are moved
to their new places automatically on the first start; the log line
"Moved ... -> ..." says what moved. If a move is not possible (another
disk, no permission) the file stays where it was and keeps being used.

## 5. Update

```bash
pipx upgrade dornix-dashboard                 # installed from GitHub
pipx install --force .                       # installed from a downloaded copy: in the new copy
pipx install --force git+https://github.com/mapletale/dornix-dashboard.git@v3.1.0   # a given version
```

Your settings, recipes, favourites, library and log are outside the
program folder, so an update never touches them. On the first start of a
new version:

- settings that the new version added are appended to your settings
  file, commented out and with their default values, under a header such
  as `# --- Added by dornix-dashboard 3.1.0 on 2027-01-15 ---`; nothing you
  wrote is changed;
- a copy of the file as it was is kept as `config.py.bak-3.1.0`;
- `CONFIG_AUTO_UPGRADE = False` in the file (or `--no-config-upgrade`)
  turns this off.

A source checkout updates with `git pull`.

## 6. Uninstall completely

**1. The program and its commands:**

```bash
dornix-dashboard --remove-autostart       # if you installed them
dornix-dashboard --remove-menu-entry
pipx uninstall dornix-dashboard
```

**2. Your settings and data** (only if you want them gone too; this
deletes your settings, recipes, favourites, shopping list, watch history
and log):

```bash
rm -rf ~/.config/dornix-dashboard \
       ~/.local/share/dornix-dashboard \
       ~/.local/state/dornix-dashboard \
       ~/.cache/dornix-dashboard
```

If you set `XDG_CONFIG_HOME`, `XDG_DATA_HOME`, `XDG_STATE_HOME` or
`XDG_CACHE_HOME`, the folders are under those instead;
`dornix-dashboard --paths` (run before uninstalling) prints the exact
list. Folders you chose yourself in the settings (`DATA_DIR`,
`RECIPES_DIR`...) are yours and are not listed here.

**3. Leftovers of older versions** (only if you used them):

```bash
rm -f ~/.dashboard_xbindkeysrc                 # global shortcuts, versions before 3.0
rm -rf ~/smart_dashboard                       # the folder an old version was unpacked into
```

Your films, music and photos are never touched by any of this.

## Where everything lives

Linux and other XDG systems (`dornix-dashboard --paths` prints the real
paths on your machine):

| Path | What | Written by | Removed by |
|---|---|---|---|
| `~/.local/share/pipx/venvs/dornix-dashboard/` | the program and its own Python environment (pipx before 1.3: `~/.local/pipx/venvs/`) | pipx | `pipx uninstall` |
| `~/.local/bin/dornix-dashboard`, `dornix-dashboard-recipes`, `dornix-dashboard-convert-recipes`, `dornix-dashboard-selftest` | the commands | pipx | `pipx uninstall` |
| `~/.config/dornix-dashboard/config.py` | your settings (`config.py.bak-*`: backups made by updates) | first start, Settings screen | you |
| `~/.local/share/dornix-dashboard/` | your data: `recipes/`, `announces/`, `plugins/`, `favorites.json`, `shopping.json`, an optional `vlc/` | the program | you |
| `~/.local/state/dornix-dashboard/` | program state: `library.db` (library and watch history), `timers.json`, `alarms.json`, `streams.json`, `music.json`, `radio.json`, `recipe_samples.json`, `media_servers.json`, `xbindkeysrc`, `dashboard.log` | the program | you |
| `~/.cache/dornix-dashboard/thumbs/` | poster thumbnails, rebuilt when missing | the program | you (safe to delete any time) |
| `$XDG_RUNTIME_DIR/dornix-dashboard/` (or `/tmp/dornix-dashboard-USER`) | flag files for global shortcuts while it runs | the program | the system at logout |
| `~/.config/autostart/dornix-dashboard.desktop` | autostart entry | `--install-autostart` | `--remove-autostart` |
| `~/.local/share/applications/dornix-dashboard.desktop` | applications-menu entry | `--install-menu-entry` | `--remove-menu-entry` |
| `~/.local/state/pipx/`, `~/.cache/pipx/` | pipx's own log and cache | pipx | pipx, or delete |

Windows: settings in `%APPDATA%\dornix-dashboard\`, data in
`%LOCALAPPDATA%\dornix-dashboard\` (state in its `state\`, thumbnails in
its `cache\`), autostart in the Startup folder (`dornix-dashboard.cmd`).
macOS: `~/Library/Application Support/dornix-dashboard/` (state in its
`state/`), thumbnails in `~/Library/Caches/dornix-dashboard/`, autostart in
`~/Library/LaunchAgents/org.dornix-dashboard.plist`.

Nothing is written outside your home folder, except the temporary files
pip itself uses while building the package (in the system's temporary
folder, removed afterwards) and, when `XDG_RUNTIME_DIR` is not set, the
small flag folder `/tmp/dornix-dashboard-USER`.
