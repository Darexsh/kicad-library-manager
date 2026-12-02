"""KiCad Plugin and Content Manager action plugin."""

import os
from pathlib import Path

import pcbnew

from .plugin_support import (
    _ensure_vendor_path,
    _find_icon_path,
    _focus_existing_window,
)

class KiCadLibraryManager(pcbnew.ActionPlugin):
    def defaults(self):
        self.name = "KiCad Library Manager"
        self.category = "Library"
        self.description = "Manage KiCad library ZIP imports/exports and project utilities."
        self.show_toolbar_button = True
        icon = _find_icon_path()
        if icon:
            self.icon_file_name = str(icon)

    def Run(self):
        _ensure_vendor_path()
        try:
            import wx
            from .dialog_support import show_message
        except Exception as exc:
            print(f"KiCad Library Manager: wxPython not available: {exc}")
            return
        if _focus_existing_window(wx):
            return

        board = pcbnew.GetBoard()
        project_dir = None
        if board:
            board_path = board.GetFileName()
            if board_path:
                project_dir = Path(board_path).resolve().parent

        if not project_dir:
            show_message(
                None,
                "No PCB project is loaded. Open a board and try again.",
                "KiCad Library Manager",
                wx.OK | wx.ICON_ERROR,
            )
            return

        os.environ["KLM_PROJECT_DIR"] = str(project_dir)
        os.environ["KLM_BASE_PATH"] = str(project_dir)
        # Default runtime data one level above project dir unless overridden by env.
        os.environ.setdefault("KLM_DATA_DIR", "../data/klm_data")
        # Store 3D models in shared global folder unless overridden by env.
        os.environ.setdefault("KLM_3D_DIR", "../data/3dmodels")
        # Store symbols in shared global folder unless overridden by env.
        os.environ.setdefault("KLM_SYMBOL_LIB", "../data/symbols/ProjectSymbols.kicad_sym")
        # Store imported footprints in shared global folder unless overridden by env.
        os.environ.setdefault(
            "KLM_FOOTPRINT_DIR", "../data/footprints/ProjectFootprints.pretty"
        )

        try:
            from . import gui_wx

            if hasattr(gui_wx, "get_or_create_main_frame"):
                gui_wx.get_or_create_main_frame()
            else:
                gui_wx.MainFrame()
        except Exception as exc:
            show_message(
                None,
                f"Failed to start KiCad Library Manager:\n{exc}",
                "KiCad Library Manager",
                wx.OK | wx.ICON_ERROR,
            )
