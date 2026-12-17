"""Semantic actions first. Only explicit DSH system-input requests reach the portal."""

import time

from . import keyboard
from .accessibility import Atspi
from .errors import NativeFailure
from .ops_common import point, selection, window

METHODS = {
    "sendKeyEvent",
    "toggleMouse",
    "click",
    "drag",
    "mouseMove",
    "pressKey",
    "typeText",
    "paste",
    "scroll",
}


def focus_text(node):
    if node.get_state_set().contains(Atspi.StateType.FOCUSED):
        return {"dispatched": True}
    try:
        return {"dispatched": bool(node.grab_focus())}
    except Exception as exc:
        raise NativeFailure(
            "FOCUS_REQUIRED", "Focus the editable control first"
        ) from exc


def semantic_click(service, params, selected, target):
    if (
        params.get("mouseButton", "left") != "left"
        or params.get("clickCount", 1) != 1
        or params.get("modifiers")
        or params.get("holdMs")
    ):
        raise NativeFailure(
            "SYSTEM_INPUT_REQUIRED", "Use explicit system input for this click"
        )
    if params.get("elementId"):
        element = service.element(
            params["appHandle"], params["snapshotId"], params["elementId"]
        )
        if element.window_id != target.id:
            raise NativeFailure("STALE_SNAPSHOT", "Element belongs to another window")
        if element.node.get_process_id() != target.pid:
            raise NativeFailure("STALE_SNAPSHOT", "Element belongs to another process")
        if element.role in {"AXTextArea", "AXTextField"}:
            return focus_text(element.node)
        return {"dispatched": service.accessibility.invoke(element)}
    _, x, y, _ = point(service, params, selected)
    tree = service.accessibility.snapshot(
        service.accessibility.app_for(target.pid),
        target,
        max_elements=2000,
        max_depth=25,
        include_menus=False,
        details=True,
    )
    candidates = []
    for e in tree.elements.values():
        b = e.bounds
        if (
            e.role
            not in {
                "AXButton",
                "AXCheckBox",
                "AXLink",
                "AXRadioButton",
                "AXMenuItem",
                "AXTab",
                "AXTextField",
                "AXTextArea",
            }
            or not b
        ):
            continue
        if b["x"] <= x < b["x"] + b["width"] and b["y"] <= y < b["y"] + b["height"]:
            candidates.append(e)
    if len(candidates) != 1:
        raise NativeFailure(
            "AMBIGUOUS_TARGET",
            "No unique accessible control here. Read the accessibility tree.",
        )
    e = candidates[0]
    if e.role in {"AXTextField", "AXTextArea"}:
        return focus_text(e.node)
    return {"dispatched": service.accessibility.invoke(e)}


def edit(service, target, params):
    if params.get("format", "text") != "text":
        raise NativeFailure("UNSUPPORTED", "Only plain text is supported")
    tree = service.accessibility.snapshot(
        service.accessibility.app_for(target.pid),
        target,
        max_elements=2000,
        max_depth=25,
        include_menus=False,
        details=True,
    )
    for e in tree.elements.values():
        n = e.node
        if not n.get_state_set().contains(Atspi.StateType.FOCUSED):
            continue
        if not n.get_editable_text_iface() or not n.get_text_iface():
            continue
        if n.get_role() == Atspi.Role.PASSWORD_TEXT:
            break
        if Atspi.Text.get_n_selections(n):
            raise NativeFailure(
                "SELECTION_ACTIVE", "Use setValue or clear the selection first"
            )
        pos = Atspi.Text.get_caret_offset(n)
        if pos < 0:
            break
        text = params.get("text", "")
        ok = Atspi.EditableText.insert_text(n, pos, text, len(text.encode()))
        if ok:
            Atspi.Text.set_caret_offset(n, pos + len(text))
        return {"dispatched": bool(ok)}
    raise NativeFailure("NO_EDITABLE", "Use setValue on a text field or focus it first")


def handle(service, method, params):
    selected = selection(service, params)
    primitive = method in {"sendKeyEvent", "toggleMouse"}
    if primitive:
        key = method == "sendKeyEvent"
        record = {
            "appHandle": params["appHandle"],
            "windowId": params["windowId"],
            "mode": "system",
            **(
                {"kind": "key", "key": params["key"]}
                if key
                else {"kind": "mouse", "button": params["mouseButton"]}
            ),
        }
        if params["direction"] == "up":
            # Release via the saved session even if focus has since moved.
            if record not in service.held:
                raise NativeFailure("NOT_HELD", "No matching press for this window")
            service.release(record)
            return {"dispatched": True}
        if params["direction"] != "down":
            raise NativeFailure("INVALID_ARGUMENT", "Expected down or up")
    target = window(service, params, selected)
    if (
        target.xwayland
        and method in {"typeText", "paste", "scroll", "click"}
        and not params.get("useSystemInput")
    ):
        raise NativeFailure(
            "NO_ACCESSIBILITY",
            "Use a screenshot and explicit system input for this XWayland window",
        )
    if method in {"typeText", "paste"}:
        return edit(service, target, params)
    if method == "click" and not params.get("useSystemInput"):
        return semantic_click(service, params, selected, target)
    if method == "scroll":
        # Scroll with the accessibility interface, without moving the user's cursor.
        node = service.backend.root(target)
        child = node.get_accessible_at_point(
            int(params["x"]), int(params["y"]), Atspi.CoordType.WINDOW
        )
        if not child:
            raise NativeFailure(
                "NO_TARGET", "No accessible content at the scroll point"
            )
        for _ in range(25):
            if child.get_role() == Atspi.Role.SCROLL_PANE:
                break
            child = child.get_parent()
            if child is None or child.path == node.path:
                raise NativeFailure("NO_TARGET", "No accessible scroll pane")
        else:
            raise NativeFailure("NO_TARGET", "No scroll pane")
        changed = False
        for i in range(child.get_child_count()):
            bar = child.get_child_at_index(i)
            if bar.get_role() != Atspi.Role.SCROLL_BAR:
                continue
            axis = (
                "Y" if bar.get_state_set().contains(Atspi.StateType.VERTICAL) else "X"
            )
            delta = params.get("deltaLines" + axis, 0)
            if delta:
                step = max(1, Atspi.Value.get_minimum_increment(bar))
                value = Atspi.Value.get_current_value(bar) - delta * step
                changed |= bool(
                    Atspi.Value.set_current_value(
                        bar,
                        max(
                            Atspi.Value.get_minimum_value(bar),
                            min(Atspi.Value.get_maximum_value(bar), value),
                        ),
                    )
                )
        return {"dispatched": changed}
    if service.input_blocked or not params.get("useSystemInput"):
        raise NativeFailure(
            "SYSTEM_INPUT_DISABLED",
            "Enable DSH system input and explicitly request useSystemInput",
        )
    driver = service.backend.share(target, True)
    driver.allowed = lambda: not service.input_blocked
    if service.input_blocked:
        driver.close()
        raise NativeFailure(
            "INPUT_INTERRUPTED", "System input disabled during approval"
        )
    if primitive:
        if key:
            driver.key_down(record["key"])
        else:
            if driver.last_point is None:
                raise NativeFailure(
                    "POINTER_REQUIRED", "Move to a point in the selected window first"
                )
            driver.move(*driver.last_point)
            driver.down(record["button"])
        service.hold(record)
        return {"dispatched": True}
    if method == "pressKey":
        driver.key(keyboard.chord(params["key"], params.get("modifiers")))
        return {"dispatched": True}
    if method == "drag":
        if not (
            0 <= params["toX"] < target.width and 0 <= params["toY"] < target.height
        ):
            raise NativeFailure(
                "OUT_OF_BOUNDS", "Drag destination outside selected window"
            )
        x, y = params["fromX"], params["fromY"]
    else:
        _, x, y, _ = point(service, params, selected)
    driver.move(x, y)
    if method == "mouseMove":
        return {
            "dispatched": True,
            "hoverRoute": "system-pointer",
            "systemPointerMoved": True,
        }
    button = params.get("mouseButton", "left")
    previous = set(driver.held)
    try:
        for key in params.get("modifiers", []):
            driver.key_down(key)
        if method == "click":
            driver.click(button, params.get("clickCount", 1), params.get("holdMs", 0))
        elif method == "drag":
            driver.down(button)
            steps = max(2, min(240, params.get("steps", 20)))
            for i in range(1, steps + 1):
                if service.input_blocked:
                    raise NativeFailure("INPUT_INTERRUPTED", "System input disabled")
                driver.move(
                    x + (params["toX"] - x) * i / steps,
                    y + (params["toY"] - y) * i / steps,
                )
                time.sleep(params.get("durationMs", 400) / steps / 1000)
    finally:
        for kind, code in driver.held - previous:
            driver.event(kind, code, False)
    return {"dispatched": True}
