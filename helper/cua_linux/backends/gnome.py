"""Enumerate GNOME Wayland windows using AT-SPI and XWayland client metadata."""

import os

from ..accessibility import Accessibility, Atspi
from ..errors import NativeFailure
from ..windows import Window
from .base import Backend
from .xwayland import extra_windows, read_window


class GnomeBackend(Backend):
    name = "gnome"

    def __init__(self, options):
        if Atspi is None:
            raise NativeFailure(
                "MISSING_DEPENDENCY", "Install python-gobject and at-spi2-core"
            )
        self.pid = int(os.environ.get("CUA_ONLY_PID", "0"))
        self.ax = Accessibility()
        self.portal = None
        self.cancelled = None

    def list_windows(self):
        result = []
        for app in self.ax._apps():
            pid = None
            try:
                pid = app.get_process_id()
                if pid <= 0 or (self.pid and pid != self.pid):
                    continue
                name = app.get_name() or str(pid)
                if name == "mutter-x11-frames":
                    continue
                for i in range(min(app.get_child_count(), 128)):
                    node = app.get_child_at_index(i)
                    if not node or node.get_role() not in (
                        Atspi.Role.FRAME,
                        Atspi.Role.DIALOG,
                        Atspi.Role.WINDOW,
                        Atspi.Role.ALERT,
                    ):
                        continue
                    st = node.get_state_set()
                    size = node.get_size()
                    result.append(
                        Window(
                            f"{pid}:{node.path}",
                            name,
                            node.get_name() or name,
                            pid,
                            0,
                            0,
                            max(1, size.x),
                            max(1, size.y),
                            focused=st.contains(Atspi.StateType.ACTIVE),
                            visible=st.contains(Atspi.StateType.SHOWING),
                        )
                    )
            except Exception:
                if self.pid and pid == self.pid:
                    raise
        # A PID-only test restriction must not pick an unrelated X client
        # reporting the same numeric PID from another namespace.
        if self.pid:
            return result
        return result + extra_windows(result)

    def permissions(self):
        if self.portal:
            self.portal.pump()
        return dict(
            accessibility=Atspi.get_desktop(0) is not None,
            screenRecording=bool(
                self.portal and self.portal.session and not self.portal.closed
            ),
        )

    def root(self, window):
        if window.xwayland:
            raise NativeFailure(
                "NO_ACCESSIBILITY",
                "This XWayland window requires screenshot-based interaction",
            )
        node = self.ax.window_root(self.ax.app_for(window.pid), window)
        if node is None:
            raise NativeFailure("STALE_SNAPSHOT", "The window is gone")
        return node

    def _focus(self, window):
        if not window.focused:
            node = self.root(window)
            if not node.grab_focus() or not node.get_state_set().contains(
                Atspi.StateType.ACTIVE
            ):
                raise NativeFailure("FOCUS_REQUIRED", "Focus the chosen window first")

    def input(self):
        if not self.portal or not self.portal.control:
            raise NativeFailure("SYSTEM_INPUT_DISABLED", "No active control session")
        return self.portal

    def share(self, win, control=False):
        if not self.portal:
            from ..portal import Portal

            self.portal = Portal()
        p = self.portal
        if p.held and (p.target != win.id or p.extent != (win.width, win.height)):
            raise NativeFailure(
                "INPUT_HELD",
                "Release held inputs before changing windows or window size",
            )
        before = (p.target, p.control, getattr(p, "extent", None))
        p.connect(win, control, self.cancelled)
        p.extent = (win.width, win.height)
        node = None if win.xwayland else self.root(win)

        def focused():
            if win.xwayland:
                current = read_window(win.id.split(":")[1], win.pid)
                return bool(
                    current
                    and current.focused
                    and current.app_id == win.app_id
                    and (current.width, current.height) == p.extent
                )
            size = node.get_size()
            return (size.x, size.y) == p.extent and node.get_state_set().contains(
                Atspi.StateType.ACTIVE
            )

        p.focus = focused
        if control:
            if before != (p.target, p.control, p.extent):
                p.last_point = None
                try:
                    p.frame(win)
                except Exception:
                    p.close()
                    raise
            p.check()
        return p

    def capture(self, window):
        if os.environ.get("CUA_X11_CAPTURE") == "1":
            return self.xcapture(window)
        return self.share(window).frame(window)

    def xcapture(self, window):
        import struct
        import subprocess

        def run(*cmd):
            return subprocess.run(
                cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=6
            ).stdout

        ids = run(
            "xdotool", "search", "--onlyvisible", "--pid", str(window.pid)
        ).split()
        matches = [
            i
            for i in ids
            if i.isdigit()
            and run("xdotool", "getwindowname", i).decode(errors="replace").rstrip()
            == window.title
        ]
        if window.xwayland:
            matches = [i for i in matches if int(i) == int(window.id.split(":")[1], 16)]
        if len(matches) != 1:
            raise NativeFailure(
                "WINDOW_MISMATCH",
                "Need a unique X11 window with matching PID and title",
            )
        png = run("import", "-window", matches[0], "png:-")
        if png[:8] != b"\x89PNG\r\n\x1a\n":
            raise NativeFailure("CAPTURE_FAILED", "X11 window capture failed")
        return png, *struct.unpack(">II", png[16:24])

    def clipboard(self):
        raise NativeFailure("UNSUPPORTED", "Use setValue on an editable element")

    def close(self):
        if self.portal:
            self.portal.close()
