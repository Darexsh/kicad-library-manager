import csv
import logging
import os
import subprocess
import shutil
import sys
import tempfile
import threading
import time
from pathlib import Path

import multiprocessing as mp
import queue as pyqueue
import wx
import wx.dataview as dv
from sexpdata import Symbol, loads

try:
    from ..dialog_support import show_message
    from ..gui_core import (
        APP_VERSION,
        AUTO_BORDER_KEY,
        BORDER_MARGIN_KEY,
        RENDER_PRESET_KEY,
        USE_SYMBOLNAME_KEY,
        SHOW_LOG_KEY,
        SCH_EXPORT_FORMAT_KEY,
        SCH_EXPORT_MODE_KEY,
        SCH_EXPORT_FRAME_KEY,
        LAYER_EXPORT_FORMAT_KEY,
        LAYER_EXPORT_MODE_KEY,
        LAYER_EXPORT_FRAME_KEY,
        export_symbols_with_checks,
        get_project_drc_rules_path,
        list_project_symbols,
        load_config,
        open_folder_in_explorer,
        open_output_folder,
        process_archives,
        save_config,
        scan_zip_folder,
        update_drc_rules,
    )
except ImportError:
    from dialog_support import show_message
    from gui_core import (
        APP_VERSION,
        AUTO_BORDER_KEY,
        BORDER_MARGIN_KEY,
        RENDER_PRESET_KEY,
        USE_SYMBOLNAME_KEY,
        SHOW_LOG_KEY,
        SCH_EXPORT_FORMAT_KEY,
        SCH_EXPORT_MODE_KEY,
        SCH_EXPORT_FRAME_KEY,
        LAYER_EXPORT_FORMAT_KEY,
        LAYER_EXPORT_MODE_KEY,
        LAYER_EXPORT_FRAME_KEY,
        export_symbols_with_checks,
        get_project_drc_rules_path,
        list_project_symbols,
        load_config,
        open_folder_in_explorer,
        open_output_folder,
        process_archives,
        save_config,
        scan_zip_folder,
        update_drc_rules,
    )
try:
    from ..library_manager import INPUT_ZIP_FOLDER, PROJECT_DIR, KLM_DATA_DIR
except ImportError:
    from library_manager import INPUT_ZIP_FOLDER, PROJECT_DIR, KLM_DATA_DIR

# ===============================
# Logging
# ===============================

# --- Ensure sys.stdout/stderr exist (important for PyInstaller GUI builds) ---
if not hasattr(sys, "stdout") or sys.stdout is None:
    class DevNull:
        def write(self, *_): pass
        def flush(self): pass
    sys.stdout = DevNull()
    sys.stderr = DevNull()

logger = logging.getLogger("kicad_library_manager")
logger.setLevel(logging.DEBUG)
logger.debug(f"Loaded GUI runtime from: {__file__}")


def _set_bold_labels(*controls: wx.Control) -> None:
    """Apply bold font to button-like controls."""
    for ctrl in controls:
        try:
            font = ctrl.GetFont()
            if font:
                font.SetWeight(wx.FONTWEIGHT_BOLD)
                ctrl.SetFont(font)
        except Exception:
            pass


def _tint_actions_box(box_sizer: wx.StaticBoxSizer, color: wx.Colour) -> None:
    """Keep native/default UI colors (no explicit override)."""
    return

# --- Formatter with auto-clean for duplicate prefixes ---
class CleanFormatter(logging.Formatter):
    def format(self, record):
        msg = record.getMessage()
        # Strip manually embedded tags like [INFO] [DEBUG]
        for tag in ("[INFO]", "[DEBUG]", "[WARN]", "[ERROR]", "[OK]"):
            msg = msg.replace(tag, "").strip()
        record.message = msg
        return super().format(record)

formatter = CleanFormatter("%(asctime)s [%(levelname)s] %(message)s", "%H:%M:%S")

# --- Console handler (for debug mode or when running via python gui_wx.py) ---
if not any(isinstance(h, logging.StreamHandler) for h in logger.handlers):
    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setLevel(logging.DEBUG)
    console_handler.setFormatter(formatter)
    logger.addHandler(console_handler)

# --- Remove broken handlers (from PyInstaller --noconsole builds) ---
for h in list(logger.handlers):
    if isinstance(h, logging.StreamHandler) and getattr(h.stream, "write", None) is None:
        logger.removeHandler(h)

# --- Do not propagate logs to root (prevents duplication) ---
logger.propagate = False

USE_MULTIPROCESSING = True


def _init_multiprocessing():
    global USE_MULTIPROCESSING
    try:
        import pcbnew  # noqa: F401
        # KiCad's embedded Python + spawn causes "unknown option 'E'"
        USE_MULTIPROCESSING = False
        return
    except Exception:
        pass

    if os.name == "nt":
        exe = Path(sys.executable).name.lower()
        if "kicad" in exe:
            py = Path(sys.executable).with_name("python.exe")
            if py.exists():
                mp.set_executable(str(py))
            else:
                USE_MULTIPROCESSING = False


def _make_queue():
    if USE_MULTIPROCESSING:
        return mp.get_context("spawn").Queue()
    return pyqueue.Queue()


def _start_worker(target, args):
    if USE_MULTIPROCESSING:
        ctx = mp.get_context("spawn")
        proc = ctx.Process(target=target, args=args)
        proc.start()
        return proc
    thread = threading.Thread(target=target, args=args, daemon=True)
    thread.start()
    return thread



def _focus_frame(frame: wx.Frame) -> None:
    """Bring an existing frame to the foreground if possible."""
    try:
        frame.Show(True)
        frame.Iconize(False)
        frame.Raise()
        frame.RequestUserAttention()
    except Exception:
        pass


# Initialize multiprocessing mode on import to avoid KiCad spawn issues.
_init_multiprocessing()


# --- Shared icon helper for buttons ---
ICON_SIZE = (16, 16)
def set_button_icon(btn: wx.Button, art_id, position=wx.RIGHT):
    """Attach a standard wx art bitmap to a button when available."""
    bmp = wx.ArtProvider.GetBitmap(art_id, wx.ART_BUTTON, ICON_SIZE)
    if bmp.IsOk():
        btn.SetBitmap(bmp, position)


def create_empty_state_panel(parent, message: str):
    """Create a muted message centered in the available list area."""
    panel = wx.Panel(parent)
    layout = wx.BoxSizer(wx.VERTICAL)
    layout.AddStretchSpacer(1)
    label = wx.StaticText(panel, label=message, style=wx.ALIGN_CENTER)
    label.SetForegroundColour(wx.Colour(160, 160, 160))
    layout.Add(label, 0, wx.ALIGN_CENTER_HORIZONTAL | wx.LEFT | wx.RIGHT, 12)
    layout.AddStretchSpacer(1)
    panel.SetSizer(layout)
    return panel, label


# --- GUI Log handler (later attached to wx.TextCtrl in MainFrame) ---
class WxGuiLogHandler(logging.Handler):
    """Custom logging handler that forwards logs into wx TextCtrl."""
    def __init__(self, gui_frame):
        super().__init__()
        self.gui_frame = gui_frame

    def emit(self, record):
        try:
            msg = formatter.format(record)
            wx.CallAfter(self.gui_frame.append_log, msg)
        except Exception:
            pass


# ===============================
# drag & drop feature
# ===============================

class ZipFileDropTarget(wx.FileDropTarget):
    """Handles drag-and-drop of .zip archives onto the ZIP list."""
    def __init__(self, parent_frame):
        super().__init__()
        self.parent = parent_frame

    def OnDropFiles(self, x, y, filenames):
        
        dropped = []
        target_dir = self.parent.current_folder
        target_dir.mkdir(parents=True, exist_ok=True)

        for f in filenames:
            p = Path(f)
            if p.is_file() and p.suffix.lower() == ".zip":
                target = target_dir / p.name
                try:
                    if target != p:
                        shutil.copy2(p, target)
                    dropped.append(target)
                except Exception as e:
                    wx.CallAfter(self.parent.append_log, f"[ERROR] Failed to copy {p.name}: {e}")

        if dropped:
            wx.CallAfter(self.parent.append_log, f"[OK] Added {len(dropped)} ZIP archive(s).")
            wx.CallAfter(self.parent.refresh_zip_list_async)

        return True


from .workers import (
    _delete_symbols_worker,
    _export_layers_img_worker,
    _export_schematics_pdf_worker,
    _export_symbols_worker,
    _find_kicad_cli_path,
    _find_svg_converter_path,
    _generate_bom_worker,
    _import_mouser,
    _list_symbols_worker,
    _normalize_bom_headers_inplace,
    _parse_bom_worker,
    _process_archives_worker,
    _scan_zip_folder_worker,
    _submit_order_worker,
    _subprocess_no_window_kwargs,
    _update_drc_worker,
)

