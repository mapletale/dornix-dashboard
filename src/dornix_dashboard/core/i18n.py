"""Interface translations.

Strings in the code are English and wrapped in ``_()``; a translation is a
standard gettext ``.po`` file in ``core/locale/`` named after its language code
(``core/locale/ru.po``). The files are read directly, so a new language is one
file dropped into that folder (or into ``LOCALE_DIR``), editable with any
text editor or with Poedit - nothing needs compiling.

    from dornix_dashboard.core.i18n import _, ngettext, pgettext

    _("Settings")
    ngettext("%d minute", "%d minutes", n) % n
    pgettext("month in a date", "May")

The language comes from ``config.LANGUAGE``: a code such as ``"ru"``, or
``"auto"`` for the one the operating system uses. A string without a
translation is shown in English, never as an empty label.

Strings defined before the language is known (module-level tables) are
marked with ``N_()`` and translated where they are shown.
"""

from __future__ import annotations

import gettext as _gettext
import locale
import os
import re
import sys
import threading

from dornix_dashboard import config
from dornix_dashboard.core.files import list_names
from dornix_dashboard.core.utils import get_logger

log = get_logger("i18n")

DEFAULT_LANGUAGE = "en"
_CONTEXT_SEPARATOR = "\x04"  # the gettext convention for msgctxt

_lock = threading.Lock()
_catalog: Catalog | None = None


# -- .po files ----------------------------------------------------------------


_ESCAPES = {"n": "\n", "t": "\t", "r": "\r", '"': '"', "\\": "\\", "a": "\a", "b": "\b"}


def _unquote(text: str) -> str:
    """The content of one "..." token of a .po file."""
    text = text.strip()
    if len(text) < 2 or text[0] != '"' or text[-1] != '"':
        raise ValueError("expected a quoted string: %r" % text)
    body = text[1:-1]
    return re.sub(r"\\(.)", lambda m: _ESCAPES.get(m.group(1), m.group(1)), body)


def _form_index(name: str) -> int:
    """ "msgstr[2]" -> 2; anything else sorts first."""
    match = re.match(r"msgstr\[(\d+)\]$", name)
    return int(match.group(1)) if match else -1


class _PoReader:
    """The state of parse_po() between lines."""

    def __init__(self):
        self.messages: dict = {}
        self.entry: dict = {}
        self.fuzzy = False
        self.field: str | None = None

    def finish(self) -> None:
        entry = self.entry
        if "msgid" in entry and not self.fuzzy:
            key = entry["msgid"]
            if "msgctxt" in entry:
                key = entry["msgctxt"] + _CONTEXT_SEPARATOR + key
            if "msgid_plural" in entry:
                forms = [
                    entry[name]
                    for name in sorted(entry, key=_form_index)
                    if name.startswith("msgstr[")
                ]
                if forms and all(forms):
                    self.messages[key] = forms
            elif entry.get("msgstr"):
                self.messages[key] = entry["msgstr"]
            elif key == "":
                self.messages[key] = entry.get("msgstr", "")
        self.entry, self.fuzzy, self.field = {}, False, None

    def line(self, line: str) -> None:
        if not line:
            self.finish()
        elif line.startswith("#"):
            if line.startswith("#,") and "fuzzy" in line:
                if "msgid" in self.entry:
                    self.finish()
                self.fuzzy = True
        elif line.startswith('"'):
            if self.field is None:
                raise ValueError("text outside an entry")
            self.entry[self.field] += _unquote(line)
        else:
            keyword, _sep, rest = line.partition(" ")
            if keyword in ("msgctxt", "msgid") and any(k.startswith("msgstr") for k in self.entry):
                self.finish()
            if not re.match(r"^(msgctxt|msgid|msgid_plural|msgstr(\[\d+\])?)$", keyword):
                raise ValueError("unknown keyword %r" % keyword)
            self.field = keyword
            self.entry[keyword] = _unquote(rest)


def parse_po(text: str) -> tuple[dict, dict]:
    """Parse .po text into ({key: msgstr or [plural forms]}, headers).

    The key is the msgid, prefixed with "context\\x04" when the entry has
    a msgctxt. Fuzzy and untranslated entries are left out, so they fall
    back to English instead of showing a guess.
    """
    reader = _PoReader()
    for number, raw in enumerate(text.splitlines(), 1):
        try:
            reader.line(raw.strip())
        except ValueError as exc:
            raise ValueError("line %d: %s" % (number, exc)) from None
    reader.finish()
    messages = reader.messages

    headers = {}
    for line in (messages.pop("", "") or "").splitlines():
        name, _sep, value = line.partition(":")
        if name.strip():
            headers[name.strip().lower()] = value.strip()
    return messages, headers


def _plural_function(headers: dict):
    """n -> index of the plural form, from the Plural-Forms header."""
    match = re.search(r"plural\s*=\s*([^;]+)", headers.get("plural-forms", ""))
    if match:
        try:
            # The same safe parser gettext uses for compiled catalogs.
            return _gettext.c2py(match.group(1).strip())
        except (ValueError, SyntaxError, RecursionError):
            log.warning("Bad Plural-Forms header: %s", headers.get("plural-forms"))
    return lambda n: int(n != 1)


class Catalog:
    """One language: lookups never raise and fall back to the English text."""

    def __init__(self, code=DEFAULT_LANGUAGE, messages=None, headers=None):
        self.code = code
        self.messages = messages or {}
        self.headers = headers or {}
        self.plural = _plural_function(self.headers)

    def gettext(self, message: str) -> str:
        found = self.messages.get(message)
        return found if isinstance(found, str) else message

    def ngettext(self, singular: str, plural: str, n: int) -> str:
        return self._plural(singular, singular, plural, n)

    def _plural(self, key: str, singular: str, plural: str, n: int) -> str:
        forms = self.messages.get(key)
        if isinstance(forms, list):
            try:
                index = int(self.plural(abs(int(n))))
            except Exception:
                index = 0
            if 0 <= index < len(forms):
                return forms[index]
        return singular if n == 1 else plural

    def pgettext(self, context: str, message: str) -> str:
        found = self.messages.get(context + _CONTEXT_SEPARATOR + message)
        return found if isinstance(found, str) else message

    def npgettext(self, context: str, singular: str, plural: str, n: int) -> str:
        return self._plural(context + _CONTEXT_SEPARATOR + singular, singular, plural, n)


# -- finding and choosing a language -----------------------------------------


# Shipped inside the core package so that "pip install ." carries it along.
BUILTIN_LOCALE_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "locale")


def locale_dirs() -> list[str]:
    """Where .po files are looked for: the user's folder first."""
    folders = []
    user = getattr(config, "LOCALE_DIR", None)
    if user:
        folders.append(user)
    folders.append(BUILTIN_LOCALE_DIR)
    return folders


def _po_path(code: str) -> str | None:
    for folder in locale_dirs():
        path = os.path.join(folder, code + ".po")
        if os.path.isfile(path):
            return path
    return None


def available_languages() -> list[tuple[str, str]]:
    """[(code, name in that language)], English first."""
    found = {DEFAULT_LANGUAGE: "English"}
    for folder in locale_dirs():
        try:
            names = list_names(folder)
        except OSError:
            continue
        for name in names:
            code, extension = os.path.splitext(name)
            if extension != ".po" or code in found or not re.match(r"^[A-Za-z_]+$", code):
                continue
            found[code] = _language_name(os.path.join(folder, name)) or code
    english = [(DEFAULT_LANGUAGE, found.pop(DEFAULT_LANGUAGE))]
    return english + sorted(found.items(), key=lambda item: item[1].lower())


def _language_name(path: str) -> str | None:
    try:
        with open(path, encoding="utf-8") as handle:
            head = handle.read(4096)
    except OSError:
        return None
    match = re.search(r'"X-Language-Name:\s*([^"\\]+)', head)
    return match.group(1).strip() if match else None


def _normalise(code: str | None) -> str | None:
    """ "ru_RU.UTF-8" -> "ru"; "pt_BR" stays "pt_BR" if that file exists."""
    if not code:
        return None
    code = code.split(".")[0].split("@")[0].replace("-", "_")
    if not code or code in ("C", "POSIX"):
        return None
    if _po_path(code):
        return code
    return code.split("_")[0].lower()


def detect_language() -> str:
    """The operating system's interface language, as a short code."""
    for variable in ("LANGUAGE", "LC_ALL", "LC_MESSAGES", "LANG"):
        value = os.environ.get(variable)
        if value:
            for part in value.split(":"):
                code = _normalise(part)
                if code:
                    return code
    if sys.platform == "win32":
        try:
            import ctypes

            lcid = ctypes.windll.kernel32.GetUserDefaultUILanguage()
            code = _normalise(locale.windows_locale.get(lcid))
            if code:
                return code
        except Exception:
            pass
    try:
        code = _normalise(locale.getlocale()[0])
        if code:
            return code
    except Exception:
        pass
    return DEFAULT_LANGUAGE


def resolve_language(setting: str | None) -> str:
    code = detect_language() if setting in (None, "", "auto") else _normalise(setting)
    if code and (code == DEFAULT_LANGUAGE or _po_path(code)):
        return code
    return DEFAULT_LANGUAGE


def load_catalog(code: str) -> Catalog:
    path = _po_path(code) if code != DEFAULT_LANGUAGE else None
    if not path:
        return Catalog(DEFAULT_LANGUAGE)
    try:
        with open(path, encoding="utf-8") as handle:
            messages, headers = parse_po(handle.read())
    except (OSError, ValueError, UnicodeDecodeError) as exc:
        log.error("Could not read translation %s: %s", path, exc)
        return Catalog(DEFAULT_LANGUAGE)
    log.info("Language: %s (%d strings)", code, len(messages))
    return Catalog(code, messages, headers)


def set_language(setting: str | None) -> str:
    """Switch the interface language; returns the code actually used."""
    global _catalog
    catalog = load_catalog(resolve_language(setting))
    with _lock:
        _catalog = catalog
    return catalog.code


def catalog() -> Catalog:
    global _catalog
    if _catalog is None:
        with _lock:
            if _catalog is None:
                _catalog = load_catalog(resolve_language(getattr(config, "LANGUAGE", "auto")))
    return _catalog


def current_language() -> str:
    return catalog().code


# -- the functions the rest of the program uses -------------------------------


def _(message: str) -> str:
    return catalog().gettext(message)


gettext = _


def ngettext(singular: str, plural: str, n: int) -> str:
    return catalog().ngettext(singular, plural, n)


def pgettext(context: str, message: str) -> str:
    return catalog().pgettext(context, message)


def npgettext(context: str, singular: str, plural: str, n: int) -> str:
    return catalog().npgettext(context, singular, plural, n)


def N_(message: str) -> str:
    """Mark a string for translation without translating it yet."""
    return message


def NC_(context: str, message: str) -> str:
    """Like N_(), for a string shown with pgettext(context, ...).

    For words that need different translations in different places:
    "Fair" weather and "Fair" air quality are two words in Russian.
    """
    return message


# -- dates --------------------------------------------------------------------

WEEKDAYS = (
    N_("Monday"),
    N_("Tuesday"),
    N_("Wednesday"),
    N_("Thursday"),
    N_("Friday"),
    N_("Saturday"),
    N_("Sunday"),
)
WEEKDAYS_SHORT = (N_("Mon"), N_("Tue"), N_("Wed"), N_("Thu"), N_("Fri"), N_("Sat"), N_("Sun"))
MONTHS = (
    N_("January"),
    N_("February"),
    N_("March"),
    N_("April"),
    N_("May"),
    N_("June"),
    N_("July"),
    N_("August"),
    N_("September"),
    N_("October"),
    N_("November"),
    N_("December"),
)


def weekday_name(index: int, short: bool = False) -> str:
    """Monday is 0, as in datetime.weekday()."""
    return _((WEEKDAYS_SHORT if short else WEEKDAYS)[index % 7])


def month_in_date(index: int) -> str:
    """Month name as it reads inside a date (1 = January).

    A separate context, because many languages decline it there:
    In Russian the name of May alone and in "5 May" are different words.
    """
    return pgettext("month in a date", MONTHS[(index - 1) % 12])


def extra_messages() -> list[tuple[str, str]]:
    """(context, msgid) pairs used indirectly, for tools/i18n.py."""
    return [("month in a date", month) for month in MONTHS]


def format_long_date(moment) -> str:
    """ "Friday, 5 December" in the interface language."""
    return _("{weekday}, {day} {month}").format(
        weekday=weekday_name(moment.weekday()), day=moment.day, month=month_in_date(moment.month)
    )


def format_short_date(moment) -> str:
    """ "Fri 5 Dec"-style, for compact places such as a forecast row."""
    return _("{weekday} {day}").format(weekday=weekday_name(moment.weekday(), True), day=moment.day)
