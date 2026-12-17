"""Discover managed XWayland clients even when no AT-SPI tree exists."""

import ast
import os
import re
import shutil
import subprocess
import time

from ..windows import Window


def _read(*args):
    try:
        return subprocess.check_output(
            args,
            stderr=subprocess.DEVNULL,
            timeout=0.6,
            env={**os.environ, "LC_ALL": "C.UTF-8"},
        ).decode(errors="replace")
    except (OSError, subprocess.SubprocessError):
        return ""


def _ids(properties, key):
    match = re.search(r"^" + key + r": window id # (.+)$", properties, re.M)
    return re.findall(r"0x[0-9a-fA-F]+", match[1]) if match else []


def read_window(xid, only_pid=0):
    if not re.fullmatch("0x[0-9a-fA-F]+", xid):
        return None
    raw = _read(
        "xprop",
        "-id",
        xid,
        "-notype",
        "_NET_WM_PID",
        "WM_CLASS",
        "_NET_WM_NAME",
        "_NET_WM_WINDOW_TYPE",
        "_NET_WM_STATE",
    )
    props = dict(line.split(" = ", 1) for line in raw.splitlines() if " = " in line)
    kind = props.get("_NET_WM_WINDOW_TYPE", "")
    if kind and not any(
        t in kind.split(", ")
        for t in ("_NET_WM_WINDOW_TYPE_NORMAL", "_NET_WM_WINDOW_TYPE_DIALOG")
    ):
        return None
    try:
        pid = int(props["_NET_WM_PID"])
        if pid <= 0 or (only_pid and only_pid != pid):
            return None
        classes = ast.literal_eval("(" + props["WM_CLASS"] + ",)")
        name = classes[-1]
        if not isinstance(name, str) or not name.strip() or name == "mutter-x11-frames":
            return None
        title = ast.literal_eval(props.get("_NET_WM_NAME", '""')) or name
        if not isinstance(title, str):
            return None
        state = props.get("_NET_WM_STATE", "").split(", ")
        minimized = "_NET_WM_STATE_HIDDEN" in state
        geometry = _read("xdotool", "getwindowgeometry", "--shell", xid)
        g = dict(re.findall(r"^(WINDOW|WIDTH|HEIGHT)=([0-9]+)$", geometry, re.M))
        width, height = int(g["WIDTH"]), int(g["HEIGHT"])
        if int(g["WINDOW"]) != int(xid, 16) or min(width, height) <= 1:
            return None
        return Window(
            f"x11:{xid}:{pid}",
            name,
            title,
            pid,
            0,
            0,
            width,
            height,
            focused="_NET_WM_STATE_FOCUSED" in state and not minimized,
            xwayland=True,
            visible=not minimized,
            minimized=minimized,
        )
    except (KeyError, ValueError, TypeError, SyntaxError, IndexError, RecursionError):
        return None


def extra_windows(accessible, only_pid=0):
    if not os.getenv("DISPLAY") or not all(
        shutil.which(cmd) for cmd in ("xprop", "xdotool")
    ):
        return []
    ids = _ids(
        _read("xprop", "-root", "-notype", "_NET_CLIENT_LIST_STACKING"),
        "_NET_CLIENT_LIST_STACKING",
    )
    existing = {(w.pid, w.title) for w in accessible}
    result = []
    deadline = time.monotonic() + 2
    for xid in reversed(ids[-128:]):
        if time.monotonic() > deadline:
            break
        win = read_window(xid, only_pid)
        if win and (win.pid, win.title) not in existing:
            result.append(win)
    return result
