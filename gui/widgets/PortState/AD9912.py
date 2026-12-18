import PySide6.QtCore as QtC
import PySide6.QtWidgets as QtW

import gui.crate as crate
import gui.util as util
import gui.widgets.Design as Design
import gui.widgets.Input as Input
import gui.widgets.PortState.PortState as PortState
import gui.widgets.Variables as Variables


MODULE = "artiq.coredevice.ad9912"


class Widget(PortState.Widget):
    def __init__(self, segment, portName):
        super().__init__(segment, portName, ConfigDialog)

        for key, states in [
            ("switch_enable", ["Set Switch", "Switch"]),
            ("attenuation_enable", ["Set Attenuation", "Attenuation"]),
            ("freq_enable", ["Set Frequency / Phase", "Frequency / Phase"]),
        ]:
            self.configWidgets[key] = Input.ToggleButton(
                states=states,
                default=self.getValue(key),
                changedCallback=self.getChangedCallback(key),
            )

        self.configWidgets["switch"] = Variables.BooleanButton(
            default=self.getValue("switch"),
            changedCallback=self.getChangedCallback("switch"),
        )
        self.configWidgets["attenuation"] = Input.UnitValueField(
            default=self.getValue("attenuation"),
            allowedUnits=[{"text": "dB", "factor": 1}],
            replacer=Variables.replacer,
            changedCallback=self.getChangedCallback("attenuation"),
        )
        self.configWidgets["freq"] = Input.UnitValueField(
            default=self.getValue("freq"),
            allowedUnits=[
                {"text": "Hz", "factor": 1},
                {"text": "kHz", "factor": 1e3},
                {"text": "MHz", "factor": 1e6},
            ],
            replacer=Variables.replacer,
            changedCallback=self.getChangedCallback("freq"),
        )
        self.configWidgets["phase_label"] = QtW.QLabel("Phase (0-1.0)")
        self.configWidgets["phase"] = Input.TextField(
            default=self.getValue("phase"),
            reader=eval,
            replacer=Variables.replacer,
            changedCallback=self.getChangedCallback("phase"),
        )
        self.updatePreviewWidget()

    def updatePreviewWidget(self):
        text = generatePreviewText(self.getData())
        Variables.setSwitchPreview(self.previewWidget, text, self.getData())

    def valueChange(self, valueName, newValue):
        super().valueChange(valueName, newValue)
        if valueName in ("switch_enable", "attenuation_enable", "freq_enable"):
            self.segment.sequence.alignPorts()

    def getTableViewInfo(self):
        return getTableViewInfo(self.getData())


def _with_defaults(data):
    return {**crate.Sequences.DEFAULT_PORTSTATE_VALUES[MODULE], **data}


def generatePreviewText(data):
    data = _with_defaults(data)
    lines = []
    if data["switch_enable"]:
        lines.append(Variables.previewText(data["switch"]))
    if data["attenuation_enable"]:
        lines.append(util.unitValueToText(data["attenuation"]))
    if data["freq_enable"]:
        lines.append(util.unitValueToText(data["freq"]))
        lines.append(str(data["phase"]))
    return "\n".join(lines) if lines else "empty"


def getTableViewInfo(data):
    data = _with_defaults(data)
    text = generatePreviewText(data)
    color = Variables.previewColor(data["switch"]) if data["switch_enable"] else (0, 0, 0)
    return {
        "text": text,
        "color": color,
        "next_text": text,
        "next_color": color,
    }


class ConfigDialog(PortState.ConfigDialog):
    def generateConfigurationWidgets(self):
        w = self.configWidgets
        return Design.Grid(
            [
                [w["switch_enable"], w["switch"]],
                [w["attenuation_enable"], w["attenuation"]],
                [w["freq_enable"], w["freq"]],
                [w["phase_label"], w["phase"]],
            ],
            alignment=QtC.Qt.AlignmentFlag.AlignLeft,
        )

    def updateVisibility(self):
        if self.isAboutToClose:
            return
        w = self.configWidgets
        w["switch"].setVisible(w["switch_enable"].get())
        w["attenuation"].setVisible(w["attenuation_enable"].get())
        freq_enabled = w["freq_enable"].get()
        for key in ("freq", "phase_label", "phase"):
            w[key].setVisible(freq_enabled)
