# -*- coding: utf-8 -*-
"""Python 2 name of the fake tkinter.messagebox."""
import sys

import tkinter.messagebox as _box

sys.modules[__name__] = _box
