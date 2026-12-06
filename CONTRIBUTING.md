# Contributing

Thank you for helping! Bug reports, translations, recipes, screenshots
from real devices and pull requests are all welcome. This is the
**Python 2.7 edition** (the `py27` branch). Issues are filed in the same
repository for both editions; pick "Python 2.7" in the bug form.

## Branches

- `main` is the Python 3 edition; releases are tagged `vX.Y.Z`.
- `py27` is the Python 2.7 edition for old systems (Python 2.7.3,
  libVLC 2.0.8); releases are tagged `vX.Y.Z-py27`.

New work goes to `main`. A fix that matters on old systems is then
backported to `py27` in a separate pull request against that branch
(cherry-pick, then make it Python 2.7.3 compatible; see the
compatibility rules below). The two branches are never
merged into each other.

## Reporting a bug

Open an issue with the "Bug report" form and choose the Python 2.7 edition. Most helpful:

- what you did, what you expected, what happened;
- Python version (`python2.7 -V`, exact: 2.7.3 matters), VLC version, PIL/Pillow version, distribution and release;
- the end of the log (`dornix-dashboard --paths` shows where it is) and,
  for sound or weather problems, the output of `dornix-dashboard
  --check-sound` or `dornix-dashboard --check-weather`.

Before posting a log or a settings file, remove API keys, coordinates and
anything else personal.

## Development setup

```bash
python2.7 -m pip install --user -r requirements-dev.txt
LC_ALL=C.UTF-8 python2.7 -m pytest -q
python2.7 -m flake8
```

The tests run without a display: Tk and VLC are replaced by stand-ins,
so they work over SSH and in CI. To try the real interface:
`python run.py --windowed` from the checkout (it uses your normal
settings in `~/.config/dornix-dashboard`; set `DASHBOARD_CONFIG` to a
scratch file to keep them apart).

## Compatibility rules

- **Python 2.7.3 is the floor.** It is what Ubuntu 12.04 / Mint 13 ship, and
  it differs from 2.7.18 in small ways (for example `struct.Struct` and
  some `io` functions reject unicode arguments before 2.7.7). CI runs the
  tests on a real 2.7.3; please do not raise the floor.
- **libVLC 2.0.8 is the floor.** Every `libvlc_*` function the code calls
  must exist in 2.0.8 (`libvlc.sym` in its sources). Newer functions are
  allowed only behind a check with a fallback.
- **Old PIL 1.1.7 must keep working**: use `core.thumbnails.resampling_filter`
  instead of `Image.LANCZOS`, and guard newer `ImageOps` helpers.
- Every module starts with `from __future__ import unicode_literals`;
  Python 2/3 differences live in `core/compat.py`.
- No new runtime dependencies from PyPI: users of this edition usually
  cannot install them.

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
