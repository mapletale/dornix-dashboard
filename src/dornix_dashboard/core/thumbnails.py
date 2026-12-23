# -*- coding: utf-8 -*-
"""Disk-backed poster thumbnail cache.

Decoding a full-size poster on every grid render is by far the most
expensive thing the UI does on slow hardware. Each thumbnail is produced
once, stored as PNG and reused until the source file changes.
"""
import collections
import hashlib
import os
import threading
import time

from dornix_dashboard import config
from dornix_dashboard.core import mainthread
from dornix_dashboard.core.compat import queue, replace_file, text_type, to_fs
from dornix_dashboard.core.utils import get_logger

log = get_logger("Thumbs")

# Image and ImageEnhance build the cache; ImageTk only hands the result to
# Tk. Importing them separately means a missing ImageTk does not disable
# cache generation, and keeps the cache testable without a display.
try:
    from PIL import Image, ImageEnhance, ImageOps
    HAS_IMAGING = True
except ImportError:
    Image = ImageEnhance = ImageOps = None
    HAS_IMAGING = False
    log.warning("Pillow not installed; posters will not be shown")


def resampling_filter(image_module, *names):
    """The first of the named resampling filters this PIL has.

    The names moved between releases: Pillow 9.1 put them in
    Image.Resampling, Pillow 2.7 renamed ANTIALIAS to LANCZOS, and Pillow
    10 dropped ANTIALIAS. Old PIL and Pillow on the system Python 2.7 of
    an older distribution only know ANTIALIAS, so every name is tried in
    both places, and BICUBIC (in every PIL) is the last resort.
    """
    if image_module is None:
        return None
    places = [getattr(image_module, "Resampling", None), image_module]
    for name in names + ("BICUBIC",):
        for place in places:
            value = getattr(place, name, None) if place is not None else None
            if value is not None:
                return value
    return None


# High-quality downscaling: Lanczos by any of its names.
_LANCZOS = resampling_filter(Image, "LANCZOS", "ANTIALIAS")

try:
    from PIL import ImageTk
    HAS_IMAGETK = True
except ImportError:
    ImageTk = None
    HAS_IMAGETK = False
    if HAS_IMAGING:
        log.warning("Pillow is present but ImageTk is missing; install "
                    "python-imaging-tk (python-pil.imagetk on newer "
                    "systems) to see posters")

HAS_PIL = HAS_IMAGING and HAS_IMAGETK

# PhotoImages kept in memory. A page of posters is a dozen or two, so this
# covers flipping back and forth without growing for ever on a large
# library. A label on screen holds its own reference, so eviction never
# blanks a poster that is showing.
MEMORY_LIMIT = 150
# The worker pauses this long after each poster it builds. Image work holds
# Python's lock; on a slow CPU, building a library's posters back to back
# left the interface unable to react for seconds (switching tabs felt stuck).
BUILD_PAUSE_SEC = 0.05


class ThumbnailCache(object):
    """Poster thumbnails, built once on a background thread.

    One worker thread builds everything, so two requests for the same
    poster never write the same file at once, and each file is written
    to a temporary name and renamed: a half-written PNG used to be served
    as a broken poster after a power cut.
    """

    def __init__(self, cache_dir=None):
        self.cache_dir = cache_dir or config.THUMBS_DIR
        self._memory = collections.OrderedDict()
        self._jobs = queue.Queue()
        self._pending = set()
        self._lock = threading.Lock()
        self._worker = None
        # Cache files already checked against their poster this session:
        # three file-system calls per poster per page add up on a network
        # share. Forgotten with clear_memory() (after a library scan).
        self._fresh = set()
        # Pictures that could not be read: not tried again on every redraw.
        self._failed = set()
        if HAS_IMAGING and not os.path.exists(self.cache_dir):
            try:
                os.makedirs(self.cache_dir)
            except Exception:
                log.exception("Could not create thumbnail cache directory")

    def _cache_path(self, src, width, height, dimmed):
        key = src
        if isinstance(key, text_type):
            key = key.encode("utf-8", "replace")
        digest = hashlib.md5(key).hexdigest()
        return os.path.join(self.cache_dir, "%s_%dx%d%s.png" % (
            digest, width, height, "_dim" if dimmed else ""))

    def _is_fresh(self, src, cache_file):
        try:
            return (os.path.exists(cache_file)
                    and os.path.getmtime(cache_file) >= os.path.getmtime(src))
        except EnvironmentError:
            return False

    # -- memory ------------------------------------------------------------

    def _remember(self, key, photo):
        self._memory[key] = photo
        while len(self._memory) > MEMORY_LIMIT:
            self._memory.popitem(last=False)

    def _recall(self, key):
        photo = self._memory.pop(key, None)
        if photo is not None:
            self._memory[key] = photo  # most recently used goes last
        return photo

    def clear_memory(self):
        self._memory.clear()
        self._fresh.clear()
        self._failed.clear()

    # -- Tk thread ---------------------------------------------------------

    def get(self, src, width, height, dimmed=False, on_ready=None):
        """A PhotoImage, or None.

        With on_ready, a poster that still has to be built is queued for
        the worker and None is returned at once; on_ready() then runs on
        the Tk thread when it is ready, so the caller can redraw. Without
        on_ready the thumbnail is built on the spot, as before.
        """
        if not HAS_IMAGING or not HAS_IMAGETK or not src:
            return None

        memo_key = (src, width, height, dimmed)
        photo = self._recall(memo_key)
        if photo is not None:
            return photo

        cache_file = None
        try:
            cache_file = self._cache_path(src, width, height, dimmed)
            if cache_file in self._fresh:
                photo = ImageTk.PhotoImage(Image.open(cache_file))
                self._remember(memo_key, photo)
                return photo
            if not os.path.exists(to_fs(src)):
                return None
            if not self._is_fresh(to_fs(src), cache_file):
                if cache_file in self._failed:
                    return None
                if on_ready is not None:
                    self._enqueue(src, width, height, dimmed, on_ready)
                    return None
                if not self.ensure_cached(src, width, height, dimmed):
                    return None
            photo = ImageTk.PhotoImage(Image.open(cache_file))
            self._fresh.add(cache_file)
            self._remember(memo_key, photo)
            return photo
        except Exception:
            self._fresh.discard(cache_file)
            log.exception("Could not load thumbnail for %s", src)
            # Damaged (a full disk, a power cut)? Then the next redraw
            # builds it again; kept, it would stay broken for good.
            try:
                if cache_file and os.path.exists(cache_file):
                    os.remove(cache_file)
            except EnvironmentError:
                pass
            return None

    # -- building ----------------------------------------------------------

    def ensure_cached(self, src, width, height, dimmed=False):
        """Build the thumbnail on disk without needing Tk."""
        if not HAS_IMAGING or not src:
            return None
        try:
            native = to_fs(src)
            if not os.path.exists(native):
                return None
            cache_file = self._cache_path(src, width, height, dimmed)
            if not self._is_fresh(native, cache_file):
                self._build(native, cache_file, width, height, dimmed)
            return cache_file
        except Exception:
            log.exception("Could not build thumbnail for %s", src)
            return None

    def _build(self, src, cache_file, width, height, dimmed):
        img = Image.open(src)
        try:
            # JPEG posters are decoded straight at a fraction of their size
            # (1/2 to 1/8): several times faster, and still twice the
            # thumbnail's size for a clean downscale.
            img.draft("RGB", (width * 2, height * 2))
        except Exception:
            pass
        img.load()
        # Downscale in two steps: a cheap draft-quality reduction first,
        # then a filtered resize. Plain NEAREST made posters jagged.
        img = img.convert("RGB")
        if img.size[0] > width * 2 or img.size[1] > height * 2:
            img.thumbnail((width * 2, height * 2), Image.NEAREST)
        img = img.resize((width, height), getattr(Image, "BILINEAR", 2))
        if dimmed:
            img = ImageEnhance.Brightness(img).enhance(0.38)
        temporary = "%s.%d.tmp" % (cache_file, os.getpid())
        try:
            img.save(temporary, "PNG")
            replace_file(temporary, cache_file)
        finally:
            if os.path.exists(temporary):
                try:
                    os.remove(temporary)
                except EnvironmentError:
                    pass

    def _enqueue(self, src, width, height, dimmed, on_ready=None):
        key = (src, width, height, dimmed)
        with self._lock:
            if key in self._pending and on_ready is None:
                return
            self._pending.add(key)
            self._jobs.put((key, on_ready))
            if self._worker is None or not self._worker.is_alive():
                self._worker = threading.Thread(target=self._work,
                                                name="Thumbnails")
                self._worker.daemon = True
                self._worker.start()

    def _work(self):
        while True:
            try:
                key, on_ready = self._jobs.get(timeout=30)
            except queue.Empty:
                with self._lock:
                    if self._jobs.empty():
                        self._worker = None
                        return
                continue
            src, width, height, dimmed = key
            if src is None:
                # A marker from warm(): everything before it is done.
                if on_ready is not None:
                    mainthread.post(on_ready)
                continue
            built = None
            started = time.time()
            try:
                built = self.ensure_cached(src, width, height, dimmed)
            except Exception:
                log.debug("Could not build thumbnail for %s", src)
            if not built:
                self._failed.add(self._cache_path(src, width, height, dimmed))
            with self._lock:
                self._pending.discard(key)
            if on_ready is not None and built:
                mainthread.post(on_ready)
            if time.time() - started > 0.01:  # a poster was built, not just checked
                time.sleep(BUILD_PAUSE_SEC)

    def warm(self, sources, width, height, dimmed_too=True,
             on_done=None):
        """Build thumbnails ahead of time, off the UI thread.

        Only needs Pillow, no Tk. on_done(count) runs on the Tk thread
        once the queued work is finished.

        Note the size is part of the cache key: changing POSTER_WIDTH or
        POSTER_HEIGHT orphans every existing thumbnail, and everything has
        to be rebuilt.
        """
        if not HAS_IMAGING:
            return 0

        queued = 0
        seen = set()
        for source in sources:
            if not source or source in seen:
                continue
            seen.add(source)
            variants = (False, True) if dimmed_too else (False,)
            for dimmed in variants:
                cache_file = self._cache_path(source, width, height, dimmed)
                if not os.path.exists(cache_file):
                    self._enqueue(source, width, height, dimmed)
                    queued += 1

        if queued:
            log.info("Queued %d thumbnail(s) to build in the background",
                     queued)
        if on_done:
            # Queued after the builds, so it runs when they are done.
            self._enqueue_marker(lambda: on_done(queued))
        return queued

    def _enqueue_marker(self, callback):
        with self._lock:
            self._jobs.put(((None, 0, 0, False), callback))
            if self._worker is None or not self._worker.is_alive():
                self._worker = threading.Thread(target=self._work,
                                                name="Thumbnails")
                self._worker.daemon = True
                self._worker.start()

    def purge_other_sizes(self, width, height):
        """Delete cached thumbnails built for a different size.

        Without this, changing the poster dimensions leaves the old files
        behind forever, quietly filling the cache directory. Leftover
        temporary files from an interrupted build go too.
        """
        if not os.path.exists(self.cache_dir):
            return 0
        keep = ("_%dx%d.png" % (width, height),
                "_%dx%d_dim.png" % (width, height))
        removed = 0
        try:
            for name in os.listdir(self.cache_dir):
                stale_tmp = name.endswith(".tmp")
                if not name.endswith(".png") and not stale_tmp:
                    continue
                if stale_tmp or not any(name.endswith(s) for s in keep):
                    try:
                        os.remove(os.path.join(self.cache_dir, name))
                        removed += 1
                    except EnvironmentError:
                        pass
        except EnvironmentError:
            return 0
        if removed:
            log.info("Removed %d stale thumbnail file(s)", removed)
        return removed
