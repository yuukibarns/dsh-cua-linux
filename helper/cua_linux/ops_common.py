from .errors import NativeFailure


def selection(service, params):
    handle = params.get("appHandle")
    if not isinstance(handle, str) or not handle:
        raise NativeFailure("INVALID_ARGUMENT", "The operation requires an appHandle")
    return service.selection(handle)


def window(service, params, selected, *, required=True):
    return service.window(selected, params.get("windowId"), required=required)


def point(service, params, selected):
    """Resolve a click/move target to a window and window-relative physical point."""
    selected = selected or selection(service, params)
    if params.get("snapshotId") and params.get("elementId"):
        element = service.element(
            str(params.get("appHandle")),
            str(params["snapshotId"]),
            str(params["elementId"]),
        )
        explicit = params.get("windowId")
        window_id = explicit if explicit is not None else element.window_id
        if window_id is not None:
            target = service.window(selected, str(window_id), required=True)
        else:
            target = service.focused_window(selected)
        if target is None:
            raise NativeFailure(
                "WINDOW_NOT_FOUND", "The element has no window to target"
            )
        if (
            target.id != element.window_id
            or element.node.get_process_id() != target.pid
        ):
            raise NativeFailure(
                "STALE_SNAPSHOT", "Element belongs to another window or process"
            )
        center = service.accessibility.element_center(element)
        if center is None:
            raise NativeFailure(
                "ELEMENT_NO_BOUNDS",
                "The element has no screen bounds; use a screenshot coordinate instead",
            )
        return (
            target,
            (center[0] - target.x) * target.scale,
            (center[1] - target.y) * target.scale,
            element,
        )
    if "x" in params and "y" in params:
        target = window(service, params, selected, required=True)
        return target, float(params["x"]), float(params["y"]), None
    raise NativeFailure(
        "INVALID_ARGUMENT", "The operation requires an element or a coordinate"
    )


def focus(service, target) -> bool:
    return service.backend.activate(target)
