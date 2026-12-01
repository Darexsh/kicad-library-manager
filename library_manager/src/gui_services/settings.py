"""Application settings and persistent GUI configuration."""

from __future__ import annotations

import json
import logging
import os
import sys
from pathlib import Path
from typing import Any, Dict

logger = logging.getLogger("kicad_library_manager")

APP_VERSION = "v1.03"


def ensure_logger(handler: logging.Handler | None = None, level: int = logging.INFO) -> None:
    """Attach a handler once (useful for GUI log sinks) and set level."""
    logger.setLevel(level)
    if handler and not any(isinstance(h, handler.__class__) for h in logger.handlers):
        logger.addHandler(handler)
    logger.propagate = False


# =========================
# Config persistence
# =========================
if getattr(__import__("sys"), "frozen", False):
    CONFIG_FILE = Path(__import__("sys").executable).resolve().parent / "gui_config.json"
else:
    CONFIG_FILE = Path(__file__).resolve().parent.parent / "gui_config.json"

RENAME_ASSETS_KEY = "rename_assets_default"
USE_SYMBOLNAME_KEY = "use_symbol_name_as_ref"
SHOW_LOG_KEY = "show_log"
AUTO_BORDER_KEY = "auto_border_on_generate"
BORDER_MARGIN_KEY = "auto_border_margin_px"
RENDER_PRESET_KEY = "render_preset_idx"
SCH_EXPORT_FORMAT_KEY = "sch_export_format"
SCH_EXPORT_MODE_KEY = "sch_export_mode"
SCH_EXPORT_FRAME_KEY = "sch_export_frame"
LAYER_EXPORT_FORMAT_KEY = "layer_export_format"
LAYER_EXPORT_MODE_KEY = "layer_export_mode"
LAYER_EXPORT_FRAME_KEY = "layer_export_frame"


def load_config() -> Dict[str, Any]:
    cfg: Dict[str, Any] = {}
    if CONFIG_FILE.exists():
        try:
            cfg = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
        except Exception:
            cfg = {}
    cfg.setdefault(RENAME_ASSETS_KEY, False)
    cfg.setdefault(USE_SYMBOLNAME_KEY, False)
    cfg.setdefault(SHOW_LOG_KEY, False)
    cfg.setdefault(AUTO_BORDER_KEY, True)
    cfg.setdefault(BORDER_MARGIN_KEY, 20)
    cfg.setdefault(RENDER_PRESET_KEY, 1)
    cfg.setdefault(SCH_EXPORT_FORMAT_KEY, "pdf")
    cfg.setdefault(SCH_EXPORT_MODE_KEY, "both")
    cfg.setdefault(SCH_EXPORT_FRAME_KEY, True)
    cfg.setdefault(LAYER_EXPORT_FORMAT_KEY, "svg")
    cfg.setdefault(LAYER_EXPORT_MODE_KEY, "both")
    cfg.setdefault(LAYER_EXPORT_FRAME_KEY, True)
    return cfg


def save_config(config: Dict[str, Any]) -> None:
    try:
        CONFIG_FILE.write_text(json.dumps(config, indent=4), encoding="utf-8")
    except Exception as e:
        logger.error(f"Could not save configuration to {CONFIG_FILE}: {e}")

__all__ = [name for name in globals() if not name.startswith("__")]
