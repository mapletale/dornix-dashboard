# -*- coding: utf-8 -*-
"""Python 2 name of the fake tkinter.filedialog."""
import sys

import tkinter.filedialog as _dialog

sys.modules[__name__] = _dialog
