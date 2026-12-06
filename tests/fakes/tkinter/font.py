# -*- coding: utf-8 -*-
from __future__ import absolute_import, division, print_function, unicode_literals


def families(*a, **k):
    return ("DejaVu Sans", "DejaVu Sans Mono")


class Font(object):
    def __init__(self, *a, **k):
        pass

    def measure(self, t):
        return 7 * len(t)

    def metrics(self, *a):
        return 14
