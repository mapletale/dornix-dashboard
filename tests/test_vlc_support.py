"""The shipped python-vlc copy and the lookup of an unpacked VLC."""

import os
import subprocess
import sys

from dornix_dashboard import config
from dornix_dashboard.core import vlc_support

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def test_vendored_binding_is_present_and_imports():
    code = (
        "import sys; sys.path.insert(0, sys.argv[1])\n"
        "try:\n"
        "    from dornix_dashboard.core.vendor import vlc\n"
        "    print('version', vlc.__version__)\n"
        "except (NotImplementedError, OSError):\n"  # Windows/macOS runner without VLC
        "    print('no libvlc')\n"
    )
    result = subprocess.run(
        [sys.executable, "-c", code, os.path.join(ROOT, "src")],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 0, result.stderr
    assert "version 3.0." in result.stdout or "no libvlc" in result.stdout
    assert os.path.isfile(
        os.path.join(ROOT, "src", "dornix_dashboard", "core", "vendor", "LICENSE-python-vlc.txt")
    )


def test_unpacked_vlc_folder_is_used(tmp_path, monkeypatch):
    if sys.platform == "win32":
        library = tmp_path / "libvlc.dll"
    elif sys.platform == "darwin":
        (tmp_path / "lib").mkdir()
        library = tmp_path / "lib" / "libvlc.dylib"
    else:
        library = tmp_path / "libvlc.so"
    library.write_bytes(b"")
    (tmp_path / "plugins").mkdir()
    monkeypatch.setattr(config, "VLC_DIR", str(tmp_path))
    monkeypatch.delenv("PYTHON_VLC_LIB_PATH", raising=False)
    monkeypatch.delenv("PYTHON_VLC_MODULE_PATH", raising=False)
    if hasattr(os, "add_dll_directory"):
        monkeypatch.setattr(os, "add_dll_directory", lambda path: None)
    assert vlc_support._bundled_libvlc() == str(library)
    assert os.environ["PYTHON_VLC_LIB_PATH"] == str(library)
    assert os.environ["PYTHON_VLC_MODULE_PATH"] == str(tmp_path / "plugins")


def test_no_folder_means_installed_vlc(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "VLC_DIR", str(tmp_path / "missing"))
    assert vlc_support._bundled_libvlc() is None


def test_video_args_follow_the_libvlc_version(monkeypatch):
    from dornix_dashboard import config
    from dornix_dashboard.core import vlc_support

    monkeypatch.setattr(config, "VIDEO_OUTPUT", "xv", raising=False)
    monkeypatch.setattr(config, "VIDEO_FAST_DECODING", True, raising=False)
    assert vlc_support.video_args((2, 0)) == [
        "--vout=xv",
        "--ffmpeg-fast",
        "--ffmpeg-skiploopfilter=1",
    ]
    assert vlc_support.video_args((3, 0))[1:] == ["--avcodec-fast", "--avcodec-skiploopfilter=1"]
    monkeypatch.setattr(config, "VIDEO_FAST_DECODING", False, raising=False)
    monkeypatch.setattr(config, "VIDEO_OUTPUT", "xv; rm -rf", raising=False)
    assert vlc_support.video_args((3, 0)) == []
    monkeypatch.setattr(config, "VIDEO_FAST_DECODING", "auto", raising=False)
    monkeypatch.setattr(vlc_support, "_weak_cpu", lambda: True)
    assert "--avcodec-fast" in vlc_support.video_args((3, 0))
