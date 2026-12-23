# -*- coding: utf-8 -*-
from __future__ import absolute_import, division, print_function, unicode_literals

import os

import pytest
from helpers import touch, wait_for

from dornix_dashboard.core import thumbnails as th
from dornix_dashboard.core.compat import to_text


@pytest.fixture
def cache(sandbox, monkeypatch):
    monkeypatch.setattr(th, "HAS_IMAGING", True)
    monkeypatch.setattr(th, "HAS_IMAGETK", True)
    return th.ThumbnailCache(cache_dir=to_text(sandbox / "thumbs"))


def test_build_happens_in_background_and_dedups(cache, sandbox):
    built = []
    cache.ensure_cached = lambda src, w, h, d=False: built.append(src) or "/x.png"
    src = touch(sandbox, "poster.jpg")
    ready = []
    assert cache.get(src, 10, 10, on_ready=lambda: ready.append(1)) is None
    assert wait_for(lambda: ready)
    assert built[0] == src
    done = []
    cache.warm([src, src, None], 10, 10, on_done=done.append)
    assert wait_for(lambda: done)
    assert done == [2]


def test_memory_cache_is_bounded(cache):
    for i in range(th.MEMORY_LIMIT + 10):
        cache._remember(i, object())
    assert len(cache._memory) == th.MEMORY_LIMIT


@pytest.mark.skipif(not th.Image, reason="Pillow not installed")
def test_real_poster_is_cropped_to_cell(sandbox):
    from PIL import Image

    src = to_text(sandbox / "poster.png")
    Image.new("RGB", (600, 900), "red").save(src)
    cache = th.ThumbnailCache(cache_dir=to_text(sandbox / "thumbs"))
    out = cache.ensure_cached(src, 160, 120)
    assert out and os.path.exists(out)
    result = Image.open(out)
    assert result.size == (160, 120)
    dimmed = cache.ensure_cached(src, 160, 120, True)
    assert dimmed != out and os.path.exists(dimmed)


def test_resampling_filter_on_every_pil_generation():
    from dornix_dashboard.core.thumbnails import resampling_filter

    class Old(object):  # PIL 1.1.7 / Pillow < 2.7: ANTIALIAS only
        ANTIALIAS, BICUBIC = 1, 3

    class Middle(object):  # Pillow 2.7 - 9.0
        LANCZOS = ANTIALIAS = 1
        BICUBIC = 3

    class New(object):  # Pillow >= 10: Image.Resampling, no ANTIALIAS
        class Resampling(object):
            LANCZOS, BICUBIC = "lanczos", "bicubic"

        BICUBIC = 3

    class Bare(object):
        BICUBIC = 3

    assert resampling_filter(Old, "LANCZOS", "ANTIALIAS") == 1
    assert resampling_filter(Middle, "LANCZOS", "ANTIALIAS") == 1
    assert resampling_filter(New, "LANCZOS", "ANTIALIAS") == "lanczos"
    assert resampling_filter(Bare, "LANCZOS", "ANTIALIAS") == 3
    assert resampling_filter(None, "LANCZOS") is None


@pytest.mark.skipif(not th.Image, reason="Pillow not installed")
def test_a_damaged_cache_file_is_built_again(sandbox, monkeypatch):
    from PIL import Image

    class FakeTk(object):
        @staticmethod
        def PhotoImage(image):
            image.load()
            return image

    monkeypatch.setattr(th, "HAS_IMAGETK", True)
    monkeypatch.setattr(th, "ImageTk", FakeTk)
    src = to_text(sandbox / "poster.png")
    Image.new("RGB", (60, 90), "red").save(src)
    cache = th.ThumbnailCache(cache_dir=to_text(sandbox / "thumbs"))
    cached = cache.ensure_cached(src, 16, 12)
    with open(cached, "wb") as handle:
        handle.write(b"\x89PNG\r\n")
    assert cache.get(src, 16, 12) is None
    assert cache.get(src, 16, 12) is not None


def test_a_picture_that_cannot_be_read_is_tried_once(cache, sandbox):
    tries = []
    cache.ensure_cached = lambda src, w, h, d=False: tries.append(src)
    src = touch(sandbox, "poster.jpg")
    cache.get(src, 10, 10, on_ready=lambda: None)
    assert wait_for(lambda: cache._failed and not cache._pending)
    cache.get(src, 10, 10, on_ready=lambda: None)
    assert not cache._pending and len(tries) == 1
    cache.clear_memory()  # a library scan
    cache.get(src, 10, 10, on_ready=lambda: None)
    assert wait_for(lambda: len(tries) == 2)
