"""Offline compiler and Qt tests. Run with the normal SequenceGUI Python environment."""

import ast
import copy
from contextlib import ExitStack
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

# The offline tests use real Qt widgets and stop at the scheduler boundary.
# Allow testing without the optional connection to a sipyco installation.
try:
    import sipyco.pc_rpc
except ModuleNotFoundError:
    for module in ("sipyco", "sipyco.asyncio_tools", "sipyco.pc_rpc", "sipyco.broadcast", "sipyco.sync_struct"):
        sys.modules[module] = MagicMock()

from PySide6.QtWidgets import QApplication

import gui.crate as crate
import gui.compiler as compiler
import gui.settings as settings
import gui.widgets.MultiRun as MultiRun
import gui.widgets.SequenceEditor as SequenceEditor
import gui.widgets.Sequence as Sequence
import gui.widgets.Variables as Variables
import gui.widgets.Datalist as Datalist
from gui.boolean_values import parse_boolean
import gui.widgets.TableSequenceView as Table
from gui.scan_plan import build_scan_plan


def variable(name, value):
    return {"isDir": False, "alias": name, "value": value}


def segment(ms="1", **ports):
    return {
        "type": "portstate", "ports": ports, "rpcs": {}, "enabled": True,
        "duration": {"text": ms, "unit": {"text": "ms", "factor": .001}},
    }


def sequence(**segments):
    return {"isDir": False, "segments": segments, "appearances": {}, "pre_compile_rpc": None}


def metadata(code):
    for node in ast.walk(ast.parse(code)):
        if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                and node.func.attr == "set_dataset" and node.args[0].value == "sequenceJson"):
            return json.loads(ast.literal_eval(node.args[1]))
    raise AssertionError("sequenceJson missing")


class TestCoreScan(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        crate.Config.init()

    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.temp = stack.enter_context(tempfile.TemporaryDirectory())
        stack.enter_context(patch.object(crate.FileManager, "cratePath", self.temp + "/"))
        self.saveCrateData = crate.FileManager.saveCrateData
        stack.enter_context(patch.object(crate.FileManager, "saveCrateData"))
        stack.enter_context(patch.object(compiler.Playlist, "sequenceCompiled"))
        stack.enter_context(patch.object(compiler, "submit_experiment_file"))
        stack.enter_context(patch.object(crate.History, "updateText"))
        stack.enter_context(patch.object(SequenceEditor, "dock", MagicMock()))
        stack.enter_context(patch.object(Table, "dock", MagicMock()))
        stack.enter_context(patch.object(MultiRun, "dock", MagicMock()))
        stack.enter_context(patch.object(Variables, "dock", MagicMock()))
        stack.enter_context(patch.object(MultiRun, "currentlyRunningVariables", None))
        stack.enter_context(patch.object(settings, "data", {}))
        stack.enter_context(patch.object(settings, "saveSettings"))
        settings.loadMissingDefaults()
        self.dimensions = {
            "dim0": {"steps": "2", "variables": {
                "F": {"mode": "linear", "min": "4", "max": "5"},
                "P": {"mode": "data list", "datalist": [0, .25]},
            }},
            "dim1": {"steps": "3", "variables": {
                "T": {"mode": "linear", "min": "1", "max": "3"},
            }},
        }
        rf = copy.deepcopy(crate.Sequences.DEFAULT_PORTSTATE_VALUES["artiq.coredevice.ad9912"])
        rf["freq"]["text"] = "F"
        rf["phase"] = "P"
        stack.enter_context(patch.multiple(
            crate,
            variables={k: variable(k, v) for k, v in (("F", "8"), ("P", "0"), ("T", "2"))},
            sequences={"test": sequence(a=segment("T", RF=rf))},
            multiruns={"scan": {"isDir": False, "mode": "scan", "dimensions": self.dimensions}},
            labsetup={"RF": {"module": "artiq.coredevice.ad9912", "device": "urukul1_ch0", "isDir": False}},
            device_db={"urukul1_ch0": {"arguments": {"cpld_device": "urukul1_cpld"}}},
            config={"artiqVersion": "8"}, rpcs={}, undoStack=[], redoStack=[],
            gui=SimpleNamespace(windows=[]),
        ))

    def test_preview_and_one_submission(self):
        widget = MultiRun.Widget("scan", None)
        before = copy.deepcopy(crate.variables)
        plan = widget.coreScanPlan()
        points = compiler.compileScanPoints("test", plan)
        preview = MultiRun.ScanPreview("test", points, .012)
        self.assertEqual(preview.table.rowCount(), 6)
        self.assertEqual(preview.table.columnCount(), 4)
        self.assertEqual(preview.table.item(4, 1).text(), "0.25")
        with patch.object(widget, "selectSequence", return_value="test"), \
                patch.object(MultiRun.Design, "confirmationDialog", return_value=True), \
                patch.object(MultiRun.Design, "errorDialog") as error, \
                patch.object(MultiRun.artiq_master_manager, "test_mode", False):
            widget.runCoreScan()
            error.assert_not_called()
        compiler.submit_experiment_file.assert_called_once()
        job = compiler.submit_experiment_file.call_args.kwargs
        self.assertAlmostEqual(job["duration"], .012)
        code = Path(job["file"]).read_text(encoding="utf-8")
        blocks = metadata(code)
        self.assertEqual([b["parameters"] for b in blocks], plan)
        for entry, point in zip(blocks, plan):
            state = entry["subsequence"][0]["ports"]["RF"]
            self.assertEqual(state["freq"], point["F"] * 1e6)
            self.assertEqual(state["phase"], point["P"])
            self.assertAlmostEqual(entry["duration"], point["T"] * .001)
        self.assertEqual(crate.variables, before)
        self.assertIsNone(MultiRun.currentlyRunningVariables)

    def test_generated_six_point_experiment_on_fake_devices(self):
        # Exercise the generated prepare/run bodies, including which switch
        # method is called at each simulated point boundary.
        crate.variables["Gate"] = variable("Gate", False)
        crate.sequences["test"]["segments"]["a"]["ports"]["RF"]["switch"] = {"variable": "Gate"}
        plan = build_scan_plan({
            "dim0": {"steps": 3, "variables": {
                "F": {"mode": "linear", "min": 4, "max": 6},
                "P": {"mode": "data list", "datalist": [0, .25, .5]},
            }},
            "dim1": {"steps": 2, "variables": {"Gate": {"mode": "OFF / ON"}}},
        }, variables=crate.variables)
        settings.data["relativeTimestamps"] = False
        code, code_id, duration = compiler.compileCoreScanCode("test", plan)
        tree = ast.parse(code)
        tree.body = [node for node in tree.body if isinstance(node, ast.ClassDef)]
        times = []
        context = {
            "EnvExperiment": object, "kernel": lambda fn: fn, "ms": .001,
            "delay": lambda seconds: None, "now_mu": lambda: 0, "at_mu": times.append,
        }
        exec(compile(tree, "<fake devices>", "exec"), context)
        job = context[tree.body[0].name]()
        job.core = MagicMock()
        job.core.seconds_to_mu.side_effect = lambda value: round(value * 1e9)
        job.codeID = code_id
        job.set_dataset = MagicMock()
        job.sequence_gui_rpc = MagicMock()
        job.urukul1_cpld = MagicMock()
        rf = job.urukul1_ch0 = MagicMock()
        rf.frequency_to_ftw.side_effect = lambda x: x
        rf.turns_to_pow.side_effect = lambda x: x
        job.prepare()
        job.run()
        self.assertAlmostEqual(duration, .012)
        self.assertEqual(times, [2_000_000 * i for i in range(7)])
        self.assertEqual([x[0] for x in rf.sw.method_calls], ["off", "on"] * 3)
        self.assertEqual([(x.args[0], x.kwargs["pow_"]) for x in rf.set_mu.call_args_list],
                         [(f * 1e6, p) for f, p in ((4, 0), (5, .25), (6, .5)) for _ in range(2)])

    def test_point_scoped_timing_and_sampler(self):
        crate.labsetup["adc"] = {"module": "artiq.coredevice.sampler", "device": "sampler0"}
        sample = crate.Sequences.DEFAULT_PORTSTATE_VALUES["artiq.coredevice.sampler"]
        crate.sequences["child"] = sequence(a=segment("T", adc=sample))
        block = {"type": "subsequence", "enabled": True, "subsequence": "child", "repeats": "2"}
        crate.sequences["test"] = sequence(**{str(i): segment() for i in range(11)}, nested=block)
        for relative in (False, True):
            settings.data["relativeTimestamps"] = relative
            code, _, duration = compiler.compileCoreScanCode("test", [{"T": i} for i in range(1, 13)])
            self.assertAlmostEqual(duration, .288)
            keys = [node.attr for node in ast.walk(ast.parse(code))
                    if isinstance(node, ast.Attribute) and isinstance(node.ctx, ast.Store)]
            self.assertEqual(len(keys), len(set(keys)))
            self.assertEqual(len([s for s in keys if s.startswith("dsampler0_")]), 12)
            self.assertIn("dsampler0_core_scan_11_11_0_data_ch_", code)

    def test_failure_does_not_leave_overrides(self):
        before = copy.deepcopy(crate.variables)
        with self.assertRaises(ValueError):
            compiler.submitCoreScan("test", [{"P": 0}, {"P": 2}])
        self.assertIsNone(MultiRun.currentlyRunningVariables)
        self.assertEqual(crate.variables, before)
        compiler.submit_experiment_file.assert_not_called()

    def test_limits_and_pre_compile_rpc(self):
        plan = build_scan_plan(self.dimensions)
        with self.assertRaisesRegex(ValueError, "100"):
            compiler.submitCoreScan("test", plan * 17)
        crate.sequences["test"]["pre_compile_rpc"] = "hello"
        with self.assertRaisesRegex(ValueError, "RPC"):
            compiler.submitCoreScan("test", plan)
        compiler.submit_experiment_file.assert_not_called()

    def add_gated_ports(self):
        crate.variables["Gate"] = variable("Gate", False)
        ports = crate.sequences["test"]["segments"]["a"]["ports"]
        for label, module, device in (
            ("Pulse", "ttl", "ttl0"), ("Old", "ad9910", "urukul0_ch0"),
            ("MW", "adf5356", "mirny0_ch0"),
        ):
            module = "artiq.coredevice." + module
            crate.labsetup[label] = {"isDir": False, "module": module, "device": device}
            ports[label] = copy.deepcopy(crate.Sequences.DEFAULT_PORTSTATE_VALUES[module])
            crate.device_db[device] = {"arguments": {
                "channel": 0, "cpld_device": device.split("_")[0] + "_cpld",
            }}
        for label in ports:
            ports[label]["state" if label == "Pulse" else "switch"] = {"variable": "Gate"}
        return ports

    def test_boolean_switches_in_normal_and_core_code(self):
        ports = self.add_gated_ports()
        code, _, _ = compiler.compileCode("test")
        self.assertIn("self.ttl0.off()", code)
        for device in ("urukul0_ch0", "urukul1_ch0", "mirny0_ch0"):
            self.assertIn(f"self.{device}.sw.off()", code)
        crate.labsetup["Pulse"]["inverted"] = True
        self.dimensions["dim1"]["variables"]["Gate"] = {"mode": "OFF / ON"}
        plan = build_scan_plan(self.dimensions, variables=crate.variables)
        code, _, _ = compiler.compileCoreScanCode("test", plan)
        blocks = metadata(code)
        for point, block in zip(plan, blocks):
            actual = block["subsequence"][0]["ports"]
            self.assertIs(actual["Pulse"]["state"], not point["Gate"])
            for name in ("Old", "MW", "RF"):
                self.assertIs(actual[name]["switch"], point["Gate"])
        self.assertEqual(code.count("self.urukul1_ch0.sw.on()"), 2)
        self.assertEqual(code.count("self.ttl0.on()"), 4)
        self.assertIs(crate.variables["Gate"]["value"], False)
        self.assertEqual(ports["RF"]["switch"], {"variable": "Gate"})

    def test_switch_disabled_is_distinct_from_off(self):
        ports = self.add_gated_ports()
        for name in ("Old", "RF", "MW"):
            ports[name]["switch_enable"] = False
        code, _, _ = compiler.compileCode("test", repetitions=3)
        self.assertNotIn(".sw.", code)
        compiled = metadata(code)[0]["subsequence"][0]["ports"]
        for name in ("Old", "RF", "MW"):
            self.assertIsNone(compiled[name]["switch"])

    def test_conditional_segments_change_nested_timing(self):
        crate.variables["Gate"] = variable("Gate", False)
        conditional = segment("4")
        conditional["enabled"] = {"variable": "Gate"}
        crate.sequences["child"] = sequence(a=segment("1"), b=conditional)
        block = {"type": "subsequence", "subsequence": "child", "repeats": "2", "enabled": True}
        crate.sequences["test"] = sequence(b=block, last=segment("3"))
        points = compiler.compileScanPoints("test", [{"Gate": False}, {"Gate": True}])
        self.assertAlmostEqual(points[0]["duration"], .005)
        self.assertAlmostEqual(points[1]["duration"], .013)
        self.assertAlmostEqual(points[1]["events"][1]["time"], .010)
        self.assertEqual(len(points[0]["events"][0]["subsequence"]), 1)
        self.assertEqual(len(points[1]["events"][0]["subsequence"]), 2)
        self.assertEqual(float(crate.Sequences.displayDuration(block)["text"]), 2.)
        block["enabled"] = {"variable": "Gate"}
        self.assertAlmostEqual(compiler.getDurationValue("test"), .003)

    def test_missing_or_untyped_reference_does_not_run(self):
        for ref in ("F", "Missing"):
            crate.sequences["test"]["segments"]["a"]["ports"]["RF"]["switch"] = {"variable": ref}
            with self.assertRaisesRegex(ValueError, "Boolean"):
                compiler.submitCoreScan("test", [{"T": 2}])
            self.assertIsNone(MultiRun.currentlyRunningVariables)
            compiler.submit_experiment_file.assert_not_called()
        for value in ("0", "OFF", 0, False, "false"):
            self.assertIs(parse_boolean(value), False)

    def test_empty_point_is_reported_before_submission(self):
        crate.variables["Gate"] = variable("Gate", True)
        crate.sequences["test"]["segments"]["a"]["enabled"] = {"variable": "Gate"}
        with self.assertRaisesRegex(ValueError, "point 2"):
            compiler.submitCoreScan("test", [{"Gate": True}, {"Gate": False}])
        compiler.submit_experiment_file.assert_not_called()

    def test_ordinary_multirun_queue_matches_core(self):
        self.add_gated_ports()
        self.dimensions["dim1"]["variables"]["Gate"] = {
            "mode": "data list", "datalist": ["on", "OFF", 0],
        }
        widget = MultiRun.Widget("scan", None)
        points = widget.coreScanPlan()
        preview = MultiRun.ScanPreview("test", compiler.compileScanPoints("test", points), .012)
        self.assertEqual(preview.table.item(1, 3).text(), "OFF")
        with patch.object(widget, "selectSequence", return_value="test"), \
                patch.object(MultiRun.Design, "confirmationDialog", return_value=True), \
                patch.object(MultiRun.Design, "ProgressDialog"):
            widget.scanRun()
        self.assertIsNone(MultiRun.currentlyRunningVariables)
        self.assertEqual(compiler.submit_experiment_file.call_count, len(points))
        for job, point in zip(compiler.submit_experiment_file.call_args_list, points):
            data = metadata(Path(job.kwargs["file"]).read_text(encoding="utf-8"))
            self.assertIs(data[0]["ports"]["RF"]["switch"], point["Gate"])
            self.assertEqual(data[0]["ports"]["RF"]["freq"], point["F"] * 1e6)
        self.assertIs(crate.variables["Gate"]["value"], False)
        with patch.object(compiler, "compileAndRun", side_effect=RuntimeError), \
                patch.object(MultiRun.Design, "ProgressDialog"), self.assertRaises(RuntimeError):
            widget.queueScan("test", points, len(points), None, False)
        self.assertIsNone(MultiRun.currentlyRunningVariables)

    def test_variable_editor_type_and_data_list(self):
        crate.variables["Gate"] = variable("Gate", "0")
        editor = Variables.Widget("Gate", None)
        self.assertEqual(editor.typeField.currentText(), "Numeric")
        Variables.dock.widgetValueChange.side_effect = lambda name, key, value: editor.valueChange(key, value)
        editor.typeField.setCurrentText("Boolean")
        self.assertIs(crate.variables["Gate"]["value"], False)
        editor.booleanField.click()
        self.assertIs(crate.variables["Gate"]["value"], True)
        self.assertEqual(Variables.replacer("Gate * 2"), "1 * 2")
        self.assertEqual(Variables.replacer("GateDelay"), "GateDelay")
        crate.undo()
        self.assertIs(crate.variables["Gate"]["value"], False)
        crate.undo()
        self.assertEqual(editor.typeField.currentText(), "Numeric")
        self.assertEqual(crate.variables["Gate"]["value"], "0")
        crate.redo()
        self.assertEqual(editor.typeField.currentText(), "Boolean")
        widget = MultiRun.Widget("scan", None)
        MultiRun.dock.configWidget = widget
        row = widget.dimensionWidgets["dim0"]
        row.addVariableActionClicked("Gate")
        entry = row.variableWidgets["Gate"]
        self.assertEqual(entry.modeField.currentText(), "OFF / ON")
        self.assertEqual(entry.modeField.findText("linear"), -1)
        entry.modeField.setCurrentText("data list")
        dialog = Datalist.Dialog([False, True], lambda values: None, boolean=True)
        self.assertEqual(dialog.listWidget.toPlainText(), "OFF, ON")
        dialog.listWidget.setPlainText("0, 2")
        self.assertFalse(dialog.saveButton.isEnabled())
        dialog.listWidget.setPlainText("true, OFF")
        self.assertEqual(dialog.datalist, [True, False])
        self.assertTrue(dialog.saveButton.isEnabled())
        with patch.object(Datalist, "datalistDialog", return_value=dialog.datalist):
            entry.datalistField.click()
        self.assertIs(widget.coreScanPlan()[0]["Gate"], True)
        crate.undo()
        self.assertEqual(entry.datalistField.text(), "OFF, ON")

    def test_bind_all_widgets_and_restore_fixed_value(self):
        ports = self.add_gated_ports()
        for name in ports:
            ports[name]["state" if name == "Pulse" else "switch"] = True
        editor = Sequence.Widget("test", SequenceEditor.dock)
        SequenceEditor.dock.configWidget = editor
        self.app.processEvents()
        seg = editor.getSegment("a")
        for label, port in seg.portStateWidgets.items():
            button = port.previewWidget if label == "Pulse" else port.configWidgets["switch"]
            menu = button.createMenu()
            options = [a for a in menu.actions() if a.text().startswith("Gate ")]
            self.assertEqual(len(options), 1)
            options[0].trigger()
            self.assertEqual(button.get(), {"variable": "Gate"})
            self.assertFalse(button.isChecked())
            self.assertIn("$Gate", port.previewWidget.text())
            self.assertEqual(port.getTableViewInfo()["color"], (0, 0, 0))
        header = seg.configWidgets["enabled"]
        header.selectValue({"variable": "Gate"})
        self.assertFalse(header.isChecked())
        crate.Variables.ValueChange("Gate", "value", True)
        self.assertTrue(header.isChecked())
        for port in seg.portStateWidgets.values():
            self.assertEqual(port.getTableViewInfo()["color"], (0, 1, 0))
        header.selectValue(False)
        header.click()
        self.assertIs(header.get(), True)
        crate.undo()
        crate.undo()
        self.assertEqual(header.get(), {"variable": "Gate"})
        crate.redo()
        self.assertIs(header.get(), False)

    def test_hover_reveals_complete_names_and_paths(self):
        from PySide6.QtCore import QEvent
        from PySide6.QtGui import QHelpEvent
        from PySide6.QtWidgets import QToolTip

        ports = self.add_gated_ports()
        gate = "flags/" + "clock_gate_" * 9 + "pulse"
        crate.variables[gate] = variable("enabled_gate", True)
        segment = crate.sequences["test"]["segments"]["a"]
        segment["enabled"] = {"variable": gate}
        for key in ("RF", "MW", "Old", "Pulse"):
            ports[key]["state" if key == "Pulse" else "switch"] = {"variable": gate}
        crate.variables["timing/ramsey_duration"] = variable("pulse_time", "2")
        segment["duration"]["text"] = "pulse_time * 2"
        editor = Sequence.Widget("test", SequenceEditor.dock)
        SequenceEditor.dock.configWidget = editor
        self.addCleanup(editor.close)
        self.addCleanup(QToolTip.hideText)
        editor.resize(440, 360)
        editor.show()
        self.app.processEvents()
        seg = editor.getSegment("a")

        def hover(widget):
            point = widget.rect().center()
            event = QHelpEvent(QEvent.Type.ToolTip, point, widget.mapToGlobal(point))
            self.app.sendEvent(widget, event)
            return QToolTip.text()

        header = seg.configWidgets["enabled"]
        self.assertNotIn(gate, header.text())
        for widget in [header] + [port.previewWidget for port in seg.portStateWidgets.values()]:
            tip = hover(widget)
            self.assertIn("$" + gate, tip.replace("\n", ""))
            self.assertIn("Defaults to ON", tip)
        self.assertIn("F MHz", hover(seg.portStateWidgets["RF"].previewWidget))
        duration = seg.configWidgets["duration"].lineEdit
        self.assertIn("pulse_time * 2", hover(duration))
        self.assertIn("timing/ramsey_duration", hover(duration))
        duration.setText("F")
        self.assertEqual(hover(duration), "F")
        self.assertEqual(seg.width(), 150)

    def test_hover_uses_aliases_without_evaluating_fields(self):
        from gui.widgets.VariableTooltip import expressionHint

        crate.variables["offsets/rf_frequency"] = variable("dds_freq", "10")
        self.assertIn("offsets/rf_frequency", expressionHint("dds_freq + 2"))
        self.assertEqual(expressionHint("dds_freq_offset"), "")
        self.assertEqual(expressionHint("100 MHz"), "")
        self.assertEqual(expressionHint("F + 2"), "F + 2")

    def test_rename_and_persistence(self):
        ports = self.add_gated_ports()
        self.dimensions["dim1"]["variables"]["Gate"] = {"mode": "OFF / ON"}
        crate.sequences["test"]["segments"]["a"]["enabled"] = {"variable": "Gate"}
        crate.Variables.Rename("Gate", "Flags/RF")
        self.assertEqual(ports["RF"]["switch"], {"variable": "Flags/RF"})
        self.assertIn("Flags/RF", self.dimensions["dim1"]["variables"])
        crate.undo()
        self.assertEqual(ports["Old"]["switch"], {"variable": "Gate"})
        self.assertIn("Gate", self.dimensions["dim1"]["variables"])
        # Save and reopen a real temporary crate, including the device database.
        previous = os.getcwd()
        try:
            os.chdir(self.temp)
            crate.FileManager.cratePath = "crate/"
            with patch.object(crate.FileManager, "saveCrateData", self.saveCrateData):
                crate.FileManager.save()
            Path("crate/device_db.py").write_text(f"device_db = {crate.device_db!r}", encoding="utf-8")
            crate.variables, crate.sequences, crate.multiruns = {}, {}, {}
            success, message = crate.FileManager.load("crate/")
            self.assertTrue(success, message)
        finally:
            os.chdir(previous)
        self.assertEqual(crate.sequences["test"]["segments"]["a"]["enabled"], {"variable": "Gate"})
        self.assertEqual(crate.multiruns["scan"]["dimensions"], self.dimensions)
        self.assertIs(crate.variables["Gate"]["value"], False)
        with patch.object(Variables.Design, "errorDialog") as error:
            crate.Variables.Delete("Gate")
            error.assert_called_once()
        self.assertIn("Gate", crate.variables)
        self.assertTrue(compiler.compileScanPoints("test", [{"Gate": True}]))

    def test_guard_and_cancel(self):
        widget = MultiRun.Widget("scan", None)
        with patch.object(widget, "selectSequence", return_value="test") as select, \
                patch.object(MultiRun.Design, "confirmationDialog", return_value=False), \
                patch.object(MultiRun.Design, "errorDialog") as error, \
                patch.object(MultiRun.artiq_master_manager, "test_mode", True):
            widget.runCoreScan()
            select.assert_not_called()
            error.assert_called_once()
            MultiRun.artiq_master_manager.test_mode = False
            widget.runCoreScan()
            select.assert_called_once()
        compiler.submit_experiment_file.assert_not_called()

    def test_conditional_sampler_and_alias_precedence(self):
        crate.variables["RFEnable"] = variable("RFEnable", True)
        self.assertEqual(Variables.replacer("RFEnable * F"), "1 * 8")
        crate.labsetup["adc"] = {"module": "artiq.coredevice.sampler", "device": "sampler0"}
        acquire = segment(adc=crate.Sequences.DEFAULT_PORTSTATE_VALUES["artiq.coredevice.sampler"])
        acquire["enabled"] = {"variable": "RFEnable"}
        crate.sequences["test"]["segments"]["acquire"] = acquire
        plan = [{"RFEnable": False}, {"RFEnable": True}]
        code, _, duration = compiler.compileCoreScanCode("test", plan)
        self.assertAlmostEqual(duration, .005)
        self.assertNotIn("dsampler0_core_scan_0_", code)
        self.assertIn("dsampler0_core_scan_1_1_data_ch_", code)
        self.assertNotIn("pass", code.split("def analyze(self):")[-1])

    def test_rpc_gets_its_own_point_in_nested_sequence(self):
        import gui.widgets.RPC as RPC
        from gui.widgets.Playlist import RunObserver

        crate.variables["Gate"] = variable("Gate", False)
        data = segment()
        data["rpcs"] = {"observe": {"args": "F Gate", "kargs": {}}}
        crate.sequences["child"] = sequence(rpc=data)
        crate.sequences["test"] = sequence(a={
            "type": "subsequence", "subsequence": "child", "repeats": "1", "enabled": True,
        })
        plan = [{"F": 4, "Gate": False}, {"F": 5, "Gate": True}]
        code_id = compiler.submitCoreScan("test", plan)
        code = Path(compiler.submit_experiment_file.call_args.kwargs["file"]).read_text(encoding="utf-8")
        self.assertIn('runScanPoint(0, "observe", 4, 0,', code)
        self.assertIn('runScanPoint(1, "observe", 5, 1,', code)
        playlist = RunObserver()
        _, name, variables = compiler.Playlist.sequenceCompiled.call_args.args
        playlist.addRunInfo(str(code_id), name, variables, **compiler.Playlist.sequenceCompiled.call_args.kwargs)
        playlist.currentRun = str(code_id)
        with patch.object(RPC.Playlist, "dock", SimpleNamespace(runObserver=playlist)), \
                patch.object(RPC, "dock", MagicMock()), \
                patch.dict(RPC.managers, {"observe": {"activeThreadOrProcess": None}}), \
                patch.object(crate.RPC, "getScript", return_value=""), \
                patch.object(crate.RPC, "getValue", return_value="normal"), \
                patch.object(RPC, "executeScript") as execute:
            server = RPC.Server()
            server.runScanPoint(0, "observe")
            server.runScanPoint(1, "observe")
            first, second = [call.args[4] for call in execute.call_args_list]
            self.assertIs(first["Gate"]["value"], False)
            self.assertIs(second["Gate"]["value"], True)
            self.assertEqual(second["F"]["value"], "5")
            self.assertEqual(variables["F"]["value"], "8")
            self.assertIs(variables["Gate"]["value"], False)
            server.setVariable("Gate", "ON")
            self.assertIs(crate.variables["Gate"]["value"], True)
        ordinary, _, _ = compiler.compileCode("test")
        self.assertIn('sequence_gui_rpc.run("observe",', ordinary)
