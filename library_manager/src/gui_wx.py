"""KiCad Library Manager GUI application entry point."""

try:
    from .gui.runtime import _focus_frame, _init_multiprocessing, mp, wx
    from .gui.main_frame import MainFrame
except ImportError:
    from gui.runtime import _focus_frame, _init_multiprocessing, mp, wx
    from gui.main_frame import MainFrame

_MAIN_FRAME = None  # Reuse the window when KiCad invokes the ActionPlugin again.


def get_or_create_main_frame() -> MainFrame:
    """Return the existing main window or create and track one."""
    global _MAIN_FRAME
    if _MAIN_FRAME:
        try:
            if _MAIN_FRAME.IsBeingDeleted():
                _MAIN_FRAME = None
        except Exception:
            _MAIN_FRAME = None
    if _MAIN_FRAME:
        _focus_frame(_MAIN_FRAME)
        return _MAIN_FRAME

    frame = MainFrame()
    _MAIN_FRAME = frame

    def _on_close(event):
        nonlocal frame
        global _MAIN_FRAME
        try:
            event.Skip()
        finally:
            if _MAIN_FRAME is frame:
                _MAIN_FRAME = None

    frame.Bind(wx.EVT_CLOSE, _on_close)
    return frame


class KiCadApp(wx.App):
    """Standalone wx application used when running the source directly."""

    def OnInit(self):
        _init_multiprocessing()
        self.frame = MainFrame()
        self.frame.Show()
        return True


if __name__ == "__main__":
    mp.freeze_support()
    app = KiCadApp(False)
    app.MainLoop()
