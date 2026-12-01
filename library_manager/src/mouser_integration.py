"""Compatibility facade for Mouser API, BOM, and order services."""

try:
    from .mouser import *  # noqa: F401,F403
except ImportError:
    from mouser import *  # noqa: F401,F403

__all__ = [name for name in globals() if not name.startswith("__")]
