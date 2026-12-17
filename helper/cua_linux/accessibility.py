import json
import time
from dataclasses import dataclass, field
from typing import Any

from .ax_roles import ACTIONABLE, AX_ROLES, TRANSPARENT, VALUE_ROLES

try:
    import gi

    gi.require_version("Atspi", "2.0")
    from gi.repository import Atspi
except Exception:
    Atspi = None


@dataclass
class Element:
    node: Any
    role: str
    name: str
    bounds: dict | None
    actions: list[str]
    window_id: str | None
    writable: bool = False

    def action_interface(self):
        if self.node is None:
            return None
        return self.node.get_action_iface()


@dataclass
class Tree:
    text: str
    elements: dict[str, Element] = field(default_factory=dict)
    truncated: bool = False
    unreadable: bool = False


def _state_contains(states, name: str) -> bool:
    value = getattr(Atspi.StateType, name, None)
    if value is None:
        return False
    try:
        return bool(states.contains(value))
    except Exception:
        return False


def _text_of(node) -> str | None:
    try:
        text = node.get_text_iface()
        if text is None:
            return None
        count = Atspi.Text.get_character_count(text)
        if count <= 0:
            return ""
        return Atspi.Text.get_text(text, 0, min(count, 512))
    except Exception:
        return None


def _value_of(node) -> str | None:
    try:
        value = node.get_value_iface()
        if value is None:
            return None
        return str(value.get_current_value())
    except Exception:
        return None


def _bounds_of(node) -> dict | None:
    try:
        component = node.get_component_iface()
        if component is None:
            return None
        extents = component.get_extents(Atspi.CoordType.WINDOW)
        if extents.width <= 0 or extents.height <= 0:
            return None
        return {
            "x": int(extents.x),
            "y": int(extents.y),
            "width": int(extents.width),
            "height": int(extents.height),
        }
    except Exception:
        return None


def _actions_of(node) -> list[str]:
    try:
        action = node.get_action_iface()
        if action is None:
            return []
        count = action.get_n_actions()
        return [
            name
            for name in (action.get_action_name(i) for i in range(min(count, 16)))
            if name
        ]
    except Exception:
        return []


def _window_offset(frame_bounds: dict | None, window) -> tuple[float, float]:
    """Translate window-relative AT-SPI extents, including CSD shadow margins."""
    if window is None or frame_bounds is None:
        return (0.0, 0.0)
    near_origin = abs(frame_bounds["x"]) <= 3 and abs(frame_bounds["y"]) <= 3
    near_window = (
        abs(frame_bounds["x"] - window.x) <= 3
        and abs(frame_bounds["y"] - window.y) <= 3
    )
    if not near_origin or (near_window and (abs(window.x) > 3 or abs(window.y) > 3)):
        return (0.0, 0.0)
    shadow_x = max(0, frame_bounds["width"] - window.width) / 2
    shadow_y = max(0, frame_bounds["height"] - window.height) / 2
    return (window.x - shadow_x, window.y - shadow_y)


class Accessibility:
    def __init__(self):
        self.enabled = Atspi is not None

    def _apps(self):
        if not self.enabled:
            return []
        try:
            desktop = Atspi.get_desktop(0)
            if desktop is None:
                return []
            return [
                desktop.get_child_at_index(i) for i in range(desktop.get_child_count())
            ]
        except Exception:
            return []

    def app_for(self, pid: int | None, title: str = ""):
        apps = [app for app in self._apps() if app is not None]
        if pid:
            for app in apps:
                try:
                    if app.get_process_id() == pid:
                        return app
                except Exception:
                    continue
            return None
        if title:
            for app in apps:
                try:
                    if app.get_name() and title.casefold() in app.get_name().casefold():
                        return app
                except Exception:
                    continue
        return None

    def window_root(self, app, window):
        if app is None:
            return None
        if window is None:
            return app
        try:
            count = app.get_child_count()
        except Exception:
            return app
        for i in range(count):
            child = app.get_child_at_index(i)
            if child and f"{window.pid}:{child.path}" == window.id:
                return child
        return None

    def snapshot(
        self,
        app,
        window,
        *,
        max_elements: int,
        max_depth: int,
        include_menus: bool,
        details: bool,
        deadline: float | None = None,
        windows=None,
    ) -> Tree:
        if not self.enabled or app is None:
            return Tree(text="", elements={}, truncated=False, unreadable=False)
        root = self.window_root(app, window)
        if root is None:
            return Tree(text="", elements={}, truncated=False, unreadable=False)
        tree = Tree(text="")
        lines: list[str] = []
        visited = 0
        truncated = False
        unreadable = False
        window_map = {w.id: w for w in (windows or [])}
        deadline = deadline or (time.monotonic() + 4.0)
        root_bounds = _bounds_of(root)
        initial_offset = _window_offset(root_bounds, window)
        initial_scale = window.scale if window is not None else 1.0

        def walk(
            node,
            depth: int,
            level: int,
            window_id: str | None,
            offset: tuple[float, float],
            scale: float,
        ) -> None:
            nonlocal visited, truncated, unreadable
            if (
                visited >= max_elements
                or depth > max_depth
                or time.monotonic() > deadline
            ):
                truncated = True
                return
            visited += 1
            try:
                raw_role = (node.get_role_name() or "unknown").lower()
                ax_role = AX_ROLES.get(raw_role, "AXGroup")
                name = (node.get_name() or "").strip()
            except Exception:
                unreadable = True
                return
            matched_window = None
            if (
                window_id is None
                and windows is not None
                and ax_role in {"AXWindow", "AXSheet"}
                and f"{node.get_process_id()}:{node.path}" in window_map
            ):
                matched_window = window_map[f"{node.get_process_id()}:{node.path}"]
                window_id = matched_window.id
                offset = _window_offset(_bounds_of(node), matched_window)
                scale = matched_window.scale
            try:
                states = node.get_state_set()
            except Exception:
                states = None
            enabled = True
            focused = False
            selected = None
            expanded = None
            showing = True
            writable = False
            if states is not None:
                enabled = _state_contains(states, "ENABLED") or _state_contains(
                    states, "SENSITIVE"
                )
                focused = _state_contains(states, "FOCUSED")
                if _state_contains(states, "SELECTED") or _state_contains(
                    states, "CHECKED"
                ):
                    selected = True
                elif _state_contains(states, "SELECTABLE") or _state_contains(
                    states, "CHECKABLE"
                ):
                    selected = False
                if _state_contains(states, "EXPANDABLE"):
                    expanded = _state_contains(states, "EXPANDED")
                writable = _state_contains(states, "EDITABLE") or ax_role in VALUE_ROLES
                if ax_role == "AXTextArea" and _state_contains(states, "SINGLE_LINE"):
                    ax_role = "AXTextField"
                showing = _state_contains(states, "VISIBLE") or _state_contains(
                    states, "SHOWING"
                )
            bounds = _bounds_of(node)
            if bounds is not None and offset != (0.0, 0.0):
                bounds = {
                    **bounds,
                    "x": int(bounds["x"] + offset[0]),
                    "y": int(bounds["y"] + offset[1]),
                }
            if (
                matched_window is None
                and depth == 0
                and window is not None
                and ax_role in {"AXWindow", "AXSheet"}
            ):
                matched_window = window
                scale = matched_window.scale
            if matched_window is not None and ax_role in {"AXWindow", "AXSheet"}:
                bounds = {
                    "x": int(round(matched_window.x)),
                    "y": int(round(matched_window.y)),
                    "width": max(1, int(round(matched_window.width))),
                    "height": max(1, int(round(matched_window.height))),
                }
            actions = _actions_of(node)
            value = (
                "[redacted]"
                if node.get_role() == Atspi.Role.PASSWORD_TEXT
                else _text_of(node)
            )
            if value is None:
                value = _value_of(node)
            addressable = bool(actions) or writable or ax_role in ACTIONABLE
            meaningful = bool(
                name
                or value
                or actions
                or not enabled
                or focused
                or selected
                or expanded is not None
            )
            transparent = ax_role in TRANSPARENT and not meaningful and not addressable
            skip = transparent or (
                not addressable
                and not meaningful
                and ax_role not in {"AXWindow", "AXSheet", "AXApplication"}
            )
            if not showing and ax_role not in {"AXApplication", "AXWindow", "AXSheet"}:
                skip = True
            next_level = level
            if not skip:
                element_id = None
                if addressable or details:
                    element_id = f"e{len(tree.elements) + 1}"
                    tree.elements[element_id] = Element(
                        node=node,
                        role=ax_role,
                        name=name,
                        bounds=bounds,
                        actions=actions,
                        window_id=window_id,
                        writable=writable,
                    )
                prefix = "  " * level + "- "
                parts = [ax_role]
                if element_id:
                    parts.append(f"[{element_id}]")
                if not enabled:
                    parts.append("disabled")
                if focused:
                    parts.append("focused")
                if expanded is not None:
                    parts.append(f"expanded={'true' if expanded else 'false'}")
                if selected is True:
                    parts.append("selected")
                if ax_role in VALUE_ROLES:
                    parts.append(f"valueWritable={'true' if writable else 'false'}")
                if name:
                    parts.append(json.dumps(name, ensure_ascii=False))
                if value is not None and value != name:
                    parts.append(f"= {json.dumps(value, ensure_ascii=False)}")
                shown_actions = (
                    actions
                    if details
                    else [
                        a
                        for a in actions
                        if a.casefold() not in {"click", "press", "activate"}
                    ]
                )
                if shown_actions:
                    parts.append(
                        "actions=["
                        + ",".join(
                            json.dumps(a, ensure_ascii=False) for a in shown_actions
                        )
                        + "]"
                    )
                if details and bounds:
                    parts.append(
                        f"bounds=[{round(bounds['x'] * scale)},{round(bounds['y'] * scale)},"
                        f"{round(bounds['width'] * scale)},{round(bounds['height'] * scale)}]"
                    )
                lines.append(prefix + " ".join(parts))
                next_level = level + 1
            if ax_role == "AXMenu" and not include_menus:
                return
            try:
                count = node.get_child_count()
            except Exception:
                unreadable = True
                return
            for index in range(count):
                if visited >= max_elements or time.monotonic() > deadline:
                    truncated = True
                    break
                try:
                    child = node.get_child_at_index(index)
                except Exception:
                    unreadable = True
                    continue
                if child is not None:
                    walk(child, depth + 1, next_level, window_id, offset, scale)

        try:
            walk(
                root,
                0,
                0,
                window.id if window is not None else None,
                initial_offset,
                initial_scale,
            )
        except Exception:
            unreadable = True
        text = "\n".join(lines)
        if truncated:
            text += "\nAccessibility tree truncated by the configured node, depth or time limit; read a narrower window before retrying."
        tree.text = text
        tree.truncated = truncated
        tree.unreadable = unreadable
        return tree

    def invoke(self, element: Element, action_name: str | None = None) -> bool:
        action = element.action_interface()
        if action is None:
            return False
        try:
            count = action.get_n_actions()
            if count <= 0:
                return False
            desired = (action_name or "").strip().casefold().removeprefix("ax")
            index = 0
            if desired:
                index = -1
                for candidate in range(count):
                    if (action.get_action_name(candidate) or "").casefold() == desired:
                        index = candidate
                        break
                if index < 0:
                    return False
            return bool(Atspi.Action.do_action(action, index))
        except Exception:
            return False

    def set_value(self, element: Element, value) -> bool:
        try:
            node = element.node
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                iface = node.get_value_iface()
                if iface is not None and iface.set_current_value(float(value)):
                    return True
            editable = node.get_editable_text_iface()
            if editable is not None:
                text = "" if value is None else str(value)
                return bool(Atspi.EditableText.set_text_contents(editable, text))
        except Exception:
            return False
        return False

    def select_text(
        self,
        element: Element,
        text: str,
        prefix: str | None = None,
        suffix: str | None = None,
        selection_type: str = "text",
    ) -> bool:
        try:
            iface = element.node.get_text_iface()
            if iface is None:
                return False
            length = Atspi.Text.get_character_count(iface)
            full = Atspi.Text.get_text(iface, 0, length)
            if not text:
                return False
            occurrences = []
            start = 0
            while True:
                index = full.find(text, start)
                if index < 0:
                    break
                occurrences.append(index)
                start = index + max(1, len(text))
            if prefix:
                occurrences = [
                    i
                    for i in occurrences
                    if full[max(0, i - len(prefix)) : i] == prefix
                ]
            if suffix:
                occurrences = [
                    i
                    for i in occurrences
                    if full[i + len(text) : i + len(text) + len(suffix)] == suffix
                ]
            if len(occurrences) != 1:
                return False
            index = occurrences[0]
            if selection_type == "cursor_before":
                return bool(Atspi.Text.set_caret_offset(iface, index))
            if selection_type == "cursor_after":
                return bool(Atspi.Text.set_caret_offset(iface, index + len(text)))
            return bool(Atspi.Text.set_selection(iface, 0, index, index + len(text)))
        except Exception:
            return False

    def element_center(self, element: Element) -> tuple[float, float] | None:
        if not element.bounds:
            return None
        bounds = element.bounds
        return (bounds["x"] + bounds["width"] / 2, bounds["y"] + bounds["height"] / 2)
