"""Operating-system folder helpers used by the GUI."""

from __future__ import annotations

import logging
import os
import subprocess
import sys
from pathlib import Path

from .settings import logger

try:
    from .. import library_manager as _library_manager
except ImportError:
    import library_manager as _library_manager

INPUT_ZIP_FOLDER = _library_manager.INPUT_ZIP_FOLDER

def open_folder_in_explorer(path: Path) -> None:
    """Open a folder in the OS file explorer."""
    try:
        if not path.exists() or not path.is_dir():
            logger.error(f"Folder path does not exist: {path}")
            return
        if os.name == "nt":
            os.startfile(str(path))  # type: ignore[attr-defined]
        elif sys.platform == "darwin":
            subprocess.Popen(["open", str(path)])
        else:
            subprocess.Popen(["xdg-open", str(path)])
        logger.info(f"Opened folder in explorer: {path}")
    except Exception as e:
        logger.error(f"Failed to open folder in explorer: {e}")


def open_output_folder() -> None:
    """Open /library_output in system explorer."""
    output_folder = INPUT_ZIP_FOLDER.parent / "library_output"
    output_folder.mkdir(parents=True, exist_ok=True)
    open_folder_in_explorer(output_folder)

__all__ = [name for name in globals() if not name.startswith("__")]
