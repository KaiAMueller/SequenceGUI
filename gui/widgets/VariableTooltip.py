"""Show full variable names without widening the sequence columns."""

import re
from textwrap import wrap

import PySide6.QtCore as QtC
import PySide6.QtGui as QtG
import PySide6.QtWidgets as QtW


def expressionHint(text):
    """Keep the original expression and identify aliases without evaluating it."""
    # The crate imports the input widgets as part of its own initialization.
    import gui.crate as crate

    lines = []
    paths = {}
    for line in text.splitlines():
        matched = False
        for name, data in (crate.variables or {}).items():
            alias = data.get("alias")
            if data.get("isDir") or not alias or alias not in line:
                continue
            if re.search(rf"(?<!\w){re.escape(alias)}(?!\w)", line):
                matched = True
                if name != alias:
                    paths[alias] = name
        if matched and line not in paths:
            lines.append(line)
    lines.extend(f"{alias} → {name}" for alias, name in paths.items())
    return "\n".join(lines)


def wrapHint(text):
    """Split even identifiers without spaces so they fit on a small screen."""
    return "\n".join(part for line in text.splitlines()
                     for part in wrap(line, width=64, break_on_hyphens=False, drop_whitespace=False))


class VariableTooltip(QtC.QObject):
    """Use a short hover delay even in a floating sequence dock."""

    def __init__(self, widget):
        super().__init__(widget)
        self.timer = QtC.QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.show)
        widget.installEventFilter(self)

    def eventFilter(self, widget, event):
        kind = event.type()
        if kind == QtC.QEvent.Type.Enter:
            # Leave standard help on fixed ON/OFF buttons at the system delay.
            if not widget.toolTip() or widget.toolTip().startswith("$"):
                self.timer.start(250)
        elif kind in (QtC.QEvent.Type.Leave, QtC.QEvent.Type.Hide,
                      QtC.QEvent.Type.MouseButtonPress, QtC.QEvent.Type.KeyPress):
            self.timer.stop()
        elif kind == QtC.QEvent.Type.ToolTip:
            return self.show()
        return False

    def show(self):
        widget = self.parent()
        if not widget.isVisible() or QtW.QApplication.mouseButtons():
            return False
        # A bound button has the original path in its tooltip even though
        # its displayed label has already been shortened to fit.
        text = widget.toolTip() or expressionHint(widget.text())
        if not text:
            return False
        QtW.QToolTip.showText(QtG.QCursor.pos(), wrapHint(text), widget, widget.rect())
        return True
