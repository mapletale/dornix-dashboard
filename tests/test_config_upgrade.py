# -*- coding: utf-8 -*-
"""New settings are appended to the personal file, commented out."""

from __future__ import absolute_import, division, print_function, unicode_literals

import io
import os
import stat
import sys

import pytest

from dornix_dashboard import config
from dornix_dashboard.core import config_upgrade, settings_store


def test_documented_settings_have_comments():
    found = dict(config_upgrade.documented_settings())
    assert "VIDEO_DIR" in found and "CONFIG_AUTO_UPGRADE" in found
    assert "BASE_DIR" not in found and "PERSONAL_CONFIG" not in found
    assert any("newer version" in line for line in found["CONFIG_AUTO_UPGRADE"])


def test_upgrade_appends_only_missing_settings(tmp_path):
    path = tmp_path / "config.py"
    original = '# mine\nVIDEO_DIR = "/srv/video"\n# LANGUAGE = "ru"\nRSS_FEEDS.append("x")\n'
    path.write_text(original, encoding="utf-8")
    added = config_upgrade.upgrade(str(path))
    assert added > 50
    text = path.read_text(encoding="utf-8")
    assert text.startswith(original)
    assert "# --- Added by dornix-dashboard" in text
    assert "\n# CONFIG_AUTO_UPGRADE = True" in text
    assert text.count("VIDEO_DIR =") == 1  # not repeated
    assert "\n# LANGUAGE =" not in text[len(original) :]
    assert "\n# RSS_FEEDS =" not in text[len(original) :]
    # Backup of the file as it was.
    backups = [name for name in os.listdir(str(tmp_path)) if ".bak-" in name]
    assert len(backups) == 1
    assert (tmp_path / backups[0]).read_text(encoding="utf-8") == original
    # The result still runs and changes nothing but what the user set.
    values = settings_store.evaluate(text)
    assert values["VIDEO_DIR"] == "/srv/video"
    assert values["LANGUAGE"] == config._defaults_snapshot["LANGUAGE"]
    # Second start: nothing more to add.
    assert config_upgrade.upgrade(str(path)) == 0
    assert path.read_text(encoding="utf-8") == text


def test_upgrade_keeps_the_settings_screen_block_last(tmp_path):
    path = tmp_path / "config.py"
    block = settings_store.render_block({"LANGUAGE": "de"})
    path.write_text('VIDEO_DIR = "/v"\n\n' + block, encoding="utf-8")
    config_upgrade.upgrade(str(path))
    text = path.read_text(encoding="utf-8")
    assert text.rstrip().endswith(settings_store.BLOCK_END)
    assert text.index("# --- Added by") < text.index(settings_store.BLOCK_START)
    assert settings_store.evaluate(text)["LANGUAGE"] == "de"


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX permissions")
def test_upgrade_keeps_private_permissions(tmp_path):
    path = tmp_path / "config.py"
    path.write_text('OWM_API_KEY = "secret"\n', encoding="utf-8")
    os.chmod(str(path), 0o600)
    config_upgrade.upgrade(str(path))
    assert stat.S_IMODE(os.stat(str(path)).st_mode) == 0o600


@pytest.mark.skipif(
    sys.platform == "win32" or (hasattr(os, "geteuid") and os.geteuid() == 0),
    reason="needs POSIX permissions and a non-root user",
)
def test_read_only_file_is_left_alone(tmp_path):
    path = tmp_path / "config.py"
    path.write_text('VIDEO_DIR = "/v"\n', encoding="utf-8")
    os.chmod(str(path), 0o400)
    assert config_upgrade.upgrade(str(path)) == 0
    assert path.read_text(encoding="utf-8") == 'VIDEO_DIR = "/v"\n'


def test_broken_file_is_not_touched(tmp_path):
    path = tmp_path / "config.py"
    path.write_bytes(b"\xff\xfe broken")
    assert config_upgrade.upgrade(str(path)) == 0
    assert path.read_bytes() == b"\xff\xfe broken"


def test_create_writes_a_complete_commented_file(tmp_path):
    path = str(tmp_path / "sub" / "config.py")
    assert config_upgrade.create(path) == path
    with io.open(path, encoding="utf-8") as handle:
        text = handle.read()
    values = settings_store.evaluate(text)
    for key in ("VIDEO_DIR", "LANGUAGE", "HOTKEYS"):
        assert values[key] == config._defaults_snapshot[key]
    assert config_upgrade.create(path) is None  # exists: not replaced
    assert config_upgrade.upgrade(path) == 0  # already complete
    if sys.platform != "win32":
        assert stat.S_IMODE(os.stat(path).st_mode) == 0o600
