"""Compatibility facade for GUI services used by the plugin and GUI modules."""

try:
    from .gui_services.settings import *  # noqa: F401,F403
    from .gui_services.library_actions import *  # noqa: F401,F403
    from .gui_services.drc import *  # noqa: F401,F403
    from .gui_services.filesystem import *  # noqa: F401,F403
except ImportError:
    from gui_services.settings import *  # noqa: F401,F403
    from gui_services.library_actions import *  # noqa: F401,F403
    from gui_services.drc import *  # noqa: F401,F403
    from gui_services.filesystem import *  # noqa: F401,F403

__all__ = [name for name in globals() if not name.startswith("__")]
