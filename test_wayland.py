"""Interactive, local only. Run with python test_wayland.py --live-input."""

import os
import pathlib
import subprocess
import sys
import time

import gi

ROOT = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "helper"))
TITLE = "DSH Wayland input test"


def fixture():
    gi.require_version("Gtk", "4.0")
    from gi.repository import Gdk, GLib, Gtk

    GLib.set_prgname("dsh-wayland-test")
    loop = GLib.MainLoop()
    win = Gtk.Window(title=TITLE)
    win.set_default_size(620, 360)
    win.set_decorated(False)
    win.set_resizable(False)
    win.connect("close-request", lambda *_: loop.quit())
    css = Gtk.CssProvider()
    css.load_from_data(
        b"window {background: #173466; color: white;} label {font-size: 20px;} entry {font-size: 28px;}"
    )
    Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), css, 600)
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
    win.set_child(box)
    for text in [TITLE, "Please leave the pointer and keyboard still"]:
        label = Gtk.Label(label=text)
        label.set_vexpand(True)
        box.append(label)
    entry = Gtk.Entry()
    entry.set_size_request(460, 80)
    entry.set_halign(Gtk.Align.CENTER)
    box.insert_child_after(entry, box.get_first_child())
    motion = Gtk.EventControllerMotion()
    motion.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)

    def track(_, x, y):
        print("position", round(x), round(y), flush=True)
        if abs(x - win.get_width() / 2) < 35 and abs(y - win.get_height() / 2) < 22:
            print("hover", flush=True)
        else:
            print("outside", flush=True)

    motion.connect("enter", track)
    motion.connect("motion", track)
    win.add_controller(motion)
    click = Gtk.GestureClick()
    click.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)

    # GtkText can claim the gesture, cancelling the parent's released signal.
    # Observe the initial button event and confirm focus before sending a key.
    def pressed(*_):
        def verify_focus():
            focus = win.get_focus()
            print(
                "clicked"
                if focus and (focus == entry or focus.is_ancestor(entry))
                else "no-focus",
                flush=True,
            )
            return False

        GLib.timeout_add(100, verify_focus)

    click.connect("pressed", pressed)
    entry.add_controller(click)
    entry.connect(
        "changed",
        lambda e: print("typed" if e.get_text() == "a" else "unexpected", flush=True),
    )
    win.present()
    win.set_focus(None)
    GLib.timeout_add_seconds(120, loop.quit)
    loop.run()


def test():
    from cua_linux import ops_input
    from cua_linux.apps import AppSelection
    from cua_linux.backends.gnome import GnomeBackend
    from cua_linux.service import Service

    app = subprocess.Popen(
        [sys.executable, __file__, "--fixture"],
        env=dict(os.environ, GDK_BACKEND="wayland", GTK_A11Y="atspi"),
        stdout=subprocess.PIPE,
    )
    try:
        os.environ["CUA_ONLY_PID"] = str(app.pid)
        backend = GnomeBackend(None)
        try:
            os.set_blocking(app.stdout.fileno(), False)

            def expect(event):
                for _ in range(40):
                    time.sleep(0.05)
                    lines = (app.stdout.read() or b"").splitlines()
                    if lines:
                        print("fixture", lines, flush=True)
                    if (
                        event in lines
                        and b"outside" not in lines
                        and b"unexpected" not in lines
                    ):
                        print("GTK received", event.decode(), flush=True)
                        return
                raise RuntimeError("GTK did not confirm " + event.decode())

            for _ in range(80):
                matches = [
                    w
                    for w in backend.list_windows()
                    if w.pid == app.pid and w.title == TITLE and w.width > 1
                ]
                if len(matches) == 1:
                    break
                time.sleep(0.1)
            else:
                raise RuntimeError("No accessible GTK test window")
            win = matches[0]
            service = Service(backend, input_blocked=False)
            handle = service.add_handle(
                AppSelection(service.catalog.entry_for_window(win), {app.pid}, True)
            )
            print(
                "Select only",
                TITLE,
                "in GNOME. Enable Allow Remote Interaction. Do not select a monitor.",
                flush=True,
            )
            from cua_linux.portal import Portal

            p = backend.portal = Portal()
            p.connect(win, True, None)
            png, w, h = p.frame(win)
            print("logical", p.meta.get("size"), "mapping", p.mapping, flush=True)
            from gi.repository import GdkPixbuf

            loader = GdkPixbuf.PixbufLoader.new_with_type("png")
            loader.write(png)
            loader.close()
            img = loader.get_pixbuf()
            pixels = img.get_pixels()
            for x, y in [(w // 10, h // 10), (9 * w // 10, 9 * h // 10)]:
                off = img.get_rowstride() * y + img.get_n_channels() * x
                if any(
                    abs(a - b) > 15
                    for a, b in zip(pixels[off : off + 3], (23, 52, 102))
                ):
                    raise RuntimeError("Test window color check failed")
            for _ in range(60):
                if any(v.id == win.id and v.focused for v in backend.list_windows()):
                    break
                time.sleep(0.1)
            else:
                raise RuntimeError("Test window is not active")
            args = dict(
                appHandle=handle,
                windowId=win.id,
                useSystemInput=True,
                x=win.width // 2,
                y=win.height // 2,
            )

            def send(method, **kwargs):
                if app.poll() is not None:
                    raise RuntimeError("Test window closed")
                ops_input.handle(service, method, dict(args, **kwargs))

            time.sleep(1.0)
            app.stdout.read()
            send("mouseMove", x=win.width // 4, y=win.height // 4)
            time.sleep(0.35)
            observed = (app.stdout.read() or b"").splitlines()
            print("fixture calibration", observed[-4:], flush=True)
            send("mouseMove")
            expect(b"hover")
            time.sleep(0.15)
            if b"outside" in (app.stdout.read() or b""):
                raise RuntimeError("Pointer left field")
            send("click", holdMs=55)
            expect(b"clicked")
            send("pressKey", key="a")
            expect(b"typed")
            print("PASS Wayland pointer, click and keyboard")
        finally:
            backend.close()
    finally:
        app.terminate()
        app.wait()


if __name__ == "__main__":
    if sys.argv[1:] == ["--fixture"]:
        fixture()
    elif sys.argv[1:] == ["--live-input"]:
        test()
    else:
        sys.exit(__doc__)
