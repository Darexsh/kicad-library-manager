"""Interactive board preview and crop-frame widget."""

from .runtime import wx


class BoardPreviewPanel(wx.Panel):
    """Panel that draws a scaled bitmap and interactive crop rectangle overlay."""
    def __init__(self, parent, on_crop_change=None, on_select=None, on_reset=None):
        super().__init__(parent, style=wx.BORDER_SIMPLE)
        self.SetBackgroundStyle(wx.BG_STYLE_PAINT)
        self._bmp = None
        self._scaled = None
        self._last_size = wx.Size(0, 0)
        self._active = False
        self._crop = (0, 100, 0, 100)  # x0, x1, y0, y1 (percent)
        self._image_rect = None  # wx.Rect of scaled bitmap in panel coords
        self._drag_mode = None  # "move" or edges like "l","r","t","b","lt","rb",...
        self._drag_anchor = None  # (x,y) at drag start
        self._crop_at_drag = None
        self._on_crop_change = on_crop_change
        self._on_select = on_select
        self._on_reset = on_reset
        self._loading = False
        self._loading_text = "Rendering..."
        self._loading_progress = None
        self.Bind(wx.EVT_PAINT, self._on_paint)
        self.Bind(wx.EVT_SIZE, self._on_resize)
        if hasattr(wx, "EVT_DPI_CHANGED"):
            self.Bind(wx.EVT_DPI_CHANGED, self._on_dpi_changed)
        self.Bind(wx.EVT_LEFT_DOWN, self._on_left_down)
        self.Bind(wx.EVT_LEFT_UP, self._on_left_up)
        self.Bind(wx.EVT_MOTION, self._on_mouse_move)
        self.Bind(wx.EVT_RIGHT_UP, self._on_right_up)

    def set_bitmap(self, bmp: wx.Bitmap | None):
        self._bmp = bmp if (bmp and bmp.IsOk()) else None
        self._scaled = None
        self.Refresh()

    def set_crop(self, crop: tuple[int, int, int, int]):
        self._crop = crop
        self.Refresh()

    def set_active(self, active: bool):
        self._active = bool(active)
        self.Refresh()

    def get_crop(self) -> tuple[int, int, int, int]:
        return self._crop

    def set_loading(self, loading: bool, text: str | None = None, progress: int | None = None):
        self._loading = loading
        if text:
            self._loading_text = text
        if progress is not None:
            self._loading_progress = max(0, min(100, int(progress)))
        if not loading:
            self._loading_progress = None
        self.Refresh()

    def _on_resize(self, event):
        event.Skip()
        self._scaled = None
        self.Refresh()

    def _on_dpi_changed(self, event):
        self._scaled = None
        self._last_size = wx.Size(0, 0)
        event.Skip()
        self.Refresh()

    def _get_scaled_bitmap(self) -> wx.Bitmap | None:
        if not self._bmp:
            return None
        size = self.GetClientSize()
        if size.width < 10 or size.height < 10:
            return None
        if self._scaled and self._last_size == size:
            return self._scaled
        img = self._bmp.ConvertToImage()
        w, h = img.GetWidth(), img.GetHeight()
        scale = min(size.width / w, size.height / h)
        new_w = max(int(w * scale), 1)
        new_h = max(int(h * scale), 1)
        img = img.Scale(new_w, new_h, wx.IMAGE_QUALITY_HIGH)
        self._scaled = wx.Bitmap(img)
        self._last_size = size
        return self._scaled

    def _on_paint(self, event):
        dc = wx.BufferedPaintDC(self)
        dc.SetBackground(wx.Brush(self.GetBackgroundColour()))
        dc.Clear()
        gdc = None
        try:
            gdc = wx.GCDC(dc)
        except Exception:
            gdc = None

        bmp = self._get_scaled_bitmap()
        if bmp:
            panel_size = self.GetClientSize()
            x = (panel_size.width - bmp.GetWidth()) // 2
            y = (panel_size.height - bmp.GetHeight()) // 2
            self._image_rect = wx.Rect(x, y, bmp.GetWidth(), bmp.GetHeight())
            dc.DrawBitmap(bmp, x, y, True)

            # draw crop rectangle
            x0, x1, y0, y1 = self._crop
            rect_x0 = x + int(bmp.GetWidth() * x0 / 100)
            rect_x1 = x + int(bmp.GetWidth() * x1 / 100)
            rect_y0 = y + int(bmp.GetHeight() * y0 / 100)
            rect_y1 = y + int(bmp.GetHeight() * y1 / 100)
            rect_w = max(rect_x1 - rect_x0, 1)
            rect_h = max(rect_y1 - rect_y0, 1)
            dc.SetPen(wx.Pen(wx.Colour(220, 50, 50), 2))
            # Draw outline using lines to avoid any accidental fill on some backends.
            dc.DrawLine(rect_x0, rect_y0, rect_x1, rect_y0)
            dc.DrawLine(rect_x0, rect_y1, rect_x1, rect_y1)
            dc.DrawLine(rect_x0, rect_y0, rect_x0, rect_y1)
            dc.DrawLine(rect_x1, rect_y0, rect_x1, rect_y1)

        if self._loading:
            panel_size = self.GetClientSize()
            target = gdc if gdc else dc
            target.SetBrush(wx.Brush(wx.Colour(0, 0, 0, 80)))
            target.SetPen(wx.TRANSPARENT_PEN)
            target.DrawRectangle(0, 0, panel_size.width, panel_size.height)
            target.SetTextForeground(wx.Colour(255, 255, 255))
            target.DrawLabel(self._loading_text, wx.Rect(0, 0, panel_size.width, panel_size.height), alignment=wx.ALIGN_CENTER)
            if self._loading_progress is not None:
                bar_w = max(panel_size.width // 2, 120)
                bar_h = 10
                x = (panel_size.width - bar_w) // 2
                y = (panel_size.height // 2) + 18
                target.SetBrush(wx.Brush(wx.Colour(255, 255, 255, 80)))
                target.SetPen(wx.Pen(wx.Colour(255, 255, 255, 120)))
                target.DrawRectangle(x, y, bar_w, bar_h)
                fill_w = int(bar_w * self._loading_progress / 100)
                target.SetBrush(wx.Brush(wx.Colour(80, 200, 120, 200)))
                target.SetPen(wx.TRANSPARENT_PEN)
                target.DrawRectangle(x, y, fill_w, bar_h)

        panel_size = self.GetClientSize()
        target = gdc if gdc else dc
        target.SetBrush(wx.TRANSPARENT_BRUSH)
        target.SetPen(
            wx.Pen(
                wx.Colour(75, 150, 230) if self._active else wx.Colour(110, 110, 110),
                2 if self._active else 1,
            )
        )
        target.DrawRectangle(
            1,
            1,
            max(panel_size.width - 3, 1),
            max(panel_size.height - 3, 1),
        )

    def _on_left_down(self, event):
        if not self._image_rect:
            return
        pos = event.GetPosition()
        if self._on_select:
            self._on_select()
        if not self._image_rect.Contains(pos):
            return
        self._drag_mode = self._hit_test(pos)
        if not self._drag_mode:
            return
        self._drag_anchor = (pos.x, pos.y)
        self._crop_at_drag = self._crop
        self.CaptureMouse()

    def _on_left_up(self, event):
        if self.HasCapture():
            self.ReleaseMouse()
        self._drag_mode = None
        self._drag_anchor = None
        self._crop_at_drag = None

    def _on_mouse_move(self, event):
        if not self._drag_mode or not self._drag_anchor or not self._crop_at_drag:
            return
        if not self._image_rect:
            return
        pos = event.GetPosition()
        new_crop = self._compute_crop_from_drag(pos)
        if new_crop and self._on_crop_change:
            self._on_crop_change(new_crop)

    def _on_right_up(self, event):
        if self._on_reset:
            self._on_reset()

    def _hit_test(self, pos) -> str | None:
        rect = self._image_rect
        if not rect:
            return None
        x0, x1, y0, y1 = self._crop
        left = rect.x + int(rect.width * x0 / 100)
        right = rect.x + int(rect.width * x1 / 100)
        top = rect.y + int(rect.height * y0 / 100)
        bottom = rect.y + int(rect.height * y1 / 100)
        margin = 6

        near_left = abs(pos.x - left) <= margin
        near_right = abs(pos.x - right) <= margin
        near_top = abs(pos.y - top) <= margin
        near_bottom = abs(pos.y - bottom) <= margin

        if near_left and near_top:
            return "lt"
        if near_right and near_top:
            return "rt"
        if near_left and near_bottom:
            return "lb"
        if near_right and near_bottom:
            return "rb"
        if near_left:
            return "l"
        if near_right:
            return "r"
        if near_top:
            return "t"
        if near_bottom:
            return "b"

        if left < pos.x < right and top < pos.y < bottom:
            return "move"
        return None

    def _compute_crop_from_drag(self, pos) -> tuple[int, int, int, int] | None:
        rect = self._image_rect
        if not rect:
            return None
        x0, x1, y0, y1 = self._crop_at_drag
        min_size = 2  # percent

        def clamp(v, lo=0, hi=100):
            return max(min(v, hi), lo)

        # convert mouse to percent
        px = clamp(int((pos.x - rect.x) * 100 / rect.width))
        py = clamp(int((pos.y - rect.y) * 100 / rect.height))

        mode = self._drag_mode
        if mode == "move":
            dx = int((pos.x - self._drag_anchor[0]) * 100 / rect.width)
            dy = int((pos.y - self._drag_anchor[1]) * 100 / rect.height)
            nx0 = clamp(x0 + dx)
            nx1 = clamp(x1 + dx)
            ny0 = clamp(y0 + dy)
            ny1 = clamp(y1 + dy)
            # keep size
            if nx1 - nx0 < min_size:
                nx1 = nx0 + min_size
            if ny1 - ny0 < min_size:
                ny1 = ny0 + min_size
            if nx1 > 100:
                nx0 -= nx1 - 100
                nx1 = 100
            if ny1 > 100:
                ny0 -= ny1 - 100
                ny1 = 100
            if nx0 < 0:
                nx1 -= nx0
                nx0 = 0
            if ny0 < 0:
                ny1 -= ny0
                ny0 = 0
            return (nx0, nx1, ny0, ny1)

        nx0, nx1, ny0, ny1 = x0, x1, y0, y1
        if "l" in mode:
            nx0 = clamp(min(px, nx1 - min_size))
        if "r" in mode:
            nx1 = clamp(max(px, nx0 + min_size))
        if "t" in mode:
            ny0 = clamp(min(py, ny1 - min_size))
        if "b" in mode:
            ny1 = clamp(max(py, ny0 + min_size))
        return (nx0, nx1, ny0, ny1)




# ===============================
# Main GUI Frame
# ===============================
