import copy

import gui.crate as crate
import gui.crate.FileManager
import gui.widgets.Variables
import gui.widgets.Design as Design
import gui.widgets.MultiRun as MultiRun

DEFAULT_VALUES = {
    "value": "0",
}


def getValue(variableName, valueName):
    variable = crate.variables[variableName]
    if valueName not in variable:
        if valueName == "alias":
            variable[valueName] = variableName.split("/")[-1]
        else:
            variable[valueName] = copy.deepcopy(DEFAULT_VALUES[valueName])
    return variable[valueName]


class Add(crate.Actions.Add):
    def __init__(self, variableName, variableData):
        if "value" not in variableData:
            variableData["value"] = "0"
        if "alias" not in variableData:
            variableData["alias"] = variableName.split("/")[-1]
        super(Add, self).__init__(variableName, variableData)

    def description(variableName):
        return f"{gui.widgets.Variables.title}: Variable {variableName} added"

    def do(action):
        crate.variables[action["name"]] = action["data"]
        crate.FileManager.saveVariables()
        gui.widgets.Variables.dock.addItem(action["name"], isDir=action["data"]["isDir"])

    def inverseAction():
        return Delete


def bindings(name):
    """Yield the actual fields so a rename also updates disabled switches."""
    target = {"variable": name}
    for seqName, sequence in crate.sequences.items():
        for segment in sequence.get("segments", {}).values():
            if segment.get("enabled") == target:
                yield seqName, segment, "enabled"
            for port in segment.get("ports", {}).values():
                for field in ("state", "switch"):
                    if port.get(field) == target:
                        yield seqName, port, field


def scanUses(name):
    for scanName, scan in crate.multiruns.items():
        for dimension in scan.get("dimensions", {}).values():
            if name in dimension.get("variables", {}):
                yield scanName, dimension


def firstUsage(name):
    for seqName, _, _ in bindings(name):
        return f'sequence "{seqName}"'
    for scanName, _ in scanUses(name):
        return f'MultiRun "{scanName}"'
    return None


class Delete(crate.Actions.Delete):
    def __init__(self, variableName):
        usage = firstUsage(variableName)
        if usage:
            Design.errorDialog("Variable in use", f"Remove {variableName} from {usage} before deleting it.")
            return
        super(Delete, self).__init__(variableName, crate.variables[variableName])

    def description(variableName):
        return f"{gui.widgets.Variables.title}: Variable {variableName} deleted"

    def do(action):
        crate.variables.pop(action["name"])
        crate.FileManager.saveVariables()
        gui.widgets.Variables.dock.deleteItem(action["name"])

    def inverseAction():
        return Add


class Rename(crate.Actions.Rename):
    def __init__(self, oldName, newName):
        super(Rename, self).__init__(oldName, newName)

    def description(oldName, newName):
        return f"{gui.widgets.Variables.title}: Variable {oldName} renamed to {newName}"

    def do(action):
        crate.Actions.Rename.do(
            crate.variables,
            Rename.updateData,
            [gui.crate.FileManager.saveVariables],
            gui.widgets.Variables.dock.renameItem,
            action,
        )
        gui.widgets.Variables.refreshBindings()

    def updateData(oldName, newName):
        crate.variables[newName] = crate.variables.pop(oldName)
        dock = gui.widgets.Variables.dock
        if dock.configWidget is not None and dock.configWidget.name == oldName:
            dock.configWidget.name = newName
            dock.list.setCurrentSelection(newName, silent=True)

        updated = False
        for _, container, field in bindings(oldName):
            container[field] = {"variable": newName}
            updated = True
        if updated:
            crate.FileManager.saveSequences()

        scans = set()
        for scanName, dimension in scanUses(oldName):
            dimension["variables"] = {
                (newName if key == oldName else key): data
                for key, data in dimension["variables"].items()
            }
            scans.add(scanName)
        if scans:
            crate.FileManager.saveMultiRuns()
            current = getattr(MultiRun.dock, "configWidget", None)
            if current is not None and current.name in scans:
                MultiRun.dock.changeSelection(current.name)


class ValueChange(crate.Actions.ValueChange):
    def __init__(self, variableName, valueName, newValue):
        oldValue = crate.variables[variableName][valueName]
        if oldValue == newValue:
            return
        super(ValueChange, self).__init__(variableName, valueName, oldValue, newValue)

    def description(variableName, valueName, oldValue, newValue):
        return f"{gui.widgets.Variables.title}: Variable {variableName}: Changed {valueName} from {oldValue} to {newValue}"

    def do(action):
        crate.variables[action["name"]][action["valuename"]] = action["newvalue"]
        gui.crate.FileManager.saveVariables()
        gui.widgets.Variables.dock.widgetValueChange(action["name"], action["valuename"], action["newvalue"])
        if isinstance(action["oldvalue"], bool) or isinstance(action["newvalue"], bool):
            gui.widgets.Variables.refreshBindings()
