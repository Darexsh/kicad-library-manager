"""MainFrameBoardExports methods for the main window."""

from .runtime import (
    PROJECT_DIR,
    Path,
    Symbol,
    _find_kicad_cli_path,
    _find_svg_converter_path,
    _subprocess_no_window_kwargs,
    loads,
    subprocess,
    tempfile,
    threading,
    wx,
)


class MainFrameBoardExportsMixin:
    def _find_project_file(self) -> Path | None:
        """Return the first .kicad_pro in PROJECT_DIR (if any)."""
        candidates = sorted(PROJECT_DIR.glob("*.kicad_pro"))
        return candidates[0] if candidates else None

    def _find_project_pcb(self) -> Path | None:
        """Return preferred PCB file (matching .kicad_pro stem if possible)."""
        proj_files = sorted(PROJECT_DIR.glob("*.kicad_pro"))
        if proj_files:
            preferred = PROJECT_DIR / f"{proj_files[0].stem}.kicad_pcb"
            if preferred.exists():
                return preferred
        fallback = PROJECT_DIR / "Project.kicad_pcb"
        if fallback.exists():
            return fallback
        top_level = sorted(PROJECT_DIR.glob("*.kicad_pcb"))
        if top_level:
            return top_level[0]
        nested = sorted(PROJECT_DIR.rglob("*.kicad_pcb"))
        if nested:
            return nested[0]
        return None

    def _list_project_schematics(self) -> list[Path]:
        schematics = sorted(PROJECT_DIR.rglob("*.kicad_sch"))
        return schematics

    def _list_pcb_layers(self, pcb_path: Path | None) -> list[str]:
        if not pcb_path or not pcb_path.exists():
            return []
        try:
            with pcb_path.open("r", encoding="utf-8") as f:
                sexpr = loads(f.read())
        except Exception as e:
            self.append_log(f"[ERROR] Failed to parse PCB file: {e}")
            return []

        layers_block = None
        for e in sexpr:
            if isinstance(e, list) and e and e[0] == Symbol("layers"):
                layers_block = e
                break
        if not layers_block:
            return []

        layers: list[str] = []
        for layer in layers_block[1:]:
            if isinstance(layer, list) and len(layer) > 1:
                name = str(layer[1]).strip("\"")
                if name and name not in layers:
                    layers.append(name)
        return layers

    def _count_copper_layers(self, pcb_path: Path) -> int | None:
        """Return number of copper layers in PCB file, or None on parse error."""
        try:
            with pcb_path.open("r", encoding="utf-8") as f:
                sexpr = loads(f.read())
        except Exception as e:
            self.append_log(f"[ERROR] Failed to parse PCB file: {e}")
            return None

        layers_block = None
        for e in sexpr:
            if isinstance(e, list) and e and e[0] == Symbol("layers"):
                layers_block = e
                break
        if not layers_block:
            return 0

        copper_layers = [
            layer
            for layer in layers_block[1:]
            if isinstance(layer, list)
            and len(layer) > 1
            and str(layer[1]).endswith(".Cu")
        ]
        return len(copper_layers)

    def _find_kicad_cli(self) -> str | None:
        """Locate kicad-cli via PATH or common install locations."""
        return _find_kicad_cli_path()

    def _find_svg_converter(self) -> tuple[str | None, str | None]:
        """
        Return (tool, mode) for converting SVG -> PNG.
        mode in {"magick", "rsvg", "inkscape"}.
        """
        return _find_svg_converter_path()

    def _make_placeholder_bitmap(self, size, text: str) -> wx.Bitmap:
        width, height = size
        bmp = wx.Bitmap(width, height)
        dc = wx.MemoryDC(bmp)
        bg = wx.Colour(180, 180, 180)
        border = wx.Colour(140, 140, 140)
        text_col = wx.Colour(30, 30, 30)
        # Explicit fill to avoid platform defaults showing white.
        dc.SetBrush(wx.Brush(bg))
        dc.SetPen(wx.TRANSPARENT_PEN)
        dc.DrawRectangle(0, 0, width, height)
        dc.SetPen(wx.Pen(border))
        dc.SetBrush(wx.TRANSPARENT_BRUSH)
        dc.DrawRectangle(0, 0, width, height)
        # Slight shadow + bold font for readability.
        font = self.GetFont()
        if font and font.IsOk():
            font.SetWeight(wx.FONTWEIGHT_BOLD)
            dc.SetFont(font)
        dc.SetTextForeground(wx.Colour(230, 230, 230))
        dc.DrawLabel(text, wx.Rect(0, 1, width, height), alignment=wx.ALIGN_CENTER)
        dc.SetTextForeground(text_col)
        dc.DrawLabel(text, wx.Rect(0, 0, width, height), alignment=wx.ALIGN_CENTER)
        dc.SelectObject(wx.NullBitmap)
        return bmp

    def _set_board_images(self, top_bmp: wx.Bitmap | None, bottom_bmp: wx.Bitmap | None):
        if top_bmp and top_bmp.IsOk():
            self.board_source_top = top_bmp
            self.board_image_panel_top.set_bitmap(top_bmp)
            self._update_image_label(self.board_image_label_top, top_bmp, self.board_image_panel_top)
        if bottom_bmp and bottom_bmp.IsOk():
            self.board_source_bottom = bottom_bmp
            self.board_image_panel_bottom.set_bitmap(bottom_bmp)
            self._update_image_label(self.board_image_label_bottom, bottom_bmp, self.board_image_panel_bottom)

    def _update_image_label(self, label: wx.StaticText, bmp: wx.Bitmap, panel: wx.Panel):
        label.SetLabel(f"{bmp.GetWidth()} x {bmp.GetHeight()} px")
        self._position_image_label(label, panel)

    def _position_image_label(self, label: wx.StaticText, panel: wx.Panel):
        padding = 6
        size = label.GetBestSize()
        panel_size = panel.GetClientSize()
        x = max(panel_size.width - size.width - padding, 0)
        y = max(panel_size.height - size.height - padding, 0)
        label.SetPosition((x, y))
        label.Raise()

    def on_board_image_resize(self, event):
        event.Skip()
        self._set_board_images(
            getattr(self, "board_source_top", None),
            getattr(self, "board_source_bottom", None),
        )
        self._position_image_label(self.board_image_label_top, self.board_image_panel_top)
        self._position_image_label(self.board_image_label_bottom, self.board_image_panel_bottom)

    def _get_crop_values(self) -> tuple[int, int, int, int]:
        return self.board_image_panel_top.get_crop()

    def _set_crop(self, crop: tuple[int, int, int, int]):
        self.board_image_panel_top.set_crop(crop)
        self.board_image_panel_bottom.set_crop(crop)

    def _set_active_preview(self, side: str):
        self.active_side = side
        background = self.tab_board_images.GetBackgroundColour()
        self.board_image_panel_top.SetBackgroundColour(background)
        self.board_image_panel_bottom.SetBackgroundColour(background)
        self.board_image_panel_top.set_active(side == "top")
        self.board_image_panel_bottom.set_active(side == "bottom")

    def _set_render_preset(self, width: int, height: int):
        self.txt_render_w.SetValue(str(width))
        self.txt_render_h.SetValue(str(height))

    def _auto_crop_from_alpha(self, img: wx.Image, margin_px: int = 20) -> tuple[int, int, int, int] | None:
        """Return crop rectangle in percent based on non-transparent pixels."""
        if not img.HasAlpha():
            return None
        w, h = img.GetWidth(), img.GetHeight()
        if w <= 0 or h <= 0:
            return None
        margin_px = max(0, min(int(margin_px), min(w, h) // 2))
        data = img.GetAlpha()
        if data is None:
            return None

        min_x, min_y = w, h
        max_x, max_y = -1, -1
        idx = 0
        for y in range(h):
            for x in range(w):
                if data[idx] > 0:
                    if x < min_x: min_x = x
                    if y < min_y: min_y = y
                    if x > max_x: max_x = x
                    if y > max_y: max_y = y
                idx += 1
        if max_x < min_x or max_y < min_y:
            return None

        min_x = max(min_x - margin_px, 0)
        min_y = max(min_y - margin_px, 0)
        max_x = min(max_x + margin_px, w - 1)
        max_y = min(max_y + margin_px, h - 1)

        x0 = int(min_x * 100 / w)
        x1 = int((max_x + 1) * 100 / w)
        y0 = int(min_y * 100 / h)
        y1 = int((max_y + 1) * 100 / h)
        x0 = max(0, min(100, x0))
        x1 = max(0, min(100, x1))
        y0 = max(0, min(100, y0))
        y1 = max(0, min(100, y1))
        if x1 <= x0 or y1 <= y0:
            return None
        return (x0, x1, y0, y1)

    def _auto_crop_current_preview(self, side: str):
        """Auto-fit the crop rectangle based on current preview image alpha."""
        if not self.chk_auto_border.IsChecked():
            self._set_crop((0, 100, 0, 100))
            return
        bmp = self.board_source_top if side == "top" else self.board_source_bottom
        if not bmp or not bmp.IsOk():
            self.append_log("[WARN] No preview image available to auto-fit.")
            return
        img = bmp.ConvertToImage()
        crop = self._auto_crop_from_alpha(img, margin_px=self._get_border_margin_value())
        if crop:
            self._set_crop(crop)
        else:
            self.append_log("[WARN] Auto-fit requires an image with transparency. Resetting to full frame.")
            self._set_crop((0, 100, 0, 100))

    def _parse_size_field(self, ctrl: wx.TextCtrl, label: str) -> int | None:
        raw = ctrl.GetValue().strip()
        if not raw.isdigit():
            self.append_log(f"[ERROR] {label} must be a positive integer.")
            return None
        val = int(raw)
        if val <= 0:
            self.append_log(f"[ERROR] {label} must be greater than 0.")
            return None
        return val

    def _apply_crop_to_png(
        self,
        src: Path,
        dst: Path,
        apply_crop: bool,
        log_fn=None,
    ) -> Path | None:
        if not src.exists():
            return None
        try:
            img = wx.Image(str(src))
        except Exception as e:
            if log_fn:
                log_fn(f"[WARN] Could not open image for cropping: {e}")
            else:
                self.append_log(f"[WARN] Could not open image for cropping: {e}")
            return None

        x0, x1, y0, y1 = self._get_crop_values()
        if not apply_crop:
            return src
        if (x0, x1, y0, y1) == (0, 100, 0, 100):
            return src

        w, h = img.GetWidth(), img.GetHeight()
        cx0 = int(w * x0 / 100)
        cx1 = int(w * x1 / 100)
        cy0 = int(h * y0 / 100)
        cy1 = int(h * y1 / 100)
        if cx1 <= cx0 or cy1 <= cy0:
            if log_fn:
                log_fn("[ERROR] Invalid crop rectangle.")
            else:
                self.append_log("[ERROR] Invalid crop rectangle.")
            return None

        cropped = img.GetSubImage(wx.Rect(cx0, cy0, cx1 - cx0, cy1 - cy0))
        if not cropped.IsOk():
            if log_fn:
                log_fn("[ERROR] Crop failed.")
            else:
                self.append_log("[ERROR] Crop failed.")
            return None
        cropped.SaveFile(str(dst), wx.BITMAP_TYPE_PNG)
        return dst

    def _render_board_images(self, top_size: tuple[int, int], bottom_size: tuple[int, int], apply_crop: bool):
        log = self._log_ui
        ui = wx.CallAfter
        def finish():
            ui(self.board_image_panel_top.set_loading, False)
            ui(self.board_image_panel_bottom.set_loading, False)
            ui(self._set_board_busy, False)

        pcb = self._find_project_pcb()
        if not pcb:
            log("[ERROR] No .kicad_pcb file found in project.")
            finish()
            return
        layer_count = self._count_copper_layers(pcb)
        if layer_count is None:
            finish()
            return
        if layer_count == 0:
            log("[ERROR] No copper layers found. No board to render.")
            finish()
            return

        kicad_cli = self._find_kicad_cli()
        if not kicad_cli:
            log("[ERROR] kicad-cli not found. Please add it to PATH or install KiCad.")
            finish()
            return

        if not hasattr(self, "board_temp_dir"):
            self.board_temp_dir = Path(tempfile.mkdtemp(prefix="kicad_board_"))
        output_dir = self.board_temp_dir
        top_svg = output_dir / f"{pcb.stem}_top.svg"
        bottom_svg = output_dir / f"{pcb.stem}_bottom.svg"
        top_png = output_dir / f"{pcb.stem}_top.png"
        bottom_png = output_dir / f"{pcb.stem}_bottom.png"

        log(f"[INFO] Exporting board images from {pcb.name} ...")

        def set_status(side: str, text: str, progress: int):
            panel = self.board_image_panel_top if side == "top" else self.board_image_panel_bottom
            ui(panel.set_loading, True, text, progress)

        set_status("top", "Preparing...", 2)
        set_status("bottom", "Preparing...", 2)

        # Prefer direct render (PNG). Fallback to SVG export if render is unavailable.
        cmd_render_top = [
            kicad_cli,
            "pcb",
            "render",
            "--output",
            str(top_png),
            "--width",
            str(top_size[0]),
            "--height",
            str(top_size[1]),
            "--side",
            "top",
            "--background",
            "transparent",
            "--quality",
            "high",
            str(pcb),
        ]
        cmd_render_bottom = [
            kicad_cli,
            "pcb",
            "render",
            "--output",
            str(bottom_png),
            "--width",
            str(bottom_size[0]),
            "--height",
            str(bottom_size[1]),
            "--side",
            "bottom",
            "--background",
            "transparent",
            "--quality",
            "high",
            str(pcb),
        ]

        results = {}

        def run_render(side: str, cmd):
            try:
                set_status(side, f"Preparing {side} render...", 10)
                set_status(side, f"Starting {side} render...", 20)
                res = subprocess.run(cmd, capture_output=True, text=True, **_subprocess_no_window_kwargs())
                results[side] = res
                set_status(side, f"Finishing {side} render...", 60)
            except Exception as e:
                results[side] = e

        t_top = threading.Thread(target=run_render, args=("top", cmd_render_top))
        t_bottom = threading.Thread(target=run_render, args=("bottom", cmd_render_bottom))
        t_top.start()
        t_bottom.start()
        t_top.join()
        t_bottom.join()

        res_top = results.get("top")
        res_bottom = results.get("bottom")
        if isinstance(res_top, Exception) or isinstance(res_bottom, Exception):
            err = res_top if isinstance(res_top, Exception) else res_bottom
            log(f"[ERROR] kicad-cli call failed: {err}")
            finish()
            return
        set_status("top", "Post-processing...", 75)
        set_status("bottom", "Post-processing...", 75)

        if res_top.returncode == 0 and res_bottom.returncode == 0 and top_png.exists():
            self.base_top_image_path = str(top_png)
            self.base_bottom_image_path = str(bottom_png)
            crop_top = self._apply_crop_to_png(
                top_png, output_dir / f"{pcb.stem}_top_crop.png", apply_crop, log_fn=log
            )
            crop_bottom = self._apply_crop_to_png(
                bottom_png, output_dir / f"{pcb.stem}_bottom_crop.png", apply_crop, log_fn=log
            )
            try:
                img_top = wx.Image(str(crop_top or top_png))
                if not apply_crop:
                    if self.chk_auto_border.IsChecked():
                        auto_crop = self._auto_crop_from_alpha(img_top, margin_px=self._get_border_margin_value())
                        if auto_crop:
                            ui(self._set_crop, auto_crop)
                ui(
                    self._load_and_set_board_images,
                    str(crop_top or top_png),
                    str(crop_bottom or bottom_png),
                )
                set_status("top", "Loading preview...", 95)
                set_status("bottom", "Loading preview...", 95)
                ui(self._set_board_has_images, True)
            except Exception as e:
                log(f"[WARN] Could not load PNG preview: {e}")
            if apply_crop and (crop_top or crop_bottom):
                log(f"[OK] Board images saved: {top_png.name}, {bottom_png.name} (cropped)")
            else:
                log(f"[OK] Board images saved: {top_png.name}, {bottom_png.name}")
            finish()
            return

        render_err = (res_top.stderr or res_top.stdout or "").strip()
        if render_err:
            log(f"[WARN] Render failed, falling back to SVG export: {render_err}")
            set_status("top", "Preparing SVG export...", 15)
            set_status("bottom", "Preparing SVG export...", 15)

        cmd_top = [
            kicad_cli,
            "pcb",
            "export",
            "svg",
            str(pcb),
            "--output",
            str(top_svg),
            "--layers",
            "F.Cu,F.SilkS,Edge.Cuts",
        ]
        cmd_bottom = [
            kicad_cli,
            "pcb",
            "export",
            "svg",
            str(pcb),
            "--output",
            str(bottom_svg),
            "--layers",
            "B.Cu,B.SilkS,Edge.Cuts",
        ]

        svg_results = {}

        def run_svg_export(side: str, cmd):
            try:
                set_status(side, "Starting SVG export...", 25)
                res = subprocess.run(cmd, capture_output=True, text=True, **_subprocess_no_window_kwargs())
                svg_results[side] = res
                set_status(side, "Finishing SVG export...", 55)
            except Exception as e:
                svg_results[side] = e

        t_svg_top = threading.Thread(target=run_svg_export, args=("top", cmd_top))
        t_svg_bottom = threading.Thread(target=run_svg_export, args=("bottom", cmd_bottom))
        t_svg_top.start()
        t_svg_bottom.start()
        t_svg_top.join()
        t_svg_bottom.join()

        res_top = svg_results.get("top")
        res_bottom = svg_results.get("bottom")
        if isinstance(res_top, Exception) or isinstance(res_bottom, Exception):
            err = res_top if isinstance(res_top, Exception) else res_bottom
            log(f"[ERROR] kicad-cli call failed: {err}")
            finish()
            return
        set_status("top", "SVG export done...", 70)
        set_status("bottom", "SVG export done...", 70)

        if res_top.returncode != 0:
            err = res_top.stderr.strip() or res_top.stdout.strip() or "Unknown error"
            log(f"[ERROR] Top image export failed: {err}")
            finish()
            return

        if res_bottom.returncode != 0:
            err = res_bottom.stderr.strip() or res_bottom.stdout.strip() or "Unknown error"
            log(f"[ERROR] Bottom image export failed: {err}")
            finish()
            return

        converter, mode = self._find_svg_converter()
        if converter and top_svg.exists() and bottom_svg.exists():
            log("[INFO] Converting SVGs to PNG for preview...")
            set_status("top", "Preparing conversion...", 75)
            set_status("bottom", "Preparing conversion...", 75)
            try:
                def run_convert(side: str, src_svg: Path, dst_png: Path):
                    set_status(side, "Converting...", 85)
                    if mode == "magick":
                        subprocess.run(
                            [converter, str(src_svg), str(dst_png)],
                            capture_output=True,
                            text=True,
                            **_subprocess_no_window_kwargs(),
                        )
                    elif mode == "rsvg":
                        subprocess.run(
                            [converter, str(src_svg), "-o", str(dst_png)],
                            capture_output=True,
                            text=True,
                            **_subprocess_no_window_kwargs(),
                        )
                    elif mode == "inkscape":
                        subprocess.run(
                            [converter, str(src_svg), "--export-type=png", f"--export-filename={dst_png}"],
                            capture_output=True,
                            text=True,
                            **_subprocess_no_window_kwargs(),
                        )

                t_conv_top = threading.Thread(target=run_convert, args=("top", top_svg, top_png))
                t_conv_bottom = threading.Thread(target=run_convert, args=("bottom", bottom_svg, bottom_png))
                t_conv_top.start()
                t_conv_bottom.start()
                t_conv_top.join()
                t_conv_bottom.join()
            except Exception as e:
                log(f"[WARN] SVG conversion failed: {e}")
            set_status("top", "Finishing conversion...", 92)
            set_status("bottom", "Finishing conversion...", 92)

        if top_png.exists():
            self.base_top_image_path = str(top_png)
            self.base_bottom_image_path = str(bottom_png)
            crop_top = self._apply_crop_to_png(
                top_png, output_dir / f"{pcb.stem}_top_crop.png", apply_crop, log_fn=log
            )
            crop_bottom = self._apply_crop_to_png(
                bottom_png, output_dir / f"{pcb.stem}_bottom_crop.png", apply_crop, log_fn=log
            )
            try:
                ui(
                    self._load_and_set_board_images,
                    str(crop_top or top_png),
                    str(crop_bottom or bottom_png),
                )
                set_status("top", "Loading preview...", 98)
                set_status("bottom", "Loading preview...", 98)
                ui(self._set_board_has_images, True)
            except Exception as e:
                log(f"[WARN] Could not load PNG preview: {e}")
        else:
            ui(
                self._set_board_images,
                self._make_placeholder_bitmap((520, 360), "Top SVG saved (no PNG preview)"),
                self._make_placeholder_bitmap((520, 360), "Bottom SVG saved (no PNG preview)"),
            )
            set_status("top", "Loading preview...", 98)
            set_status("bottom", "Loading preview...", 98)

        log(
            f"[OK] Board images saved: {top_svg.name}, {bottom_svg.name}"
            + (f" (PNG preview: {top_png.name}, {bottom_png.name})" if top_png.exists() else "")
        )
        finish()
