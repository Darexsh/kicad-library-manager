"""EasyEDA component download and project-library import tab."""

from .runtime import (
    _make_queue,
    _set_bold_labels,
    _start_worker,
    set_button_icon,
    wx,
)
from .easyeda_workers import _easyeda_import_worker


class EasyedaImportTab(wx.Panel):
    """Download LCSC/EasyEDA symbol, footprint, and 3D assets into the project."""

    def __init__(self, parent, log_callback=None):
        wx.Panel.__init__(self, parent)
        self.log_callback = log_callback
        self._queue = None
        self._worker = None
        self._timer = None

        layout = wx.BoxSizer(wx.VERTICAL)
        box = wx.StaticBox(self, label="Download EasyEDA components")
        box_sizer = wx.StaticBoxSizer(box, wx.VERTICAL)

        intro = wx.StaticText(
            self,
            label=(
                "Enter one or more LCSC part numbers (for example C2040). "
                "The selected assets are converted and added to this project's libraries."
            ),
        )
        intro.Wrap(760)
        box_sizer.Add(intro, 0, wx.EXPAND | wx.ALL, 8)

        id_row = wx.BoxSizer(wx.HORIZONTAL)
        id_row.Add(
            wx.StaticText(self, label="LCSC part number(s):"),
            0,
            wx.ALIGN_CENTER_VERTICAL | wx.RIGHT,
            8,
        )
        self.txt_part_numbers = wx.TextCtrl(
            self,
            style=wx.TE_PROCESS_ENTER,
        )
        self.txt_part_numbers.SetHint("C2040, C20197")
        id_row.Add(self.txt_part_numbers, 1, wx.EXPAND)
        box_sizer.Add(id_row, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, 8)

        options_row = wx.BoxSizer(wx.HORIZONTAL)
        self.chk_symbol = wx.CheckBox(self, label="Symbol")
        self.chk_footprint = wx.CheckBox(self, label="Footprint")
        self.chk_model = wx.CheckBox(self, label="3D model")
        self.chk_overwrite = wx.CheckBox(self, label="Overwrite existing assets")
        for control in (self.chk_symbol, self.chk_footprint, self.chk_model):
            control.SetValue(True)
            options_row.Add(control, 0, wx.RIGHT | wx.ALIGN_CENTER_VERTICAL, 16)
        options_row.Add(self.chk_overwrite, 0, wx.ALIGN_CENTER_VERTICAL)
        box_sizer.Add(options_row, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, 8)

        target = wx.StaticText(
            self,
            label="Destination: the configured project symbol, footprint, and 3D libraries.",
        )
        target.Wrap(760)
        target.SetForegroundColour(wx.Colour(105, 105, 105))
        box_sizer.Add(target, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, 8)

        self.btn_import = wx.Button(self, label="DOWNLOAD TO PROJECT")
        set_button_icon(self.btn_import, wx.ART_GO_DOWN)
        self.btn_import.SetMinSize((-1, 32))
        _set_bold_labels(self.btn_import)
        box_sizer.Add(self.btn_import, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 8)
        layout.Add(box_sizer, 0, wx.EXPAND | wx.ALL, 8)

        self.lbl_status = wx.StaticText(self, label="Ready. An internet connection is required.")
        layout.Add(self.lbl_status, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, 8)

        self.log_ctrl = wx.TextCtrl(
            self,
            style=wx.TE_MULTILINE | wx.TE_READONLY | wx.HSCROLL,
        )
        self.log_ctrl.SetMinSize((-1, 180))
        layout.Add(self.log_ctrl, 1, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, 8)
        self.SetSizer(layout)

        self.btn_import.Bind(wx.EVT_BUTTON, self.on_import)
        self.txt_part_numbers.Bind(wx.EVT_TEXT_ENTER, self.on_import)

    def _append_log(self, message: str) -> None:
        if self.log_ctrl:
            self.log_ctrl.AppendText(message.rstrip() + "\n")
        if self.log_callback:
            self.log_callback(message)

    @staticmethod
    def _parse_part_numbers(value: str) -> list[str]:
        values = value.replace(",", " ").replace(";", " ").split()
        return list(dict.fromkeys(item.strip().upper() for item in values if item.strip()))

    def on_import(self, event):
        part_numbers = self._parse_part_numbers(self.txt_part_numbers.GetValue())
        if not part_numbers:
            self.lbl_status.SetLabel("Enter at least one LCSC part number.")
            return

        options = {
            "symbol": self.chk_symbol.GetValue(),
            "footprint": self.chk_footprint.GetValue(),
            "model": self.chk_model.GetValue(),
        }
        if not any(options.values()):
            self.lbl_status.SetLabel("Select at least one asset type.")
            return

        self.btn_import.Disable()
        self.lbl_status.SetLabel(f"Preparing to import {len(part_numbers)} component(s)...")
        self.log_ctrl.Clear()
        self._queue = _make_queue()
        self._worker = _start_worker(
            _easyeda_import_worker,
            (part_numbers, options, self.chk_overwrite.GetValue(), self._queue),
        )
        if not self._timer:
            self._timer = wx.Timer(self)
            self.Bind(wx.EVT_TIMER, self._poll_worker, self._timer)
        self._timer.Start(150)

    def _poll_worker(self, event):
        finished = False
        succeeded = failed = 0
        while True:
            try:
                message = self._queue.get_nowait()
            except Exception:
                break

            kind = message[0]
            if kind == "progress":
                self.lbl_status.SetLabel(message[1])
            elif kind == "log":
                self._append_log(message[1])
            elif kind == "result":
                imported = ", ".join(message[1].get("imported", []))
                part_number = message[1].get("part_number", "")
                self._append_log(f"[OK] {part_number}: {imported}")
            elif kind == "error":
                self._append_log(f"[ERROR] {message[1]}: {message[2]}")
            elif kind == "complete":
                _, succeeded, failed = message
                finished = True

        if finished or (self._worker and not self._worker.is_alive()):
            if self._timer:
                self._timer.Stop()
            if self._worker and self._worker.is_alive():
                self._worker.join(timeout=0)
            self.btn_import.Enable()
            self.lbl_status.SetLabel(
                f"Finished: {succeeded} succeeded, {failed} failed."
                if finished
                else "Import stopped before reporting a result. See the application log."
            )

    def Destroy(self):
        if self._timer and self._timer.IsRunning():
            self._timer.Stop()
        return wx.Panel.Destroy(self)


__all__ = ["EasyedaImportTab"]
