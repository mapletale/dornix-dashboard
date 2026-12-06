# Contributing

Thank you for helping! Bug reports, translations, recipes, screenshots
from real devices and pull requests are all welcome. This is the
**Python 3 edition**.

## Branches

- `main` is the Python 3 edition; releases are tagged `vX.Y.Z`.
- `py27` is the Python 2.7 edition for old systems (Python 2.7.3,
  libVLC 2.0.8); releases are tagged `vX.Y.Z-py27`.

New work goes to `main`. A fix that matters on old systems is then
backported to `py27` in a separate pull request against that branch
(cherry-pick, then make it Python 2.7.3 compatible; see the rules in
CONTRIBUTING.md on the `py27` branch). The two branches are never
merged into each other.

## Reporting a bug

Open an issue with the "Bug report" form. Most helpful:

- what you did, what you expected, what happened;
- Python version, libVLC/VLC version, Pillow version, OS;
- the end of the log (`dornix-dashboard --paths` shows where it is) and,
  for sound or weather problems, the output of `dornix-dashboard
  --check-sound` or `dornix-dashboard --check-weather`.

Before posting a log or a settings file, remove API keys, coordinates and
anything else personal.

## Development setup

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -e ".[dev]"
pytest -q
ruff check . && ruff format --check .
```

The tests run without a display: Tk and VLC are replaced by stand-ins,
so they work over SSH and in CI. To try the real interface:
`python run.py --windowed` from the checkout (it uses your normal
settings in `~/.config/dornix-dashboard`; set `DASHBOARD_CONFIG` to a
scratch file to keep them apart).

## Compatibility rules

- Code must run on Python 3.9 (the oldest version CI tests) and on Linux,
  Windows and macOS. Optional dependencies (Pillow, icalendar, dbus) are
  imported lazily; the program must start without them.
- libVLC 3.x is the target; check that new libVLC calls exist in 3.0.

## Pull requests

- One topic per pull request; add or update tests for behaviour changes.
- Keep the linter and the tests green; CI runs both.
- New settings go into `config.py` with a comment above them: the
  comment is what users see when an update appends the setting to their
  file. Add the setting to the Settings screen when people will change it.
- User-visible strings go through `_()`; run `python tools/i18n.py update` to
  update the `.po` files. Translations other than Russian and English
  were machine-assisted, so corrections from native speakers are very
  welcome.
- Do not commit personal data: `config_local.py`, API keys, coordinates,
  your media paths.

## Licence

By contributing you agree that your contribution is licensed under the
MIT licence of this project.
