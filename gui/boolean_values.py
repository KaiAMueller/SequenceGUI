"""Boolean variables use native JSON booleans. Legacy numeric/text values remain strings."""


def is_boolean(variable):
    return not variable.get("isDir", False) and isinstance(variable.get("value"), bool)


def parse_boolean(value):
    """Parse explicit states only. In particular, never use bool("OFF")."""
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)) and value in (0, 1):
        return bool(value)
    if isinstance(value, str):
        token = value.strip().lower()
        if token in ("on", "true", "1"):
            return True
        if token in ("off", "false", "0"):
            return False
    raise ValueError(f"Expected ON or OFF (1 or 0), got {value!r}.")


def resolve_boolean(state, variables, location="ON/OFF"):
    """Bindings point to a full variable path, independent of text aliases."""
    if isinstance(state, dict):
        name = state.get("variable")
        if not isinstance(name, str) or name not in variables:
            raise ValueError(f"{location}: unknown Boolean variable {name!r}.")
        if not is_boolean(variables[name]):
            raise ValueError(f"{location}: {name!r} is not a Boolean variable.")
        return variables[name]["value"]
    return parse_boolean(state)


def state_text(value):
    return "ON" if parse_boolean(value) else "OFF"
