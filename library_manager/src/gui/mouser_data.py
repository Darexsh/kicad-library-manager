"""MouserData behavior for the Mouser tab."""

from .runtime import dv, os, show_message, wx


class MouserDataMixin:
    def _apply_bom_data(self, data):
        """
        Apply parsed BOM data to UI (choices + DataView).
        """
        try:
            headers = list(data.keys())
            if "Reference" not in headers or "Qty" not in headers:
                self.log("[ERROR] BOM missing required columns (Reference/Qty).")
                return

            choices = [h for h in headers if h not in ("Reference", "Qty")]
            if not choices:
                choices = [self.mouser.CSV_MOUSER_COLUMN_NAME]
            current_mnr = self.choice_mnr.GetValue()
            self.choice_mnr.Clear()
            self.choice_mnr.AppendItems(choices)
            default_idx = 0
            if self.mouser.CSV_MOUSER_COLUMN_NAME in choices:
                default_idx = choices.index(self.mouser.CSV_MOUSER_COLUMN_NAME)
            elif "Value" in choices:
                default_idx = choices.index("Value")
            if current_mnr in choices:
                self.choice_mnr.SetStringSelection(current_mnr)
            else:
                self.choice_mnr.SetSelection(default_idx)

            group_choices = ["(none)"] + [h for h in headers if h not in ("Reference", "Qty")]
            current_group = self.choice_group.GetValue()
            self.choice_group.Clear()
            self.choice_group.AppendItems(group_choices)
            if current_group in group_choices:
                self.choice_group.SetStringSelection(current_group)
            elif "Value" in group_choices:
                self.choice_group.SetStringSelection("Value")
            else:
                self.choice_group.SetStringSelection("(none)")

            self.multiplier.SetValue(5)

            self.current_data_array = data
            self._final_overrides.clear()

            self.dv.GetStore().DeleteAllItems()
            mnr_col = self.choice_mnr.GetValue() or choices[0]
            self.col_mnr.SetTitle(mnr_col)
            refs = data.get("Reference", [])
            mnrs = data.get(mnr_col, [""] * len(refs))
            qtys = data.get("Qty", [""] * len(refs))
            for ref, mnr, qty in zip(refs, mnrs, qtys):
                final_qty = self._compute_final_qty(qty, "0")
                self.dv.GetStore().AppendItem([True, str(ref), str(mnr), str(qty), "0", str(final_qty)])
            for row in range(self.dv.GetStore().GetCount()):
                self._enforce_final_qty_selection(row)
                self._update_extra_qty_style(row)

            if len(refs) == 0:
                self.log("[WARN] BOM contains no parts.")
            else:
                self.log(f"[OK] Loaded {len(refs)} BOM rows.")
            self._update_master_mouser_state()
            self._update_empty_state()
        except Exception as e:
            self.log(f"[ERROR] Failed to apply BOM data: {e}")

    def on_mnr_changed(self, evt):
        """Update DataView column when user selects a different MNR column."""
        if not self.current_data_array:
            return

        mnr_col = self.choice_mnr.GetValue()
        self.col_mnr.SetTitle(mnr_col)
        
        store = self.dv.GetStore()
        store.DeleteAllItems()
        self._final_overrides.clear()

        refs = self.current_data_array.get("Reference", [])
        mnrs = self.current_data_array.get(mnr_col, [""] * len(refs))
        qtys = self.current_data_array.get("Qty", [""] * len(refs))

        for ref, mnr, qty in zip(refs, mnrs, qtys):
            final_qty = self._compute_final_qty(qty, "0")
            store.AppendItem([True, str(ref), str(mnr), str(qty), "0", str(final_qty)])
        for row in range(store.GetCount()):
            self._enforce_final_qty_selection(row)
            wx.CallAfter(self._update_extra_qty_style, row)
        self._update_master_mouser_state()
        self._update_empty_state()

    def _get_group_by_field(self) -> str | None:
        value = self.choice_group.GetValue().strip() if self.choice_group else ""
        if not value or value.lower() == "(none)":
            return None
        return value

    def on_group_changed(self, evt):
        """Re-parse BOM using the selected grouping column."""
        if not self.current_bom_file:
            return
        self._start_bom_parse(self.current_bom_file)

    def _update_master_mouser_state(self):
        """Sync master checkbox label/value based on current rows."""
        store = self.dv.GetStore()
        total = store.GetCount()
        checked = sum(1 for row in range(total) if store.GetValueByRow(row, 0))
        all_checked = total > 0 and checked == total
        self.chk_master_mouser.SetValue(all_checked)
        self.chk_master_mouser.SetLabel("Deselect All" if all_checked else "Select All")

    def on_master_mouser_toggle(self, event):
        """Select or deselect all BOM rows."""
        checked = self.chk_master_mouser.IsChecked()
        store = self.dv.GetStore()
        for row in range(store.GetCount()):
            store.SetValueByRow(checked, row, 0)
        self.dv.Refresh()
        self.chk_master_mouser.SetLabel("Deselect All" if checked else "Select All")
        if event:
            event.Skip()

    def on_dv_value_changed(self, event):
        """Handle DataView value changes (include toggle + qty edits)."""
        if self._suppress_qty_sync:
            if event:
                event.Skip()
            return
        try:
            col = event.GetColumn()
        except Exception:
            col = None
        try:
            item = event.GetItem()
        except Exception:
            item = None
        row = self.dv.ItemToRow(item) if item else None
        if col == self.COL_INCLUDE:
            if row is not None:
                store = self.dv.GetStore()
                try:
                    include_now = bool(store.GetValueByRow(row, self.COL_INCLUDE))
                except Exception:
                    include_now = False
                if include_now:
                    base_qty = store.GetValueByRow(row, self.COL_QTY)
                    try:
                        base = int(str(base_qty).strip())
                    except Exception:
                        base = 0
                    try:
                        mult = int(self.multiplier.GetValue() or 1)
                    except Exception:
                        mult = 1
                    final_val = max(0, base * mult)
                    try:
                        current_final = int(str(store.GetValueByRow(row, self.COL_FINAL)).strip())
                    except Exception:
                        current_final = 0
                    if current_final <= 0 and final_val > 0:
                        self._suppress_qty_sync = True
                        store.SetValueByRow(str(final_val), row, self.COL_FINAL)
                        store.SetValueByRow("0", row, self.COL_EXTRA)
                        self._suppress_qty_sync = False
                        wx.CallAfter(self._update_extra_qty_style, row)
            self._update_master_mouser_state()
        elif col == self.COL_FINAL and row is not None:
            store = self.dv.GetStore()
            base_qty = store.GetValueByRow(row, self.COL_QTY)
            final_qty = store.GetValueByRow(row, self.COL_FINAL)
            try:
                base = int(str(base_qty).strip())
            except Exception:
                base = 0
            try:
                final_val = int(str(final_qty).strip())
            except Exception:
                final_val = 0
            if final_val < 0:
                final_val = 0
                self._suppress_qty_sync = True
                store.SetValueByRow(str(final_val), row, self.COL_FINAL)
                self._suppress_qty_sync = False
            try:
                mult = int(self.multiplier.GetValue() or 1)
            except Exception:
                mult = 1
            extra_val = final_val - (base * mult)
            self._suppress_qty_sync = True
            store.SetValueByRow(str(extra_val), row, self.COL_EXTRA)
            self._suppress_qty_sync = False
            self._enforce_final_qty_selection(row)
            wx.CallAfter(self._update_extra_qty_style, row)
        elif col == self.COL_EXTRA and row is not None:
            store = self.dv.GetStore()
            base_qty = store.GetValueByRow(row, self.COL_QTY)
            extra_qty = store.GetValueByRow(row, self.COL_EXTRA)
            self._suppress_qty_sync = True
            store.SetValueByRow(str(self._compute_final_qty(base_qty, extra_qty)), row, self.COL_FINAL)
            self._suppress_qty_sync = False
            self._enforce_final_qty_selection(row)
            wx.CallAfter(self._update_extra_qty_style, row)
        if event:
            event.Skip()

    def _compute_final_qty(self, base_qty, extra_qty):
        try:
            base = int(str(base_qty).strip())
        except Exception:
            base = 0
        try:
            extra = int(str(extra_qty).strip())
        except Exception:
            extra = 0
        try:
            mult = int(self.multiplier.GetValue() or 1)
        except Exception:
            mult = 1
        return max(0, base * mult + extra)

    def _enforce_final_qty_selection(self, row):
        store = self.dv.GetStore()
        try:
            final_val = int(str(store.GetValueByRow(row, self.COL_FINAL)).strip())
        except Exception:
            final_val = 0
        if final_val <= 0:
            try:
                currently_checked = bool(store.GetValueByRow(row, self.COL_INCLUDE))
            except Exception:
                currently_checked = False
            store.SetValueByRow(False, row, self.COL_INCLUDE)
            if currently_checked:
                self._update_master_mouser_state()

    def _update_extra_qty_style(self, row):
        store = self.dv.GetStore()
        try:
            extra_val = int(str(store.GetValueByRow(row, self.COL_EXTRA)).strip())
        except Exception:
            extra_val = 0
        was_negative = row in self._negative_extra_rows
        is_negative = extra_val < 0
        try:
            attr = dv.DataViewItemAttr()
            if is_negative:
                attr.SetColour(wx.Colour(200, 0, 0))
                attr.SetBackgroundColour(wx.Colour(255, 230, 230))
            else:
                attr.SetColour(wx.NullColour)
                attr.SetBackgroundColour(wx.NullColour)
            if hasattr(store, "SetAttrByRow"):
                store.SetAttrByRow(row, self.COL_EXTRA, attr)
            elif hasattr(store, "SetAttr"):
                store.SetAttr(row, self.COL_EXTRA, attr)
            elif hasattr(self.dv, "SetAttr"):
                self.dv.SetAttr(row, self.COL_EXTRA, attr)
            try:
                self.dv.RefreshRow(row)
            except Exception:
                self.dv.Refresh()
        except Exception:
            return
        if is_negative and not was_negative:
            try:
                ref = store.GetValueByRow(row, self.COL_REF)
            except Exception:
                ref = ""
            self._negative_extra_rows.add(row)
            self.log(f"[ERROR] Negative Extra Qty for {ref or 'row ' + str(row)}: {extra_val}")
        elif not is_negative and was_negative:
            self._negative_extra_rows.discard(row)

    def on_multiplier_changed(self, event):
        """Recalculate final qty for rows that are not manually overridden."""
        store = self.dv.GetStore()
        total = store.GetCount()
        self._suppress_qty_sync = True
        for row in range(total):
            base_qty = store.GetValueByRow(row, self.COL_QTY)
            extra_qty = store.GetValueByRow(row, self.COL_EXTRA)
            store.SetValueByRow(str(self._compute_final_qty(base_qty, extra_qty)), row, self.COL_FINAL)
            self._enforce_final_qty_selection(row)
        self._suppress_qty_sync = False
        if event:
            event.Skip()

    def on_bom_cell_edited(self, event):
        """Track manual overrides and recompute final qty when extra qty changes."""
        if self._suppress_qty_sync:
            if event:
                event.Skip()
            return
        try:
            item = event.GetItem()
        except Exception:
            item = None
        row = self.dv.ItemToRow(item) if item else None
        col = event.GetColumn()
        store = self.dv.GetStore()
        if row is None:
            if event:
                event.Skip()
            return
        if col == self.COL_FINAL:
            base_qty = store.GetValueByRow(row, self.COL_QTY)
            final_qty = store.GetValueByRow(row, self.COL_FINAL)
            try:
                base = int(str(base_qty).strip())
            except Exception:
                base = 0
            try:
                final_val = int(str(final_qty).strip())
            except Exception:
                final_val = 0
            if final_val < 0:
                final_val = 0
                self._suppress_qty_sync = True
                store.SetValueByRow(str(final_val), row, self.COL_FINAL)
                self._suppress_qty_sync = False
            try:
                mult = int(self.multiplier.GetValue() or 1)
            except Exception:
                mult = 1
            extra_val = final_val - (base * mult)
            self._suppress_qty_sync = True
            store.SetValueByRow(str(extra_val), row, self.COL_EXTRA)
            self._suppress_qty_sync = False
            self._enforce_final_qty_selection(row)
            wx.CallAfter(self._update_extra_qty_style, row)
        elif col == self.COL_EXTRA:
            base_qty = store.GetValueByRow(row, self.COL_QTY)
            extra_qty = store.GetValueByRow(row, self.COL_EXTRA)
            self._suppress_qty_sync = True
            store.SetValueByRow(str(self._compute_final_qty(base_qty, extra_qty)), row, self.COL_FINAL)
            self._suppress_qty_sync = False
            self._enforce_final_qty_selection(row)
            self._update_extra_qty_style(row)
        if event:
            event.Skip()

    def on_dv_left_down(self, event):
        """Start editing editable qty fields on single click."""
        pos = event.GetPosition()
        hit = self.dv.HitTest(pos)
        item = None
        col = None
        if isinstance(hit, tuple):
            if len(hit) >= 1:
                item = hit[0]
            if len(hit) >= 2:
                col = hit[1]
        if item and col in (self.COL_EXTRA, self.COL_FINAL):
            self._pending_edit = (item, col)
            event.Skip()
            wx.CallAfter(self._begin_pending_edit)
            return
        event.Skip()

    def _begin_pending_edit(self):
        if not self._pending_edit:
            return
        item, col = self._pending_edit
        self._pending_edit = None
        try:
            self.dv.EditItem(item, col)
        except Exception:
            pass

    def collect_selected_for_order(self):
        """
        Collect checked DataView rows for ordering.
        Returns a dict compatible with MouserOrderClient.
        """
        store = self.dv.GetStore()
        refs, mnrs, qtys = [], [], []
        extras = []
        col_mnr_name = self.choice_mnr.GetValue() or self.mouser.CSV_MOUSER_COLUMN_NAME
        for row in range(store.GetCount()):
            include_flag = store.GetValueByRow(row, 0)
            if not include_flag:
                continue
            refs.append(store.GetValueByRow(row, 1))
            mnrs.append(store.GetValueByRow(row, 2))
            base_qty = store.GetValueByRow(row, self.COL_QTY)
            extra_qty = store.GetValueByRow(row, self.COL_EXTRA)
            final_qty = store.GetValueByRow(row, self.COL_FINAL)
            try:
                final_val = int(str(final_qty).strip())
            except Exception:
                final_val = self._compute_final_qty(base_qty, extra_qty)
            if final_val <= 0:
                continue
            qtys.append(str(final_val))
            extras.append("0")
        return {
            "Reference": refs,
            col_mnr_name: mnrs,
            "MNR_Column_Name": col_mnr_name,
            "Qty": qtys,
            "ExtraQty": extras,
            "Multiplier": 1,
        }

    def on_submit_order(self, evt):
        """Submit selected BOM items to Mouser cart using a background process."""
        api_key_name = self.mouser.ENVIRONMENT_VARIABLE_API_KEY_NAME
        if not os.environ.get(api_key_name, "").strip():
            show_message(
                self,
                f"{api_key_name} is not set.\n\n"
                "Set it as an environment variable available to KiCad, then close and reopen KiCad.\n"
                "On Windows, a User variable is sufficient; it does not need to be System-wide.\n\n"
                "You can still generate or load BOMs without the API key.",
                "Mouser API key required",
                wx.OK | wx.ICON_WARNING,
            )
            self.log(f"[WARN] {api_key_name} is not set. Cart submission was not started.")
            return

        if not self.current_data_array:
            self.log("[WARN] No BOM loaded.")
            return

        data_for_order = self.collect_selected_for_order()
        if not data_for_order["Reference"]:
            self.log("[WARN] No items selected for ordering.")
            return

        self._start_submit_order(data_for_order)
