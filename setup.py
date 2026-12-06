# -*- coding: utf-8 -*-
"""Installation for the Python 2.7 edition.

Works with what an old system already has, nothing newer is needed:

    python2 setup.py install --user        setuptools/distribute 0.6+ or plain distutils
    python2 -m pip install --user .        any pip that runs on Python 2.7 (1.0 and later)

Both put the program into your home folder (~/.local) and need no sudo.
See INSTALL.md for install.sh, the route that needs neither pip nor
setuptools, and for updating and removing.
"""

import io
import os
import re
import sys

if sys.version_info[:2] != (2, 7):
    sys.exit(
        "This is the Python 2.7 edition of dornix-dashboard. For Python 3 use the "
        "dornix-dashboard project (pipx install ...)."
    )

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, "src")


def version():
    with io.open(os.path.join(SRC, "dornix_dashboard", "__init__.py"), encoding="utf-8") as handle:
        return re.search(r'__version__ = "([^"]+)"', handle.read()).group(1)


def packages():
    """Every folder with an __init__.py under src/ (find_packages without setuptools)."""
    found = []
    for root, dirs, files in os.walk(os.path.join(SRC, "dornix_dashboard")):
        dirs[:] = [d for d in dirs if d != "__pycache__"]
        if "__init__.py" in files:
            found.append(os.path.relpath(root, SRC).replace(os.sep, "."))
    return sorted(found)


def long_description():
    with io.open(os.path.join(HERE, "README.md"), encoding="utf-8") as handle:
        return handle.read()


COMMANDS = [
    ("dornix-dashboard", "dornix_dashboard.cli:main"),
    ("dornix-dashboard-recipes", "dornix_dashboard.tui_recipes:main"),
    ("dornix-dashboard-convert-recipes", "dornix_dashboard.convert_recipes:main"),
    ("dornix-dashboard-selftest", "dornix_dashboard.selftest:main"),
]

OPTIONS = dict(
    name="dornix-dashboard-py27",
    version=version(),
    description=(
        "Fullscreen, touch-friendly home dashboard for old computers running Python 2.7: "
        "films and series, music, radio, recipes, kitchen timers, alarms, news and weather."
    ),
    long_description=long_description(),
    author="mapletale",
    url="https://github.com/mapletale/dornix-dashboard/tree/py27",
    license="MIT",
    package_dir={"": "src"},
    packages=packages(),
    package_data={
        "dornix_dashboard": [
            "assets/sample_recipes/*/*.json",
        ],
        "dornix_dashboard.core": ["locale/*.po"],
        "dornix_dashboard.core.vendor": ["LICENSE-python-vlc.txt"],
    },
    classifiers=[
        "Development Status :: 5 - Production/Stable",
        "Environment :: X11 Applications",
        "Intended Audience :: End Users/Desktop",
        "License :: OSI Approved :: MIT License",
        "Operating System :: POSIX :: Linux",
        "Programming Language :: Python :: 2",
        "Programming Language :: Python :: 2.7",
        "Topic :: Home Automation",
        "Topic :: Multimedia :: Video :: Display",
    ],
)

try:
    from setuptools import setup

    OPTIONS["entry_points"] = {
        "console_scripts": ["%s = %s" % pair for pair in COMMANDS],
    }
    OPTIONS["zip_safe"] = False
except ImportError:
    # Plain distutils (no setuptools installed): small launcher scripts
    # instead of entry points. distutils points their first line at the
    # Python running this setup.py.
    from distutils.core import setup

    OPTIONS["scripts"] = [os.path.join("scripts", name) for name, _target in COMMANDS]

setup(**OPTIONS)
