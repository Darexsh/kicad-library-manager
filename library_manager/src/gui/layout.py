"""Main window layout builders, grouped by application tab."""

from .runtime import (
    APP_VERSION,
    AUTO_BORDER_KEY,
    BORDER_MARGIN_KEY,
    RENDER_PRESET_KEY,
    SHOW_LOG_KEY,
    ZipFileDropTarget,
    _set_bold_labels,
    _tint_actions_box,
    create_empty_state_panel,
    dv,
    get_project_drc_rules_path,
    load_config,
    set_button_icon,
    wx,
)
from .board_preview import BoardPreviewPanel
from .easyeda_tab import EasyedaImportTab
from .mouser_tab import MouserAutoOrderTab


class MainFrameLayoutMixin:
    def InitUI(self):
        panel = wx.Panel(self)
        self.panel = panel
        vbox = wx.BoxSizer(wx.VERTICAL)
        self._build_project_header(panel, vbox)
        self._create_tabs(panel, vbox)
        self._build_zip_tab()
        self._build_symbol_tab()
        self._build_drc_tab()
        self._build_board_tabs()
        self._build_log_panel(panel, vbox)
        self._build_footer(panel, vbox)
        panel.SetSizer(vbox)
        self._load_ui_preferences()
        self._bind_events()


    def _build_project_header(self, panel, vbox):
        # --- Project opener ---
        self.project_file = self._find_project_file()
        proj_label = (
            f"Project: {self.project_file}"
            if self.project_file
            else "Project: not found"
        )
        proj_box = wx.BoxSizer(wx.HORIZONTAL)
        self.btn_open_project = wx.Button(panel, label="Open KiCad Project in New Window")
        self.btn_open_project.Enable(bool(self.project_file))
        set_button_icon(self.btn_open_project, wx.ART_NORMAL_FILE)
        self.lbl_project = wx.StaticText(panel, label=proj_label)
        proj_box.Add(self.btn_open_project, 0, wx.RIGHT, 8)
        proj_box.Add(self.lbl_project, 0, wx.ALIGN_CENTER_VERTICAL)
        vbox.Add(proj_box, 0, wx.EXPAND | wx.ALL, 8)
        self.log_popup = None
        self.log_popup_ctrl = None

    def _create_tabs(self, panel, vbox):
        # --- Tabs ---
        self.notebook = wx.Notebook(panel)
        self.tab_library = wx.Panel(self.notebook)
        self.library_notebook = wx.Notebook(self.tab_library)
        self.tab_zip = wx.Panel(self.library_notebook)
        self.tab_symbol = wx.Panel(self.library_notebook)
        self.tab_drc = wx.Panel(self.notebook)
        self.tab_board = wx.Panel(self.notebook)
        self.tab_mouser = MouserAutoOrderTab(self.notebook, log_callback=self.append_log)
        self.tab_easyeda = EasyedaImportTab(self.notebook, log_callback=self.append_log)

        library_sizer = wx.BoxSizer(wx.VERTICAL)
        library_sizer.Add(self.library_notebook, 1, wx.EXPAND)
        self.tab_library.SetSizer(library_sizer)
        self.library_notebook.AddPage(self.tab_zip, "Import ZIP Archives")
        self.library_notebook.AddPage(self.tab_symbol, "Export Project Symbols")

        self.notebook.AddPage(self.tab_library, "Import / Export")
        self.notebook.AddPage(self.tab_drc, "DRC Manager")
        self.notebook.AddPage(self.tab_board, "PCB Exports")
        self.notebook.AddPage(self.tab_easyeda, "EasyEDA")
        self.notebook.AddPage(self.tab_mouser, "Mouser Auto Order")
        vbox.Add(self.notebook, 1, wx.EXPAND | wx.ALL, 8)

    def _build_zip_tab(self):
        # --- ZIP tab content ---
        self.zip_vbox = wx.BoxSizer(wx.VERTICAL)

        # === Folder selection (ZIP tab only) ===
        box1 = wx.StaticBox(self.tab_zip, label="Select Archive Folder")
        s1 = wx.StaticBoxSizer(box1, wx.VERTICAL)
        h_buttons = wx.BoxSizer(wx.HORIZONTAL)
        self.btn_select = wx.Button(self.tab_zip, label="SELECT ZIP FOLDER")
        self.btn_open = wx.Button(self.tab_zip, label="OPEN ZIP FOLDER")
        set_button_icon(self.btn_select, wx.ART_NEW_DIR)
        set_button_icon(self.btn_open, wx.ART_FOLDER_OPEN)
        _set_bold_labels(self.btn_select, self.btn_open)
        h_buttons.Add(self.btn_select, 0, wx.RIGHT, 8)
        h_buttons.Add(self.btn_open, 0)
        self.current_folder_txt = wx.StaticText(
            self.tab_zip, label="Current Folder: (Initializing...)"
        )
        s1.Add(h_buttons, 0, wx.BOTTOM, 5)
        s1.Add(self.current_folder_txt, 0, wx.TOP, 2)

        # === Top controls ===
        h_zip_top = wx.BoxSizer(wx.HORIZONTAL)
        self.btn_refresh_zips = wx.Button(self.tab_zip, label="Refresh ZIPs")
        set_button_icon(self.btn_refresh_zips, wx.ART_REDO)
        self.chk_master_zip = wx.CheckBox(self.tab_zip, label="Select All")
        h_zip_top.Add(self.btn_refresh_zips, 0, wx.RIGHT, 8)
        h_zip_top.Add(self.chk_master_zip, 0, wx.ALIGN_CENTER_VERTICAL)
        self.zip_vbox.Add(h_zip_top, 0, wx.BOTTOM, 5)

        # === ZIP file list ===
        self.zip_list_panel = wx.Panel(self.tab_zip)
        self.zip_list_sizer = wx.BoxSizer(wx.VERTICAL)
        self.zip_file_list = dv.DataViewListCtrl(
            self.zip_list_panel,
            style=dv.DV_ROW_LINES | dv.DV_VERT_RULES | dv.DV_SINGLE
        )
        self.zip_empty_panel, self.zip_empty_label = create_empty_state_panel(
            self.zip_list_panel,
            "No ZIP archives found.\nDrop a ZIP here or select a folder above.",
        )
        self.zip_file_list.Hide()
        self.zip_list_sizer.Add(self.zip_file_list, 1, wx.EXPAND)
        self.zip_list_sizer.Add(self.zip_empty_panel, 1, wx.EXPAND)
        self.zip_list_panel.SetSizer(self.zip_list_sizer)
        self.zip_col_include = self.zip_file_list.AppendToggleColumn("Include", width=80)
        self.zip_col_include.SetAlignment(wx.ALIGN_CENTER)
        self.zip_col_name = self.zip_file_list.AppendTextColumn("Archive Name", width=300)
        self.zip_col_status = self.zip_file_list.AppendIconTextColumn("Status", width=250, align=wx.ALIGN_LEFT)
        self.zip_col_export_status = self.zip_file_list.AppendIconTextColumn(
            "Export Status", width=180, align=wx.ALIGN_LEFT
        )
        self.zip_col_delete = self.zip_file_list.AppendTextColumn("Delete", width=80, align=wx.ALIGN_CENTER)
        self.zip_file_list.SetDropTarget(ZipFileDropTarget(self))
        self.zip_list_panel.SetDropTarget(ZipFileDropTarget(self))
        self.zip_empty_panel.SetDropTarget(ZipFileDropTarget(self))
        self.zip_empty_label.SetDropTarget(ZipFileDropTarget(self))
        self.zip_file_list.Bind(dv.EVT_DATAVIEW_ITEM_VALUE_CHANGED, self.on_zip_checkbox_changed)
        self.zip_file_list.Bind(dv.EVT_DATAVIEW_ITEM_ACTIVATED, self.on_zip_delete_clicked)
        
        # dynamically resize columns to always fill 100%
        self.zip_file_list.Bind(wx.EVT_SIZE, self.on_resize_zip_columns)        
        self.zip_vbox.Add(wx.StaticText(self.tab_zip, label="ZIP Archives:"), 0, wx.BOTTOM, 5)
        self.zip_vbox.Add(self.zip_list_panel, 1, wx.EXPAND | wx.BOTTOM, 5)

        # === Option checkbox ===
        self.chk_use_symbol_name = wx.CheckBox(
            self.tab_zip,
            label="Use symbol name as footprint and 3D model name"
        )
        self.zip_vbox.Add(self.chk_use_symbol_name, 0, wx.TOP | wx.BOTTOM, 5)

        # === Process / Purge buttons ===
        self.btn_process = wx.Button(self.tab_zip, label="PROCESS / IMPORT")
        self.btn_purge = wx.Button(self.tab_zip, label="PURGE / DELETE")
        set_button_icon(self.btn_process, wx.ART_GO_FORWARD)
        set_button_icon(self.btn_purge, wx.ART_DELETE)
        self.btn_process.SetMinSize((-1, 32))
        self.btn_purge.SetMinSize((-1, 32))
        _set_bold_labels(self.btn_process, self.btn_purge)
        actions_tint = wx.Colour(238, 250, 246)
        zip_actions_box = wx.StaticBoxSizer(wx.VERTICAL, self.tab_zip, "Actions")
        h_zip_actions = wx.BoxSizer(wx.HORIZONTAL)
        h_zip_btns = wx.BoxSizer(wx.HORIZONTAL)
        h_zip_btns.Add(self.btn_process, 0, wx.RIGHT, 8)
        h_zip_btns.Add(self.btn_purge, 0)
        h_zip_actions.Add(h_zip_btns, 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 12)
        h_zip_actions.Add(s1, 1, wx.EXPAND)
        zip_actions_box.Add(h_zip_actions, 1, wx.ALL | wx.EXPAND, 6)
        _tint_actions_box(zip_actions_box, actions_tint)
        self.zip_vbox.Add(zip_actions_box, 0, wx.EXPAND | wx.TOP, 5)

        self.tab_zip.SetSizer(self.zip_vbox)

    def _build_symbol_tab(self):
        actions_tint = wx.Colour(238, 250, 246)

        # --- Symbol tab content ---
        self.sym_vbox = wx.BoxSizer(wx.VERTICAL)
        
        h_sym_top = wx.BoxSizer(wx.HORIZONTAL)
        self.btn_refresh_symbols = wx.Button(self.tab_symbol, label="Refresh Symbols")
        set_button_icon(self.btn_refresh_symbols, wx.ART_REDO)
        self.chk_master_symbols = wx.CheckBox(self.tab_symbol, label="Select All")
        
        # --- fix ghost button / layout artifact ---
        self.btn_refresh_symbols.SetMinSize((150, -1))
        self.chk_master_symbols.SetMinSize((100, -1))
        self.btn_refresh_symbols.SetWindowStyleFlag(wx.BU_EXACTFIT)

        h_sym_top.Add(self.btn_refresh_symbols, 0, wx.RIGHT, 8)
        h_sym_top.Add(self.chk_master_symbols, 0, wx.ALIGN_CENTER_VERTICAL)
        self.sym_vbox.Add(h_sym_top, 0, wx.BOTTOM, 5)
        
        self.symbol_list_panel = wx.Panel(self.tab_symbol)
        self.symbol_list_sizer = wx.BoxSizer(wx.VERTICAL)
        self.symbol_list = dv.DataViewListCtrl(
            self.symbol_list_panel,
            style=dv.DV_ROW_LINES | dv.DV_VERT_RULES,
        )
        self.symbol_empty_panel, self.symbol_empty_label = create_empty_state_panel(
            self.symbol_list_panel,
            "No project symbols found.\nImport a component or check the project's symbol library.",
        )
        self.symbol_list.Hide()
        self.symbol_list_sizer.Add(self.symbol_list, 1, wx.EXPAND)
        self.symbol_list_sizer.Add(self.symbol_empty_panel, 1, wx.EXPAND)
        self.symbol_list_panel.SetSizer(self.symbol_list_sizer)
        self.sym_col_include = self.symbol_list.AppendToggleColumn("Include", width=80)
        self.sym_col_include.SetAlignment(wx.ALIGN_CENTER)
        self.sym_col_name = self.symbol_list.AppendTextColumn("Symbol", width=300)
        self.sym_vbox.Add(wx.StaticText(self.tab_symbol, label="Project Symbols:"), 0, wx.BOTTOM, 5)
        self.sym_vbox.Add(self.symbol_list_panel, 1, wx.EXPAND | wx.BOTTOM, 5)

        # --- Export + Orphan Delete Buttons ---
        self.btn_export = wx.Button(self.tab_symbol, label="EXPORT SELECTED")
        self.btn_open_output = wx.Button(self.tab_symbol, label="OPEN OUTPUT FOLDER")
        set_button_icon(self.btn_export, wx.ART_FILE_SAVE_AS)
        set_button_icon(self.btn_open_output, wx.ART_FOLDER_OPEN)
        self.btn_export.SetMinSize((-1, 32))
        self.btn_open_output.SetMinSize((-1, 32))
        _set_bold_labels(self.btn_export, self.btn_open_output)
        self.tab_symbol.Layout()

        h_sym_btns = wx.BoxSizer(wx.HORIZONTAL)
        self.btn_delete_selected = wx.Button(self.tab_symbol, label="DELETE SELECTED")
        set_button_icon(self.btn_delete_selected, wx.ART_DELETE)
        self.btn_delete_selected.SetForegroundColour(wx.RED)
        self.btn_delete_selected.SetMinSize((-1, 32))
        _set_bold_labels(self.btn_delete_selected)

        sym_actions_box = wx.StaticBoxSizer(wx.VERTICAL, self.tab_symbol, "Actions")
        h_sym_btns.Add(self.btn_export, 0, wx.RIGHT, 8)
        h_sym_btns.Add(self.btn_open_output, 0, wx.RIGHT, 8)
        h_sym_btns.Add(self.btn_delete_selected, 0)
        sym_actions_box.Add(h_sym_btns, 0, wx.ALL, 6)
        _tint_actions_box(sym_actions_box, actions_tint)
        self.sym_vbox.Add(sym_actions_box, 0, wx.EXPAND | wx.TOP, 5)
        self.tab_symbol.SetSizer(self.sym_vbox)

    def _build_drc_tab(self):
        actions_tint = wx.Colour(238, 250, 246)

        # --- DRC tab content ---
        self.drc_vbox = wx.BoxSizer(wx.VERTICAL)
        self.btn_drc = wx.Button(self.tab_drc, label="UPDATE DRC RULES")
        self.btn_drc.SetMinSize((-1, 32))
        set_button_icon(self.btn_drc, wx.ART_REDO)
        self.btn_drc_edit = wx.Button(self.tab_drc, label="EDIT PROJECT RULES")
        self.btn_drc_edit.SetMinSize((-1, 32))
        set_button_icon(self.btn_drc_edit, wx.ART_FILE_OPEN)
        _set_bold_labels(self.btn_drc, self.btn_drc_edit)
        self.drc_vbox.Add(
            wx.StaticText(
                self.tab_drc,
                label="Manage the active project's DRC rules or apply a layer-count template.",
            ),
            0,
            wx.LEFT | wx.RIGHT | wx.BOTTOM,
            8,
        )
        drc_rules_box = wx.StaticBoxSizer(wx.VERTICAL, self.tab_drc, "Project DRC Rules")
        h_drc_actions = wx.BoxSizer(wx.HORIZONTAL)
        h_drc_actions.Add(self.btn_drc, 0, wx.RIGHT, 8)
        h_drc_actions.Add(self.btn_drc_edit, 0, wx.RIGHT, 8)
        self.lbl_drc_feedback = wx.StaticText(self.tab_drc, label="")
        self.lbl_drc_feedback.SetMinSize((24, -1))
        feedback_font = self.lbl_drc_feedback.GetFont()
        self.lbl_drc_feedback.SetFont(feedback_font.Bold())
        h_drc_actions.Add(self.lbl_drc_feedback, 0, wx.ALIGN_CENTER_VERTICAL)
        self.lbl_drc_layer_info = wx.StaticText(self.tab_drc, label="")
        self.lbl_drc_layer_info.SetForegroundColour(wx.Colour(0, 150, 0))
        self.lbl_drc_layer_info.SetMinSize((220, -1))
        self.lbl_drc_rules_path = wx.StaticText(
            self.tab_drc,
            label=f"Rules file: {get_project_drc_rules_path()}",
        )
        self.lbl_drc_rules_path.Wrap(1020)
        drc_rules_box.Add(h_drc_actions, 0, wx.ALL, 8)
        drc_rules_box.Add(self.lbl_drc_layer_info, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 8)
        drc_rules_box.Add(self.lbl_drc_rules_path, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 8)
        drc_rules_box.Add(
            wx.StaticText(
                self.tab_drc,
                label="Edit changes the active project's .kicad_dru file. Updating replaces it with a layer-count template.",
            ),
            0,
            wx.LEFT | wx.RIGHT | wx.BOTTOM,
            8,
        )
        _tint_actions_box(drc_rules_box, actions_tint)
        self.drc_vbox.Add(drc_rules_box, 0, wx.EXPAND)
        self.tab_drc.SetSizer(self.drc_vbox)

    def _build_board_tabs(self):
        actions_tint = wx.Colour(238, 250, 246)

        # --- Generate Images from PCB tab content ---
        self.board_notebook = wx.Notebook(self.tab_board)
        self.tab_board_images = wx.Panel(self.board_notebook)
        self.tab_export_schematic = wx.Panel(self.board_notebook)
        self.tab_export_layers = wx.Panel(self.board_notebook)
        self.board_notebook.AddPage(self.tab_board_images, "Board Images")
        self.board_notebook.AddPage(self.tab_export_schematic, "Export Schematic")
        self.board_notebook.AddPage(self.tab_export_layers, "Export Gerber Layers")
        self.board_notebook.Bind(wx.EVT_NOTEBOOK_PAGE_CHANGED, self.on_board_tab_changed)
        board_root = wx.BoxSizer(wx.VERTICAL)
        board_root.Add(self.board_notebook, 1, wx.EXPAND)
        self.tab_board.SetSizer(board_root)

        # --- Board Images sub-tab content ---
        self.board_vbox = wx.BoxSizer(wx.VERTICAL)

        self.board_controls = wx.BoxSizer(wx.HORIZONTAL)
        self.board_controls.Add(
            wx.StaticText(self.tab_board_images, label="Generate top/bottom board images from .kicad_pcb:"),
            0,
            wx.ALIGN_CENTER_VERTICAL,
        )
        self.board_vbox.Add(self.board_controls, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.TOP, 8)

        self.btn_generate_board = wx.Button(self.tab_board_images, label="GENERATE FROM .KICAD_PCB")
        set_button_icon(self.btn_generate_board, wx.ART_EXECUTABLE_FILE)
        self.btn_render_custom = wx.Button(self.tab_board_images, label="CROP TO FRAME")
        set_button_icon(self.btn_render_custom, wx.ART_EXECUTABLE_FILE)
        self.btn_save_board = wx.Button(self.tab_board_images, label="SAVE PREVIEWS")
        set_button_icon(self.btn_save_board, wx.ART_FILE_SAVE_AS)
        self.btn_open_board_folder = wx.Button(self.tab_board_images, label="OPEN OUTPUT FOLDER")
        set_button_icon(self.btn_open_board_folder, wx.ART_FOLDER_OPEN)
        self.btn_generate_board.SetMinSize((-1, 32))
        self.btn_render_custom.SetMinSize((-1, 32))
        self.btn_save_board.SetMinSize((-1, 32))
        self.btn_open_board_folder.SetMinSize((-1, 32))
        _set_bold_labels(self.btn_generate_board, self.btn_render_custom, self.btn_save_board)
        _set_bold_labels(self.btn_open_board_folder)
        self._board_has_images = False

        self.board_sizes_box = wx.StaticBoxSizer(wx.VERTICAL, self.tab_board_images, "Render Resolution")
        self.board_sizes = wx.FlexGridSizer(cols=4, vgap=4, hgap=8)
        self.board_sizes.AddGrowableCol(1, 0)
        self.board_sizes.AddGrowableCol(3, 0)

        self.board_sizes.Add(wx.StaticText(self.tab_board_images, label="Width"), 0, wx.ALIGN_CENTER_VERTICAL)
        self.txt_render_w = wx.TextCtrl(self.tab_board_images, value="1920", size=(70, -1))
        self.board_sizes.Add(self.txt_render_w, 0, wx.ALIGN_CENTER_VERTICAL)
        self.board_sizes.Add(wx.StaticText(self.tab_board_images, label="Height"), 0, wx.ALIGN_CENTER_VERTICAL)
        self.txt_render_h = wx.TextCtrl(self.tab_board_images, value="1080", size=(70, -1))
        self.board_sizes.Add(self.txt_render_h, 0, wx.ALIGN_CENTER_VERTICAL)
        self.board_sizes_box.Add(self.board_sizes, 0, wx.ALL, 6)

        self.preset_radio = wx.RadioBox(
            self.tab_board_images,
            label="Resolution Preset",
            choices=["720p", "1080p", "2K", "4K"],
            majorDimension=4,
            style=wx.RA_SPECIFY_COLS,
        )
        cfg = load_config()
        preset_idx = cfg.get(RENDER_PRESET_KEY, 1)
        if not isinstance(preset_idx, int):
            preset_idx = 1
        preset_idx = max(0, min(preset_idx, self.preset_radio.GetCount() - 1))
        self.preset_radio.SetSelection(preset_idx)
        preset_values = {
            0: (1280, 720),
            1: (1920, 1080),
            2: (2560, 1440),
            3: (3840, 2160),
        }
        if preset_idx in preset_values:
            w, h = preset_values[preset_idx]
            self._set_render_preset(w, h)

        self.chk_auto_border = wx.CheckBox(
            self.tab_board_images,
            label="Use auto-border placement",
        )
        self.chk_auto_border.SetValue(cfg.get(AUTO_BORDER_KEY, True))
        self.btn_border_margin_dec = wx.Button(self.tab_board_images, label="-10", size=(50, -1))
        self.btn_border_margin_inc = wx.Button(self.tab_board_images, label="+10", size=(50, -1))
        self.txt_border_margin = wx.TextCtrl(
            self.tab_board_images,
            value=str(cfg.get(BORDER_MARGIN_KEY, 20)),
            size=(60, -1),
            style=wx.TE_PROCESS_ENTER,
        )

        self.border_margin_sizer = wx.BoxSizer(wx.HORIZONTAL)
        self.border_margin_sizer.Add(
            wx.StaticText(self.tab_board_images, label="Border margin (px)"),
            0,
            wx.ALIGN_CENTER_VERTICAL | wx.RIGHT,
            8,
        )
        self.border_margin_sizer.Add(self.btn_border_margin_dec, 0, wx.RIGHT, 6)
        self.border_margin_sizer.Add(self.txt_border_margin, 0, wx.RIGHT, 6)
        self.border_margin_sizer.Add(self.btn_border_margin_inc, 0)

        self.border_settings_box = wx.StaticBoxSizer(wx.VERTICAL, self.tab_board_images, "Border Settings")
        self.border_settings_row = wx.BoxSizer(wx.HORIZONTAL)
        self.border_settings_row.Add(self.chk_auto_border, 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 10)
        self.border_settings_row.Add(self.border_margin_sizer, 0, wx.ALIGN_CENTER_VERTICAL)
        self.border_settings_box.Add(self.border_settings_row, 0, wx.ALL, 6)
        self.board_sizes_row = wx.BoxSizer(wx.HORIZONTAL)
        self.board_sizes_row.Add(self.board_sizes_box, 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 12)
        self.board_sizes_row.Add(self.preset_radio, 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 12)
        self.board_sizes_row.Add(self.border_settings_box, 0, wx.ALIGN_CENTER_VERTICAL)
        self.board_vbox.Add(self.board_sizes_row, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 8)
        wx.CallAfter(self._normalize_board_section_heights)

        self.lbl_crop_help = wx.StaticText(
            self.tab_board_images,
            label="Tip: Drag the red box to move/resize the crop frame. Right-click an image to auto-fit (or reset).",
        )
        self.lbl_crop_help.SetFont(wx.Font(wx.FontInfo().Bold().Italic()))
        self.lbl_crop_help.SetForegroundColour(wx.Colour(200, 80, 20))
        self.board_vbox.Add(self.lbl_crop_help, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 8)

        # GridSizer gives both previews identical cell widths even after DPI relayouts.
        self.board_hbox = wx.GridSizer(rows=1, cols=2, vgap=0, hgap=0)
        self.board_image_panel_top = BoardPreviewPanel(
            self.tab_board_images,
            on_crop_change=self._set_crop,
            on_select=lambda: self._set_active_preview("top"),
            on_reset=lambda: self._auto_crop_current_preview("top"),
        )
        self.board_image_panel_bottom = BoardPreviewPanel(
            self.tab_board_images,
            on_crop_change=self._set_crop,
            on_select=lambda: self._set_active_preview("bottom"),
            on_reset=lambda: self._auto_crop_current_preview("bottom"),
        )
        self.board_image_label_top = wx.StaticText(self.board_image_panel_top, label="")
        self.board_image_label_top.SetBackgroundColour(wx.Colour(240, 240, 240))
        self.board_image_label_top.SetForegroundColour(wx.Colour(60, 60, 60))
        self.board_image_label_bottom = wx.StaticText(self.board_image_panel_bottom, label="")
        self.board_image_label_bottom.SetBackgroundColour(wx.Colour(240, 240, 240))
        self.board_image_label_bottom.SetForegroundColour(wx.Colour(60, 60, 60))

        placeholder_top = self._make_placeholder_bitmap((520, 360), "Top image")
        placeholder_bottom = self._make_placeholder_bitmap((520, 360), "Bottom image")
        self.board_source_top = placeholder_top
        self.board_source_bottom = placeholder_bottom
        self._set_board_images(placeholder_top, placeholder_bottom)
        self._set_crop((0, 100, 0, 100))
        self.active_side = "top"
        self._set_active_preview("top")
        self._update_board_action_state()
        self.board_image_panel_top.Bind(wx.EVT_SIZE, self.on_board_image_resize)
        self.board_image_panel_bottom.Bind(wx.EVT_SIZE, self.on_board_image_resize)

        self.board_hbox.Add(self.board_image_panel_top, 0, wx.EXPAND | wx.ALL, 8)
        self.board_hbox.Add(self.board_image_panel_bottom, 0, wx.EXPAND | wx.ALL, 8)
        self.board_vbox.Add(self.board_hbox, 1, wx.EXPAND)
        self.board_actions_box = wx.StaticBoxSizer(wx.VERTICAL, self.tab_board_images, "Actions")
        self.board_actions = wx.BoxSizer(wx.HORIZONTAL)
        self.board_actions.Add(self.btn_generate_board, 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 10)
        self.board_actions.Add(self.btn_render_custom, 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 10)
        self.board_actions.Add(self.btn_save_board, 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 10)
        self.board_actions.Add(self.btn_open_board_folder, 0, wx.ALIGN_CENTER_VERTICAL)
        self.board_actions_box.Add(self.board_actions, 0, wx.ALL, 6)
        _tint_actions_box(self.board_actions_box, actions_tint)
        self.board_vbox.Add(self.board_actions_box, 0, wx.EXPAND | wx.ALL, 8)
        self.tab_board_images.SetSizer(self.board_vbox)

        # --- Export Schematics sub-tab content ---
        self.schematic_vbox = wx.BoxSizer(wx.VERTICAL)
        h_sch_top = wx.BoxSizer(wx.HORIZONTAL)
        self.btn_refresh_schematics = wx.Button(self.tab_export_schematic, label="Refresh Schematics")
        set_button_icon(self.btn_refresh_schematics, wx.ART_REDO)
        self.chk_master_schematics = wx.CheckBox(self.tab_export_schematic, label="Select All")
        h_sch_top.Add(self.btn_refresh_schematics, 0, wx.RIGHT, 8)
        h_sch_top.Add(self.chk_master_schematics, 0, wx.ALIGN_CENTER_VERTICAL)
        self.btn_open_schematic_folder = wx.Button(self.tab_export_schematic, label="Open Output Folder")
        set_button_icon(self.btn_open_schematic_folder, wx.ART_FOLDER_OPEN)
        h_sch_top.Add(self.btn_open_schematic_folder, 0, wx.LEFT, 8)
        self.schematic_vbox.Add(h_sch_top, 0, wx.ALL, 8)

        self.schematic_list = dv.DataViewListCtrl(
            self.tab_export_schematic,
            style=dv.DV_ROW_LINES | dv.DV_VERT_RULES
        )
        self.schematic_rows = []
        self.sch_col_include = self.schematic_list.AppendToggleColumn("Include", width=80)
        self.sch_col_include.SetAlignment(wx.ALIGN_CENTER)
        self.sch_col_name = self.schematic_list.AppendTextColumn("Schematic", width=420)
        self.schematic_vbox.Add(
            wx.StaticText(self.tab_export_schematic, label="Project Schematics:"),
            0,
            wx.LEFT | wx.RIGHT | wx.BOTTOM,
            8,
        )
        self.schematic_vbox.Add(
            self.schematic_list,
            1,
            wx.EXPAND | wx.LEFT | wx.RIGHT,
            8,
        )

        sch_actions_box = wx.StaticBoxSizer(wx.VERTICAL, self.tab_export_schematic, "Actions")
        sch_actions_row = wx.BoxSizer(wx.HORIZONTAL)
        sch_opts = wx.StaticBoxSizer(wx.VERTICAL, self.tab_export_schematic, "Export Options")
        h_sch_opts = wx.BoxSizer(wx.HORIZONTAL)
        self.rb_sch_format = wx.RadioBox(
            self.tab_export_schematic,
            label="Format",
            choices=["PDF", "SVG"],
            majorDimension=2,
            style=wx.RA_SPECIFY_COLS,
        )
        self.rb_sch_mode = wx.RadioBox(
            self.tab_export_schematic,
            label="Output",
            choices=["Single Files + Combined", "Single Files Only", "Combined Only"],
            majorDimension=1,
            style=wx.RA_SPECIFY_ROWS,
        )
        self.chk_sch_frame = wx.CheckBox(self.tab_export_schematic, label="Frame")
        self.chk_sch_frame.SetValue(True)
        self.rb_sch_mode.SetSelection(0)
        h_sch_opts.Add(self.rb_sch_format, 0, wx.RIGHT, 12)
        h_sch_opts.Add(self.rb_sch_mode, 0, wx.RIGHT, 12)
        h_sch_opts.Add(self.chk_sch_frame, 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 10)
        sch_opts.Add(h_sch_opts, 0, wx.ALL, 6)
        h_sch_actions = wx.BoxSizer(wx.HORIZONTAL)
        self.btn_export_schematics = wx.Button(self.tab_export_schematic, label="EXPORT SELECTED FILES")
        set_button_icon(self.btn_export_schematics, wx.ART_FILE_SAVE_AS)
        self.btn_export_schematics.SetMinSize((-1, 32))
        _set_bold_labels(self.btn_export_schematics)
        h_sch_actions.Add(self.btn_export_schematics, 0)
        sch_actions_row.Add(h_sch_actions, 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 12)
        sch_actions_row.Add(sch_opts, 1, wx.EXPAND)
        sch_actions_box.Add(sch_actions_row, 0, wx.EXPAND | wx.ALL, 6)
        _tint_actions_box(sch_actions_box, actions_tint)
        self.schematic_vbox.Add(sch_actions_box, 0, wx.EXPAND | wx.ALL, 8)
        self.rb_sch_format.Show(True)
        self.rb_sch_mode.Show(True)
        self.chk_sch_frame.Show(True)

        self.tab_export_schematic.SetSizer(self.schematic_vbox)
        self.btn_open_schematic_folder.Show(True)
        self.btn_export_schematics.Show(True)
        self.rb_sch_format.Show(True)
        self.rb_sch_mode.Show(True)
        self.chk_sch_frame.Show(True)
        self.tab_export_schematic.Layout()
        self.tab_export_schematic.Layout()

        # --- Export Gerber Layers sub-tab content ---
        self.layer_vbox = wx.BoxSizer(wx.VERTICAL)
        h_layer_top = wx.BoxSizer(wx.HORIZONTAL)
        self.btn_refresh_layers = wx.Button(self.tab_export_layers, label="Refresh Layers")
        set_button_icon(self.btn_refresh_layers, wx.ART_REDO)
        self.chk_master_layers = wx.CheckBox(self.tab_export_layers, label="Select All")
        self.btn_select_copper_layers = wx.Button(self.tab_export_layers, label="All Copper Layers")
        h_layer_top.Add(self.btn_refresh_layers, 0, wx.RIGHT, 8)
        h_layer_top.Add(self.chk_master_layers, 0, wx.ALIGN_CENTER_VERTICAL)
        h_layer_top.Add(self.btn_select_copper_layers, 0, wx.LEFT, 8)
        self.btn_open_layer_folder = wx.Button(self.tab_export_layers, label="Open Output Folder")
        set_button_icon(self.btn_open_layer_folder, wx.ART_FOLDER_OPEN)
        h_layer_top.Add(self.btn_open_layer_folder, 0, wx.LEFT, 8)
        self.layer_vbox.Add(h_layer_top, 0, wx.ALL, 8)

        self.layer_list = dv.DataViewListCtrl(
            self.tab_export_layers,
            style=dv.DV_ROW_LINES | dv.DV_VERT_RULES
        )
        self.layer_rows = []
        self.layer_col_include = self.layer_list.AppendToggleColumn("Include", width=80)
        self.layer_col_include.SetAlignment(wx.ALIGN_CENTER)
        self.layer_col_name = self.layer_list.AppendTextColumn("Layer", width=300)
        self.layer_vbox.Add(
            wx.StaticText(self.tab_export_layers, label="PCB Layers:"),
            0,
            wx.LEFT | wx.RIGHT | wx.BOTTOM,
            8,
        )
        self.layer_vbox.Add(
            self.layer_list,
            1,
            wx.EXPAND | wx.LEFT | wx.RIGHT,
            8,
        )

        layer_actions_box = wx.StaticBoxSizer(wx.VERTICAL, self.tab_export_layers, "Actions")
        layer_actions_row = wx.BoxSizer(wx.HORIZONTAL)
        layer_opts = wx.StaticBoxSizer(wx.VERTICAL, self.tab_export_layers, "Export Options")
        h_layer_opts = wx.BoxSizer(wx.HORIZONTAL)
        self.rb_layer_format = wx.RadioBox(
            self.tab_export_layers,
            label="Format",
            choices=["PDF", "SVG"],
            majorDimension=2,
            style=wx.RA_SPECIFY_COLS,
        )
        self.rb_layer_mode = wx.RadioBox(
            self.tab_export_layers,
            label="Output",
            choices=["Single Files + Combined", "Single Files Only", "Combined Only"],
            majorDimension=1,
            style=wx.RA_SPECIFY_ROWS,
        )
        self.chk_layer_frame = wx.CheckBox(self.tab_export_layers, label="Frame")
        self.chk_layer_frame.SetValue(True)
        self.rb_layer_mode.SetSelection(0)
        h_layer_opts.Add(self.rb_layer_format, 0, wx.RIGHT, 12)
        h_layer_opts.Add(self.rb_layer_mode, 0, wx.RIGHT, 12)
        h_layer_opts.Add(self.chk_layer_frame, 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 10)
        layer_opts.Add(h_layer_opts, 0, wx.ALL, 6)
        h_layer_actions = wx.BoxSizer(wx.HORIZONTAL)
        self.btn_export_layers = wx.Button(self.tab_export_layers, label="EXPORT SELECTED FILES")
        set_button_icon(self.btn_export_layers, wx.ART_FILE_SAVE_AS)
        self.btn_export_layers.SetMinSize((-1, 32))
        _set_bold_labels(self.btn_export_layers)
        h_layer_actions.Add(self.btn_export_layers, 0)
        layer_actions_row.Add(h_layer_actions, 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 12)
        layer_actions_row.Add(layer_opts, 1, wx.EXPAND)
        layer_actions_box.Add(layer_actions_row, 0, wx.EXPAND | wx.ALL, 6)
        _tint_actions_box(layer_actions_box, actions_tint)
        self.layer_vbox.Add(layer_actions_box, 0, wx.EXPAND | wx.ALL, 8)
        self.rb_layer_format.Show(True)
        self.rb_layer_mode.Show(True)
        self.chk_layer_frame.Show(True)

        self.tab_export_layers.SetSizer(self.layer_vbox)
        self.btn_open_layer_folder.Show(True)
        self.btn_export_layers.Show(True)
        self.rb_layer_format.Show(True)
        self.rb_layer_mode.Show(True)
        self.chk_layer_frame.Show(True)
        self.tab_export_layers.Layout()
        self.tab_export_layers.Layout()

    def _build_log_panel(self, panel, vbox):
        # --- Log output ---
        self.log_panel = wx.Panel(panel)
        log_box = wx.BoxSizer(wx.VERTICAL)
        log_header = wx.BoxSizer(wx.HORIZONTAL)
        log_header.Add(wx.StaticText(self.log_panel, label="Log:"), 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 6)
        self.btn_toggle_log = wx.Button(self.log_panel, label="Open Log Window")
        set_button_icon(self.btn_toggle_log, wx.ART_LIST_VIEW)
        log_header.Add(self.btn_toggle_log, 0)
        log_box.Add(log_header, 0, wx.BOTTOM, 4)

        self.log_ctrl = wx.TextCtrl(self.log_panel, style=wx.TE_MULTILINE | wx.TE_READONLY)
        self.log_ctrl.SetMinSize((-1, 120))  # keep compact on main window
        log_box.Add(self.log_ctrl, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, 8)
        self.log_panel.SetSizer(log_box)
        vbox.Add(self.log_panel, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, 8)

    def _build_footer(self, panel, vbox):
        # --- Footer ---
        footer_box = wx.BoxSizer(wx.HORIZONTAL)
        self.btn_author = wx.Button(panel, label="By: Ihysol (Tobias Gent)", style=wx.BU_EXACTFIT)
        self.btn_author.SetForegroundColour(wx.Colour(50, 50, 255))
        self.btn_author.SetBackgroundColour(panel.GetBackgroundColour())
        self.btn_author.SetCursor(wx.Cursor(wx.CURSOR_HAND))
        footer_box.Add(self.btn_author, 0, wx.RIGHT | wx.ALIGN_CENTER_VERTICAL, 10)
        self.btn_contributor = wx.Button(
            panel,
            label="Contributions: Darexsh by Daniel Sichler",
            style=wx.BU_EXACTFIT,
        )
        self.btn_contributor.SetForegroundColour(wx.Colour(50, 50, 255))
        self.btn_contributor.SetBackgroundColour(panel.GetBackgroundColour())
        self.btn_contributor.SetCursor(wx.Cursor(wx.CURSOR_HAND))
        footer_box.Add(
            self.btn_contributor,
            0,
            wx.RIGHT | wx.ALIGN_CENTER_VERTICAL,
            10,
        )
        self.btn_issues = wx.Button(panel, label="Report Bug / Suggest Feature", style=wx.BU_EXACTFIT)
        self.btn_issues.SetForegroundColour(wx.Colour(50, 50, 255))
        self.btn_issues.SetBackgroundColour(panel.GetBackgroundColour())
        self.btn_issues.SetCursor(wx.Cursor(wx.CURSOR_HAND))
        footer_box.Add(self.btn_issues, 0, wx.RIGHT | wx.ALIGN_CENTER_VERTICAL, 10)
        self.chk_show_log = wx.CheckBox(panel, label="Show log")
        self.lbl_version = wx.StaticText(panel, label=f"Version: {APP_VERSION}")
        footer_box.AddStretchSpacer(1)
        footer_box.Add(self.chk_show_log, 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 10)
        footer_box.Add(self.lbl_version, 0, wx.ALIGN_CENTER_VERTICAL)
        vbox.Add(footer_box, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, 8)

    def _load_ui_preferences(self):
        # Apply persisted log visibility
        cfg = load_config()
        show_log = cfg.get(SHOW_LOG_KEY, False)
        self.chk_show_log.SetValue(show_log)
        self._apply_log_visibility(show_log, save_pref=False)
        self._apply_export_config(cfg)

    def _bind_events(self):
        # --- Bind events ---
        self.Bind(wx.EVT_BUTTON, lambda e: self.open_url("https://github.com/Ihysol"), self.btn_author)
        self.Bind(
            wx.EVT_BUTTON,
            lambda e: self.open_url("https://github.com/Darexsh"),
            self.btn_contributor,
        )
        self.Bind(wx.EVT_BUTTON, lambda e: self.open_url("https://github.com/Ihysol/kicad-template"), self.btn_issues)
        self.Bind(wx.EVT_BUTTON, self.on_open_project, self.btn_open_project)
        self.Bind(wx.EVT_BUTTON, self.on_refresh_symbols, self.btn_refresh_symbols)
        self.symbol_list.Bind(dv.EVT_DATAVIEW_ITEM_VALUE_CHANGED, self.on_symbol_item_toggled)
        self.schematic_list.Bind(dv.EVT_DATAVIEW_ITEM_VALUE_CHANGED, self.on_schematic_item_toggled)
        self.layer_list.Bind(dv.EVT_DATAVIEW_ITEM_VALUE_CHANGED, self.on_layer_item_toggled)
        self.Bind(wx.EVT_CHECKBOX, self.on_use_symbol_name_toggled, self.chk_use_symbol_name)
        self.Bind(wx.EVT_CHECKBOX, self.on_toggle_show_log, self.chk_show_log)
        self.Bind(wx.EVT_BUTTON, self.on_delete_selected, self.btn_delete_selected)


        self.Bind(wx.EVT_CHECKBOX, self.on_master_symbols_toggle, self.chk_master_symbols)
        self.Bind(wx.EVT_CHECKBOX, self.on_master_schematics_toggle, self.chk_master_schematics)
        self.Bind(wx.EVT_CHECKBOX, self.on_master_layers_toggle, self.chk_master_layers)
        self.Bind(wx.EVT_BUTTON, self.on_select_copper_layers, self.btn_select_copper_layers)
        self.Bind(wx.EVT_BUTTON, self.on_export, self.btn_export)
        self.Bind(wx.EVT_BUTTON, self.on_open_output, self.btn_open_output)
        self.Bind(wx.EVT_BUTTON, self.on_select_zip_folder, self.btn_select)
        self.Bind(wx.EVT_BUTTON, self.on_open_folder, self.btn_open)
        self.Bind(wx.EVT_BUTTON, self.on_process, self.btn_process)
        self.Bind(wx.EVT_BUTTON, self.on_purge, self.btn_purge)
        self.Bind(wx.EVT_BUTTON, self.on_drc_update, self.btn_drc)
        self.Bind(wx.EVT_BUTTON, self.on_drc_edit, self.btn_drc_edit)
        self.Bind(wx.EVT_BUTTON, self.on_refresh_zips, self.btn_refresh_zips)
        self.Bind(wx.EVT_CHECKBOX, self.on_master_zip_toggle, self.chk_master_zip)
        self.notebook.Bind(wx.EVT_NOTEBOOK_PAGE_CHANGED, self.on_tab_changed)
        self.library_notebook.Bind(
            wx.EVT_NOTEBOOK_PAGE_CHANGED, self.on_library_tab_changed
        )
        self.Bind(wx.EVT_BUTTON, self.on_toggle_log, self.btn_toggle_log)
        self.Bind(wx.EVT_BUTTON, self.on_generate_board_images, self.btn_generate_board)
        self.Bind(wx.EVT_BUTTON, self.on_generate_custom_board_images, self.btn_render_custom)
        self.Bind(wx.EVT_BUTTON, self.on_save_board_images, self.btn_save_board)
        self.Bind(wx.EVT_BUTTON, self.on_open_board_output, self.btn_open_board_folder)
        self.Bind(wx.EVT_BUTTON, self.on_refresh_schematics, self.btn_refresh_schematics)
        self.Bind(wx.EVT_BUTTON, self.on_export_schematics, self.btn_export_schematics)
        self.Bind(wx.EVT_BUTTON, self.on_open_schematic_output, self.btn_open_schematic_folder)
        self.Bind(wx.EVT_BUTTON, self.on_refresh_layers, self.btn_refresh_layers)
        self.Bind(wx.EVT_BUTTON, self.on_export_layers, self.btn_export_layers)
        self.Bind(wx.EVT_BUTTON, self.on_open_layer_output, self.btn_open_layer_folder)
        self.Bind(wx.EVT_RADIOBOX, self.on_schematic_export_options_changed, self.rb_sch_format)
        self.Bind(wx.EVT_RADIOBOX, self.on_schematic_export_options_changed, self.rb_sch_mode)
        self.Bind(wx.EVT_CHECKBOX, self.on_schematic_export_options_changed, self.chk_sch_frame)
        self.Bind(wx.EVT_RADIOBOX, self.on_layer_export_options_changed, self.rb_layer_format)
        self.Bind(wx.EVT_RADIOBOX, self.on_layer_export_options_changed, self.rb_layer_mode)
        self.Bind(wx.EVT_CHECKBOX, self.on_layer_export_options_changed, self.chk_layer_frame)
        self.Bind(wx.EVT_RADIOBOX, self.on_preset_changed, self.preset_radio)
        self.Bind(wx.EVT_CHECKBOX, self.on_auto_border_toggled, self.chk_auto_border)
        self.Bind(wx.EVT_BUTTON, self.on_border_margin_dec, self.btn_border_margin_dec)
        self.Bind(wx.EVT_BUTTON, self.on_border_margin_inc, self.btn_border_margin_inc)
        self.Bind(wx.EVT_TEXT_ENTER, self.on_border_margin_commit, self.txt_border_margin)
        self.txt_border_margin.Bind(wx.EVT_KILL_FOCUS, self.on_border_margin_commit)
