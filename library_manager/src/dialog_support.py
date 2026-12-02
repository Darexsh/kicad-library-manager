"""Consistent, wrapped modal dialogs used by the plugin and its GUI."""

import wx
from wx.lib.wordwrap import wordwrap


def _dip(window, value: int) -> int:
    """Scale a layout measurement for the current display DPI."""
    if hasattr(window, "FromDIP"):
        return window.FromDIP(value)
    return value


def _message_icon(style: int):
    if style & wx.ICON_ERROR:
        return wx.ART_ERROR
    if style & wx.ICON_WARNING:
        return wx.ART_WARNING
    if style & wx.ICON_QUESTION:
        return wx.ART_QUESTION
    if style & wx.ICON_INFORMATION:
        return wx.ART_INFORMATION
    return None


def show_message(parent, message: str, caption: str, style: int = wx.OK | wx.ICON_INFORMATION):
    """Show an app-styled modal message with wrapped text and standard button IDs."""
    dialog = wx.Dialog(parent, title=caption, style=wx.DEFAULT_DIALOG_STYLE)
    padding = _dip(dialog, 14)
    gap = _dip(dialog, 10)
    max_text_width = _dip(dialog, 520)
    min_text_width = _dip(dialog, 320)

    content = wx.BoxSizer(wx.VERTICAL)
    message_row = wx.BoxSizer(wx.HORIZONTAL)

    art_id = _message_icon(style)
    if art_id:
        icon_size = _dip(dialog, 32)
        bitmap = wx.ArtProvider.GetBitmap(
            art_id,
            wx.ART_MESSAGE_BOX,
            wx.Size(icon_size, icon_size),
        )
        if bitmap.IsOk():
            icon = wx.StaticBitmap(dialog, bitmap=bitmap)
            message_row.Add(icon, 0, wx.ALIGN_TOP | wx.RIGHT, gap)

    dc = wx.ClientDC(dialog)
    dc.SetFont(dialog.GetFont())
    wrapped_message = wordwrap(
        str(message),
        max_text_width,
        dc,
        breakLongWords=True,
    )
    text = wx.StaticText(dialog, label=wrapped_message)
    text.SetMinSize(wx.Size(min_text_width, -1))
    message_row.Add(text, 1, wx.EXPAND)
    content.Add(message_row, 1, wx.EXPAND | wx.ALL, padding)

    if style & wx.YES_NO:
        button_ids = [wx.ID_YES, wx.ID_NO]
        if style & wx.CANCEL:
            button_ids.append(wx.ID_CANCEL)
    else:
        button_ids = [wx.ID_OK]

    button_sizer = wx.StdDialogButtonSizer()
    buttons = {}
    for button_id in button_ids:
        button = wx.Button(dialog, id=button_id)
        button.Bind(
            wx.EVT_BUTTON,
            lambda event, result=button_id: dialog.EndModal(result),
        )
        button_sizer.AddButton(button)
        buttons[button_id] = button
    button_sizer.Realize()
    content.Add(
        button_sizer,
        0,
        wx.ALIGN_RIGHT | wx.LEFT | wx.RIGHT | wx.BOTTOM,
        padding,
    )

    default_id = (
        wx.ID_NO
        if style & wx.NO_DEFAULT and wx.ID_NO in buttons
        else button_ids[0]
    )
    buttons[default_id].SetDefault()
    escape_id = (
        wx.ID_CANCEL
        if wx.ID_CANCEL in buttons
        else wx.ID_NO
        if wx.ID_NO in buttons
        else wx.ID_OK
    )
    dialog.SetEscapeId(escape_id)
    dialog.SetSizerAndFit(content)
    dialog.CentreOnParent()

    try:
        return dialog.ShowModal()
    finally:
        dialog.Destroy()
