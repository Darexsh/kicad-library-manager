"""MouserWorkflow behavior for the Mouser tab."""

from .runtime import (
    PROJECT_DIR,
    Path,
    _find_kicad_cli_path,
    _generate_bom_worker,
    _make_queue,
    _parse_bom_worker,
    _start_worker,
    _submit_order_worker,
    csv,
    wx,
)


class MouserWorkflowMixin:
    def log(self, text):
        """Log to panel and optionally forward to main logger."""
        if self.log_callback:
            try:
                self.log_callback(text)
            except Exception:
                pass

    def _log_ui(self, text: str):
        wx.CallAfter(self.log, text)

    def _update_empty_state(self):
        has_rows = self.dv.GetStore().GetCount() > 0
        self.dv.Show(has_rows)
        self.empty_state_panel.Show(not has_rows)
        if not has_rows:
            if self.current_data_array is None:
                self.empty_state_label.SetLabel(
                    "No BOM loaded.\nGenerate a project BOM or open a BOM CSV."
                )
            else:
                self.empty_state_label.SetLabel("This BOM contains no components.")
        self.bom_table_panel.Layout()

    def _set_mouser_busy(self, busy: bool):
        self._mouser_busy = busy
        controls = [
            self.btn_generate_bom,
            self.btn_open_bom,
            self.btn_submit,
            self.choice_mnr,
            self.choice_group,
            self.multiplier,
            self.chk_master_mouser,
            self.dv,
        ]
        for ctrl in controls:
            try:
                ctrl.Enable(not busy)
            except Exception:
                pass

    def _start_bom_generate(self, schematic_path: Path):
        if self._mouser_busy:
            return
        self._set_mouser_busy(True)
        bom_path = self.temp_bom_dir / f"{schematic_path.stem}_bom.csv"
        self._bom_generate_queue = _make_queue()
        self._bom_generate_process = _start_worker(
            _generate_bom_worker,
            (str(schematic_path), str(bom_path), self._bom_generate_queue),
        )
        if not self._bom_generate_timer:
            self._bom_generate_timer = wx.Timer(self)
            self.Bind(wx.EVT_TIMER, self._on_bom_generate_poll, self._bom_generate_timer)
        self._bom_generate_timer.Start(200)

    def _on_bom_generate_poll(self, event):
        try:
            status, payload = self._bom_generate_queue.get_nowait()
        except Exception:
            return
        self._bom_generate_timer.Stop()
        if self._bom_generate_process and self._bom_generate_process.is_alive():
            self._bom_generate_process.join(timeout=0)
        if status == "ok":
            self.current_bom_file = payload
            self._start_bom_parse(payload)
        else:
            self._log_ui(f"[ERROR] {payload}")
            self._set_mouser_busy(False)

    def _start_bom_parse(self, bom_path: str):
        if not self._mouser_busy:
            self._set_mouser_busy(True)
        self._log_ui(f"[INFO] Loading BOM: {bom_path}")
        group_by = self._get_group_by_field()
        self._bom_parse_queue = _make_queue()
        self._bom_parse_process = _start_worker(
            _parse_bom_worker,
            (bom_path, group_by, self._bom_parse_queue),
        )
        if not self._bom_parse_timer:
            self._bom_parse_timer = wx.Timer(self)
            self.Bind(wx.EVT_TIMER, self._on_bom_parse_poll, self._bom_parse_timer)
        self._bom_parse_timer.Start(200)

    def _on_bom_parse_poll(self, event):
        try:
            status, payload = self._bom_parse_queue.get_nowait()
        except Exception:
            return
        self._bom_parse_timer.Stop()
        if self._bom_parse_process and self._bom_parse_process.is_alive():
            self._bom_parse_process.join(timeout=0)
        if status == "ok":
            wx.CallAfter(self._apply_bom_data, payload)
            self._log_ui(f"[OK] BOM loaded: {Path(self.current_bom_file).name}")
        else:
            self._log_ui(f"[ERROR] BOM load failed: {payload}")
        self._set_mouser_busy(False)

    def _start_submit_order(self, data_for_order: dict):
        if self._mouser_busy:
            return
        self._set_mouser_busy(True)
        self._order_queue = _make_queue()
        self._order_process = _start_worker(
            _submit_order_worker,
            (data_for_order, self._order_queue),
        )
        if not self._order_timer:
            self._order_timer = wx.Timer(self)
            self.Bind(wx.EVT_TIMER, self._on_order_poll, self._order_timer)
        self._order_timer.Start(200)

    def _on_order_poll(self, event):
        try:
            msg = self._order_queue.get_nowait()
        except Exception:
            return
        kind = msg[0]
        if kind == "log":
            self._log_ui(msg[1])
            return

        self._order_timer.Stop()
        if self._order_process and self._order_process.is_alive():
            self._order_process.join(timeout=0)
        if kind == "ok" and msg[1]:
            self._log_ui("[OK] Mouser order submitted successfully.")
        elif kind == "ok":
            self._log_ui("[FAIL] Mouser order failed. See log for details.")
        else:
            self._log_ui(f"[ERROR] Mouser order failed: {msg[1]}")
        self._set_mouser_busy(False)

    def on_open_bom(self, evt):
        """Open file dialog to pick a BOM CSV file and load it."""
        with wx.FileDialog(self, "Open BOM CSV", wildcard="CSV files (*.csv)|*.csv",
                            style=wx.FD_OPEN | wx.FD_FILE_MUST_EXIST,) as fdg:
            if fdg.ShowModal() != wx.ID_OK:
                return
            path = fdg.GetPath()
            self.current_bom_file = path
            self._start_bom_parse(path)

    def on_generate_bom(self, evt):
        """Generate BOM from current KiCad project using kicad-cli, then open and load it."""
        schematic = self._find_project_schematic()
        if not schematic:
            self.log("[ERROR] Keine .kicad_sch Datei im Projekt gefunden.")
            return
        self.log(f"[INFO] Generiere BOM aus {schematic.name} ...")
        self._start_bom_generate(schematic)

    def _find_project_schematic(self) -> Path | None:
        """Return preferred schematic for BOM export (matching the .kicad_pro stem)."""
        proj_files = sorted(PROJECT_DIR.glob("*.kicad_pro"))
        if proj_files:
            preferred = PROJECT_DIR / f"{proj_files[0].stem}.kicad_sch"
            if preferred.exists():
                return preferred
        fallback = PROJECT_DIR / "Project.kicad_sch"
        if fallback.exists():
            return fallback
        top_level = sorted(PROJECT_DIR.glob("*.kicad_sch"))
        if top_level:
            return top_level[0]
        nested = sorted(PROJECT_DIR.rglob("*.kicad_sch"))
        if nested:
            return nested[0]
        return None

    def _find_kicad_cli(self) -> str | None:
        """Compatibility wrapper for older code paths."""
        return _find_kicad_cli_path()

    def _normalize_bom_headers(self, bom_path: Path):
        """Rename KiCad 'Quantity' column to 'Qty' for Mouser importer expectations."""
        try:
            with open(bom_path, newline="", encoding="utf-8") as f:
                reader = list(csv.DictReader(f))
                fieldnames = reader[0].keys() if reader else []
        except Exception as e:
            self.log(f"[WARN] BOM konnte nicht geprüft werden: {e}")
            return

        if not fieldnames:
            return

        fieldnames = list(fieldnames)
        mapped = ["Qty" if h == "Quantity" else h for h in fieldnames]
        if mapped == fieldnames:
            return

        try:
            with open(bom_path, "w", newline="", encoding="utf-8") as f:
                writer = csv.DictWriter(f, fieldnames=mapped)
                writer.writeheader()
                for row in reader:
                    writer.writerow({new: row.get(old, "") for new, old in zip(mapped, fieldnames)})
        except Exception as e:
            self.log(f"[WARN] Konnte BOM-Header nicht anpassen: {e}")

    def load_bom(self, bom_path):
        """
        Load BOM CSV in a background process and apply results.
        """
        self.current_bom_file = bom_path
        self._start_bom_parse(bom_path)
