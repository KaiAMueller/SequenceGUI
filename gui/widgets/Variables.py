import re

import PySide6.QtCore as QtC
import PySide6.QtWidgets as QtW

import gui.crate as crate
import gui.widgets.Design as Design
import gui.widgets.Dock as Dock
import gui.widgets.Input as Input
import gui.widgets.MultiRun as MultiRun
import gui.widgets.Viewer as Viewer
from gui.widgets.VariableTooltip import VariableTooltip, expressionHint
from gui.boolean_values import is_boolean, parse_boolean, resolve_boolean, state_text


def activeVariables():
    snapshot = MultiRun.currentlyRunningVariables
    return crate.variables if snapshot is None else snapshot


def resolveBoolean(value, location):
    return resolve_boolean(value, activeVariables(), location)


def replacer(text):
    # Resolve whole Boolean names before legacy substring replacements.
    # Otherwise a numeric alias F can corrupt a Boolean alias RFEnable.
    entries = [v for v in activeVariables().values() if not v.get("isDir") and v.get("alias")]
    booleans = [v for v in entries if is_boolean(v)]
    strings = [v for v in entries if not is_boolean(v)]
    changed = True
    counter = 0
    while changed:
        changed = False
        for variable in booleans:
            alias = variable["alias"]
            if alias in text:
                pattern = rf"(?<!\w){re.escape(alias)}(?!\w)"
                text, count = re.subn(pattern, str(int(variable["value"])), text)
                changed |= count > 0
        for variable in strings:
            alias = variable["alias"]
            if alias in text:
                text = text.replace(alias, variable["value"])
                changed = True
        counter += 1
        if counter > 100:
            raise ValueError(f"Infinite loop in variable: {text}")
    return text


def previewState(value):
    """Use saved defaults in the editor even while another scan is queueing."""
    try:
        return resolve_boolean(value, crate.variables)
    except ValueError:
        return None  # broken reference, never show as ON


def previewText(value):
    state = previewState(value)
    if isinstance(value, dict):
        name = str(value.get("variable", "?"))
        return ("$" if state is not None else "?") + name.split("/")[-1]
    return "?" if state is None else state_text(state)


def previewColor(value):
    state = previewState(value)
    if state is None:
        return (1, .3, 0)
    return (0, 1, 0) if state else (0, 0, 0)


def bindingHint(value):
    state = previewState(value)
    label = "Invalid Boolean binding" if state is None else f"Defaults to {state_text(state)}"
    return f"${value.get('variable', '?')}\n{label}"


def previewHint(text, binding):
    if isinstance(binding, dict):
        details = expressionHint(text.partition("\n")[2])
        return "\n".join(filter(None, [bindingHint(binding), details]))
    return expressionHint(text)


def setSwitchPreview(button, text, data):
    """Keep the $ marker visible in narrow sequence columns."""
    switch = data.get("switch")
    if data.get("switch_enable") and isinstance(switch, dict):
        first, newline, rest = text.partition("\n")
        first = button.fontMetrics().elidedText(first, QtC.Qt.TextElideMode.ElideRight, 60)
        button.setText(first + newline + rest)
        button.setToolTip(previewHint(text, switch))
    else:
        button.setText(text)
        button.setToolTip("")


class BooleanButton(QtW.QPushButton):
    """An ON/OFF control with explicit, reversible variable binding."""

    def __init__(self, default, changedCallback, configure=None, labelWidth=None):
        super().__init__()
        self.setFont(Design.ValueFont())
        self.setCheckable(True)
        self.setAutoDefault(False)
        VariableTooltip(self)
        self.labelWidth = labelWidth
        self.changedCallback = changedCallback
        self.configure = configure
        self.set(default)
        self.clicked.connect(self.onClicked)

    def set(self, value):
        self.value = value
        state = previewState(value)
        self.setChecked(state is True)
        text = previewText(value)
        if isinstance(value, dict):
            if self.labelWidth is not None:
                text = self.fontMetrics().elidedText(text, QtC.Qt.TextElideMode.ElideRight, self.labelWidth)
            self.setToolTip(f"{bindingHint(value)}\nClick to change or unbind.")
        else:
            self.setToolTip("Click to toggle. Right-click to select a Boolean variable.")
        self.setText(text)

    def get(self):
        return self.value

    def onClicked(self):
        if isinstance(self.value, dict):
            self.set(self.value)
            self.showMenu()
        else:
            self.selectValue(self.isChecked())

    def selectValue(self, value):
        self.set(value)
        self.changedCallback(value)

    def createMenu(self):
        menu = QtW.QMenu()

        def option(title, value):
            action = menu.addAction(title)
            action.setCheckable(True)
            action.setChecked(value == self.value)
            action.triggered.connect(lambda checked=False: self.selectValue(value))

        option("Fixed ON", True)
        option("Fixed OFF", False)
        menu.addSection("Boolean variables")
        choices = sorted(name for name, data in crate.variables.items() if is_boolean(data))
        for name in choices:
            option(f'{name}   ({state_text(crate.variables[name]["value"])})', {"variable": name})
        if not choices:
            menu.addAction("Create a Boolean in Variables first").setEnabled(False)
        if self.configure is not None:
            menu.addSeparator()
            menu.addAction("Port settings…", self.configure)
        return menu

    def showMenu(self):
        menu = self.createMenu()
        menu.exec(self.mapToGlobal(self.rect().bottomLeft()))

    def contextMenuEvent(self, event):
        event.accept()
        self.showMenu()


def refreshBindings():
    """Update the open sequence without closing any configuration dialogs."""
    import gui.widgets.SequenceEditor as SequenceEditor
    import gui.widgets.TableSequenceView as Table

    editor = getattr(SequenceEditor.dock, "configWidget", None)
    if editor is not None:
        for segment in editor.segments():
            segment.configWidgets["enabled"].set(
                crate.Sequences.segmentGet(editor.name, segment.name, "enabled")
            )
            for port in getattr(segment, "portStateWidgets", {}).values():
                for key in ("state", "switch"):
                    if key in port.configWidgets:
                        port.configWidgets[key].set(port.getValue(key))
                        port.updatePreviewWidget()
            if hasattr(segment, "refreshDuration"):
                segment.refreshDuration()
    if Table.dock is not None:
        Table.updateTable()


dock = None
title = "🔤 Variables"


class Dock(Dock.ListConfigDockExtension):
    def __init__(self, gui):
        super(Dock, self).__init__(
            title=title,
            gui=gui,
            widgetClass=Widget,
            itemKind="Variable",
            backendCallbacks=crate.Variables,
            icon="🔤",
        )
        global dock
        dock = self

    def loadCrate(self):
        super(Dock, self).loadCrate(crate.variables)


class Widget(Design.VBox):
    def __init__(self, name, dock):
        self.name = name
        self.dock = dock
        value = crate.Variables.getValue(self.name, "value")
        self.typeField = Input.ComboBox(
            itemsGenerateFunction=lambda: ["Numeric", "Boolean"],
            default="Boolean" if isinstance(value, bool) else "Numeric",
            changedCallback=self.changeType,
        )
        self.defaultValueField = Input.TextField(
            default="" if isinstance(value, bool) else value,
            replacer=replacer,
            reader=str,
            changedCallback=lambda text: crate.Variables.ValueChange(self.name, "value", text),
            dontUpdateMetrics=True,
        )
        self.booleanField = Input.ToggleButton(
            changedCallback=lambda state: crate.Variables.ValueChange(self.name, "value", state),
        )
        self.booleanHint = Design.HintText("Right-click an ON/OFF button in a sequence to bind this variable.")
        self.booleanHint.setWordWrap(True)
        self.aliasField = Input.TextField(
            default=crate.Variables.getValue(self.name, "alias"),
            reader=self.aliasReader,
            changedCallback=lambda value: crate.Variables.ValueChange(self.name, "alias", value),
            dontUpdateMetrics=True,
        )
        super(Widget, self).__init__(
            Design.HBox("Type", 1, self.typeField),
            Design.HBox("Default value", 1, self.defaultValueField, self.booleanField),
            Design.HBox("Alias", 1, self.aliasField),
            self.booleanHint,
            Design.Spacer(),
            Design.HBox(Design.Spacer(), Viewer.InfoButton(crate.variables[self.name])),
        )
        self.valueChange("value", value)

    def changeType(self, kind):
        current = crate.Variables.getValue(self.name, "value")
        usage = crate.Variables.firstUsage(self.name)
        if usage:
            self.valueChange("value", current)
            Design.errorDialog("Variable in use", f"Remove {self.name} from {usage} before changing its type.")
            return
        if kind == "Boolean":
            try:
                new = parse_boolean(current)
            except ValueError:
                if not Design.confirmationDialog("Boolean variable", "Replace the existing value with OFF?"):
                    self.valueChange("value", current)
                    return
                new = False
        else:
            new = str(int(current))
        crate.Variables.ValueChange(self.name, "value", new)

    def aliasReader(self, alias):
        try:
            float(alias)
            return None
        except ValueError:
            pass
        for variableName, variableData in crate.variables.items():
            if self.name == variableName:
                continue
            if variableData["isDir"]:
                continue
            alias2 = crate.Variables.getValue(variableName, "alias")
            if alias in alias2 or alias2 in alias:
                return None
        return alias

    def valueChange(self, valueName, value):
        if valueName == "alias":
            self.aliasField.set(value)
            return
        boolean = isinstance(value, bool)
        self.typeField.set("Boolean" if boolean else "Numeric")
        self.defaultValueField.setVisible(not boolean)
        self.booleanField.setVisible(boolean)
        self.booleanHint.setVisible(boolean)
        if boolean:
            self.booleanField.set(value)
        else:
            self.defaultValueField.set(value)
