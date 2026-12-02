"""MainFrameEvents methods for the main window."""

from .runtime import (
    AUTO_BORDER_KEY,
    BORDER_MARGIN_KEY,
    KLM_DATA_DIR,
    LAYER_EXPORT_FORMAT_KEY,
    LAYER_EXPORT_FRAME_KEY,
    LAYER_EXPORT_MODE_KEY,
    Path,
    RENDER_PRESET_KEY,
    SCH_EXPORT_FORMAT_KEY,
    SCH_EXPORT_FRAME_KEY,
    SCH_EXPORT_MODE_KEY,
    USE_SYMBOLNAME_KEY,
    dv,
    get_project_drc_rules_path,
    load_config,
    open_folder_in_explorer,
    open_output_folder,
    os,
    save_config,
    show_message,
    shutil,
    subprocess,
    sys,
    threading,
    wx,
)


class MainFrameEventsMixin:
    def _apply_export_config(self, cfg):
        sch_fmt = (cfg.get(SCH_EXPORT_FORMAT_KEY, "pdf") or "pdf").lower()
        sch_mode = (cfg.get(SCH_EXPORT_MODE_KEY, "both") or "both").lower()
        sch_frame = bool(cfg.get(SCH_EXPORT_FRAME_KEY, True))
        sch_fmt_map = {"pdf": 0, "svg": 1}
        self.rb_sch_format.SetSelection(sch_fmt_map.get(sch_fmt, 0))
        self.rb_sch_mode.SetSelection({"both": 0, "single": 1, "combined": 2}.get(sch_mode, 0))
        self.chk_sch_frame.SetValue(sch_frame)

        layer_fmt = (cfg.get(LAYER_EXPORT_FORMAT_KEY, "svg") or "svg").lower()
        layer_mode = (cfg.get(LAYER_EXPORT_MODE_KEY, "both") or "both").lower()
        layer_frame = bool(cfg.get(LAYER_EXPORT_FRAME_KEY, True))
        layer_fmt_map = {"pdf": 0, "svg": 1}
        self.rb_layer_format.SetSelection(layer_fmt_map.get(layer_fmt, 1))
        self.rb_layer_mode.SetSelection({"both": 0, "single": 1, "combined": 2}.get(layer_mode, 0))
        self.chk_layer_frame.SetValue(layer_frame)

        self._update_export_option_state()

    def _update_export_option_state(self):
        pass

    def on_schematic_export_options_changed(self, event):
        self._update_export_option_state()
        cfg = load_config()
        cfg[SCH_EXPORT_FORMAT_KEY] = (self.rb_sch_format.GetStringSelection() or "PDF").lower()
        cfg[SCH_EXPORT_MODE_KEY] = {0: "both", 1: "single", 2: "combined"}.get(
            self.rb_sch_mode.GetSelection(), "both"
        )
        cfg[SCH_EXPORT_FRAME_KEY] = bool(self.chk_sch_frame.IsChecked())
        save_config(cfg)
        if event:
            event.Skip()

    def on_layer_export_options_changed(self, event):
        self._update_export_option_state()
        cfg = load_config()
        cfg[LAYER_EXPORT_FORMAT_KEY] = (self.rb_layer_format.GetStringSelection() or "SVG").lower()
        cfg[LAYER_EXPORT_MODE_KEY] = {0: "both", 1: "single", 2: "combined"}.get(
            self.rb_layer_mode.GetSelection(), "both"
        )
        cfg[LAYER_EXPORT_FRAME_KEY] = bool(self.chk_layer_frame.IsChecked())
        save_config(cfg)
        if event:
            event.Skip()

    def on_resize_zip_columns(self, event):
        """Keep ZIP list columns evenly split when resized."""
        event.Skip()
        total_width = self.zip_file_list.GetClientSize().width
        toggle_col_width = 80  # keep the first checkbox column fixed
        usable_width = max(total_width - toggle_col_width, 0)

        # Split remaining width equally among the 4 visible columns
        col_width = usable_width // 4
        self.zip_file_list.GetColumn(1).SetWidth(col_width)  # Archive Name
        self.zip_file_list.GetColumn(2).SetWidth(col_width)  # Status
        self.zip_file_list.GetColumn(3).SetWidth(col_width)  # Export Status
        self.zip_file_list.GetColumn(4).SetWidth(col_width)  # Delete

    def on_delete_selected(self, event):
        """Delete selected symbols (and linked footprints + 3D models)."""
        model = self.symbol_list.GetStore()
        total = model.GetCount()
        selected = [model.GetValueByRow(i, 1) for i in range(total) if model.GetValueByRow(i, 0)]

        if not selected:
            self.append_log("[WARN] No symbols selected for deletion.")
            return

        result = show_message(
            self,
            f"Delete {len(selected)} selected symbol(s) and their linked assets?",
            "Confirm Delete",
            wx.YES_NO | wx.NO_DEFAULT | wx.ICON_WARNING,
        )
        if result != wx.ID_YES:
            return
        self._start_delete_symbols(selected)

    def on_zip_delete_clicked(self, event):
        """Purge a ZIP's imported assets, then remove the archive itself."""
        item = event.GetItem()
        if not item.IsOk():
            return

        model = self.zip_file_list.GetStore()
        row = model.GetRow(item)
        if row < 0:
            return

        col = event.GetColumn()
        if col != 4:
            return

        if row >= len(self.zip_rows):
            return
        zip_path = Path(self.zip_rows[row].get("path", ""))

        result = show_message(
            self,
            f"Purge this archive's symbols, footprints, and 3D models from the project, "
            f"then delete '{zip_path.name}' from the input folder?",
            "Confirm Purge and Delete",
            wx.YES_NO | wx.NO_DEFAULT | wx.ICON_WARNING,
        )
        if result != wx.ID_YES:
            return

        self._start_zip_process(
            [zip_path],
            is_purge=True,
            use_symbol_name=self.chk_use_symbol_name.GetValue(),
            delete_archives=True,
        )

    def on_use_symbol_name_toggled(self, event):
        """Save preference to backend config."""
        value = self.chk_use_symbol_name.IsChecked()
        cfg = load_config()
        cfg[USE_SYMBOLNAME_KEY] = value
        save_config(cfg)
        state = "enabled" if value else "disabled"
        self.append_log(f"[INFO] 'Use symbol name as footprint/3D model' {state}.")

    def on_auto_border_toggled(self, event):
        """Persist auto-border setting for board image generation/reset."""
        value = self.chk_auto_border.IsChecked()
        cfg = load_config()
        cfg[AUTO_BORDER_KEY] = value
        save_config(cfg)
        state = "enabled" if value else "disabled"
        self.append_log(f"[INFO] Auto-border placement {state}.")

    def _set_border_margin_value(self, value: int):
        value = max(0, int(value))
        self.txt_border_margin.ChangeValue(str(value))
        cfg = load_config()
        cfg[BORDER_MARGIN_KEY] = value
        save_config(cfg)
        if self.chk_auto_border.IsChecked() and getattr(self, "_board_has_images", False):
            self._auto_crop_current_preview(self.active_side)

    def _get_border_margin_value(self) -> int:
        raw = self.txt_border_margin.GetValue().strip()
        if not raw.isdigit():
            return 0
        return max(0, int(raw))

    def on_border_margin_dec(self, event):
        self._set_border_margin_value(self._get_border_margin_value() - 10)

    def on_border_margin_inc(self, event):
        self._set_border_margin_value(self._get_border_margin_value() + 10)

    def on_border_margin_commit(self, event):
        if self.txt_border_margin.IsModified():
            self._set_border_margin_value(self._get_border_margin_value())
        event.Skip()

    def open_url(self, url):
        import webbrowser
        webbrowser.open_new_tab(url)

    def on_master_zip_toggle(self, event):
        """Select or deselect all checkboxes in the DataView list."""
        checked = self.chk_master_zip.IsChecked()
        model = self.zip_file_list.GetStore()
        total = model.GetCount()

        # Update all checkbox values
        for row in range(total):
            model.SetValueByRow(checked, row, 0)

        # Force the view to repaint (Windows quirk)
        self.zip_file_list.Refresh()

        # Update label
        self.chk_master_zip.SetLabel("Deselect All" if checked else "Select All")
        event.Skip()

    def on_zip_checkbox_changed(self, event):
        model = self.zip_file_list.GetStore()
        total = model.GetCount()
        checked = sum(1 for row in range(total) if model.GetValueByRow(row, 0))
        all_checked = checked == total and total > 0
        self.chk_master_zip.SetValue(all_checked)
        self.chk_master_zip.SetLabel("Deselect All" if all_checked else "Select All")
        if event:
            event.Skip()

    def on_symbol_item_toggled(self, event):
        model = self.symbol_list.GetStore()
        total = model.GetCount()
        checked = sum(1 for i in range(total) if model.GetValueByRow(i, 0))
        all_checked = checked == total and total > 0
        self.chk_master_symbols.SetValue(all_checked)
        self.chk_master_symbols.SetLabel("Deselect All" if all_checked else "Select All")
        if event:
            event.Skip()

    def on_refresh_symbols(self, event):
        self.refresh_symbol_list_async()

    def on_refresh_zips(self, event):
        self.refresh_zip_list_async()

    def on_master_symbols_toggle(self, event):
        checked = self.chk_master_symbols.IsChecked()
        model = self.symbol_list.GetStore()
        for i in range(model.GetCount()):
            model.SetValueByRow(checked, i, 0)
        self.symbol_list.Refresh()
        self.chk_master_symbols.SetLabel("Deselect All" if checked else "Select All")
        if event:
            event.Skip()

    def on_master_schematics_toggle(self, event):
        checked = self.chk_master_schematics.IsChecked()
        model = self.schematic_list.GetStore()
        for i in range(model.GetCount()):
            model.SetValueByRow(checked, i, 0)
        self.schematic_list.Refresh()
        self.chk_master_schematics.SetLabel("Deselect All" if checked else "Select All")
        if event:
            event.Skip()

    def on_master_layers_toggle(self, event):
        checked = self.chk_master_layers.IsChecked()
        model = self.layer_list.GetStore()
        for i in range(model.GetCount()):
            model.SetValueByRow(checked, i, 0)
        self.layer_list.Refresh()
        self.chk_master_layers.SetLabel("Deselect All" if checked else "Select All")
        if event:
            event.Skip()

    def _update_master_checkbox(self, checkbox: wx.CheckBox, list_ctrl: dv.DataViewListCtrl):
        model = list_ctrl.GetStore()
        total = model.GetCount()
        checked = sum(1 for i in range(total) if model.GetValueByRow(i, 0))
        all_checked = total > 0 and checked == total
        checkbox.SetValue(all_checked)
        checkbox.SetLabel("Deselect All" if all_checked else "Select All")

    def _set_list_checked(self, list_ctrl: dv.DataViewListCtrl, checked: bool):
        model = list_ctrl.GetStore()
        for i in range(model.GetCount()):
            model.SetValueByRow(checked, i, 0)
        list_ctrl.Refresh()

    def on_select_copper_layers(self, event):
        model = self.layer_list.GetStore()
        for i in range(model.GetCount()):
            layer = model.GetValueByRow(i, 1)
            model.SetValueByRow(".Cu" in str(layer), i, 0)
        self.layer_list.Refresh()
        self._update_master_checkbox(self.chk_master_layers, self.layer_list)
        if event:
            event.Skip()

    def on_schematic_item_toggled(self, event):
        model = self.schematic_list.GetStore()
        total = model.GetCount()
        checked = sum(1 for i in range(total) if model.GetValueByRow(i, 0))
        all_checked = checked == total and total > 0
        self.chk_master_schematics.SetValue(all_checked)
        self.chk_master_schematics.SetLabel("Deselect All" if all_checked else "Select All")
        if event:
            event.Skip()

    def on_layer_item_toggled(self, event):
        model = self.layer_list.GetStore()
        total = model.GetCount()
        checked = sum(1 for i in range(total) if model.GetValueByRow(i, 0))
        all_checked = checked == total and total > 0
        self.chk_master_layers.SetValue(all_checked)
        self.chk_master_layers.SetLabel("Deselect All" if all_checked else "Select All")
        if event:
            event.Skip()

    def on_refresh_schematics(self, event):
        if self._schematic_busy:
            return
        self.refresh_schematic_list()

    def on_refresh_layers(self, event):
        if self._layer_busy:
            return
        self.refresh_layer_list()

    def on_select_zip_folder(self, event):
        dlg = wx.DirDialog(
            self,
            "Select Folder Containing ZIP Archives",
            str(self.current_folder),
            style=wx.DD_DIR_MUST_EXIST,
        )
        if dlg.ShowModal() == wx.ID_OK:
            self.current_folder = Path(dlg.GetPath())
            self.refresh_zip_list_async()
        dlg.Destroy()

    def on_open_folder(self, event):
        open_folder_in_explorer(self.current_folder)

    def on_process(self, event):
        self.run_process_action(is_purge=False)

    def on_purge(self, event):
        self.run_process_action(is_purge=True)

    def on_export(self, event):
        selected_symbols = self.collect_selected_symbols_for_export()
        if not selected_symbols:
            self.append_log("[WARN] No symbols selected for export.")
            return
        self._start_export_symbols(selected_symbols)

    def on_export_schematics(self, event):
        selected = self.collect_selected_schematics_for_export()
        if not selected:
            self.append_log("[WARN] No schematics selected for export.")
            return
        self._start_export_schematics(selected)

    def on_open_schematic_output(self, event):
        export_dir = getattr(self, "_last_schematic_export_dir", None) or (KLM_DATA_DIR / "images" / "schematic_images")
        try:
            export_dir.mkdir(parents=True, exist_ok=True)
            open_folder_in_explorer(export_dir)
        except Exception as e:
            self.append_log(f"[ERROR] Could not open schematic output folder: {e}")

    def on_export_layers(self, event):
        selected = self.collect_selected_layers_for_export()
        if not selected:
            self.append_log("[WARN] No layers selected for export.")
            return
        self._start_export_layers(selected)

    def on_open_layer_output(self, event):
        export_dir = getattr(self, "_last_layer_export_dir", None) or (KLM_DATA_DIR / "images" / "gerber_images")
        try:
            export_dir.mkdir(parents=True, exist_ok=True)
            open_folder_in_explorer(export_dir)
        except Exception as e:
            self.append_log(f"[ERROR] Could not open layer output folder: {e}")

    def on_open_board_output(self, event):
        export_dir = KLM_DATA_DIR / "images"
        try:
            export_dir.mkdir(parents=True, exist_ok=True)
            open_folder_in_explorer(export_dir)
        except Exception as e:
            self.append_log(f"[ERROR] Could not open board image output folder: {e}")

    def on_open_output(self, event):
        open_output_folder()

    def on_drc_update(self, event):
        rules_path = get_project_drc_rules_path()
        if rules_path.exists():
            result = show_message(
                self,
                f"Replace the current DRC rules file?\n\n{rules_path}\n\nAny custom edits in this file will be overwritten by the layer-count template.",
                "Replace Project DRC Rules?",
                wx.YES_NO | wx.ICON_WARNING,
            )
            if result != wx.ID_YES:
                return
        self._start_drc_update()

    def on_drc_edit(self, event):
        rules_path = get_project_drc_rules_path()
        if not rules_path.is_file():
            show_message(
                self,
                "This project does not have a DRC rules file yet. Use UPDATE DRC RULES to create one, then edit it here.",
                "DRC Rules Not Found",
                wx.OK | wx.ICON_INFORMATION,
            )
            return

        try:
            original_text = rules_path.read_text(encoding="utf-8-sig")
        except Exception as exc:
            show_message(
                self,
                f"Could not read the project DRC rules file:\n{exc}",
                "DRC Rules Error",
                wx.OK | wx.ICON_ERROR,
            )
            return

        dialog = wx.Dialog(
            self,
            title="Edit Project DRC Rules",
            style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER,
        )
        layout = wx.BoxSizer(wx.VERTICAL)
        file_label = wx.StaticText(dialog, label=f"File: {rules_path}")
        file_label.Wrap(880)
        layout.Add(file_label, 0, wx.EXPAND | wx.ALL, 8)

        editor = wx.TextCtrl(
            dialog,
            value=original_text,
            style=wx.TE_MULTILINE | wx.HSCROLL | wx.TE_DONTWRAP,
        )
        editor.SetFont(
            wx.Font(
                10,
                wx.FONTFAMILY_TELETYPE,
                wx.FONTSTYLE_NORMAL,
                wx.FONTWEIGHT_NORMAL,
            )
        )
        layout.Add(editor, 1, wx.EXPAND | wx.LEFT | wx.RIGHT, 8)

        note = wx.StaticText(
            dialog,
            label="Save writes directly to this project's .kicad_dru file. UPDATE DRC RULES will replace these edits with a template.",
        )
        note.Wrap(880)
        layout.Add(note, 0, wx.EXPAND | wx.ALL, 8)

        buttons = wx.BoxSizer(wx.HORIZONTAL)
        buttons.AddStretchSpacer(1)
        save_button = wx.Button(dialog, label="Save")
        cancel_button = wx.Button(dialog, id=wx.ID_CANCEL, label="Cancel")
        buttons.Add(save_button, 0, wx.RIGHT, 8)
        buttons.Add(cancel_button, 0)
        layout.Add(buttons, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, 8)
        dialog.SetSizer(layout)
        dialog.SetSize((920, 720))
        dialog.CentreOnParent()

        def save_rules() -> bool:
            try:
                rules_path.write_text(editor.GetValue(), encoding="utf-8")
            except Exception as exc:
                show_message(
                    dialog,
                    f"Could not save the project DRC rules file:\n{exc}",
                    "DRC Rules Error",
                    wx.OK | wx.ICON_ERROR,
                )
                return False
            self.append_log(f"[OK] Saved project DRC rules: {rules_path.name}")
            return True

        def confirm_close() -> bool:
            if editor.GetValue() == original_text:
                return True
            result = show_message(
                dialog,
                "Save your DRC rule changes before closing?",
                "Unsaved DRC Changes",
                wx.YES_NO | wx.CANCEL | wx.ICON_QUESTION,
            )
            if result == wx.ID_YES:
                return save_rules()
            return result == wx.ID_NO

        def on_save(event):
            if save_rules():
                dialog.EndModal(wx.ID_OK)

        def on_cancel(event):
            if confirm_close():
                dialog.EndModal(wx.ID_CANCEL)

        def on_dialog_close(event):
            if confirm_close():
                event.Skip()
            else:
                event.Veto()

        save_button.Bind(wx.EVT_BUTTON, on_save)
        cancel_button.Bind(wx.EVT_BUTTON, on_cancel)
        dialog.Bind(wx.EVT_CLOSE, on_dialog_close)
        dialog.ShowModal()
        dialog.Destroy()

    def on_tab_changed(self, event):
        """Automatically refresh the correct list when switching tabs."""
        if event.GetEventObject() is not self.notebook:
            event.Skip()
            return

        new_sel = self.notebook.GetSelection()
        if hasattr(self, "_last_tab") and new_sel == self._last_tab:
            event.Skip()
            return
        self._last_tab = new_sel
        sel = self.notebook.GetSelection()
        tab_label = self.notebook.GetPageText(sel)

        if "Import / Export" in tab_label:
            self._refresh_active_library_tab()

        elif "DRC" in tab_label:
            self.append_log("[INFO] DRC Manager ready.")

        elif "Generate Images from PCB" in tab_label:
            self.append_log("[INFO] Generate Images from PCB ready.")
            self._refresh_active_board_subtab()

        elif "mouser" in tab_label.lower():
            self.append_log("[INFO] Mouser Auto Order ready.")
        elif "easyeda" in tab_label.lower():
            self.append_log("[INFO] EasyEDA component import ready.")
        event.Skip()

    def on_library_tab_changed(self, event):
        """Refresh the import or export list when switching inner tabs."""
        self._refresh_active_library_tab()
        event.Skip()

    def _refresh_active_library_tab(self):
        selection = self.library_notebook.GetSelection()
        if selection != wx.NOT_FOUND:
            tab_label = self.library_notebook.GetPageText(selection)
            if "Import ZIP" in tab_label:
                self.refresh_zip_list_async()
            elif "Export Project" in tab_label:
                self.refresh_symbol_list_async()

    def on_board_tab_changed(self, event):
        self._refresh_active_board_subtab()
        event.Skip()

    def on_preset_changed(self, event):
        idx = self.preset_radio.GetSelection()
        presets = {
            0: (1280, 720),
            1: (1920, 1080),
            2: (2560, 1440),
            3: (3840, 2160),
        }
        if idx in presets:
            w, h = presets[idx]
            self._set_render_preset(w, h)
        cfg = load_config()
        cfg[RENDER_PRESET_KEY] = idx
        save_config(cfg)

    def on_generate_custom_board_images(self, event):
        """Crop existing generated images using the current crop frame."""
        if getattr(self, "_board_busy", False):
            return
        self._set_board_busy(True)

        def worker():
            log = self._log_ui
            top = getattr(self, "last_top_image_path", None) or getattr(self, "base_top_image_path", None)
            bottom = getattr(self, "last_bottom_image_path", None) or getattr(self, "base_bottom_image_path", None)
            if not top or not bottom or not Path(top).exists() or not Path(bottom).exists():
                log("[ERROR] No generated PNGs available to crop. Click 'Generate Board Images' first.")
                wx.CallAfter(self._set_board_busy, False)
                return

            wx.CallAfter(self.board_image_panel_top.set_loading, True, "Cropping...", 0)
            wx.CallAfter(self.board_image_panel_bottom.set_loading, True, "Cropping...", 0)

            top_path = Path(top)
            bottom_path = Path(bottom)
            cropped_top = self._apply_crop_to_png(
                top_path,
                top_path.with_name(f"{top_path.stem}_crop{top_path.suffix}"),
                True,
                log_fn=log,
            )
            cropped_bottom = self._apply_crop_to_png(
                bottom_path,
                bottom_path.with_name(f"{bottom_path.stem}_crop{bottom_path.suffix}"),
                True,
                log_fn=log,
            )
            if not cropped_top or not cropped_bottom:
                wx.CallAfter(self.board_image_panel_top.set_loading, False)
                wx.CallAfter(self.board_image_panel_bottom.set_loading, False)
                wx.CallAfter(self._set_board_busy, False)
                return

            wx.CallAfter(self._load_and_set_board_images, str(cropped_top), str(cropped_bottom))
            wx.CallAfter(self.board_image_panel_top.set_loading, True, "Cropping...", 100)
            wx.CallAfter(self.board_image_panel_bottom.set_loading, True, "Cropping...", 100)
            wx.CallAfter(self.board_image_panel_top.set_loading, False)
            wx.CallAfter(self.board_image_panel_bottom.set_loading, False)
            log("[OK] Cropped previews updated.")
            wx.CallAfter(self._set_crop, (0, 100, 0, 100))
            wx.CallAfter(self._set_board_busy, False)

        threading.Thread(target=worker, daemon=True).start()

    def on_generate_board_images(self, event):
        """Generate top/bottom board images via kicad-cli (full size, no crop)."""
        if getattr(self, "_board_busy", False):
            return
        self._set_board_busy(True)
        threading.Thread(
            target=self._render_board_images,
            args=((2560, 1440), (2560, 1440), False),
            daemon=True,
        ).start()

    def on_save_board_images(self, event):
        """Save last generated images as board_preview_top/bottom.png."""
        top = getattr(self, "last_top_image_path", None)
        bottom = getattr(self, "last_bottom_image_path", None)
        if not top or not bottom or not Path(top).exists() or not Path(bottom).exists():
            self.append_log("[ERROR] No generated PNGs available to save.")
            return

        dst_dir = KLM_DATA_DIR / "images"
        dst_dir.mkdir(parents=True, exist_ok=True)
        dst_top = dst_dir / "board_preview_top.png"
        dst_bottom = dst_dir / "board_preview_bottom.png"
        try:
            shutil.copy2(top, dst_top)
            shutil.copy2(bottom, dst_bottom)
        except Exception as e:
            self.append_log(f"[ERROR] Failed to save previews: {e}")
            return
        self.append_log(f"[OK] Saved previews: {dst_top.name}, {dst_bottom.name}")

    def on_toggle_log(self, event):
        """Open or focus a separate log window without resizing main layout."""
        if self.log_popup and self.log_popup.IsShown():
            self.log_popup.Raise()
            self.log_popup.Restore()
            return

        dlg = wx.Frame(self, title="Log", size=(900, 500))
        panel = wx.Panel(dlg)
        sizer = wx.BoxSizer(wx.VERTICAL)
        ctrl = wx.TextCtrl(panel, style=wx.TE_MULTILINE | wx.TE_READONLY)
        ctrl.SetValue(self.log_ctrl.GetValue())
        sizer.Add(ctrl, 1, wx.EXPAND | wx.ALL, 5)
        panel.SetSizer(sizer)
        dlg.Centre()

        def on_close(evt):
            self.log_popup = None
            self.log_popup_ctrl = None
            evt.Skip()

        dlg.Bind(wx.EVT_CLOSE, on_close)
        self.log_popup = dlg
        self.log_popup_ctrl = ctrl
        dlg.Show()

    def on_toggle_show_log(self, event):
        """Handle 'Show log' checkbox toggling."""
        show = self.chk_show_log.IsChecked()
        self._apply_log_visibility(show)

    def on_open_project(self, event):
        """Open the KiCad project file with the default application."""
        if not self.project_file or not self.project_file.exists():
            self.append_log("[ERROR] No .kicad_pro file found to open.")
            return
        try:
            if os.name == "nt":
                os.startfile(str(self.project_file))
            elif sys.platform == "darwin":
                subprocess.Popen(["open", str(self.project_file)])
            else:
                subprocess.Popen(["xdg-open", str(self.project_file)])
            self.append_log(f"[OK] Opening project: {self.project_file.name}")
        except Exception as e:
            self.append_log(f"[ERROR] Could not open project: {e}")

    def run_process_action(self, *, is_purge: bool):
        active_files = self._get_selected_zip_paths()
        if not active_files:
            return

        use_symbolname_as_ref = self.chk_use_symbol_name.GetValue()
        self._start_zip_process(
            active_files,
            is_purge=is_purge,
            use_symbol_name=use_symbolname_as_ref,
        )
