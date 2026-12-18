"""One explicitly shared Wayland window per DSH helper. No full-display fallback."""

import ctypes
import os
import time

import gi

from .errors import NativeFailure, fail_if
from .keyboard import keysym

gi.require_version("Xdp", "1.0")
gi.require_version("Gst", "1.0")
gi.require_version("GstApp", "1.0")
gi.require_version("GdkPixbuf", "2.0")
gi.require_version("GstVideo", "1.0")
from gi.repository import (
    Gio,
    GLib,
    Gst,
    GstApp,  # noqa: F401
    GstVideo,
    Xdp,
)


# PyGObject exposes the generic GstMeta wrapper. Read GstVideoCropMeta
# while its owning buffer is alive (gstmeta.h and gstvideometa.h).
class CropMeta(ctypes.Structure):
    _fields_ = [("flags", ctypes.c_uint), ("info", ctypes.c_void_p)] + [
        (k, ctypes.c_uint) for k in ("x", "y", "width", "height")
    ]


def visible_region(buf, w, h):
    meta = buf.get_meta(GstVideo.video_crop_meta_api_get_type())
    if meta is None:
        return 0, 0, w, h
    crop = CropMeta.from_address(hash(meta))
    if (
        not crop.width
        or not crop.height
        or crop.x + crop.width > w
        or crop.y + crop.height > h
    ):
        raise NativeFailure("INVALID_CROP", "Invalid PipeWire crop rectangle")
    return crop.x, crop.y, crop.width, crop.height


def wait(context, start, finish, cancelled):
    cancel = Gio.Cancellable()
    done = []

    def callback(obj, result, *_):
        done.append(result)

    start(cancel, callback)
    end = time.monotonic() + 90
    while not done:
        context.iteration(False)
        if time.monotonic() > end or (cancelled and cancelled.is_set()):
            cancel.cancel()
            raise NativeFailure("CANCELLED", "Sharing request cancelled or timed out")
        time.sleep(0.01)
    return finish(done[0])


def choose_stream(streams):
    if len(streams) != 1:
        raise NativeFailure("WRONG_STREAM", "Share one application window")
    node, meta = streams[0]
    if meta.get("source_type") != int(Xdp.OutputType.WINDOW):
        raise NativeFailure("WRONG_STREAM", "Only a single window may be shared")
    return node, meta


def frame_crop(w, h, width, height):
    # GTK client decorations can add a shadow outside the AT-SPI allocation.
    for quarter in range(4, 25):
        scale = quarter / 4
        dx, dy = w - round(width * scale), h - round(height * scale)
        if min(dx, dy) >= -1 and max(dx, dy) <= 64 * scale and abs(dx - dy) <= 2:
            return max(0, dx // 2), max(0, dy // 2), w - max(0, dx), h - max(0, dy)
    if abs((w / h) / (width / height) - 1) < 0.018:
        return 0, 0, w, h
    raise NativeFailure(
        "WINDOW_MISMATCH",
        f"Stream {w}x{h} does not fit accessible window {width}x{height}. Select its exact window.",
    )


class Portal:
    def __init__(self):
        self.ctx = GLib.MainContext.new()
        self.session = self.pipeline = self.target = self.fd = None
        self.closed = False
        self.control = False
        self.cancel = None
        self.held = set()
        self.last_point = None
        self.focus = None
        self.meta = {}
        self.allowed = lambda: True

    def pump(self):
        while self.ctx.pending():
            self.ctx.iteration(False)

    def close(self):
        if self.session:
            for kind, code in list(self.held):
                try:
                    self.event(kind, code, False)
                except Exception:
                    pass
            self.session.close()
        if self.pipeline:
            self.pipeline.set_state(Gst.State.NULL)
        if self.fd is not None:
            try:
                os.close(self.fd)
            except OSError:
                pass
        self.fd = self.pipeline = self.target = self.session = None
        self.held.clear()
        self.last_point = None
        self.control = False

    def _closed(self, session):
        if self.session == session:
            self.closed = True

    def connect(self, win, control, cancel):
        self.cancel = cancel
        self.pump()
        if self.session and self.closed:
            self.close()
            raise NativeFailure("SESSION_CLOSED", "Screen sharing was stopped")
        if self.target == win.id and (not control or self.control):
            return
        self.close()
        self.closed = False
        self.ctx.push_thread_default()
        try:
            self.portal = p = Xdp.Portal.new()
            if control:
                devices = Xdp.DeviceType.POINTER | Xdp.DeviceType.KEYBOARD
                create = lambda c, cb: p.create_remote_desktop_session(
                    devices,
                    Xdp.OutputType.WINDOW,
                    Xdp.RemoteDesktopFlags(0),
                    Xdp.CursorMode.HIDDEN,
                    c,
                    cb,
                )
                finish = p.create_remote_desktop_session_finish
            else:
                create = lambda c, cb: p.create_screencast_session(
                    Xdp.OutputType.WINDOW,
                    Xdp.ScreencastFlags(0),
                    Xdp.CursorMode.HIDDEN,
                    Xdp.PersistMode.NONE,
                    None,
                    c,
                    cb,
                )
                finish = p.create_screencast_session_finish
            self.session = s = wait(self.ctx, create, finish, cancel)
            s.connect("closed", self._closed)
            wait(self.ctx, lambda c, cb: s.start(None, c, cb), s.start_finish, cancel)
            if control and s.get_devices() & devices != devices:
                raise NativeFailure(
                    "PERMISSION_DENIED",
                    f"GNOME granted device mask {int(s.get_devices())}, expected 3. Enable Allow Remote Interaction.",
                )
            self.node, self.meta = choose_stream(s.get_streams().unpack())
            self.fd = s.open_pipewire_remote()
            Gst.init(None)
            self.pipeline = Gst.parse_launch(
                f"pipewiresrc fd={self.fd} path={self.node} always-copy=false keepalive-time=180 ! video/x-raw,format=(string){{ BGRx, BGRA, RGBx, RGBA }} ! appsink name=frames sync=false max-buffers=1 drop=true"
            )
            self.sink = self.pipeline.get_by_name("frames")
            self.pipeline.set_state(Gst.State.PLAYING)
            self.target = win.id
            self.control = control
        except Exception as e:
            self.close()
            if isinstance(e, NativeFailure):
                raise
            raise NativeFailure("PORTAL_FAILED", str(e)) from e
        finally:
            self.ctx.pop_thread_default()

    def frame(self, win):
        from gi.repository import GdkPixbuf

        for _ in range(60):
            self.pump()
            fail_if(self.cancel)
            if self.closed:
                raise NativeFailure("SESSION_CLOSED", "Window sharing stopped")
            sample = self.sink.try_pull_sample(100 * Gst.MSECOND)
            if sample:
                break
        else:
            raise NativeFailure("CAPTURE_TIMEOUT", "No PipeWire frame received")
        caps = sample.get_caps()
        info = GstVideo.VideoInfo.new_from_caps(caps)
        buf = sample.get_buffer()
        try:
            ox, oy, w, h = visible_region(buf, info.width, info.height)
            x, y, cw, ch = frame_crop(w, h, win.width, win.height)
        except NativeFailure:
            self.close()
            raise
        # Mutter maps input to the surface in logical coordinates. A
        # window stream may advertise the monitor size even when cropped.
        self.mapping = (x, y, cw, ch, w, h)
        layout = GstVideo.buffer_get_video_meta(buf) or info
        stride = layout.stride[0]
        offset = layout.offset[0] + (oy + y) * stride + (ox + x) * 4
        if (
            stride < 4 * cw
            or offset < 0
            or offset + (ch - 1) * stride + 4 * cw > buf.get_size()
        ):
            raise NativeFailure("INVALID_LAYOUT", "Invalid frame stride")
        rgb = bytearray(cw * ch * 3)
        red = 2 if caps.get_structure(0).get_string("format").startswith("B") else 0
        for row in range(ch):
            pixels = buf.extract_dup(offset + row * stride, cw * 4)
            start = row * cw * 3
            for i, channel in enumerate((red, 1, 2 - red)):
                rgb[start + i : start + cw * 3 : 3] = pixels[channel::4]
        pix = GdkPixbuf.Pixbuf.new_from_bytes(
            GLib.Bytes.new(bytes(rgb)),
            GdkPixbuf.Colorspace.RGB,
            False,
            8,
            cw,
            ch,
            cw * 3,
        )
        return bytes(pix.save_to_bufferv("png", ["compression"], ["1"])[1]), cw, ch

    def check(self):
        fail_if(self.cancel)
        self.pump()
        if self.closed or not self.control or not self.allowed() or not self.focus():
            raise NativeFailure(
                "INPUT_INTERRUPTED", "Window lost focus or input permission"
            )

    def move(self, x, y):
        self.check()
        w, h = self.extent
        if not (0 <= x < w and 0 <= y < h):
            raise NativeFailure("OUT_OF_BOUNDS", "Window coordinates required")
        ox, oy, cw, ch, _, _ = self.mapping
        self.session.pointer_position(self.node, x + ox * w / cw, y + oy * h / ch)
        self.last_point = (x, y)

    def event(self, kind, code, down):
        if down:
            self.check()
            if (kind, code) in self.held:
                raise NativeFailure("ALREADY_HELD", "Input is already pressed")
        if kind == "key":
            self.session.keyboard_key(
                True, code, Xdp.KeyState.PRESSED if down else Xdp.KeyState.RELEASED
            )
        else:
            self.session.pointer_button(
                code, Xdp.ButtonState.PRESSED if down else Xdp.ButtonState.RELEASED
            )
        (self.held.add if down else self.held.discard)((kind, code))

    def down(self, button):
        self.event("mouse", {"left": 272, "middle": 274, "right": 273}[button], True)

    def up(self, button):
        self.event("mouse", {"left": 272, "middle": 274, "right": 273}[button], False)

    def click(self, button, count, hold_ms):
        for _ in range(count):
            self.down(button)
            try:
                deadline = time.monotonic() + hold_ms / 1000
                while (left := deadline - time.monotonic()) > 0:
                    self.check()
                    time.sleep(min(left, 0.03))
            finally:
                self.up(button)

    @staticmethod
    def sym(name):
        code = ctypes.CDLL("libxkbcommon.so.0").xkb_keysym_from_name(
            keysym(name).encode(), 0
        )
        if not code:
            raise NativeFailure("INVALID_KEY", name)
        return code

    def key_down(self, name):
        self.event("key", self.sym(name), True)

    def key_up(self, name):
        self.event("key", self.sym(name), False)

    def key(self, chain):
        held = []
        try:
            for name in chain.split("+"):
                self.key_down(name)
                held.append(name)
        finally:
            for name in reversed(held):
                self.key_up(name)
