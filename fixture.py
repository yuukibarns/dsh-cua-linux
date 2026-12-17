import gi

gi.require_version("Gtk", "4.0")
from gi.repository import GLib, Gtk

GLib.set_prgname("dsh-gnome-test")
w = Gtk.Window(title="DSH local test")
loop = GLib.MainLoop()
w.connect("close-request", lambda *_: loop.quit())
w.set_default_size(520, 290)
box = Gtk.Box(spacing=10)
outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
w.set_child(outer)
outer.append(box)
for name in ["Amber", "Cobalt", "Mint"]:
    b = Gtk.Button(label=name)
    b.set_focus_on_click(False)
    b.connect("clicked", lambda btn: btn.set_label("Selected " + btn.get_label()))
    box.append(b)
entry = Gtk.Entry()
outer.append(entry)

w.present()
entry.grab_focus()
GLib.timeout_add_seconds(200, loop.quit)
loop.run()
