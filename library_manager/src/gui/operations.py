"""MainFrameOperations methods for the main window."""

from .runtime import (
    KLM_DATA_DIR,
    PROJECT_DIR,
    Path,
    SHOW_LOG_KEY,
    _delete_symbols_worker,
    _export_layers_img_worker,
    _export_schematics_pdf_worker,
    _export_symbols_worker,
    _list_symbols_worker,
    _make_queue,
    _process_archives_worker,
    _scan_zip_folder_worker,
    _start_worker,
    _update_drc_worker,
    load_config,
    save_config,
    wx,
)


class MainFrameOperationsMixin:
    def append_log(self, text):
        if "[FAIL]" in text or "[ERROR]" in text:
            self.log_ctrl.SetDefaultStyle(wx.TextAttr(wx.RED))
        elif "[OK]" in text or "[SUCCESS]" in text:
            self.log_ctrl.SetDefaultStyle(wx.TextAttr(wx.GREEN))
        elif "[WARN]" in text:
            self.log_ctrl.SetDefaultStyle(wx.TextAttr(wx.Colour(255, 165, 0)))
        else:
            self.log_ctrl.SetDefaultStyle(wx.TextAttr(wx.WHITE))
        self.log_ctrl.AppendText(text + "\n")
        self.log_ctrl.SetDefaultStyle(wx.TextAttr(wx.WHITE))
        if self.log_popup_ctrl:
            self.log_popup_ctrl.AppendText(text + "\n")

    def _log_ui(self, text: str):
        wx.CallAfter(self.append_log, text)

    def _set_board_busy(self, busy: bool):
        self._board_busy = busy
        self.btn_generate_board.Enable(not busy)
        self.btn_render_custom.Enable(not busy and self._board_has_images)
        self.btn_save_board.Enable(not busy and self._board_has_images)
        self.preset_radio.Enable(not busy)
        self.txt_render_w.Enable(not busy)
        self.txt_render_h.Enable(not busy)

    def _normalize_board_section_heights(self):
        """Align heights of the board settings subsections."""
        sections = [
            self.board_sizes_box.GetStaticBox(),
            self.preset_radio,
            self.border_settings_box.GetStaticBox(),
        ]
        max_h = 0
        for section in sections:
            try:
                _, h = section.GetBestSize()
                max_h = max(max_h, h)
            except Exception:
                pass
        if max_h <= 0:
            return
        max_h += 7
        for section in sections:
            try:
                section.SetMinSize((-1, max_h))
            except Exception:
                pass
        if hasattr(self, "board_sizes_row"):
            self.board_sizes_row.Layout()
        if hasattr(self, "board_vbox"):
            self.board_vbox.Layout()

    def _update_board_action_state(self):
        if getattr(self, "_board_busy", False):
            self.btn_render_custom.Enable(False)
            self.btn_save_board.Enable(False)
            return
        self.btn_render_custom.Enable(self._board_has_images)
        self.btn_save_board.Enable(self._board_has_images)

    def _set_board_has_images(self, has_images: bool):
        self._board_has_images = has_images
        self._update_board_action_state()

    def _set_zip_busy(self, busy: bool):
        self._zip_busy = busy
        controls = [
            self.btn_refresh_zips,
            self.btn_process,
            self.btn_purge,
            self.btn_select,
            self.btn_open,
            self.chk_master_zip,
            self.zip_file_list,
        ]
        for ctrl in controls:
            try:
                ctrl.Enable(not busy)
            except Exception:
                pass

    def _set_symbols_busy(self, busy: bool):
        self._sym_busy = busy
        controls = [
            self.btn_refresh_symbols,
            self.btn_export,
            self.btn_delete_selected,
            self.chk_master_symbols,
            self.symbol_list,
        ]
        for ctrl in controls:
            try:
                ctrl.Enable(not busy)
            except Exception:
                pass

    def _set_schematic_busy(self, busy: bool):
        self._schematic_busy = busy
        controls = [
            self.btn_refresh_schematics,
            self.btn_export_schematics,
            self.btn_open_schematic_folder,
            self.chk_master_schematics,
            self.schematic_list,
            self.rb_sch_format,
            self.rb_sch_mode,
            self.chk_sch_frame,
        ]
        for ctrl in controls:
            try:
                ctrl.Enable(not busy)
            except Exception:
                pass

    def _set_layer_busy(self, busy: bool):
        self._layer_busy = busy
        controls = [
            self.btn_refresh_layers,
            self.btn_export_layers,
            self.btn_open_layer_folder,
            self.chk_master_layers,
            self.layer_list,
            self.rb_layer_format,
            self.rb_layer_mode,
            self.chk_layer_frame,
        ]
        for ctrl in controls:
            try:
                ctrl.Enable(not busy)
            except Exception:
                pass

    def refresh_symbol_list_async(self):
        if self._sym_busy:
            return
        self.append_log("[INFO] Refreshing project symbol list...")
        self._set_symbols_busy(True)
        self._sym_list_queue = _make_queue()
        self._sym_list_process = _start_worker(
            _list_symbols_worker,
            (self._sym_list_queue,),
        )
        if not self._sym_list_timer:
            self._sym_list_timer = wx.Timer(self)
            self.Bind(wx.EVT_TIMER, self._on_sym_list_poll, self._sym_list_timer)
        self._sym_list_timer.Start(100)

    def _on_sym_list_poll(self, event):
        try:
            status, payload = self._sym_list_queue.get_nowait()
        except Exception:
            return
        self._sym_list_timer.Stop()
        if self._sym_list_process and self._sym_list_process.is_alive():
            self._sym_list_process.join(timeout=0)
        self._set_symbols_busy(False)
        if status == "ok":
            self.refresh_symbol_list(symbols=payload)
            self.append_log("[OK] Project symbol list refreshed.")
        else:
            self.append_log(f"[ERROR] Symbol refresh failed: {payload}")

    def _start_export_symbols(self, selected_symbols):
        if self._sym_busy:
            return
        self._set_symbols_busy(True)
        self._sym_export_queue = _make_queue()
        self._sym_export_process = _start_worker(
            _export_symbols_worker,
            (selected_symbols, self._sym_export_queue),
        )
        if not self._sym_export_timer:
            self._sym_export_timer = wx.Timer(self)
            self.Bind(wx.EVT_TIMER, self._on_sym_export_poll, self._sym_export_timer)
        self._sym_export_timer.Start(200)

    def _on_sym_export_poll(self, event):
        try:
            status, success, _ = self._sym_export_queue.get_nowait()
        except Exception:
            return
        self._sym_export_timer.Stop()
        if self._sym_export_process and self._sym_export_process.is_alive():
            self._sym_export_process.join(timeout=0)
        self._set_symbols_busy(False)
        if status == "ok" and success:
            self.append_log("[OK] Export complete.")
        elif status == "ok":
            self.append_log("[FAIL] Export failed. See log for details.")
        else:
            self.append_log(f"[ERROR] Export failed: {success}")

    def _start_export_schematics(self, selected_schematics: list[Path]):
        if self._schematic_busy:
            return
        self._set_schematic_busy(True)
        out_dir = KLM_DATA_DIR / "images" / "schematic_images"
        project_dir = str(PROJECT_DIR)
        fmt = "pdf"
        mode = "single"
        include_frame = True
        try:
            fmt = (self.rb_sch_format.GetStringSelection() or "PDF").lower()
            mode_idx = self.rb_sch_mode.GetSelection()
            mode = {0: "both", 1: "single", 2: "combined"}.get(mode_idx, "single")
            include_frame = bool(self.chk_sch_frame.IsChecked())
        except Exception:
            pass
        self._last_schematic_export = list(selected_schematics)
        self._last_schematic_export_dir = out_dir
        self._last_schematic_export_format = fmt
        self._last_schematic_export_mode = mode
        self._last_schematic_export_frame = include_frame
        fmt_label = "PDF(s)" if fmt == "pdf" else f"{fmt.upper()} file(s)"
        self.append_log(f"[INFO] Exporting {len(selected_schematics)} schematic {fmt_label}...")
        self._schematic_export_queue = _make_queue()
        self._schematic_export_process = _start_worker(
            _export_schematics_pdf_worker,
            (
                [str(p) for p in selected_schematics],
                str(out_dir),
                project_dir,
                self._schematic_export_queue,
                fmt,
                include_frame,
                mode,
            ),
        )
        if not self._schematic_export_timer:
            self._schematic_export_timer = wx.Timer(self)
            self.Bind(wx.EVT_TIMER, self._on_schematic_export_poll, self._schematic_export_timer)
        self._schematic_export_timer.Start(200)

    def _on_schematic_export_poll(self, event):
        while True:
            try:
                msg = self._schematic_export_queue.get_nowait()
            except Exception:
                return
            if not isinstance(msg, (list, tuple)):
                self.append_log(str(msg))
                continue
            status = msg[0] if msg else "error"
            if status == "log":
                payload = msg[1] if len(msg) > 1 else ""
                if payload:
                    self.append_log(str(payload))
                continue
            if status not in ("ok", "error"):
                self.append_log(str(status))
                continue
            self._schematic_export_timer.Stop()
            if self._schematic_export_process and self._schematic_export_process.is_alive():
                self._schematic_export_process.join(timeout=0)
            self._set_schematic_busy(False)
            if status == "ok":
                ok_count = msg[1] if len(msg) > 1 else 0
                errors = msg[2] if len(msg) > 2 else []
                warnings = msg[3] if len(msg) > 3 else []
                fmt = getattr(self, "_last_schematic_export_format", "pdf")
                fmt_label = "PDF(s)" if fmt == "pdf" else f"{fmt.upper()} file(s)"
                if ok_count:
                    self.append_log(f"[OK] Exported {ok_count} schematic {fmt_label}.")
                else:
                    self.append_log(f"[WARN] No schematic {fmt_label} exported.")
                for warn in warnings:
                    self.append_log(f"[WARN] {warn}")
                for err in errors:
                    self.append_log(f"[ERROR] {err}")
            else:
                payload = msg[1] if len(msg) > 1 else "Unknown error"
                export_dir = getattr(self, "_last_schematic_export_dir", None)
                selected = getattr(self, "_last_schematic_export", None)
                fmt = getattr(self, "_last_schematic_export_format", "pdf")
                if export_dir and selected:
                    existing = []
                    missing = []
                    for sch in selected:
                        sch_path = Path(sch)
                        if fmt == "svg":
                            matches = list(Path(export_dir).glob(f"{sch_path.stem}*.svg"))
                            if matches:
                                existing.extend(matches)
                            else:
                                missing.append(f"{sch_path.stem}*.svg")
                        elif fmt == "png":
                            matches = list(Path(export_dir).glob(f"{sch_path.stem}*.png"))
                            if matches:
                                existing.extend(matches)
                            else:
                                missing.append(f"{sch_path.stem}*.png")
                        else:
                            pdf_path = Path(export_dir) / f"{sch_path.stem}.pdf"
                            if pdf_path.exists():
                                existing.append(pdf_path)
                            else:
                                missing.append(pdf_path.name)
                    if existing:
                        kind = "PDF" if fmt == "pdf" else fmt.upper()
                        self.append_log(
                            f"[WARN] Schematic export reported an error, but {len(existing)} {kind}(s) exist."
                        )
                        if missing:
                            self.append_log(f"[WARN] Missing {kind}s: {', '.join(missing)}")
                        self.append_log(f"[WARN] {payload}")
                        return
                # Fallback: if kicad-cli reports "Exporting PDF ..." but output exists, treat as warn.
                try:
                    if "Exporting PDF" in str(payload):
                        parts = str(payload).split(":")
                        sch_name = parts[-1].strip() if parts else ""
                        if sch_name.endswith(".kicad_sch"):
                            pdf_name = Path(sch_name).stem + ".pdf"
                        pdf_path = (export_dir or (KLM_DATA_DIR / "images" / "schematic_images")) / pdf_name
                        if Path(pdf_path).exists():
                            self.append_log(
                                "[WARN] Schematic export reported an error, but output PDF exists."
                            )
                            self.append_log(f"[WARN] {payload}")
                            return
                except Exception:
                    pass
                self.append_log(f"[ERROR] Schematic export failed: {payload}")
            return

    def _start_export_layers(self, selected_layers: list[str]):
        if self._layer_busy:
            return
        self._set_layer_busy(True)
        pcb = self._find_project_pcb()
        if not pcb:
            self.append_log("[ERROR] No .kicad_pcb file found in project.")
            self._set_layer_busy(False)
            return
        out_dir = KLM_DATA_DIR / "images" / "gerber_images"
        project_dir = str(PROJECT_DIR)
        fmt = "svg"
        mode = "single"
        include_frame = True
        try:
            fmt = (self.rb_layer_format.GetStringSelection() or "SVG").lower()
            mode_idx = self.rb_layer_mode.GetSelection()
            mode = {0: "both", 1: "single", 2: "combined"}.get(mode_idx, "single")
            include_frame = bool(self.chk_layer_frame.IsChecked())
        except Exception:
            pass
        self._last_layer_export = list(selected_layers)
        self._last_layer_export_dir = out_dir
        self._last_layer_export_pcb = pcb
        self._last_layer_export_format = fmt
        self._last_layer_export_mode = mode
        self._last_layer_export_frame = include_frame
        fmt_label = "image(s)" if fmt == "png" else f"{fmt.upper()} file(s)"
        self.append_log(f"[INFO] Exporting {len(selected_layers)} layer {fmt_label}...")
        self._layer_export_queue = _make_queue()
        self._layer_export_process = _start_worker(
            _export_layers_img_worker,
            (
                str(pcb),
                selected_layers,
                str(out_dir),
                project_dir,
                self._layer_export_queue,
                fmt,
                include_frame,
                mode,
            ),
        )
        if not self._layer_export_timer:
            self._layer_export_timer = wx.Timer(self)
            self.Bind(wx.EVT_TIMER, self._on_layer_export_poll, self._layer_export_timer)
        self._layer_export_timer.Start(200)

    def _on_layer_export_poll(self, event):
        while True:
            try:
                msg = self._layer_export_queue.get_nowait()
            except Exception:
                return
            if not isinstance(msg, (list, tuple)):
                self.append_log(str(msg))
                continue
            status = msg[0] if msg else "error"
            if status == "log":
                payload = msg[1] if len(msg) > 1 else ""
                if payload:
                    self.append_log(str(payload))
                continue
            if status not in ("ok", "error"):
                self.append_log(str(status))
                continue
            self._layer_export_timer.Stop()
            if self._layer_export_process and self._layer_export_process.is_alive():
                self._layer_export_process.join(timeout=0)
            self._set_layer_busy(False)
            if status == "ok":
                ok_count = msg[1] if len(msg) > 1 else 0
                errors = msg[2] if len(msg) > 2 else []
                warnings = msg[3] if len(msg) > 3 else []
                fmt = getattr(self, "_last_layer_export_format", "png")
                fmt_label = "image(s)" if fmt == "png" else f"{fmt.upper()} file(s)"
                if ok_count:
                    self.append_log(f"[OK] Exported {ok_count} layer {fmt_label}.")
                else:
                    self.append_log(f"[WARN] No layer {fmt_label} exported.")
                for warn in warnings:
                    self.append_log(f"[WARN] {warn}")
                for err in errors:
                    self.append_log(f"[ERROR] {err}")
            else:
                payload = msg[1] if len(msg) > 1 else "Unknown error"
                export_dir = getattr(self, "_last_layer_export_dir", None)
                selected = getattr(self, "_last_layer_export", None)
                pcb_path = getattr(self, "_last_layer_export_pcb", None)
                fmt = getattr(self, "_last_layer_export_format", "png")
                mode = getattr(self, "_last_layer_export_mode", "single")
                if export_dir and selected and pcb_path:
                    existing = []
                    missing = []
                    pcb_stem = Path(pcb_path).stem
                    ext = {"png": "png", "svg": "svg", "pdf": "pdf"}.get(fmt, "png")
                    if mode in ("single", "both"):
                        for layer in selected:
                            safe_layer = layer.replace("/", "_")
                            out_path = Path(export_dir) / f"{pcb_stem}_{safe_layer}.{ext}"
                            if out_path.exists():
                                existing.append(out_path)
                            else:
                                missing.append(out_path.name)
                    if mode in ("combined", "both"):
                        combined_path = Path(export_dir) / f"{pcb_stem}_combined.{ext}"
                        if combined_path.exists():
                            existing.append(combined_path)
                        else:
                            missing.append(combined_path.name)
                    if existing:
                        kind = "PNG" if fmt == "png" else fmt.upper()
                        self.append_log(
                            f"[WARN] Layer export reported an error, but {len(existing)} {kind}(s) exist."
                        )
                        if missing:
                            self.append_log(f"[WARN] Missing {kind}s: {', '.join(missing)}")
                        self.append_log(f"[WARN] {payload}")
                        return
                self.append_log(f"[ERROR] Layer export failed: {payload}")
            return

    def _start_delete_symbols(self, selected_symbols):
        if self._sym_busy:
            return
        self._set_symbols_busy(True)
        self._sym_delete_queue = _make_queue()
        self._sym_delete_process = _start_worker(
            _delete_symbols_worker,
            (selected_symbols, self._sym_delete_queue),
        )
        if not self._sym_delete_timer:
            self._sym_delete_timer = wx.Timer(self)
            self.Bind(wx.EVT_TIMER, self._on_sym_delete_poll, self._sym_delete_timer)
        self._sym_delete_timer.Start(200)

    def _on_sym_delete_poll(self, event):
        try:
            status, deleted_syms, deleted_fp, deleted_3d = self._sym_delete_queue.get_nowait()
        except Exception:
            return
        self._sym_delete_timer.Stop()
        if self._sym_delete_process and self._sym_delete_process.is_alive():
            self._sym_delete_process.join(timeout=0)
        self._set_symbols_busy(False)
        if status == "ok":
            self.append_log(
                f"[INFO] Deleted {deleted_syms} symbols, {deleted_fp} footprints, {deleted_3d} 3D models."
            )
            self.refresh_symbol_list_async()
        else:
            self.append_log(f"[ERROR] Delete failed: {deleted_syms}")

    def _set_drc_busy(self, busy: bool):
        self._drc_busy = busy
        try:
            self.btn_drc.Enable(not busy)
            self.btn_drc_edit.Enable(not busy)
        except Exception:
            pass
        if busy:
            self._set_drc_feedback("", wx.Colour(120, 120, 120))
            self._set_drc_layer_info("")

    def _set_drc_feedback(self, text: str, color: wx.Colour):
        try:
            self.lbl_drc_feedback.SetLabel(text)
            self.lbl_drc_feedback.SetForegroundColour(color)
            self.lbl_drc_feedback.Refresh()
        except Exception:
            pass

    def _set_drc_layer_info(self, text: str):
        try:
            self.lbl_drc_layer_info.SetLabel(text)
            self.lbl_drc_layer_info.Refresh()
        except Exception:
            pass

    def _schedule_drc_feedback_clear(self, delay_ms: int = 3500):
        if not self._drc_feedback_timer:
            self._drc_feedback_timer = wx.Timer(self)
            self.Bind(wx.EVT_TIMER, self._on_drc_feedback_timeout, self._drc_feedback_timer)
        self._drc_feedback_timer.Start(delay_ms, oneShot=True)

    def _on_drc_feedback_timeout(self, event):
        self._set_drc_feedback("", wx.Colour(120, 120, 120))

    def _start_drc_update(self):
        if self._drc_busy:
            return
        self._set_drc_feedback("", wx.Colour(120, 120, 120))
        self._set_drc_busy(True)
        self._drc_queue = _make_queue()
        self._drc_process = _start_worker(_update_drc_worker, (self._drc_queue,))
        if not self._drc_timer:
            self._drc_timer = wx.Timer(self)
            self.Bind(wx.EVT_TIMER, self._on_drc_poll, self._drc_timer)
        self._drc_timer.Start(200)

    def _on_drc_poll(self, event):
        try:
            msg = self._drc_queue.get_nowait()
        except Exception:
            return
        status = msg[0] if isinstance(msg, tuple) and msg else "error"
        payload = msg[1] if isinstance(msg, tuple) and len(msg) > 1 else None
        layers = msg[2] if isinstance(msg, tuple) and len(msg) > 2 else None
        self._drc_timer.Stop()
        if self._drc_process and self._drc_process.is_alive():
            self._drc_process.join(timeout=0)
        self._set_drc_busy(False)
        if status == "ok" and payload:
            self._set_drc_feedback("✓", wx.Colour(0, 150, 0))
            if layers in (2, 4):
                self._set_drc_layer_info(f"Applied {layers}-layer DRC template")
                self.append_log(f"[OK] DRC updated successfully ({layers}-layer template).")
            elif isinstance(layers, int):
                self._set_drc_layer_info(f"Applied {layers}-layer DRC template")
                self.append_log(f"[OK] DRC updated successfully ({layers}-layer template).")
            else:
                self._set_drc_layer_info("DRC template applied")
                self.append_log("[OK] DRC updated successfully.")
            self._schedule_drc_feedback_clear()
        elif status == "ok":
            self._set_drc_feedback("✗", wx.Colour(200, 0, 0))
            self._set_drc_layer_info("")
            self.append_log("[FAIL] DRC update failed. See log for details.")
        else:
            self._set_drc_feedback("✗", wx.Colour(200, 0, 0))
            self._set_drc_layer_info("")
            self.append_log(f"[ERROR] DRC update failed: {payload}")

    def refresh_zip_list_async(self):
        """Scan ZIPs in a separate process and update the list."""
        if self._zip_busy:
            return
        self.append_log("[INFO] Scanning ZIP archives...")
        self._set_zip_busy(True)
        self._start_zip_scan()

    def _start_zip_scan(self):
        self._zip_scan_queue = _make_queue()
        self._zip_scan_process = _start_worker(
            _scan_zip_folder_worker,
            (str(self.current_folder), self._zip_scan_queue),
        )
        if not self._zip_scan_timer:
            self._zip_scan_timer = wx.Timer(self)
            self.Bind(wx.EVT_TIMER, self._on_zip_scan_poll, self._zip_scan_timer)
        self._zip_scan_timer.Start(100)

    def _on_zip_scan_poll(self, event):
        try:
            status, payload = self._zip_scan_queue.get_nowait()
        except Exception:
            return
        self._zip_scan_timer.Stop()
        if self._zip_scan_process and self._zip_scan_process.is_alive():
            self._zip_scan_process.join(timeout=0)
        self._set_zip_busy(False)
        if status == "ok":
            self.refresh_zip_list(rows=payload)
            self.append_log("[OK] ZIP archive list refreshed.")
        else:
            self.append_log(f"[ERROR] ZIP scan failed: {payload}")

    def _start_zip_process(
        self,
        paths,
        is_purge: bool,
        use_symbol_name: bool,
        delete_archives: bool = False,
    ):
        if self._zip_busy:
            return
        self.append_log("[INFO] Processing ZIP archives in background...")
        self._set_zip_busy(True)
        self._zip_delete_archives_after_purge = delete_archives
        self._zip_process_queue = _make_queue()
        self._zip_process = _start_worker(
            _process_archives_worker,
            (
                [str(p) for p in paths],
                is_purge,
                False,
                use_symbol_name,
                delete_archives,
                self._zip_process_queue,
            ),
        )
        if not self._zip_process_timer:
            self._zip_process_timer = wx.Timer(self)
            self.Bind(wx.EVT_TIMER, self._on_zip_process_poll, self._zip_process_timer)
        self._zip_process_timer.Start(200)

    def _on_zip_process_poll(self, event):
        try:
            status, payload = self._zip_process_queue.get_nowait()
        except Exception:
            return
        self._zip_process_timer.Stop()
        if self._zip_process and self._zip_process.is_alive():
            self._zip_process.join(timeout=0)
        self._set_zip_busy(False)
        if status == "ok" and payload:
            if getattr(self, "_zip_delete_archives_after_purge", False):
                self.append_log(
                    "[OK] Purged project assets and deleted the selected ZIP archive."
                )
            else:
                self.append_log("[OK] Action complete. Refreshing lists...")
            self._zip_delete_archives_after_purge = False
            self.refresh_zip_list_async()
            self.refresh_symbol_list()
        elif status == "ok":
            self._zip_delete_archives_after_purge = False
            self.append_log("[FAIL] Action failed. See log for details.")
        else:
            self._zip_delete_archives_after_purge = False
            self.append_log(f"[ERROR] Action failed: {payload}")

    def _load_and_set_board_images(self, top_path: str | None, bottom_path: str | None):
        try:
            bmp_top = wx.Bitmap(wx.Image(top_path)) if top_path else None
            bmp_bottom = wx.Bitmap(wx.Image(bottom_path)) if bottom_path else None
            self._set_board_images(bmp_top, bmp_bottom)
            if top_path:
                self.last_top_image_path = top_path
            if bottom_path:
                self.last_bottom_image_path = bottom_path
        except Exception as e:
            self.append_log(f"[WARN] Could not load PNG preview: {e}")

    def clear_log(self):
        self.log_ctrl.Clear()

    def _apply_log_visibility(self, show: bool, save_pref: bool = True):
        """Show/hide inline log panel and save preference."""
        self.log_panel.Show(show)
        self.log_panel.SetMinSize((-1, 120 if show else 0))
        self.btn_toggle_log.Enable(show)
        if not show and self.log_popup:
            self.log_popup.Destroy()
            self.log_popup = None
            self.log_popup_ctrl = None
        # Re-layout immediately so other content expands/collapses without restart
        self.log_panel.Layout()
        if hasattr(self, "panel"):
            self.panel.Layout()
        self.Layout()
        self.SendSizeEvent()
        if save_pref:
            cfg = load_config()
            cfg[SHOW_LOG_KEY] = show
            save_config(cfg)
