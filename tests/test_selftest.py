# -*- coding: utf-8 -*-
from __future__ import absolute_import, division, print_function, unicode_literals


def test_bundled_selftest_passes(capsys):
    from dornix_dashboard import selftest
    failures = selftest.main()
    output = capsys.readouterr().out
    assert failures == 0, output
