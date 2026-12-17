import os
import shutil
import subprocess
import time
from dataclasses import dataclass, field
from pathlib import Path

from . import icons
from .errors import NativeFailure


@dataclass(frozen=True)
class AppEntry:
    key: str
    name: str
    desktop_id: str | None
    executable: str | None
    icon: str | None
    info: object | None = field(default=None, compare=False, hash=False)


@dataclass
class AppSelection:
    entry: AppEntry
    pids: set[int] | None = None
    running: bool = False


class Catalog:
    """Freedesktop desktop entries joined with windows from the compositor."""

    def __init__(self):
        self._loaded = False
        self._desktop = []
        self._by_id: dict[str, object] = {}
        self._by_class: dict[str, object] = {}
        self._by_exe: dict[str, list[object]] = {}

    def _load(self) -> None:
        if self._loaded:
            return
        self._loaded = True
        try:
            import gi

            gi.require_version("Gio", "2.0")
            from gi.repository import Gio

            try:
                gi.require_version("GioUnix", "2.0")
                from gi.repository import GioUnix

                desktop_class = GioUnix.DesktopAppInfo
            except Exception:
                desktop_class = Gio.DesktopAppInfo

            entries = [
                app for app in Gio.AppInfo.get_all() if isinstance(app, desktop_class)
            ]
        except Exception:
            entries = []
            Gio = None

        for info in entries:
            self._desktop.append(info)
            try:
                desktop_id = info.get_id()
            except Exception:
                desktop_id = None
            if desktop_id:
                self._by_id[desktop_id.casefold()] = info
                self._by_id[desktop_id.removesuffix(".desktop").casefold()] = info
            try:
                wm_class = info.get_startup_wm_class()
            except Exception:
                wm_class = None
            if wm_class:
                self._by_class[wm_class.casefold()] = info
            self._index_executable(info)

    def _index_executable(self, info) -> None:
        try:
            executable = info.get_executable()
        except Exception:
            return
        if not executable:
            return
        resolved = shutil.which(executable) or executable
        if os.path.isabs(resolved) and os.path.exists(resolved):
            resolved = os.path.realpath(resolved)
        for key in {executable, resolved, Path(executable).name}:
            if key:
                self._by_exe.setdefault(key, []).append(info)

    def _entry_for_exe(self, executable: str | None):
        if not executable:
            return None
        key = os.path.realpath(executable) if os.path.exists(executable) else executable
        for candidate in (key, Path(executable).name):
            entries = self._by_exe.get(candidate, [])
            if len(entries) == 1:
                return entries[0]
        return None

    def _entry(self, info) -> AppEntry:
        desktop_id = None
        try:
            desktop_id = info.get_id()
        except Exception:
            pass
        name = None
        try:
            name = info.get_name()
        except Exception:
            pass
        executable = None
        try:
            executable = info.get_executable()
            executable = shutil.which(executable) or executable
            if executable and os.path.exists(executable):
                executable = os.path.realpath(executable)
        except Exception:
            pass
        icon = None
        try:
            icon = icons.target_for_icon(info.get_icon())
        except Exception:
            pass
        key = desktop_id or (f"exe:{executable}" if executable else None)
        if key is None:
            key = f"app:{name or 'unknown'}"
        return AppEntry(
            key=key,
            name=name
            or desktop_id
            or (Path(executable).stem if executable else "Application"),
            desktop_id=desktop_id,
            executable=executable,
            icon=icon,
            info=info,
        )

    def _pid_executable(self, pid: int | None) -> str | None:
        if not pid:
            return None
        try:
            return os.path.realpath(os.readlink(f"/proc/{pid}/exe"))
        except OSError:
            return None

    def entry_for_window(self, window) -> AppEntry:
        self._load()
        # X11 client PIDs can be namespace-local. Never infer executable
        # identity or reuse an accessibility grant from client properties.
        if window.xwayland:
            return AppEntry(
                key=f"{window.id}:{window.app_id}",
                name=window.app_id,
                desktop_id=None,
                executable=None,
                icon=None,
            )
        app_id = (window.app_id or "").casefold()
        info = self._by_id.get(app_id) or self._by_class.get(app_id)
        executable = self._pid_executable(window.pid)
        if info is None and executable:
            info = self._entry_for_exe(executable)
        if info is not None:
            return self._entry(info)
        if window.app_id:
            return AppEntry(
                key=f"app:{window.app_id.casefold()}",
                name=window.app_id,
                desktop_id=None,
                executable=executable,
                icon=None,
            )
        if executable:
            return AppEntry(
                key=f"exe:{executable}",
                name=Path(executable).stem,
                desktop_id=None,
                executable=executable,
                icon=None,
            )
        label = window.app_id or window.title or "Application"
        return AppEntry(
            key=f"app:{label.casefold()}",
            name=label,
            desktop_id=None,
            executable=None,
            icon=None,
        )

    def groups(self, windows):
        groups = {}
        for window in windows:
            entry = self.entry_for_window(window)
            group = groups.setdefault(
                entry.key, {"entry": entry, "windows": [], "pids": set()}
            )
            group["windows"].append(window)
            if window.pid:
                group["pids"].add(window.pid)
        return groups

    def _row(self, entry: AppEntry, is_running: bool, pids: set[int]):
        row = {
            "id": entry.key,
            "identity": entry.key,
            "isRunning": is_running,
        }
        if is_running and len(pids) == 1:
            row["pid"] = next(iter(pids))
        return row

    def list_running(self, windows):
        rows = []
        for group in self.groups(windows).values():
            row = self._row(group["entry"], True, group["pids"])
            row["name"] = group["entry"].name
            rows.append(row)
        return rows

    def discover(self, windows, query: str | None, limit: int):
        groups = self.groups(windows)
        rows = []
        seen = set()
        needle = query.casefold() if query else None

        def matches(entry: AppEntry) -> bool:
            if needle is None:
                return True
            hay = " ".join(
                x for x in (entry.name, entry.key, entry.executable or "") if x
            ).casefold()
            return needle in hay

        for key, group in groups.items():
            entry = group["entry"]
            if not matches(entry) and not any(
                w.xwayland and needle in w.title.casefold() for w in group["windows"]
            ):
                continue
            row = self._row(entry, True, group["pids"])
            row["displayName"] = entry.name
            rows.append(row)
            seen.add(key)

        self._load()
        for info in self._desktop:
            entry = self._entry(info)
            if entry.key in seen or not matches(entry):
                continue
            try:
                if not info.should_show():
                    continue
            except Exception:
                pass
            row = self._row(entry, False, set())
            row["displayName"] = entry.name
            rows.append(row)
            seen.add(entry.key)

        if needle is not None and len(rows) > limit:
            raise NativeFailure(
                "AMBIGUOUS_APP",
                f"{len(rows)} applications match {query!r}; use a more specific query",
            )
        return rows

    def resolve(self, selector: str, windows) -> AppSelection:
        self._load()
        text = selector.strip()
        if text.isdecimal() and text != "0":
            pid = int(text)
            group_windows = [window for window in windows if window.pid == pid]
            if group_windows:
                entry = self.entry_for_window(group_windows[0])
                return AppSelection(entry=entry, pids={pid}, running=True)
        groups = self.groups(windows)
        matches = [
            group
            for group in groups.values()
            if text.casefold()
            in {group["entry"].key.casefold(), group["entry"].name.casefold()}
        ]
        if len(matches) > 1:
            raise NativeFailure("AMBIGUOUS_APP", "Use the exact app ID from listApps")
        if matches:
            group = matches[0]
            return AppSelection(
                entry=group["entry"], pids=set(group["pids"]), running=True
            )
        info = self._by_id.get(text.casefold().removesuffix(".desktop"))
        if info is None:
            info = self._by_id.get(text.casefold())
        if info is None:
            info = self._by_class.get(text.casefold())
        if info is None:
            info = self._entry_for_exe(text)
        if info is not None:
            entry = self._entry(info)
            wanted = {entry.executable.casefold()} if entry.executable else set()
            running = bool(wanted) and any(
                (self._pid_executable(window.pid) or "").casefold() in wanted
                for window in windows
            )
            pids = {
                window.pid
                for window in windows
                if window.pid
                and (self._pid_executable(window.pid) or "").casefold() in wanted
            }
            return AppSelection(entry=entry, pids=pids or None, running=running)
        raise NativeFailure("APP_NOT_FOUND", f"No application matched {selector!r}")

    def launch(self, selection: AppSelection) -> None:
        info = selection.entry.info
        if info is not None:
            try:
                info.launch([], None)
                return
            except Exception:
                pass
        if selection.entry.desktop_id and shutil.which("gtk-launch"):
            subprocess.Popen(
                ["gtk-launch", selection.entry.desktop_id],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
            )
            return
        executable = selection.entry.executable
        if executable:
            subprocess.Popen(
                [executable],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
            )
            return
        raise NativeFailure(
            "LAUNCH_FAILED", f"Could not launch {selection.entry.name!r}"
        )

    def wait_for_windows(self, backend, key: str, timeout: float = 5.0):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            try:
                windows = backend.list_windows()
            except Exception:
                windows = []
            if any(self.entry_for_window(window).key == key for window in windows):
                return True
            time.sleep(0.2)
        return False
