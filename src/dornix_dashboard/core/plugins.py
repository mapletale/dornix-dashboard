"""Pluggable providers: where the weather, media servers and calendars come from.

Each kind of provider is a small, documented interface (see the classes
in services/weather.py, services/media_servers/base.py and
services/calendar_ics.py). The ones that ship with the program register
themselves when their module is imported; anyone can add another by
putting a ``.py`` file in the plugins folder (``PLUGINS_DIR``, by default
``<data folder>/plugins``). Such a file is ordinary Python that calls
``register()``:

    # plugins/my_weather.py
    from dornix_dashboard.core import plugins
    from dornix_dashboard.services.weather import WeatherProvider

    class MyWeather(WeatherProvider):
        name = "my-weather"
        title = "My weather service"

        def fetch(self, latitude, longitude, units, language):
            ...

    plugins.register("weather", MyWeather)

A plugin that fails to load is logged and skipped; it can never stop the
dashboard from starting. Plugins written for versions before 3.0 import
``core``, ``services`` and ``config`` directly; those names keep working
for them (see ``_legacy_aliases``).
"""

from __future__ import annotations

import importlib.util
import os

from dornix_dashboard import config
from dornix_dashboard.core.files import list_names
from dornix_dashboard.core.utils import get_logger

log = get_logger("Plugins")

KINDS = ("weather", "media_server", "calendar")

_registry: dict[str, dict[str, type]] = {kind: {} for kind in KINDS}
_loaded_files: list[str] = []
_failed_files: list[tuple[str, str]] = []


def register(kind: str, provider: type) -> type:
    """Make `provider` available under its ``name``. Usable as a decorator."""
    if kind not in _registry:
        raise ValueError("unknown provider kind %r (known: %s)" % (kind, ", ".join(KINDS)))
    name = getattr(provider, "name", None)
    if not name:
        raise ValueError("a provider needs a 'name' attribute")
    if name in _registry[kind]:
        log.info("%s provider %r replaced by %r", kind, name, provider)
    _registry[kind][name] = provider
    return provider


def get(kind: str, name: str) -> type | None:
    _ensure_builtin(kind)
    return _registry.get(kind, {}).get(name)


def available(kind: str) -> list[type]:
    """Registered providers of one kind, built-in ones first."""
    _ensure_builtin(kind)
    return list(_registry.get(kind, {}).values())


def names(kind: str) -> list[str]:
    return [provider.name for provider in available(kind)]


# The modules that hold the built-in providers. Imported on first use, so
# a provider whose module cannot load (a missing optional library) costs
# nothing until somebody asks for it.
_BUILTIN = {
    "weather": ("dornix_dashboard.services.weather",),
    "media_server": (
        "dornix_dashboard.services.media_servers.jellyfin",
        "dornix_dashboard.services.media_servers.plex",
    ),
    "calendar": ("dornix_dashboard.services.calendar_ics",),
}
_builtin_done: set[str] = set()


def _ensure_builtin(kind: str) -> None:
    if kind in _builtin_done:
        return
    _builtin_done.add(kind)
    for module in _BUILTIN.get(kind, ()):
        try:
            importlib.import_module(module)
        except Exception:
            log.exception("Built-in %s provider %s failed to load", kind, module)


def plugins_dir() -> str | None:
    folder = getattr(config, "PLUGINS_DIR", None)
    if folder is None and getattr(config, "DATA_DIR", None):
        folder = os.path.join(config.DATA_DIR, "plugins")
    return folder


def _legacy_aliases():
    """Let pre-3.0 plugins say ``from core import plugins``: the old
    top-level names point at this package's modules. Names that some
    other installed module already uses are left alone."""
    import sys

    from dornix_dashboard import core, services

    # The interfaces plugins subclass, loaded once under their real names.
    for interfaces in _BUILTIN.values():
        for module in interfaces:
            try:
                importlib.import_module(
                    module.rsplit(".", 1)[0] + ".base" if "media_servers" in module else module
                )
            except Exception:
                pass
    for name, module in (("core", core), ("services", services), ("config", config)):
        sys.modules.setdefault(name, module)
    for full in list(sys.modules):
        if full.startswith(("dornix_dashboard.core.", "dornix_dashboard.services.")):
            sys.modules.setdefault(full[len("dornix_dashboard.") :], sys.modules[full])


def load_user_plugins(folder: str | None = None) -> list[str]:
    """Run every .py file in the plugins folder once. Returns the files loaded."""
    folder = folder or plugins_dir()
    if not folder or not os.path.isdir(folder):
        return []
    try:
        found = list_names(folder)
    except OSError:
        log.exception("Could not read the plugins folder %s", folder)
        return []
    if any(name.endswith(".py") for name in found):
        _legacy_aliases()
    loaded = []
    for name in found:
        path = os.path.join(folder, name)
        if not name.endswith(".py") or name.startswith("_") or path in _loaded_files:
            continue
        module_name = "dashboard_plugin_" + os.path.splitext(name)[0]
        try:
            spec = importlib.util.spec_from_file_location(module_name, path)
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
        except Exception as exc:
            log.exception("Plugin %s failed to load", path)
            _failed_files.append((path, str(exc)))
            continue
        _loaded_files.append(path)
        loaded.append(path)
        log.info("Plugin loaded: %s", path)
    return loaded


def report() -> dict:
    """What the System screen shows."""
    return {
        "loaded": list(_loaded_files),
        "failed": list(_failed_files),
        "providers": {kind: names(kind) for kind in KINDS},
    }
