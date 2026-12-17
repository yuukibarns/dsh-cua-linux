import base64
import json
import time

from .errors import NativeFailure, fail_if
from .ops_common import selection
from .ops_common import window as resolve_window

METHODS = {
    "show",
    "activate",
    "screenshot",
    "getState",
    "listActions",
    "getActionSchema",
    "performAction",
    "invoke",
    "setValue",
    "selectText",
}


def _window(service, params, selected):
    return resolve_window(service, params, selected)


def _fallback_tree(target, selected) -> str:
    entry = selected.entry
    if target is not None:
        title = json.dumps(target.title or entry.name, ensure_ascii=False)
        return f"- AXWindow {title}\n  (No AT-SPI accessibility tree was reported for this window; use a screenshot and coordinates)"
    title = json.dumps(entry.name, ensure_ascii=False)
    return f"- AXApplication {title}\n  (No AT-SPI accessibility application was found; use a screenshot and coordinates)"


def handle(service, method, params):
    if method == "activate":
        selected = selection(service, params)
        target = service.focused_window(selected)
        if target is None:
            raise NativeFailure(
                "WINDOW_NOT_FOUND", "The selected application has no window"
            )
        changed = service.backend.activate(target)
        return {"dispatched": True, "windowId": target.id, "foregroundChanged": changed}

    if method == "show":
        selected = selection(service, params)
        target = _window(service, params, selected)
        changed = service.backend.show(target)
        return {"dispatched": True, "windowId": target.id, "foregroundChanged": changed}

    if method == "screenshot":
        selected = selection(service, params)
        target = _window(service, params, selected)
        data, width, height = service.backend.capture(target)
        bounds = target.api(selected.entry.name)["bounds"]
        return {
            "mimeType": "image/png",
            "data": base64.b64encode(data).decode("ascii"),
            "pixelWidth": width,
            "pixelHeight": height,
            "windowId": target.id,
            "bounds": bounds,
            "coordinateSpace": "window-points",
        }

    if method == "getState":
        return _get_state(service, params)

    if method == "listActions":
        element = service.element(
            str(params.get("appHandle")),
            str(params.get("snapshotId")),
            str(params.get("elementId")),
        )
        return list(element.actions)

    if method == "getActionSchema":
        return {
            "type": "object",
            "properties": {"argument": {}},
            "required": [],
            "additionalProperties": False,
        }

    if method == "performAction":
        element = service.element(
            str(params.get("appHandle")),
            str(params.get("snapshotId")),
            str(params.get("elementId")),
        )
        action = str(params.get("action") or "").strip()
        argument = params.get("argument")
        if (
            action.casefold().removeprefix("ax") in {"setvalue", "set value"}
            and argument is not None
        ):
            return {"dispatched": service.accessibility.set_value(element, argument)}
        if argument is not None:
            raise NativeFailure(
                "INVALID_ARGUMENT",
                "This accessibility action does not accept an argument",
            )
        return {
            "dispatched": service.accessibility.invoke(element, action)
            if action
            else service.accessibility.invoke(element)
        }

    if method == "invoke":
        element = service.element(
            str(params.get("appHandle")),
            str(params.get("snapshotId")),
            str(params.get("elementId")),
        )
        return {"dispatched": service.accessibility.invoke(element)}

    if method == "setValue":
        element = service.element(
            str(params.get("appHandle")),
            str(params.get("snapshotId")),
            str(params.get("elementId")),
        )
        return {
            "dispatched": service.accessibility.set_value(element, params.get("value"))
        }

    if method == "selectText":
        element = service.element(
            str(params.get("appHandle")),
            str(params.get("snapshotId")),
            str(params.get("elementId")),
        )
        return {
            "dispatched": service.accessibility.select_text(
                element,
                str(params.get("text") or ""),
                params.get("prefix"),
                params.get("suffix"),
                str(params.get("selectionType") or "text"),
            ),
        }

    raise NativeFailure("UNKNOWN_METHOD", f"Unsupported window method {method!r}")


def _get_state(service, params):
    selected = selection(service, params)
    windows = service.windows()
    app_windows = service.app_windows(selected, windows)
    requested = params.get("windowId")
    target = None
    if requested is not None:
        target = service.window(
            selected, str(requested), windows=windows, required=True
        )
    focused = next((item.id for item in app_windows if item.focused), None)
    if target is not None:
        pid = target.pid
    elif focused is not None:
        pid = next((item.pid for item in app_windows if item.id == focused), None)
    else:
        pid = None
    if not pid and app_windows:
        pid = app_windows[0].pid
    app = (
        None
        if selected.entry.key.startswith("x11:")
        else service.accessibility.app_for(pid, selected.entry.name)
    )
    max_elements = max(1, min(10000, int(params.get("maxElements") or 2000)))
    max_depth = max(1, min(100, int(params.get("maxDepth") or 25)))
    tree = service.accessibility.snapshot(
        app,
        target,
        max_elements=max_elements,
        max_depth=max_depth,
        include_menus=bool(params.get("includeMenus")),
        details=bool(params.get("details")),
        deadline=time.monotonic() + 4.0,
        windows=app_windows,
    )
    if not tree.text:
        tree.text = _fallback_tree(target, selected)
        tree.unreadable = True
    fail_if(service.cancelled)
    snapshot_id = service.store_snapshot(str(params.get("appHandle")), tree)
    response = {
        "appHandle": str(params.get("appHandle")),
        "windowId": str(requested) if requested is not None else None,
        "snapshotId": snapshot_id,
        "tree": tree.text,
        "windows": [item.api(selected.entry.name) for item in app_windows],
        "truncated": tree.truncated,
        "hasUnreadableElements": tree.unreadable,
    }
    if focused is not None:
        response["focusedWindowId"] = focused
    return response
