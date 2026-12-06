# -*- coding: utf-8 -*-
"""The restart under a UTF-8 locale that Python 2 needs for file names."""
from __future__ import absolute_import, division, print_function, unicode_literals

import locale
import os
import sys

from dornix_dashboard.core import compat


def _no_exec(calls):
    def execve(path, args, env):
        calls.append((path, args, env))

    return execve


def test_utf8_already_does_nothing(monkeypatch):
    calls = []
    monkeypatch.setattr(sys, "getfilesystemencoding", lambda: "UTF-8")
    monkeypatch.setattr(os, "execve", _no_exec(calls))
    compat.ensure_utf8_locale("run.py", [])
    assert calls == []


def test_ascii_restarts_once_with_first_available_locale(monkeypatch):
    calls = []
    monkeypatch.setattr(compat, "PY2", True)
    monkeypatch.setattr(sys, "getfilesystemencoding", lambda: "ANSI_X3.4-1968")
    monkeypatch.setattr(os, "execve", _no_exec(calls))
    monkeypatch.delenv(str("DASHBOARD_LOCALE_RETRY"), raising=False)
    available = compat.UTF8_LOCALES[2]

    def setlocale(category, name):
        if name != available:
            raise locale.Error("unsupported")

    monkeypatch.setattr(locale, "setlocale", setlocale)
    compat.ensure_utf8_locale("run.py", ["--windowed"])
    assert len(calls) == 1
    path, args, env = calls[0]
    assert args[1:] == [os.path.abspath("run.py"), "--windowed"]
    assert env["LC_ALL"] == available
    assert env["DASHBOARD_LOCALE_RETRY"] == "1"


def test_no_second_restart(monkeypatch, capsys):
    calls = []
    monkeypatch.setattr(compat, "PY2", True)
    monkeypatch.setattr(sys, "getfilesystemencoding", lambda: "ascii")
    monkeypatch.setattr(os, "execve", _no_exec(calls))
    monkeypatch.setenv(str("DASHBOARD_LOCALE_RETRY"), str("1"))
    compat.ensure_utf8_locale("run.py", [])
    assert calls == []
    assert "no UTF-8 locale" in capsys.readouterr().err


def test_installed_package_restarts_as_module(monkeypatch):
    calls = []
    monkeypatch.setattr(compat, "PY2", True)
    monkeypatch.setattr(sys, "getfilesystemencoding", lambda: "ascii")
    monkeypatch.setattr(os, "execve", _no_exec(calls))
    monkeypatch.delenv(str("DASHBOARD_LOCALE_RETRY"), raising=False)
    monkeypatch.setattr(locale, "setlocale", lambda category, name: None)
    compat.ensure_utf8_locale(module="dornix_dashboard", argv=["--windowed"])
    path, args, env = calls[0]
    assert args[1:] == ["-m", "dornix_dashboard", "--windowed"]
    package_parent = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(compat.__file__))))
    assert env["PYTHONPATH"].split(os.pathsep)[0] == package_parent
    assert all(isinstance(arg, str) for arg in args)
