# Installing, updating and removing Dornix Dashboard (Python 2.7 edition)

[Русская версия](INSTALL_RU.md)

Everything here installs into your home folder and needs no sudo. Only
the system packages in step 1 come from your distribution.

- [1. What the system needs](#1-what-the-system-needs)
- [2. Install with install.sh (recommended)](#2-install-with-installsh-recommended)
- [3. Other ways: setup.py --user, pip --user, no install](#3-other-ways-setuppy---user-pip---user-no-install)
- [4. First start and settings from an older version](#4-first-start-and-settings-from-an-older-version)
- [5. Update](#5-update)
- [6. Uninstall completely](#6-uninstall-completely)
- [Where everything lives](#where-everything-lives)
- [Why there is no pipx route](#why-there-is-no-pipx-route)

## 1. What the system needs

On Ubuntu 12.04, Linux Mint 13 and other systems of that age:

```bash
sudo apt-get install python2.7 python-tk vlc
# optional:
sudo apt-get install python-imaging python-imaging-tk sox xbindkeys curl
```

| Package | Version this edition is tested with | Needed for |
|---|---|---|
| Python 2.7 with Tk | 2.7.3 (and 2.7.18) | everything |
| VLC / libVLC | 2.0.8 | sound and video |
| PIL (`python-imaging`) or Pillow | PIL 1.1.7 / Pillow 6.2 | posters, photos (optional) |
| sox, xbindkeys, curl | any | timer sounds, global shortcuts, HTTPS fallback (optional) |

These are the only steps with sudo, and only because they are system
packages. If you cannot use sudo, ask whoever administers the machine.

Ubuntu 12.04 and Mint 13 repositories have moved to the archive; if
`apt-get` cannot find the packages, point `/etc/apt/sources.list` at
`http://old-releases.ubuntu.com/ubuntu/`.

## 2. Install with install.sh (recommended)

Download and unpack a release (or the current code), then run the
installer from the unpacked folder:

```bash
wget -O dornix-dashboard-py27.tar.gz https://github.com/mapletale/dornix-dashboard/archive/refs/heads/py27.tar.gz
tar xzf dornix-dashboard-py27.tar.gz
cd dornix-dashboard-py27
./install.sh
```

(`wget` on these systems may fail on GitHub's TLS; then download the
archive on another computer, or use `curl -L -o ...`, and copy it over.)

`install.sh` needs only Python 2.7 and `sh`: no pip, no setuptools, no
network. It

- finds Python 2.7 (`--python /path/to/python2.7` to choose one),
- warns about missing system packages (Tk, VLC, PIL) without stopping,
- copies the program to `~/.local/lib/dornix-dashboard/` (an update
  replaces it in one step),
- writes the commands `dornix-dashboard`, `dornix-dashboard-recipes`,
  `dornix-dashboard-convert-recipes`, `dornix-dashboard-selftest` to
  `~/.local/bin/`,
- copies the settings of an older unpacked version if it finds one (see
  step 4).

Options:

```bash
./install.sh --menu                    # also add it to the applications menu
./install.sh --autostart               # also start it when you log in
./install.sh --import ~/old-folder     # copy settings from that old folder
./install.sh --prefix ~/apps           # install under ~/apps instead of ~/.local
```

On Ubuntu 12.04 / Mint 13 `~/.local/bin` is not on `PATH` by default.
Either start it as `~/.local/bin/dornix-dashboard`, or add this line to
`~/.profile` and log in again:

```bash
PATH="$HOME/.local/bin:$PATH"
```

Check it:

```bash
~/.local/bin/dornix-dashboard --version
~/.local/bin/dornix-dashboard-selftest     # logic checks, no display needed
~/.local/bin/dornix-dashboard --windowed   # first start, in a window
```

## 3. Other ways: setup.py --user, pip --user, no install

**`setup.py install --user`** works with what the system already has:
setuptools/distribute of any age, or plain distutils when there is no
setuptools at all:

```bash
python2 setup.py install --user --record ~/.local/share/dornix-dashboard-files.txt
```

The commands go to `~/.local/bin`, the program to
`~/.local/lib/python2.7/site-packages/dornix_dashboard`. Keep the
`--record` file: it lists what to delete when uninstalling.

**`pip install --user`** with any pip that runs on Python 2.7 (from
1.0 on; nothing is downloaded, the program needs nothing from PyPI):

```bash
python2 -m pip install --user .        # pip 1.x: pip install --user .
```

**Without installing:**

```bash
python2 run.py --windowed
```

`run.py` uses the same settings and files as an installed copy, and still
reads a `config_local.py` next to it (the layout before 3.0).

## 4. First start and settings from an older version

The first start writes `~/.config/dornix-dashboard/config.py` with every
setting listed, explained and commented out. Change settings on the
**Settings** screen or in any editor; only lines without `#` count.

**Coming from a version before 3.0** (unpacked into a folder, started
with `python run.py`, settings in `config_local.py`): `install.sh` looks
for `config_local.py` in the folder it is run from and in
`~/smart_dashboard_py27`, `~/smart_dashboard`, `~/smart-dashboard` and
`~/dashboard`, and copies it when there is no settings file yet. For any
other folder:

```bash
dornix-dashboard --import ~/path/to/old-folder
```

This copies `config_local.py` to `~/.config/dornix-dashboard/config.py`
(paths that were relative to the old folder become full paths), and old
`data/` and `library.db` from that folder. The old folder is not changed;
delete it once the new version works. If a settings file exists already,
`--import` stops; `--import ... --force` replaces it and keeps the
previous one as `config.py.bak`.

Versions before 3.0 were called Smart Dashboard. Their folders
(`~/.config/smart-dashboard`, `~/.local/share/smart-dashboard` and so on)
are renamed to `dornix-dashboard` on the first start, and the files they
kept in `~/.local/share/smart-dashboard`
(library database, timers, history, thumbnails, log) move to their new
places on the first start; the log says "Moved ... -> ...". A file that
cannot be moved keeps being used where it is.

## 5. Update

Unpack the new version and run its `install.sh` again (with the same
options as before). It replaces only the program in
`~/.local/lib/dornix-dashboard` and the commands; your settings and data
are elsewhere and stay as they are.

- `setup.py` route: `python2 setup.py install --user --record ...` in the
  new folder.
- `pip` route: `python2 -m pip install --user --upgrade .` in the new
  folder.

On the first start of the new version, settings it added are appended to
your settings file, commented out and with their defaults, under a
header such as `# --- Added by dornix-dashboard 3.1.0 on 2027-01-15 ---`.
Nothing you wrote changes, and the file as it was is kept as
`config.py.bak-3.1.0`. `CONFIG_AUTO_UPGRADE = False` (or
`--no-config-upgrade`) turns this off.

## 6. Uninstall completely

**1. The program**, installed with `install.sh`:

```bash
~/.local/lib/dornix-dashboard/uninstall.sh
```

It removes the program, its four commands, the menu and autostart
entries, the runtime flag folder and `~/.dashboard_xbindkeysrc` of older
versions, stops a running dashboard first, and lists what it kept.
Installed with `--prefix DIR`? Add `--prefix DIR`.

Installed with `setup.py`:

```bash
dornix-dashboard --remove-autostart; dornix-dashboard --remove-menu-entry
xargs -d '\n' rm -f < ~/.local/share/dornix-dashboard-files.txt
rm -rf ~/.local/lib/python2.7/site-packages/dornix_dashboard \
       ~/.local/share/dornix-dashboard-files.txt
```

Installed with pip:

```bash
dornix-dashboard --remove-autostart; dornix-dashboard --remove-menu-entry
python2 -m pip uninstall dornix-dashboard-py27
rm -rf ~/.local/lib/python2.7/site-packages/dornix_dashboard   # .pyc files pip may leave
```

**2. Your settings and data** (only if you want them gone: settings,
recipes, favourites, shopping list, watch history, log):

```bash
~/.local/lib/dornix-dashboard/uninstall.sh --purge     # install.sh route; asks first
# or by hand, for any route:
rm -rf ~/.config/dornix-dashboard ~/.local/share/dornix-dashboard \
       ~/.local/state/dornix-dashboard ~/.cache/dornix-dashboard
```

With `XDG_*_HOME` set, the folders are under those; `dornix-dashboard
--paths` (before uninstalling) prints the exact list. Folders you chose
yourself in the settings (`DATA_DIR`, `RECIPES_DIR`...) are not touched.

**3. Leftovers of older versions:** the folder the old version was
unpacked into (e.g. `~/smart_dashboard_py27`), if you no longer need it.

Your films, music and photos are never touched.

## Where everything lives

`dornix-dashboard --paths` prints the real paths on your machine.

| Path | What | Written by | Removed by |
|---|---|---|---|
| `~/.local/lib/dornix-dashboard/` | the program, `uninstall.sh`, `commands.txt` | `install.sh` | `uninstall.sh` |
| `~/.local/lib/python2.7/site-packages/dornix_dashboard*` | the program (setup.py and pip routes) | setup.py / pip | see step 6 |
| `~/.local/bin/dornix-dashboard`, `dornix-dashboard-recipes`, `dornix-dashboard-convert-recipes`, `dornix-dashboard-selftest` | the commands | the installer | `uninstall.sh` / pip / the record file |
| `~/.config/dornix-dashboard/config.py` | your settings (`config.py.bak-*`: backups made by updates) | first start, Settings screen | you |
| `~/.local/share/dornix-dashboard/` | your data: `recipes/`, `announces/`, `plugins/`, `favorites.json`, `shopping.json` | the program | you, or `uninstall.sh --purge` |
| `~/.local/state/dornix-dashboard/` | program state: `library.db`, `timers.json`, `alarms.json`, `streams.json`, `music.json`, `radio.json`, `recipe_samples.json`, `xbindkeysrc`, `dashboard.log` | the program | you, or `uninstall.sh --purge` |
| `~/.cache/dornix-dashboard/thumbs/` | poster thumbnails (safe to delete) | the program | you, or `uninstall.sh --purge` |
| `$XDG_RUNTIME_DIR/dornix-dashboard/` or `/tmp/dornix-dashboard-USER` | flag files for global shortcuts while it runs | the program | logout / `uninstall.sh` |
| `~/.config/autostart/dornix-dashboard.desktop` | autostart | `--install-autostart`, `install.sh --autostart` | `--remove-autostart`, `uninstall.sh` |
| `~/.local/share/applications/dornix-dashboard.desktop` | menu entry | `--install-menu-entry`, `install.sh --menu` | `--remove-menu-entry`, `uninstall.sh` |

Nothing is written outside your home folder, except the small flag
folder `/tmp/dornix-dashboard-USER` when `XDG_RUNTIME_DIR` is not set
(Ubuntu 12.04 does set it).

## Why there is no pipx route

pipx is itself a Python 3 program and creates Python 3 virtual
environments, so it cannot install a program that needs Python 2.7. The
[Python 3 edition](https://github.com/mapletale/dornix-dashboard) is the
one that installs with pipx. For this edition, `install.sh` does the
same job pipx would: the program in its own folder under your home, the
commands in `~/.local/bin`, a clean uninstall. There is no
`pyproject.toml` here on purpose: the pip and setuptools versions that
understand it do not exist for Python 2.7.3 systems, while a plain
`setup.py` works with all of them.
