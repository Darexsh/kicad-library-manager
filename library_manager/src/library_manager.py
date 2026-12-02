"""Compatibility facade for the KiCad project library services."""

try:
    from .library_core import *  # noqa: F401,F403
except ImportError:
    from library_core import *  # noqa: F401,F403

__all__ = [name for name in globals() if not name.startswith("__")]
