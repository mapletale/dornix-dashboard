# -*- coding: utf-8 -*-
from __future__ import absolute_import, division, print_function, unicode_literals

import datetime
import os
import sys

import pytest

from dornix_dashboard import config
from dornix_dashboard.core import i18n
from dornix_dashboard.core.i18n import Catalog, parse_po

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import i18n as i18n_tool  # noqa: E402  (tools/i18n.py)
from dornix_dashboard.core.compat import to_text  # noqa: E402

PO = r"""
msgid ""
msgstr ""
"Plural-Forms: nplurals=3; plural=(n%10==1 && n%100!=11 ? 0 : n%10>=2 && n%10<=4 && (n%100<10 || n%100>=20) ? 1 : 2);\n"
"X-Language-Name: Test\n"

# a comment
msgid "Settings"
msgstr "Настройки"

msgid "Two\n"
"lines"
msgstr "Две\n"
"строки"

msgid "{n} minute"
msgid_plural "{n} minutes"
msgstr[0] "{n} минута"
msgstr[1] "{n} минуты"
msgstr[2] "{n} минут"

msgctxt "air quality"
msgid "Fair"
msgstr "Средний"

msgid "Untranslated"
msgstr ""

#, fuzzy
msgid "Fuzzy"
msgstr "Нечёткий"
"""


@pytest.fixture
def russian():
    messages, headers = parse_po(PO)
    return Catalog("ru", messages, headers)


def test_parse_and_lookup(russian):
    assert russian.gettext("Settings") == "Настройки"
    assert russian.gettext("Two\nlines") == "Две\nстроки"
    assert russian.gettext("Untranslated") == "Untranslated"
    assert russian.gettext("Fuzzy") == "Fuzzy"  # fuzzy entries are not used
    assert russian.gettext("Unknown") == "Unknown"
    assert russian.pgettext("air quality", "Fair") == "Средний"
    assert russian.gettext("Fair") == "Fair"


@pytest.mark.parametrize(
    "n, form",
    [(1, 0), (21, 0), (2, 1), (4, 1), (22, 1), (5, 2), (11, 2), (12, 2), (111, 2), (0, 2)],
)
def test_russian_plurals(russian, n, form):
    expected = ["{n} минута", "{n} минуты", "{n} минут"][form]
    assert russian.ngettext("{n} minute", "{n} minutes", n) == expected


def test_english_fallback_plurals():
    english = Catalog()
    assert english.ngettext("{n} file", "{n} files", 1) == "{n} file"
    assert english.ngettext("{n} file", "{n} files", 3) == "{n} files"


def test_language_selection(monkeypatch, tmp_path):
    (tmp_path / "xx.po").write_text(
        'msgid ""\nmsgstr ""\n"X-Language-Name: Xish\\n"\n\nmsgid "Settings"\nmsgstr "Xettings"\n',
        encoding="utf-8",
    )
    monkeypatch.setattr(config, "LOCALE_DIR", to_text(tmp_path), raising=False)
    codes = dict(i18n.available_languages())
    assert codes["en"] == "English" and codes["xx"] == "Xish" and "ru" in codes
    try:
        assert i18n.set_language("xx") == "xx" and i18n._("Settings") == "Xettings"
        assert i18n.set_language("zz") == "en"
        monkeypatch.setenv("LANGUAGE", "ru_RU.UTF-8")
        assert i18n.set_language("auto") == "ru"
        assert i18n._("Settings") != "Settings"
    finally:
        i18n.set_language("en")


def test_dates_in_russian():
    try:
        i18n.set_language("ru")
        day = datetime.date(2026, 5, 1)  # a Friday
        assert i18n.format_long_date(day) == "Пятница, 1 мая"
        assert i18n.month_in_date(5) != i18n._("May")
    finally:
        i18n.set_language("en")
    assert i18n.format_long_date(datetime.date(2026, 5, 1)) == "Friday, 1 May"


@pytest.mark.parametrize("code", i18n_tool.languages())
def test_shipped_translations_are_complete_and_consistent(code):
    assert i18n_tool.missing(code) == []
    assert i18n_tool.placeholder_errors(code) == []
