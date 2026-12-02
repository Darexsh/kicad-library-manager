"""Main application frame composed from focused GUI behavior mixins."""

from .runtime import (
    APP_VERSION,
    INPUT_ZIP_FOLDER,
    USE_SYMBOLNAME_KEY,
    WxGuiLogHandler,
    list_project_symbols,
    load_config,
    logger,
    logging,
    scan_zip_folder,
    threading,
    wx,
)
from .layout import MainFrameLayoutMixin
from .events import MainFrameEventsMixin
from .operations import MainFrameOperationsMixin
from .board_exports import MainFrameBoardExportsMixin
from .data_helpers import MainFrameDataMixin


class MainFrame(
    MainFrameLayoutMixin,
    MainFrameEventsMixin,
    MainFrameOperationsMixin,
    MainFrameBoardExportsMixin,
    MainFrameDataMixin,
    wx.Frame,
):
    def __init__(self):
        style = wx.CAPTION | wx.CLOSE_BOX | wx.MINIMIZE_BOX | wx.SYSTEM_MENU | wx.CLIP_CHILDREN
        wx.Frame.__init__(
            self,
            None,
            title=f"KiCad Library Manager (wxPython) - {APP_VERSION}",
            size=(1120, 800),
            style=style,
        )
        self._locked_size = None
        self._locking_size = False
        self.current_folder = INPUT_ZIP_FOLDER.resolve()
        self.zip_rows = []
        self._zip_busy = False
        self._zip_scan_timer = None
        self._zip_process_timer = None
        self._sym_busy = False
        self._sym_list_timer = None
        self._sym_export_timer = None
        self._sym_delete_timer = None
        self._drc_busy = False
        self._drc_timer = None
        self._drc_feedback_timer = None
        self._schematic_busy = False
        self._schematic_export_timer = None
        self._layer_busy = False
        self._layer_export_timer = None
        self.InitUI()
        self._configure_logger()
        self.Centre()
        self.Show()
        self.Bind(wx.EVT_SIZE, self._enforce_fixed_size)
        if hasattr(wx, "EVT_DPI_CHANGED"):
            self.Bind(wx.EVT_DPI_CHANGED, self._on_dpi_changed)
        wx.CallAfter(self._lock_window_size)

        # Kick off background load so the frame appears immediately
        threading.Thread(target=self._post_init_load, daemon=True).start()

    def _lock_window_size(self):
        """Lock the window size after layout has settled."""
        size = self.GetSize()
        self._locked_size = size
        self.SetMinSize(size)
        self.SetMaxSize(size)

    def _enforce_fixed_size(self, event):
        """Prevent user resizing even if the OS still shows resize affordances."""
        if self._locking_size:
            event.Skip()
            return
        if self._locked_size and self.GetSize() != self._locked_size:
            self._locking_size = True
            try:
                self.SetSize(self._locked_size)
            finally:
                self._locking_size = False
        event.Skip()

    def _on_dpi_changed(self, event):
        """Keep the fixed window size in sync with the current monitor DPI."""
        if self._locked_size:
            try:
                new_size = event.Scale(self._locked_size)
                if new_size.width > 0 and new_size.height > 0:
                    self._locked_size = new_size
                    self.SetMinSize(new_size)
                    self.SetMaxSize(new_size)
            except Exception as exc:
                logger.debug(f"Could not scale the locked window size for DPI change: {exc}")
        event.Skip()
        wx.CallAfter(self._refresh_after_dpi_change)

    def _refresh_after_dpi_change(self):
        """Relayout board previews after wx applies the new monitor scale."""
        try:
            self.panel.Layout()
            self.board_vbox.Layout()
            self.board_hbox.Layout()
            self._position_image_label(self.board_image_label_top, self.board_image_panel_top)
            self._position_image_label(self.board_image_label_bottom, self.board_image_panel_bottom)
            self.board_image_panel_top.Refresh()
            self.board_image_panel_bottom.Refresh()
        except Exception as exc:
            logger.debug(f"Could not relayout board previews after DPI change: {exc}")

    def _post_init_load(self):
        """Load config and initial data without blocking the UI thread."""
        cfg = load_config()
        try:
            zip_rows = scan_zip_folder(self.current_folder)
        except Exception as e:
            logger.error(f"Failed to scan ZIP folder: {e}")
            zip_rows = []
        try:
            symbols = list_project_symbols()
        except Exception as e:
            logger.error(f"Failed to load project symbols: {e}")
            symbols = []

        wx.CallAfter(self._apply_initial_data, cfg, zip_rows, symbols)

    def _apply_initial_data(self, cfg, zip_rows, symbols):
        self.chk_use_symbol_name.SetValue(cfg.get(USE_SYMBOLNAME_KEY, False))
        self.refresh_zip_list(rows=zip_rows)
        self.refresh_symbol_list(symbols=symbols)

    def _configure_logger(self):
        """Attach GUI log handler once."""
        if not any(isinstance(h, WxGuiLogHandler) for h in logger.handlers):
            gui_handler = WxGuiLogHandler(self)
            gui_handler.setFormatter(
                logging.Formatter("%(asctime)s [%(levelname)s] %(message)s", "%H:%M:%S")
            )
            logger.addHandler(gui_handler)
        logger.setLevel(logging.DEBUG)
        logger.propagate = False  # prevent double-printing via root logger

    def _refresh_active_board_subtab(self):
        if not hasattr(self, "board_notebook"):
            return
        sel = self.board_notebook.GetSelection()
        if sel < 0:
            return
        label = self.board_notebook.GetPageText(sel)
        if "Export Schematic" in label:
            self.refresh_schematic_list()
        elif "Export Gerber" in label:
            self.refresh_layer_list()
