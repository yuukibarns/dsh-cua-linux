"""Read-only diagnostics. Does not enumerate window names or request access."""

import os
import shutil
import subprocess

import gi

for name, version in [("Atspi", "2.0"), ("Xdp", "1.0"), ("Gst", "1.0"), ("Gtk", "4.0")]:
    gi.require_version(name, version)
from gi.repository import Atspi, Gio, Gst

Gst.init(None)
print("Session", os.getenv("XDG_SESSION_TYPE"), os.getenv("XDG_CURRENT_DESKTOP"))
print("DSH", subprocess.check_output(["dsh", "--version"], text=True).strip())
print("Accessible app count", Atspi.get_desktop(0).get_child_count())
print("PipeWire GStreamer source", bool(Gst.ElementFactory.find("pipewiresrc")))
for iface, prop in [
    ("ScreenCast", "AvailableSourceTypes"),
    ("RemoteDesktop", "AvailableDeviceTypes"),
]:
    try:
        bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        from gi.repository import GLib

        result = bus.call_sync(
            "org.freedesktop.portal.Desktop",
            "/org/freedesktop/portal/desktop",
            "org.freedesktop.DBus.Properties",
            "Get",
            GLib.Variant("(ss)", ("org.freedesktop.portal." + iface, prop)),
            None,
            Gio.DBusCallFlags.NONE,
            3000,
            None,
        )
        print(iface, prop, result.unpack()[0])
    except Exception as e:
        print(iface, str(e))
print(
    "Optional X11 utilities",
    [n for n in ["xprop", "xdotool", "import"] if shutil.which(n)],
)
