"""Mouser BOM ordering panel and CSV drop support."""

from .runtime import (
    Path,
    _import_mouser,
    _set_bold_labels,
    _tint_actions_box,
    create_empty_state_panel,
    dv,
    set_button_icon,
    tempfile,
    wx,
)
from .mouser_workflow import MouserWorkflowMixin
from .mouser_data import MouserDataMixin


class BOMFileDropTarget(wx.FileDropTarget):
    """Enable drag-and-drop of BOM CSV files onto the Mouser tab."""
    def __init__(self, panel):
        super().__init__()
        self.panel = panel

    def OnDropFiles(self, x, y, filenames):
        for f in filenames:
            p = Path(f)
            if p.is_file() and p.suffix.lower() == ".csv":
                self.panel.current_bom_file = str(p)
                wx.CallAfter(self.panel.load_bom, str(p))
                wx.CallAfter(self.panel.log, f"[OK] Loaded BOM via drag-and-drop: {p.name}")
                return True
        wx.CallAfter(self.panel.log, "[WARN] Only CSV files are accepted for BOM import.")
        return False


class MouserAutoOrderTab(MouserWorkflowMixin, MouserDataMixin, wx.Panel):
    """Tab for loading BOMs, selecting parts, and submitting Mouser orders."""

    def __init__(self, parent, log_callback=None):
        """
        Initialize the panel with controls for loading BOM, selecting columns,
        setting multiplier, and submitting orders. Also sets up the data view.
        """
        wx.Panel.__init__(self, parent)
        self.mouser = _import_mouser()  # heavy import: defer until tab creation
        self.log_callback = log_callback
        self.bom_handler = self.mouser.BOMHandler() # BOM parsing utility
        self.order_client = self.mouser.MouserOrderClient() # Mouser order API client
        self.current_bom_file = None
        self.current_data_array = None
        self._final_overrides = set()
        self._suppress_qty_sync = False
        self._negative_extra_rows = set()
        self.temp_bom_dir = Path(tempfile.gettempdir()) / "kicad_mouser_bom"
        self.temp_bom_dir.mkdir(parents=True, exist_ok=True)
        self._mouser_busy = False
        self._bom_generate_timer = None
        self._bom_parse_timer = None
        self._order_timer = None

        s = wx.BoxSizer(wx.VERTICAL)

        # Top controls
        top = wx.BoxSizer(wx.HORIZONTAL)
        self.btn_generate_bom = wx.Button(self, label="GENERATE PROJECT BOM")
        self.btn_generate_bom.SetToolTip(
            "Use kicad-cli to generate a BOM from the current project, then load it here."
        )
        self.btn_open_bom = wx.Button(self, label="OPEN BOM CSV...")
        self.btn_open_bom.SetToolTip("Open a BOM CSV file to load parts from.")
        self.btn_submit = wx.Button(self, label="SUBMIT CART TO MOUSER")
        self.btn_submit.SetToolTip(
            "Submit the selected parts to Mouser. Requires MOUSER_API_KEY in the environment available to KiCad.\n\n"
            "Restart KiCad after setting the key. A Windows User variable is sufficient."
        )
        self.lbl_api_key_hint = wx.StaticText(
            self,
            label="Cart submission requires MOUSER_API_KEY in your environment. Restart KiCad after setting it.",
        )
        
        # Set button icons
        set_button_icon(self.btn_generate_bom, wx.ART_REPORT_VIEW)
        set_button_icon(self.btn_open_bom, wx.ART_FOLDER_OPEN)
        set_button_icon(self.btn_submit, wx.ART_GO_DIR_UP)
        self.btn_generate_bom.SetMinSize((-1, 32))
        self.btn_open_bom.SetMinSize((-1, 32))
        self.btn_submit.SetMinSize((-1, 32))
        _set_bold_labels(self.btn_generate_bom, self.btn_open_bom, self.btn_submit)

        lbl_mnr_column = wx.StaticText(self, label="Mouser # column:")
        lbl_mnr_column.SetToolTip("Select which column in the BOM contains the Mouser Part Numbers.")
        top.Add(lbl_mnr_column, 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 6)
        self.choice_mnr = wx.ComboBox(self, choices=[], style=wx.CB_READONLY)
        top.Add(self.choice_mnr, 0, wx.ALIGN_CENTER_VERTICAL)
        s.Add(top, 0, wx.ALL, 0)
        s.AddSpacer(10)

        # ---------- Configuration row: group-by + multiplier ----------
        cfg = wx.BoxSizer(wx.HORIZONTAL)
        lbl_group_by = wx.StaticText(self, label="Group by:")
        lbl_group_by.SetToolTip("Group BOM lines by the selected column before loading. Choose '(none)' to disable.")
        cfg.Add(lbl_group_by, 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 0)
        self.choice_group = wx.ComboBox(self, choices=["Value", "(none)"], style=wx.CB_READONLY)
        self.choice_group.SetSelection(0)
        cfg.Add(self.choice_group, 0, wx.RIGHT, 12)

        lbl_multiplier = wx.StaticText(self, label="Multiplier:")
        lbl_multiplier.SetToolTip("Number of parts to order, e.g. 5: order 5x the BOM quantity for 5 PCBs.")
        cfg.Add(lbl_multiplier, 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 0)
        self.multiplier = wx.SpinCtrl(self, min=1, max=1000, initial=5)
        cfg.Add(self.multiplier, 0, wx.RIGHT, 12)

        s.Add(cfg, 0, wx.ALL | wx.EXPAND, 0)
        s.AddSpacer(10)
        
        # ---------- Label + master toggle ----------
        header = wx.BoxSizer(wx.HORIZONTAL)
        self.label_dv_header = wx.StaticText(self, label="Components to order (check to include):")
        self.label_dv_header.SetToolTip("Checked items will be included in the order; uncheck to exclude specific lines.")
        header.Add(self.label_dv_header, 0, wx.ALIGN_CENTER_VERTICAL)
        header.AddStretchSpacer()
        self.chk_master_mouser = wx.CheckBox(self, label="Select All")
        self.chk_master_mouser.SetToolTip("Toggle all BOM lines on or off.")
        header.Add(self.chk_master_mouser, 0, wx.ALIGN_CENTER_VERTICAL)
        s.Add(header, 0, wx.LEFT | wx.RIGHT | wx.TOP, 0)

        # ---------- DataView for BOM rows ----------
        self.bom_table_panel = wx.Panel(self)
        self.bom_table_sizer = wx.BoxSizer(wx.VERTICAL)
        self.dv = dv.DataViewListCtrl(
            self.bom_table_panel,
            style=dv.DV_ROW_LINES | dv.DV_VERT_RULES,
        )
        self.empty_state_panel, self.empty_state_label = create_empty_state_panel(
            self.bom_table_panel,
            "No BOM loaded.\nGenerate a project BOM or open a BOM CSV.",
        )
        self.dv.Hide()
        self.bom_table_sizer.Add(self.dv, 1, wx.EXPAND)
        self.bom_table_sizer.Add(self.empty_state_panel, 1, wx.EXPAND)
        self.bom_table_panel.SetSizer(self.bom_table_sizer)
        self.col_exclude = self.dv.AppendToggleColumn("Include", width=80) # Checkbox to include items
        self.col_exclude.SetAlignment(wx.ALIGN_CENTER)
        self.col_ref     = self.dv.AppendTextColumn("Reference", width=250)
        self.col_mnr     = self.dv.AppendTextColumn("Mouser Number", width=200)
        self.col_qty     = self.dv.AppendTextColumn("Per board Qty", width=120)
        self.col_extra   = self.dv.AppendTextColumn(
            "Extra Qty", width=90, mode=dv.DATAVIEW_CELL_EDITABLE
        )
        self.col_final   = self.dv.AppendTextColumn(
            "Final Qty", width=90, mode=dv.DATAVIEW_CELL_EDITABLE
        )
        self.COL_INCLUDE = 0
        self.COL_REF = 1
        self.COL_MNR = 2
        self.COL_QTY = 3
        self.COL_EXTRA = 4
        self.COL_FINAL = 5
        self.dv.SetDropTarget(BOMFileDropTarget(self))
        self.bom_table_panel.SetDropTarget(BOMFileDropTarget(self))
        self.empty_state_panel.SetDropTarget(BOMFileDropTarget(self))
        self.empty_state_label.SetDropTarget(BOMFileDropTarget(self))
        self.SetDropTarget(BOMFileDropTarget(self))
        s.Add(self.bom_table_panel, 1, wx.EXPAND | wx.ALL, 0)

        actions_box = wx.StaticBoxSizer(wx.VERTICAL, self, "Actions")
        actions_row = wx.BoxSizer(wx.HORIZONTAL)
        actions_row.Add(self.btn_generate_bom, 0, wx.RIGHT, 8)
        actions_row.Add(self.btn_open_bom, 0, wx.RIGHT, 8)
        actions_row.Add(self.btn_submit, 0)
        actions_box.Add(actions_row, 0, wx.ALL, 6)
        actions_box.Add(self.lbl_api_key_hint, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 8)
        _tint_actions_box(actions_box, wx.Colour(238, 250, 246))
        s.Add(actions_box, 0, wx.EXPAND | wx.TOP, 6)

        self.SetSizer(s)

        # ---------- Bind events ----------
        self.btn_generate_bom.Bind(wx.EVT_BUTTON, self.on_generate_bom)
        self.btn_open_bom.Bind(wx.EVT_BUTTON, self.on_open_bom)
        self.btn_submit.Bind(wx.EVT_BUTTON, self.on_submit_order)
        self.choice_mnr.Bind(wx.EVT_COMBOBOX, self.on_mnr_changed)
        self.choice_group.Bind(wx.EVT_COMBOBOX, self.on_group_changed)
        self.Bind(wx.EVT_CHECKBOX, self.on_master_mouser_toggle, self.chk_master_mouser)
        self.dv.Bind(dv.EVT_DATAVIEW_ITEM_VALUE_CHANGED, self.on_dv_value_changed)
        self.dv.Bind(dv.EVT_DATAVIEW_ITEM_EDITING_DONE, self.on_bom_cell_edited)
        self.multiplier.Bind(wx.EVT_SPINCTRL, self.on_multiplier_changed)
        self.multiplier.Bind(wx.EVT_TEXT, self.on_multiplier_changed)
        self.dv.Bind(wx.EVT_LEFT_DOWN, self.on_dv_left_down)
        self._pending_edit = None
