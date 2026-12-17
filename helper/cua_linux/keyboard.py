import re

from .errors import NativeFailure

_SPECIAL = {
    "enter": "Return",
    "return": "Return",
    "kp_enter": "KP_Enter",
    "tab": "Tab",
    "space": "space",
    "backspace": "BackSpace",
    "back_space": "BackSpace",
    "delete": "Delete",
    "del": "Delete",
    "escape": "Escape",
    "esc": "Escape",
    "up": "Up",
    "arrowup": "Up",
    "down": "Down",
    "arrowdown": "Down",
    "left": "Left",
    "arrowleft": "Left",
    "right": "Right",
    "arrowright": "Right",
    "home": "Home",
    "end": "End",
    "pageup": "Prior",
    "page_up": "Prior",
    "pagedown": "Next",
    "page_down": "Next",
    "insert": "Insert",
    "menu": "Menu",
    "capslock": "Caps_Lock",
    "numlock": "Num_Lock",
    "scrolllock": "Scroll_Lock",
    "printscreen": "Print",
    "print": "Print",
    "pause": "Pause",
    "shift": "Shift_L",
    "control": "Control_L",
    "ctrl": "Control_L",
    "alt": "Alt_L",
    "option": "Alt_L",
    "command": "Super_L",
    "cmd": "Super_L",
    "super": "Super_L",
    "win": "Super_L",
    "meta": "Super_L",
    "fn": "XF86WakeUp",
}

_ASCII = {
    " ": "space",
    "\t": "Tab",
    "\n": "Return",
    "\r": "Return",
    "!": "exclam",
    '"': "quotedbl",
    "#": "numbersign",
    "$": "dollar",
    "%": "percent",
    "&": "ampersand",
    "'": "apostrophe",
    "(": "parenleft",
    ")": "parenright",
    "*": "asterisk",
    "+": "plus",
    ",": "comma",
    "-": "minus",
    ".": "period",
    "/": "slash",
    ":": "colon",
    ";": "semicolon",
    "<": "less",
    "=": "equal",
    ">": "greater",
    "?": "question",
    "@": "at",
    "[": "bracketleft",
    "\\": "backslash",
    "]": "bracketright",
    "^": "asciicircum",
    "_": "underscore",
    "`": "grave",
    "{": "braceleft",
    "|": "bar",
    "}": "braceright",
    "~": "asciitilde",
}

_MODIFIERS = {
    "control": "ctrl",
    "ctrl": "ctrl",
    "alt": "alt",
    "option": "alt",
    "shift": "shift",
    "win": "super",
    "command": "super",
    "cmd": "super",
    "super": "super",
    "fn": None,
}


def keysym(key: str) -> str:
    if key in _ASCII:
        return _ASCII[key]
    name = key.strip()
    low = name.lower()
    if low in _SPECIAL:
        return _SPECIAL[low]
    if re.fullmatch(r"f([1-9]|1[0-9]|2[0-4])", low):
        return low.upper()
    if len(name) == 1:
        if name in _ASCII:
            return _ASCII[name]
        if name.isascii() and name.isalnum():
            return name
        if ord(name) > 0x7F:
            return f"U{ord(name):04X}"
        return name
    return name


def modifiers(names) -> list[str]:
    result: list[str] = []
    for name in names or ():
        low = str(name).strip().lower()
        if low not in _MODIFIERS:
            raise NativeFailure("INVALID_ARGUMENT", f"Unsupported modifier {name!r}")
        token = _MODIFIERS[low]
        if token is not None and token not in result:
            result.append(token)
    return result


def chord(key: str, mods) -> str:
    parts = modifiers(mods)
    parts.append(keysym(key))
    return "+".join(parts)


def safe_pair(key: str, mods) -> tuple[str, ...]:
    """Return modifier tokens followed by the key keysym, for separate dispatch."""
    return (*modifiers(mods), keysym(key))
