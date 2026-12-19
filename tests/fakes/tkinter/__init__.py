# -*- coding: utf-8 -*-
"""Very small headless stand-in for tkinter, enough to build every screen."""

from __future__ import absolute_import, division, print_function, unicode_literals

END = "end"
LEFT = "left"
RIGHT = "right"
TOP = "top"
BOTTOM = "bottom"
BOTH = "both"
X = "x"
Y = "y"
CENTER = "center"
NONE = "none"
_after = []


class Misc(object):
    def __init__(self, master=None, *a, **k):
        self.master = master
        self._cfg = dict(k)
        self.children_ = []
        self._binds = {}
        if isinstance(master, Misc):
            master.children_.append(self)

    def __getattr__(self, name):
        if name.startswith("__"):
            raise AttributeError(name)

        def f(*a, **k):
            return None

        return f

    def config(self, **k):
        self._cfg.update(k)

    configure = config

    def cget(self, k):
        return self._cfg.get(k, "")

    def bind(self, seq, fn=None, add=None):
        self._binds[seq] = fn
        return "b"

    def bind_all(self, seq, fn=None, add=None):
        return "b"

    def after(self, ms, fn=None, *a):
        _after.append((fn, a))
        return "after#%d" % len(_after)

    def after_cancel(self, j):
        pass

    def winfo_children(self):
        return list(self.children_)

    def destroy(self):
        if isinstance(self.master, Misc) and self in self.master.children_:
            self.master.children_.remove(self)

    def winfo_width(self):
        return 800

    def winfo_height(self):
        return 500

    def winfo_reqheight(self):
        return 100

    def winfo_reqwidth(self):
        return 60

    def winfo_exists(self):
        return True

    def yview(self, *a):
        return (0.0, 1.0)

    def itemcget(self, *a):
        return ""

    # Geometry managers: only whether the widget is shown is tracked, so a
    # view that swaps one panel for another can be checked.
    def _show(self, *a, **k):
        self._mapped = True

    def _hide(self, *a, **k):
        self._mapped = False

    pack = pack_configure = grid = grid_configure = place = place_configure = _show
    pack_forget = grid_forget = grid_remove = place_forget = _hide

    def winfo_ismapped(self):
        return self.__dict__.get("_mapped", True)

    def pack_slaves(self):
        return [w for w in self.children_ if w.__dict__.get("_mapped")]

    grid_slaves = place_slaves = pack_slaves

    def winfo_screenwidth(self):
        return 1024

    def winfo_screenheight(self):
        return 600

    def winfo_toplevel(self):
        return self

    def winfo_containing(self, x, y):
        return self

    def index(self, *a):
        return None

    def curselection(self):
        return (0,)

    def size(self):
        return 3

    def get(self, *a):
        return ""

    def bbox(self, *a):
        return (0, 0, 1, 1)

    def create_window(self, *a, **k):
        return 1

    def create_rectangle(self, *a, **k):
        return 1

    def protocol(self, *a):
        pass


class Tk(Misc):
    def __init__(self, *a, **k):
        Misc.__init__(self, None)


class Frame(Misc):
    pass


class Label(Misc):
    pass


class Canvas(Misc):
    pass


class Entry(Misc):
    pass


class Text(Misc):
    def __init__(self, *a, **k):
        Misc.__init__(self, *a, **k)
        self._text = ""

    def insert(self, index, text, *a):
        self._text += text

    def delete(self, *a):
        self._text = ""

    def get(self, *a):
        return self._text + "\n"


class Listbox(Misc):
    pass


class Scrollbar(Misc):
    pass


class Menubutton(Misc):
    pass


class Menu(Misc):
    pass


class Toplevel(Misc):
    pass


class Scale(Misc):
    pass


class Spinbox(Misc):
    pass


class Checkbutton(Misc):
    pass


class TclError(Exception):
    pass


class StringVar(object):
    def __init__(self, value="", **k):
        self.v = value

    def set(self, v):
        self.v = v

    def get(self):
        return self.v


ERRORS = []


def run_after(n=3):
    """Run the callbacks queued with after(); exceptions are collected in
    ERRORS (and printed) so tests can fail on them."""
    for _ in range(n):
        jobs = list(_after)
        del _after[:]
        for fn, a in jobs:
            if fn:
                try:
                    fn(*a)
                except Exception as exc:
                    import traceback

                    traceback.print_exc()
                    ERRORS.append(exc)
