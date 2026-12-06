# -*- coding: utf-8 -*-
from __future__ import absolute_import, division, print_function, unicode_literals


def test_lists_are_reused_until_the_database_changes(sandbox):
    from dornix_dashboard.core import database
    from dornix_dashboard.core.video import VideoManager

    manager = VideoManager()
    calls = []
    original = manager.db.get_videos

    def counting(*args, **kwargs):
        calls.append(args)
        return original(*args, **kwargs)

    manager.db.get_videos = counting
    first = manager.list_category("Movies")
    manager.list_category("Movies")
    assert len(calls) == 1
    first.append({"name": "mine"})  # callers get copies
    assert len(manager.list_category("Movies")) == len(first) - 1
    before = database.revision()
    conn = manager.db.get_conn()
    with conn:
        conn.execute("UPDATE videos SET watched=0")
    conn.close()
    assert database.revision() > before
    manager.list_category("Movies")
    assert len(calls) == 2
