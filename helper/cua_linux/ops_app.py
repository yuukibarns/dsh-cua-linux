import hashlib

from . import icons
from .apps import AppEntry
from .errors import NativeFailure, fail_if

METHODS = {"listApps", "findApps", "getApp", "launchApp", "listWindows"}


def _entry_for_selection(selection) -> AppEntry:
    return selection.entry


def _authorization(entry: AppEntry) -> dict:
    digest = hashlib.sha256(f"linux:{entry.key}".encode()).hexdigest()
    result = {"id": digest, "name": entry.name}
    if entry.executable:
        result["executablePath"] = entry.executable
    if entry.icon:
        result["iconPath"] = entry.icon
    attributes = {}
    if entry.desktop_id:
        attributes["linux.desktopId"] = [entry.desktop_id]
    if entry.executable:
        attributes["linux.exe"] = [entry.executable]
    if attributes:
        result["attributes"] = attributes
    return result


def handle(service, method, params):
    if method == "listApps":
        return service.catalog.list_running(service.windows())

    if method == "findApps":
        query = params.get("query")
        if query is not None and not isinstance(query, str):
            raise NativeFailure(
                "INVALID_ARGUMENT", "findApps query must be a string or null"
            )
        if isinstance(query, str) and query != "" and not query.strip():
            raise NativeFailure(
                "INVALID_ARGUMENT", "findApps rejects a whitespace-only query"
            )
        limit = int(params.get("maxAppMatches") or 20)
        return service.catalog.discover(service.windows(), query, limit)

    if method == "getApp":
        selector = params.get("selector")
        if not isinstance(selector, str) or not selector:
            raise NativeFailure(
                "INVALID_ARGUMENT", "getApp requires a non-empty selector"
            )
        windows = service.windows()
        selection = service.catalog.resolve(selector, windows)
        if selection.pids is None:
            selection.pids = {
                window.pid
                for window in service.app_windows(selection, windows)
                if window.pid
            } or None
        selection.running = bool(service.app_windows(selection, windows))
        if service.backend.pid and not selection.running:
            raise NativeFailure(
                "APP_RESTRICTED", "Only the selected process is available"
            )
        handle_id = service.add_handle(selection)
        entry = _entry_for_selection(selection)
        result = {
            "appHandle": handle_id,
            "name": entry.name,
            "running": selection.running,
            "authorization": _authorization(entry),
        }
        icon = icons.resolve(entry.icon)
        if icon:
            result["applicationIcon"] = icon
        return result

    if method == "launchApp":
        handle_id = str(params.get("appHandle") or "")
        selection = service.selection(handle_id)
        if not selection.entry.info:
            raise NativeFailure(
                "LAUNCH_FAILED", "Only registered desktop applications can be started"
            )
        service.catalog.launch(selection)
        if not service.catalog.wait_for_windows(
            service.backend, selection.entry.key, timeout=5.0
        ):
            raise NativeFailure(
                "LAUNCH_FAILED", "No accessible window appeared within five seconds"
            )
        fail_if(service.cancelled)
        return {
            "appHandle": handle_id,
            "name": selection.entry.name,
            "running": True,
        }

    if method == "listWindows":
        selection = service.selection(str(params.get("appHandle") or ""))
        entry = _entry_for_selection(selection)
        return [window.api(entry.name) for window in service.app_windows(selection)]

    raise NativeFailure("UNKNOWN_METHOD", f"Unsupported application method {method!r}")
