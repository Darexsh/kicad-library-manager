"""MainFrameData methods for the main window."""

from .runtime import PROJECT_DIR, Path, list_project_symbols, scan_zip_folder, wx


class MainFrameDataMixin:
    def _make_status_icon(self, colour: wx.Colour, size=12):
        bmp = wx.Bitmap(size, size)
        dc = wx.MemoryDC(bmp)
        dc.SetBrush(wx.Brush(colour))
        dc.SetPen(wx.TRANSPARENT_PEN)
        dc.DrawRectangle(0, 0, size, size)
        dc.SelectObject(wx.NullBitmap)
        return bmp

    def _make_delete_icon(self, size=16):
        bmp = wx.ArtProvider.GetBitmap(wx.ART_DELETE, wx.ART_MENU, (size, size))
        if bmp and bmp.IsOk():
            return bmp
        return self._make_status_icon(wx.Colour(220, 50, 50), size=min(size, 12))

    def refresh_zip_list(self, rows=None):
        """Scan current folder and rebuild ZIP DataView list."""
        self.current_folder.mkdir(parents=True, exist_ok=True)
        self.current_folder_txt.SetLabel(f"Current Folder: {self.current_folder}")
        if rows is None:
            rows = scan_zip_folder(self.current_folder)
        self.zip_rows = rows

        model = self.zip_file_list.GetStore()
        model.DeleteAllItems()

        status_styles = {
            "NEW": (wx.Colour(0, 255, 0), "NEW"),
            "PARTIAL": (wx.Colour(255, 160, 0), "IN PROJECT"),
            "MISSING_SYMBOL": (wx.Colour(255, 80, 80), "Missing Symbol (cannot import)"),
            "MISSING_FOOTPRINT": (wx.Colour(255, 80, 80), "Missing Footprint (cannot import)"),
            "ERROR": (wx.Colour(255, 80, 80), "ERROR"),
            "NONE": (wx.Colour(180, 180, 180), "MISSING"),
        }
        export_status_styles = {
            "EXPORTED": (wx.Colour(0, 255, 0), "EXPORTED"),
            "NOT EXPORTED": (wx.Colour(255, 80, 80), "NOT EXPORTED"),
            "PARTIAL": (wx.Colour(255, 160, 0), "PARTIAL"),
            "UNKNOWN": (wx.Colour(180, 180, 180), "UNKNOWN"),
            "N/A": (wx.Colour(180, 180, 180), "N/A"),
        }
        for row in self.zip_rows:
            raw_status = row.get("status", "")
            colour, text = status_styles.get(raw_status, (wx.Colour(180, 180, 180), raw_status or "-"))
            is_disabled = raw_status in ("MISSING_SYMBOL", "MISSING_FOOTPRINT")
            icontext = wx.dataview.DataViewIconText(f" {text}", self._make_status_icon(colour))
            raw_export_status = row.get("export_status", "UNKNOWN")
            export_colour, export_text = export_status_styles.get(
                raw_export_status,
                (wx.Colour(180, 180, 180), raw_export_status or "UNKNOWN"),
            )
            export_icontext = wx.dataview.DataViewIconText(
                f" {export_text}", self._make_status_icon(export_colour)
            )
            model.AppendItem(
                [
                    not is_disabled and raw_status != "PARTIAL",
                    row.get("name", "unknown.zip"),
                    icontext,
                    export_icontext,
                    "double-click to purge and delete",
                ]
            )

        self.chk_master_zip.SetValue(False)
        self.chk_master_zip.SetLabel("Select All")
        has_archives = bool(self.zip_rows)
        self.zip_file_list.Show(has_archives)
        self.zip_empty_panel.Show(not has_archives)
        self.zip_list_panel.Layout()
        self.zip_file_list.Refresh()

    def refresh_symbol_list(self, symbols=None):
        if symbols is None:
            symbols = list_project_symbols()
        self.symbol_list.GetStore().DeleteAllItems()
        for sym in symbols:
            self.symbol_list.GetStore().AppendItem([False, sym])
        self.chk_master_symbols.SetValue(False)
        self.chk_master_symbols.SetLabel("Select All")
        has_symbols = bool(symbols)
        self.symbol_list.Show(has_symbols)
        self.symbol_empty_panel.Show(not has_symbols)
        self.symbol_list_panel.Layout()

    def refresh_schematic_list(self):
        self.schematic_list.GetStore().DeleteAllItems()
        self.schematic_rows = []
        schematics = self._list_project_schematics()
        for sch in schematics:
            rel = str(sch.relative_to(PROJECT_DIR)) if sch.is_absolute() else str(sch)
            self.schematic_list.GetStore().AppendItem([False, rel])
            self.schematic_rows.append({"path": sch})
        self.chk_master_schematics.SetValue(False)
        self.chk_master_schematics.SetLabel("Select All")

    def refresh_layer_list(self):
        self.layer_list.GetStore().DeleteAllItems()
        self.layer_rows = []
        pcb = self._find_project_pcb()
        layers = self._list_pcb_layers(pcb) if pcb else []
        for layer in layers:
            preselect = ".Cu" in layer
            self.layer_list.GetStore().AppendItem([preselect, layer])
            self.layer_rows.append({"layer": layer})
        model = self.layer_list.GetStore()
        total = model.GetCount()
        checked = sum(1 for i in range(total) if model.GetValueByRow(i, 0))
        all_checked = total > 0 and checked == total
        self.chk_master_layers.SetValue(all_checked)
        self.chk_master_layers.SetLabel("Deselect All" if all_checked else "Select All")

    def collect_selected_symbols_for_export(self):
        model = self.symbol_list.GetStore()
        return [model.GetValueByRow(i, 1) for i in range(model.GetCount()) if model.GetValueByRow(i, 0)]

    def collect_selected_schematics_for_export(self) -> list[Path]:
        model = self.schematic_list.GetStore()
        selected: list[Path] = []
        for i in range(model.GetCount()):
            if not model.GetValueByRow(i, 0):
                continue
            if i >= len(self.schematic_rows):
                continue
            entry = self.schematic_rows[i]
            if entry.get("path"):
                selected.append(entry["path"])
        return selected

    def collect_selected_layers_for_export(self) -> list[str]:
        model = self.layer_list.GetStore()
        selected: list[str] = []
        for i in range(model.GetCount()):
            if not model.GetValueByRow(i, 0):
                continue
            if i >= len(self.layer_rows):
                continue
            entry = self.layer_rows[i]
            if entry.get("layer"):
                selected.append(entry["layer"])
        return selected

    def _get_selected_zip_paths(self) -> list[Path]:
        model = self.zip_file_list.GetStore()
        selected: list[Path] = []
        for i in range(model.GetCount()):
            if not model.GetValueByRow(i, 0):
                continue
            if i >= len(self.zip_rows):
                continue
            entry = self.zip_rows[i]
            status = entry.get("status", "")
            if status in ("MISSING_SYMBOL", "MISSING_FOOTPRINT"):
                self.append_log(f"[WARN] Skipping {entry.get('name','?')}: missing required files.")
                continue
            path = entry.get("path")
            if path:
                selected.append(Path(path))
        if not selected:
            self.append_log("[WARN] No valid ZIPs selected for import (must contain both symbol + footprint).")
        return selected
