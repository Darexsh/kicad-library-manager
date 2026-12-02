"""Path, icon, vendor, and window helpers for the PCM plugin."""

import sys
from pathlib import Path

def _find_icon_path():
    here = Path(__file__).resolve()
    # Support both layouts:
    # 1) <root>/plugins/__init__.py
    # 2) <root>/plugins/<pkg>/__init__.py
    local_candidates = (
        here.parents[1] / "resources" / "icon.png",
        here.parents[2] / "resources" / "icon.png",
    )
    for candidate in local_candidates:
        if candidate.exists():
            return candidate

    # Installed PCM layouts under KiCad user directory.
    identifier = "com_github_ihysol_kicad-library-manager"
    for parent in here.parents:
        if parent.name.lower() == "3rdparty":
            installed_candidates = (
                parent / "resources" / identifier / "icon.png",
                parent / "plugins" / "resources" / identifier / "icon.png",
            )
            for candidate in installed_candidates:
                if candidate.exists():
                    return candidate
            break

    return None


def _ensure_vendor_path():
    plugin_dir = Path(__file__).resolve().parent
    plugin_path = str(plugin_dir)
    if plugin_path not in sys.path:
        sys.path.insert(0, plugin_path)
    vendor_dir = plugin_dir / "vendor"
    if vendor_dir.exists():
        vendor_path = str(vendor_dir)
        if vendor_path not in sys.path:
            sys.path.insert(0, vendor_path)


def _focus_existing_window(wx_mod) -> bool:
    """Bring an existing GUI window to the foreground if it's already open."""
    try:
        for win in wx_mod.GetTopLevelWindows():
            try:
                title = win.GetTitle()
            except Exception:
                continue
            if "KiCad Library Manager" in title:
                try:
                    win.Show(True)
                    win.Iconize(False)
                    win.Raise()
                    win.RequestUserAttention()
                except Exception:
                    pass
                return True
    except Exception:
        return False
    return False
