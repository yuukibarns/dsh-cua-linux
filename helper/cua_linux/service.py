from collections import OrderedDict
from dataclasses import dataclass

from . import ops_app, ops_input, ops_system, ops_window
from .accessibility import Accessibility
from .apps import AppSelection, Catalog
from .errors import NativeFailure
from .keyboard import keysym


@dataclass
class Snapshot:
    app_handle: str
    elements: dict


class Service:
    """State owned by one native connection."""

    def __init__(self, backend, input_blocked: bool = True):
        self.backend = backend
        self.input_blocked = bool(input_blocked)
        self.catalog = Catalog()
        self.accessibility = Accessibility()
        self.handles: dict[str, AppSelection] = {}
        self.handle_counter = 0
        self.snapshot_counter = 0
        self.snapshots: OrderedDict[str, Snapshot] = OrderedDict()
        self.held: list[dict] = []
        self.cancelled = None

    def set_input_blocked(self, blocked: bool) -> None:
        self.input_blocked = bool(blocked)

    def windows(self):
        return self.backend.list_windows()

    def add_handle(self, selection: AppSelection) -> str:
        self.handle_counter += 1
        handle = f"app-{self.handle_counter}"
        self.handles[handle] = selection
        return handle

    def selection(self, handle: str) -> AppSelection:
        selected = self.handles.get(str(handle))
        if selected is None:
            raise NativeFailure(
                "APP_NOT_FOUND", "The application handle is unknown or expired"
            )
        return selected

    def app_windows(self, selected: AppSelection, windows=None):
        windows = windows if windows is not None else self.windows()
        result = []
        for window in windows:
            if self.catalog.entry_for_window(window).key != selected.entry.key:
                continue
            if selected.pids and window.pid not in selected.pids:
                continue
            result.append(window)
        return result

    def focused_window(self, selected: AppSelection, windows=None):
        app_windows = self.app_windows(selected, windows)
        for window in app_windows:
            if window.focused:
                return window
        for window in app_windows:
            if window.is_on_screen:
                return window
        return app_windows[0] if app_windows else None

    def window(
        self, selected: AppSelection, window_id: str | None, windows=None, required=True
    ):
        app_windows = self.app_windows(selected, windows)
        if window_id is not None:
            for window in app_windows:
                if window.id == str(window_id):
                    return window
            raise NativeFailure(
                "WINDOW_NOT_FOUND",
                f"Window {window_id!r} does not belong to the selected application",
            )
        if not required:
            return None
        window = self.focused_window(selected, windows)
        if window is None:
            raise NativeFailure(
                "WINDOW_NOT_FOUND", "The selected application has no window"
            )
        return window

    def store_snapshot(self, app_handle: str, tree) -> str:
        self.snapshot_counter += 1
        snapshot_id = f"snap-{self.snapshot_counter}"
        for sid in list(self.snapshots):
            if self.snapshots[sid].app_handle == app_handle:
                del self.snapshots[sid]
        self.snapshots[snapshot_id] = Snapshot(
            app_handle=app_handle, elements=dict(tree.elements)
        )
        while len(self.snapshots) > 8:
            self.snapshots.popitem(last=False)
        return snapshot_id

    def element(self, app_handle: str, snapshot_id: str, element_id: str):
        snapshot = self.snapshots.get(str(snapshot_id))
        if snapshot is None or snapshot.app_handle != app_handle:
            raise NativeFailure(
                "STALE_SNAPSHOT",
                "The accessibility snapshot is unknown or expired; read the tree again",
            )
        element = snapshot.elements.get(str(element_id))
        if element is None:
            raise NativeFailure(
                "STALE_SNAPSHOT",
                "The element no longer belongs to the latest accessibility snapshot",
            )
        return element

    def held_records(self):
        return [dict(record) for record in self.held]

    def hold(self, record: dict) -> None:
        self.held.append(record)

    def unhold_key(self, app_handle: str, key: str) -> None:
        for index, record in enumerate(self.held):
            if (
                record.get("kind") == "key"
                and record.get("appHandle") == app_handle
                and record.get("key") == key
            ):
                del self.held[index]
                return

    def unhold_mouse(self, app_handle: str, window_id: str, button: str) -> None:
        for index, record in enumerate(self.held):
            if (
                record.get("kind") == "mouse"
                and record.get("appHandle") == app_handle
                and record.get("windowId") == window_id
                and record.get("button") == button
            ):
                del self.held[index]
                return

    def release_inputs(self) -> list[dict]:
        if not self.held:
            return []
        driver = self.backend.input()
        released = []
        errors = []
        remaining = []
        for record in self.held:
            try:
                if record.get("kind") == "key":
                    driver.key_up(keysym(record["key"]))
                elif record.get("kind") == "mouse":
                    driver.up(record["button"])
                released.append(dict(record))
            except Exception as error:
                remaining.append(record)
                errors.append(
                    f"{record.get('kind')} {record.get('key') or record.get('button')}: {error}"
                )
        self.held = remaining
        if errors:
            raise NativeFailure(
                "INPUT_CLEANUP_FAILED", "Could not release: " + "; ".join(errors)
            )
        return released

    def dispatch(self, method: str, params: dict, cancelled=None):
        if self.backend.pid and method in {"launchApp", "findApps"}:
            raise NativeFailure(
                "APP_RESTRICTED", "Only the specified process is enabled"
            )
        self.backend.cancelled = cancelled
        self.cancelled = cancelled
        for module in (ops_app, ops_window, ops_input, ops_system):
            if method in module.METHODS:
                return module.handle(self, method, params)
        raise NativeFailure("UNKNOWN_METHOD", f"Unsupported CUA method {method!r}")

    def close(self):
        try:
            self.release_inputs()
        except Exception:
            pass
        self.backend.close()
