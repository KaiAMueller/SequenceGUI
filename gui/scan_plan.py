"""Plan scans without importing Qt or starting ARTIQ."""

from itertools import product
from math import isfinite, prod

import numpy as np

from gui.boolean_values import is_boolean, parse_boolean


CORE_SCAN_LIMIT = 100


def scan_size(dimensions):
    if not dimensions:
        raise ValueError("Add at least one scan dimension.")
    counts = []
    for name, dimension in dimensions.items():
        try:
            steps = int(str(dimension["steps"]))
            if steps < 1:
                raise ValueError
        except (ValueError, KeyError):
            raise ValueError(f"{name}: steps must be a positive integer.") from None
        if not dimension.get("variables"):
            raise ValueError(f"{name}: add at least one variable.")
        counts.append(steps)
    return prod(counts)


def _values(name, settings, steps, boolean):
    mode = settings["mode"]
    if boolean and mode in ("OFF / ON", "ON / OFF"):
        first = mode == "ON / OFF"
        return [first if i % 2 == 0 else not first for i in range(steps)]
    if boolean and mode != "data list":
        raise ValueError(f"{name}: choose alternating states or a Boolean data list.")
    if mode == "linear":
        start, stop = float(settings["min"]), float(settings["max"])
        if not (isfinite(start) and isfinite(stop)):
            raise ValueError(f"{name}: use finite scan limits.")
        values = np.linspace(start, stop, steps).tolist()
    elif mode == "data list":
        values = list(settings["datalist"])
        if len(values) != steps:
            raise ValueError(f"{name}: expected {steps} values, got {len(values)}.")
    else:
        raise ValueError(f"{name}: unsupported scan mode {mode!r}.")
    if boolean:
        try:
            return [parse_boolean(value) for value in values]
        except ValueError as exc:
            raise ValueError(f"{name}: {exc}") from exc
    if not all(isfinite(float(value)) for value in values):
        raise ValueError(f"{name}: all scan values must be finite.")
    return values


def iter_scan_points(dimensions, *, variables=None, max_points=None):
    """Validate first, then stream the product, last dimension fastest."""
    count = scan_size(dimensions)
    if max_points is not None and count > max_points:
        raise ValueError(
            f"Core Scan has {count} points. The limit is {max_points} across all dimensions."
        )

    seen = set()
    axes = []
    for dimension in dimensions.values():
        steps = int(dimension["steps"])
        columns = {}
        for name, settings in dimension["variables"].items():
            if name in seen:
                raise ValueError(f"Variable {name} appears in multiple dimensions.")
            seen.add(name)
            if variables is not None and (
                name not in variables or variables[name].get("isDir", False)
            ):
                raise ValueError(f"Unknown scan variable or directory: {name}")
            boolean = variables is not None and is_boolean(variables[name])
            columns[name] = _values(name, settings, steps, boolean)
        # One row advances all variables in this dimension together.
        axes.append([dict(zip(columns, row)) for row in zip(*columns.values())])

    return (
        {key: value for row in combination for key, value in row.items()}
        for combination in product(*axes)
    )


def build_scan_plan(dimensions, *, variables=None, max_points=None):
    """Materialize points for a single compiled experiment."""
    return list(iter_scan_points(dimensions, variables=variables, max_points=max_points))


def apply_scan_point(variables, parameters):
    """Override a private snapshot, preserving each variable's value type."""
    for name, value in parameters.items():
        if name not in variables or variables[name].get("isDir", False):
            raise ValueError(f"Unknown scan variable or directory: {name}")
        variable = variables[name]
        variable["value"] = parse_boolean(value) if is_boolean(variable) else str(value)
