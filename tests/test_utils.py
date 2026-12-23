# -*- coding: utf-8 -*-
from __future__ import absolute_import, division, print_function, unicode_literals

import logging

from dornix_dashboard.core import utils


def test_a_log_line_with_bytes_is_written():
    formatter = utils.LogFormatter("%(message)s")
    name = "Фильм.avi"
    record = logging.LogRecord(
        str("t"), logging.INFO, str("f"), 1, "%s and %s: %d", (name, name.encode("utf-8"), 7), None
    )
    assert "Фильм.avi: 7" in formatter.format(record)


def test_duration_is_read_from_the_whole_format_section(monkeypatch):
    # ffprobe 0.8 knows -show_format, but not -show_entries.
    commands = []
    answers = [
        (0, b"[FORMAT]\nfilename=\xf4\nduration=25.500000\nsize=1\n[/FORMAT]\n"),
        (0, b"[FORMAT]\nduration=N/A\n[/FORMAT]\n"),
        (1, b""),
    ]

    def run(command, timeout):
        commands.append(command)
        return answers[len(commands) - 1]

    monkeypatch.setattr(utils, "_FFPROBE", "ffprobe")
    monkeypatch.setattr(utils, "run_with_timeout", run)
    assert [utils.probe_duration("/v/%d" % n) for n in range(3)] == [25.5, None, None]
    assert not any("-show_entries" in command for command in commands)
