# -*- coding: utf-8 -*-
"""Bring settings and data over from a version that ran from its own folder.

    dornix-dashboard --import ~/smart_dashboard

Before 3.0 the program was unpacked into a folder and started with
"python run.py"; personal settings were usually in config_local.py there,
and very old installations also kept data/ and library.db in that folder.
This copies (never moves) them to the per-user folders, so the old folder
stays as it was and can be deleted once the new version works.
"""

from __future__ import absolute_import, division, print_function, unicode_literals

import os
import shutil

from dornix_dashboard import config
from dornix_dashboard.core import config_upgrade
from dornix_dashboard.core.compat import expanduser, python_source, string_types, to_fs, walk

PATH_SUFFIXES = ("_DIR", "_FILE", "_SOUND")


def _relative_paths(path):
    """{name: value} of path settings in the file that are relative (they
    were relative to the old folder)."""
    namespace = dict((k, v) for k, v in getattr(config, "_defaults_snapshot", {}).items())
    namespace["os"] = os
    before = dict(namespace)
    try:
        with open(path, "rb") as handle:
            exec(compile(python_source(handle.read()), to_fs(path), "exec"), namespace)
    except Exception:
        return {}
    found = {}
    for name, value in namespace.items():
        if not name.isupper() or not name.endswith(PATH_SUFFIXES):
            continue
        if value == before.get(name) or not isinstance(value, string_types) or not value:
            continue
        if not os.path.isabs(expanduser(value)):
            found[name] = value
    return found


def _copy_tree_missing(source, target, copied):
    """Copy files from source into target, skipping files that exist."""
    for root, _dirs, files in walk(source):
        relative = os.path.relpath(root, source)
        destination = os.path.normpath(os.path.join(target, relative))
        for name in files:
            new = os.path.join(destination, name)
            if os.path.exists(new):
                continue
            if not os.path.isdir(destination):
                os.makedirs(destination)
            shutil.copy2(os.path.join(root, name), new)
            copied.append(new)


def import_from(old, force=False, report=print):
    """Copy settings (and data) from ``old`` - a folder or a settings file.
    Returns 0 on success, 1 when there was nothing to import or the
    settings file exists already (use force to replace it; a backup is
    kept)."""
    old = os.path.abspath(expanduser(old))
    if os.path.isdir(old):
        folder = old
        settings = os.path.join(old, "config_local.py")
    else:
        folder = os.path.dirname(old)
        settings = old
    target = os.path.join(config.CONFIG_DIR, "config.py")
    status = 0

    if os.path.isfile(settings):
        if os.path.exists(target) and not force:
            report("%s exists already; nothing copied. Use --force to replace it" % target)
            report("(the current file is then kept as %s.bak)." % target)
            return 1
        if not os.path.isdir(config.CONFIG_DIR):
            os.makedirs(config.CONFIG_DIR)
        if os.path.exists(target):
            shutil.copy2(target, target + ".bak")
        shutil.copy2(settings, target)
        relative = _relative_paths(settings)
        if relative:
            with open(target, "ab") as handle:
                lines = [
                    "",
                    "# Imported from %s: these paths were relative to that folder." % folder,
                ]
                for name in sorted(relative):
                    lines.append(
                        "%s = %r" % (name, os.path.normpath(os.path.join(folder, relative[name])))
                    )
                handle.write(("\n".join(lines) + "\n").encode("utf-8"))
        report("Settings: %s -> %s" % (settings, target))
        added = config_upgrade.upgrade(target)
        if added:
            report("Added %d newer setting(s) to it, commented out." % added)
    else:
        report("No settings file at %s" % settings)
        status = 1

    copied = []
    data = os.path.join(folder, "data")
    if os.path.isdir(data):
        _copy_tree_missing(data, config.DATA_DIR, copied)
    database = os.path.join(folder, "library.db")
    if os.path.isfile(database):
        new = os.path.join(config.STATE_DIR, "library.db")
        if not os.path.exists(new):
            if not os.path.isdir(config.STATE_DIR):
                os.makedirs(config.STATE_DIR)
            shutil.copy2(database, new)
            copied.append(new)
    if copied:
        report(
            "Data: %d file(s) copied to %s and %s"
            % (len(copied), config.DATA_DIR, config.STATE_DIR)
        )
        status = 0
    report("The old folder was not changed; delete it once everything works.")
    return status
