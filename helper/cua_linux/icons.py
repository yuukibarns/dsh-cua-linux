import base64
from pathlib import Path

from .errors import NativeFailure


def _gdeps():
    import gi

    gi.require_version("Gtk", "3.0")
    gi.require_version("GdkPixbuf", "2.0")
    from gi.repository import GdkPixbuf, Gtk

    return Gtk, GdkPixbuf


def target_for_icon(icon) -> str | None:
    if icon is None:
        return None
    try:
        import gi

        gi.require_version("Gio", "2.0")
        from gi.repository import Gio

        if isinstance(icon, Gio.ThemedIcon):
            names = icon.get_names()
            if names:
                return f"theme:{names[0]}"
        if isinstance(icon, Gio.FileIcon):
            path = icon.get_file().get_path()
            if path:
                return f"file:{path}"
    except Exception:
        pass
    return None


def _encode(pixbuf) -> str:
    ok, data = pixbuf.save_to_bufferv("png", [], [])
    if not ok or data is None:
        raise NativeFailure("ICON_FAILED", "Could not encode the application icon")
    return "data:image/png;base64," + base64.b64encode(data).decode("ascii")


def resolve(target: str | None, size: int = 48) -> str | None:
    if not target:
        return None
    try:
        Gtk, GdkPixbuf = _gdeps()
    except Exception:
        return None
    kind, _, value = target.partition(":")
    try:
        if kind == "file" and value:
            path = Path(value)
            if not path.is_file():
                return None
            pixbuf = GdkPixbuf.Pixbuf.new_from_file_at_scale(
                str(path), size, size, True
            )
            return _encode(pixbuf)
        name = value or target
        theme = Gtk.IconTheme.get_default()
        if theme is None:
            return None
        pixbuf = theme.load_icon(name, size, Gtk.IconLookupFlags.FORCE_SIZE)
        return _encode(pixbuf)
    except Exception:
        return None
