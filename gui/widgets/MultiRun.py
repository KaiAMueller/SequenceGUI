import copy
import time

import PySide6.QtCore as QtC
import PySide6.QtWidgets as QtW

import gui.artiq_master_manager as artiq_master_manager
import gui.compiler
import gui.crate as crate
import gui.widgets.Design as Design
import gui.widgets.Dock as Dock
import gui.widgets.Input as Input
import gui.widgets.RPC as RPC
import gui.widgets.SequenceEditor as SequenceEditor
import gui.widgets.Viewer as Viewer
from gui.boolean_values import is_boolean, state_text
from gui.scan_plan import CORE_SCAN_LIMIT, apply_scan_point, build_scan_plan, iter_scan_points, scan_size

currentlyRunningVariables = None

dock = None
title = "🔁 Multi Run"


class Dock(Dock.ListConfigDockExtension):
    def __init__(self, gui):
        super(Dock, self).__init__(
            title=title,
            gui=gui,
            itemKind="MultiRun",
            widgetClass=Widget,
            backendCallbacks=crate.MultiRun,
            icon="🔁",
        )

        self.coreScanCodeButton = Design.IconButton(
            "🗔",
            self.showCoreScanCode
        )

        self.coreScanCodeButton.setToolTip(
            "Generate and display Core Scan ARTIQ code"
        )

        self.coreScanCodeButton.setEnabled(False)

        global dock
        dock = self

        self.runButton = Design.RunButton()
        self.runButton.setText("▶ Queue")
        self.runButton.setFont(Design.ValueFont())
        self.runButton.setToolTip("Queue one ARTIQ experiment per scan point")
        self.runButton.setEnabled(False)
        self.runButton.clicked.connect(self.run)

        self.coreScanPreviewButton = Design.Button(
            "Preview",
            size="medium"
        )
        self.coreScanPreviewButton.setToolTip(
            "Core Scan: preview all scan points in execution order"
        )
        self.coreScanPreviewButton.setEnabled(False)
        self.coreScanPreviewButton.clicked.connect(self.previewCoreScan)

        self.coreScanRunButton = Design.RunButton()
        self.coreScanRunButton.setText("▶ Core")
        self.coreScanRunButton.setFont(Design.ValueFont())

        self.coreScanRunButton.setToolTip(
            "Execute the entire scan in one ARTIQ experiment"
        )

        self.coreScanRunButton.setEnabled(False)

        self.coreScanRunButton.clicked.connect(
            self.runCoreScan
        )

        self.setRightWidget(
            Design.HBox(
                self.coreScanPreviewButton,
                self.coreScanCodeButton,
                self.coreScanRunButton,
                self.runButton
            )
        )

    def loadCrate(self):
        super(Dock, self).loadCrate(crate.multiruns)

    def changeSelection(self, newSelection):
        super().changeSelection(newSelection)
        self.runButton.setEnabled(newSelection is not None)
        self.coreScanPreviewButton.setEnabled(newSelection is not None)
        self.coreScanRunButton.setEnabled(newSelection is not None)
        self.coreScanCodeButton.setEnabled(newSelection is not None)

    def run(self):
        if self.configWidget is not None:
            self.configWidget.run()

    def runCoreScan(self):
        if self.configWidget is not None:
            self.configWidget.runCoreScan()


    def previewCoreScan(self):
        if self.configWidget is not None:
            self.configWidget.previewCoreScan()

    def showCoreScanCode(self):
        if self.configWidget is not None:
            self.configWidget.previewCoreScan(show_code=True)


class ScanPreview(Design.DialogDesign):
    """Display every point in the same order used for submission."""

    def __init__(self, sequence, points, total_duration):
        super().__init__("Core Scan Preview", "🔁")
        names = list(points[0]["parameters"])
        self.table = QtW.QTableWidget(len(points), len(names) + 1)
        self.table.setHorizontalHeaderLabels([*names, "Duration (s)"])
        self.table.setSelectionBehavior(QtW.QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setAlternatingRowColors(True)
        self.table.setWordWrap(False)
        self.table.horizontalHeader().setMinimumSectionSize(max(85, 550 // (len(names) + 1)))
        self.table.setEditTriggers(QtW.QAbstractItemView.EditTrigger.NoEditTriggers)
        for row, point in enumerate(points):
            cells = [
                state_text(v) if isinstance(v, bool) else str(v)
                for v in (point["parameters"][name] for name in names)
            ]
            cells.append(f'{point["duration"]:.9g}')
            for col, value in enumerate(cells):
                item = QtW.QTableWidgetItem(value)
                item.setTextAlignment(QtC.Qt.AlignmentFlag.AlignCenter)
                self.table.setItem(row, col, item)
        self.table.resizeColumnsToContents()
        self.table.horizontalHeader().setStretchLastSection(True)
        done = Design.Button("Done")
        done.clicked.connect(self.accept)
        self.frameLayout.addWidget(QtW.QLabel(
            f"{sequence}  ·  {len(points)} points  ·  {total_duration:.9g} s total"
        ))
        self.frameLayout.addWidget(self.table)
        self.frameLayout.addWidget(done)
        self.resize(620, min(500, 140 + 34 * len(points)))


class Widget(Design.VBox):
    def __init__(self, name, dock):
        self.name = name
        self.dock = dock
        self.dimensionWidgets = {dimension: Dimension(dimension, self.name) for dimension in crate.MultiRun.getValue(self.name, "dimensions").keys()}
        self.dimensionWidgetsLayout = Design.VBox(*list(self.dimensionWidgets.values()))
        self.modeComboBox = Input.ComboBox(
            itemsGenerateFunction=lambda: [
                "scan",
                "monte carlo",
                "differential evolution",
            ],
            default=crate.MultiRun.getValue(self.name, "mode"),
            changedCallback=lambda mode: crate.MultiRun.ValueChange(self.name, "mode", mode),
        )
        
        
        self.addDimensionButton = Design.AlignedButton("Add Dimension")
        self.addDimensionButton.setFlat(True)
        self.addDimensionButton.clicked.connect(lambda: crate.MultiRun.DimensionAdd(self.name))
        super(Widget, self).__init__(
            Design.HBox(
                QtW.QLabel("mode"),
                self.modeComboBox,
                Design.Spacer(),
                Viewer.InfoButton(crate.multiruns[self.name]),
            ),
            Design.HintText("Variables in one dimension step together. The last dimension changes fastest."),
            self.dimensionWidgetsLayout,
            self.addDimensionButton,
            Design.Spacer(),
        )

    def valueChange(self, valueName, value):
        if valueName == "mode":
            self.modeComboBox.setCurrentText(value)
            stepsEnabled = value == "scan"
            for dimensionWidget in self.dimensionWidgets.values():
                dimensionWidget.stepsField.setVisible(stepsEnabled)
                dimensionWidget.stepsLabel.setVisible(stepsEnabled)


    def addDimensionWidget(self, dimension):
        self.dimensionWidgets[dimension] = Dimension(dimension, self.name)
        self.dimensionWidgetsLayout.layout().addWidget(self.dimensionWidgets[dimension])

    def deleteDimensionWidget(self, dimension):
        self.dimensionWidgetsLayout.layout().removeWidget(self.dimensionWidgets[dimension])
        self.dimensionWidgets[dimension].deleteLater()
        self.dimensionWidgets.pop(dimension)

    def run(self):
        if artiq_master_manager.test_mode:
            Design.errorDialog("Error", "Test device_db is active. Cannot run on Hardware.")
            return
        if crate.MultiRun.getValue(self.name, "mode") == "scan":
            self.scanRun()
        else:
            Design.errorDialog("Error", "Not implemented.")

    def selectSequence(self, title):
        return Design.comboBoxDialog(
            title,
            "Select a sequence to scan",
            [name for name, data in crate.sequences.items() if not data.get("isDir", False)],
            defaultOption=SequenceEditor.dock.list.currentSelection,
        )

    def coreScanPlan(self):
        if crate.MultiRun.getValue(self.name, "mode") != "scan":
            raise ValueError("Only scan mode is supported.")
        return build_scan_plan(
            crate.MultiRun.getValue(self.name, "dimensions"),
            variables=crate.variables,
            max_points=CORE_SCAN_LIMIT,
        )

    def previewCoreScan(self, show_code=False):
        try:
            plan = self.coreScanPlan()
            sequence = self.selectSequence("Core Scan")
            if not sequence:
                return
            points = gui.compiler.compileScanPoints(sequence, plan)
            code, _, duration = gui.compiler.generateCoreScanCode(sequence, points)
            if show_code:
                Viewer.Dialog(code).exec()
            else:
                ScanPreview(sequence, points, duration).exec()
        except Exception as e:
            Design.errorDialog("Core Scan Error", str(e))

    def scanRun(self):
        if currentlyRunningVariables is not None:
            Design.errorDialog("MultiRun", "Another MultiRun is already active.")
            return
        sequence = self.selectSequence("MultiRun")
        if not sequence:
            return
        try:
            dimensions = crate.MultiRun.getValue(self.name, "dimensions")
            runCount = scan_size(dimensions)
            if not Design.confirmationDialog(
                "Scan", f'MultiRun sequence "{sequence}"? This will queue {runCount} runs.'
            ):
                return
            points = iter_scan_points(dimensions, variables=crate.variables)
        except (ValueError, KeyError, TypeError, OverflowError) as e:
            Design.errorDialog("MultiRun", str(e))
            return
        pre_compile_rpc = crate.Sequences.getSequenceValue(sequence, "pre_compile_rpc")
        wait_for_pre_compile_rpc_finish = False
        if pre_compile_rpc is not None:
            if crate.RPC.getValue(pre_compile_rpc, "mode") != "normal":
                wait_for_pre_compile_rpc_finish = Design.confirmationDialog(
                    "Pre-Compile RPC",
                    f'Pre-Compile RPC "{pre_compile_rpc}" is not in normal mode, means they will all run in parallel. Wait for each RPC completion before compiling next?',
                )
        self.queueScan(sequence, points, runCount, pre_compile_rpc, wait_for_pre_compile_rpc_finish)

    def queueScan(self, sequence, points, runCount, pre_compile_rpc, wait_for_rpc):
        global currentlyRunningVariables
        progress = Design.ProgressDialog("Scan", "Queueing runs...")
        cancelled = False

        def cancel():
            nonlocal cancelled
            cancelled = True

        progress.onClose = cancel
        progress.show()
        currentlyRunningVariables = copy.deepcopy(crate.variables)
        try:
            for index, parameters in enumerate(points):
                while not cancelled and wait_for_rpc and RPC.isRPCActive(pre_compile_rpc):
                    time.sleep(0.1)
                    QtC.QCoreApplication.processEvents()
                if cancelled:
                    Design.infoDialog("Scan", f"Cancelled after {index} of {runCount} runs.")
                    break
                apply_scan_point(currentlyRunningVariables, parameters)
                gui.compiler.compileAndRun(sequence)
                progress.setProgress((index + 1) / runCount)
                QtC.QCoreApplication.processEvents()
        finally:
            currentlyRunningVariables = None
            progress.close()

    def runCoreScan(self):
        if artiq_master_manager.test_mode:
            Design.errorDialog("Core Scan", "Test device_db is active. Cannot run on hardware.")
            return
        try:
            plan = self.coreScanPlan()
            sequence = self.selectSequence("Core Scan")
            if not sequence:
                return
            if not Design.confirmationDialog(
                "Core Scan",
                f"Execute '{sequence}' with {len(plan)} points in one ARTIQ experiment?",
            ):
                return
            gui.compiler.submitCoreScan(sequence, plan)
        except Exception as e:
            Design.errorDialog("Core Scan Error", str(e))


class Dimension(Design.Frame):
    def __init__(self, dimension, multirun):
        self.dimension = dimension
        self.multirun = multirun
        self.variableWidgets = {name: Variable(name, self.dimension, self.multirun) for name in crate.MultiRun.getDimensionValue(self.multirun, self.dimension, "variables").keys()}
        self.variableWidgetsLayout = Design.VBox(*list(self.variableWidgets.values()))

        self.addVariableButton = Design.AlignedButton("Add Variable")
        self.addVariableButton.setFlat(True)
        self.addVariableButton.clicked.connect(self.addVariableButtonClicked)

        self.stepsField = Input.TextField(
            default=crate.MultiRun.getDimensionValue(self.multirun, self.dimension, "steps"),
            reader=int,
            changedCallback=lambda value: crate.MultiRun.DimensionValueChange(self.multirun, self.dimension, "steps", value),
            dontUpdateMetrics=True,
        )
        self.stepsLabel = QtW.QLabel("steps")
        stepsVisible = crate.MultiRun.getValue(self.multirun, "mode") == "scan"
        if not stepsVisible:
            self.stepsField.setVisible(False)
            self.stepsLabel.setVisible(False)
        self.stepsField.setFixedWidth(40)
        self.valueFields = {
            "steps": self.stepsField,
        }
        
        self.menu = QtW.QMenu()
        self.menu.addAction(
            "Delete Dimension",
            lambda: crate.MultiRun.DimensionDelete(self.multirun, self.dimension),
        )

        super(Dimension, self).__init__(
            Design.VBox(
                Design.HBox(
                    Design.HintText(f"{self.dimension}"),
                    Design.Spacer(),
                    self.stepsLabel,
                    self.stepsField,
                ),
                self.variableWidgetsLayout,
                Design.HBox(Design.Spacer(), self.addVariableButton),
            )
        )

    def contextMenuEvent(self, event):
        self.menu.exec(event.globalPos())

    def valueChange(self, valueName, value):
        self.valueFields[valueName].set(value)

    def addVariableButtonClicked(self):
        usedVariables = []
        for dimData in crate.MultiRun.getValue(self.multirun, "dimensions").values():
            usedVariables += list(dimData["variables"].keys())
        menu = Design.MenuSelectFromDirList(crate.variables, self.addVariableActionClicked, removedOptions=usedVariables)
        menu.exec(self.addVariableButton.mapToGlobal(QtC.QPoint(0, self.addVariableButton.height())))

    def addVariableActionClicked(self, variableName):
        if variableName is None or variableName == "":
            return
        if variableName in crate.MultiRun.getDimensionValue(self.multirun, self.dimension, "variables"):
            Design.errorDialog("Error", f'Variable "{variableName}" already exists.')
            return
        crate.MultiRun.VariableAdd(self.multirun, self.dimension, variableName)

    def addVariableWidget(self, variableName):
        if variableName is None or variableName == "" or variableName in self.variableWidgets:
            return
        self.variableWidgets[variableName] = Variable(variableName, self.dimension, self.multirun)
        self.variableWidgetsLayout.layout().addWidget(self.variableWidgets[variableName])

    def deleteVariableWidget(self, variableName):
        if variableName not in self.variableWidgets:
            return
        self.variableWidgetsLayout.layout().removeWidget(self.variableWidgets[variableName])
        self.variableWidgets[variableName].deleteLater()
        self.variableWidgets.pop(variableName)


class Variable(Design.HBox):
    def __init__(self, name, dimension, multirun):
        self.name = name
        self.dimension = dimension
        self.multirun = multirun
        boolean = is_boolean(crate.variables.get(name, {}))
        modes = ["OFF / ON", "ON / OFF", "data list"] if boolean else ["linear", "data list"]
        self.modeField = Input.ComboBox(
            itemsGenerateFunction=lambda: modes,
            default=crate.MultiRun.getVariableValue(self.multirun, self.dimension, self.name, "mode"),
            changedCallback=lambda mode: crate.MultiRun.VariableValueChange(self.multirun, self.dimension, self.name, "mode", mode),
        )
        if boolean:
            self.modeField.setToolTip("Alternate states at each step or enter an explicit list.")
        self.minField = Input.TextField(
            default=crate.MultiRun.getVariableValue(self.multirun, self.dimension, self.name, "min"),
            reader=eval,
            changedCallback=lambda value: crate.MultiRun.VariableValueChange(self.multirun, self.dimension, self.name, "min", value),
            dontUpdateMetrics=True,
        )
        self.maxField = Input.TextField(
            default=crate.MultiRun.getVariableValue(self.multirun, self.dimension, self.name, "max"),
            reader=eval,
            changedCallback=lambda value: crate.MultiRun.VariableValueChange(self.multirun, self.dimension, self.name, "max", value),
            dontUpdateMetrics=True,
        )
        datalist = crate.MultiRun.getVariableValue(self.multirun, self.dimension, self.name, "datalist")

        def describe(values):
            if not values:
                return "empty"
            if boolean:
                try:
                    labels = [state_text(v) for v in values]
                except ValueError:
                    return "Invalid list"
                if len(labels) <= 3:
                    return ", ".join(labels)
                return f"{labels[0]} ... {labels[-1]} ({len(labels)} points)"
            return f"{values[0]} ... {values[-1]} ({len(values)} points)"

        self.datalistField = Input.DatalistEditor(
            boolean=boolean,
            textGenerator=describe,
            default=datalist,
            changedCallback=lambda value: crate.MultiRun.VariableValueChange(self.multirun, self.dimension, self.name, "datalist", value),
        )
        self.valueFields = {
            "datalist": self.datalistField,
            "mode": self.modeField,
            "min": self.minField,
            "max": self.maxField,
        }
        self.minField.setFixedWidth(60)
        self.maxField.setFixedWidth(60)
        self.removeButton = Design.DeleteButton()
        self.removeButton.clicked.connect(lambda: crate.MultiRun.VariableDelete(self.multirun, self.dimension, self.name))
        self.linearSettings = Design.HBox(
            "from",
            self.minField,
            QtW.QLabel("to"),
            self.maxField,
        )
        self.datasetSettings = Design.HBox(
            self.datalistField,
        )
        super(Variable, self).__init__(
            Design.Spacer(),
            self.name,
            self.modeField,
            self.linearSettings,
            self.datasetSettings,
            self.removeButton,
        )
        self.updateVisibility()

    def updateVisibility(self):
        mode = crate.MultiRun.getVariableValue(self.multirun, self.dimension, self.name, "mode")
        self.linearSettings.setVisible(mode == "linear")
        self.datasetSettings.setVisible(mode == "data list")

    def valueChange(self, valueName, value):
        self.valueFields[valueName].set(value)
        if valueName == "mode":
            self.updateVisibility()
