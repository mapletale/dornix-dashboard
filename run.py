#!/usr/bin/env python2
# -*- coding: utf-8 -*-
"""Start the dashboard from a source checkout, without installing it.

    python2 run.py [options]        the same options as "dornix-dashboard"

A config_local.py next to this file (the layout of versions before 3.0)
is still read when there is no ~/.config/dornix-dashboard/config.py.
"""

import os
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(ROOT, "src"))
os.environ.setdefault(str("DASHBOARD_LEGACY_ROOT"), ROOT)

from dornix_dashboard.cli import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
