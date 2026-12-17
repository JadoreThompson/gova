"""Discord and Twitch platform integration packages.

This package shares its name with the standard library ``platform`` module.
It re-exports the standard library API so libraries that import ``platform``
after the application package is loaded keep working.
"""
from __future__ import annotations

import importlib.util
import sysconfig
from pathlib import Path


def _load_stdlib_platform():
    stdlib_dir = Path(sysconfig.get_path("stdlib") or "")
    platform_path = stdlib_dir / "platform.py"
    if not platform_path.is_file():
        return None
    spec = importlib.util.spec_from_file_location(
        "_gova_stdlib_platform", platform_path
    )
    if spec is None or spec.loader is None:
        return None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


_stdlib_platform = _load_stdlib_platform()
if _stdlib_platform is not None:
    for _name in dir(_stdlib_platform):
        if not _name.startswith("__"):
            globals()[_name] = getattr(_stdlib_platform, _name)
del _stdlib_platform
