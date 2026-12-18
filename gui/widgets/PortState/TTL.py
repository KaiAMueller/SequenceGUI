import PySide6.QtWidgets as QtW

import gui.widgets.Design as Design
import gui.widgets.Variables as Variables
import gui.widgets.PortState.PortState as PortState


class Widget(PortState.Widget):
    def __init__(self, segment, portName):
        super(Widget, self).__init__(segment, portName, ConfigDialog)

        self.configWidgets["state"] = Variables.BooleanButton(
            default=self.getValue("state"),
            changedCallback=self.getChangedCallback("state"),
        )
        self.updatePreviewWidget()

    def generatePreviewWidget(self):
        widget = Variables.BooleanButton(
            default=self.getValue("state"),
            configure=self.openConfigButtonClicked,
            labelWidth=64,
            changedCallback=self.getChangedCallback("state"),
        )
        widget.setObjectName("medium")
        return widget

    def updatePreviewWidget(self):
        self.previewWidget.set(self.getValue("state"))

    def getTableViewInfo(self):
        return getTableViewInfo(self.getData())


def getTableViewInfo(data):
    tv = {
        "text": Variables.previewText(data["state"]),
        "color": Variables.previewColor(data["state"]),
    }
    tv["next_text"] = tv["text"]
    tv["next_color"] = tv["color"]
    return tv


class ConfigDialog(PortState.ConfigDialog):
    def generateConfigurationWidgets(self):
        return Design.VBox(
            Design.HBox(QtW.QLabel("State"), Design.Spacer(), self.configWidgets["state"]),
        )
