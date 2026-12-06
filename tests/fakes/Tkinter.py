# -*- coding: utf-8 -*-
"""Python 2 name of the fake tkinter package (see tkinter/)."""
import sys

import tkinter as _tk

sys.modules[__name__] = _tk
