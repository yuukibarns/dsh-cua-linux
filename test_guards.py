"""Local regression tests that do not start DSH or connect to a desktop."""

import pathlib
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import Mock

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent / "helper"))
from cua_linux import ops_input
from cua_linux.errors import NativeFailure
from cua_linux.portal import Portal, choose_stream, frame_crop
from cua_linux.service import Service
from cua_linux.windows import Window


class Guards(unittest.TestCase):
    def test_pipewire_crop(self):
        from cua_linux.portal import CropMeta, Gst, GstVideo, visible_region

        Gst.init(None)
        buf = Gst.Buffer.new()
        meta = buf.add_meta(GstVideo.video_crop_meta_get_info(), None)
        crop = CropMeta.from_address(hash(meta))
        crop.x, crop.y, crop.width, crop.height = 4, 7, 520, 290
        self.assertEqual(visible_region(buf, 2240, 1400), (4, 7, 520, 290))
        with self.assertRaises(NativeFailure):
            visible_region(buf, 520, 290)

    def test_frame_pixels(self):
        from cua_linux.portal import CropMeta, Gst, GstVideo
        from gi.repository import GdkPixbuf

        Gst.init(None)
        caps = Gst.Caps.from_string(
            "video/x-raw,format=BGRx,width=20,height=12,framerate=30/1"
        )
        buf = Gst.Buffer.new_allocate(None, 20 * 12 * 4, None)
        buf.memset(0, 0, buf.get_size())
        buf.fill((20 * 2 + 1) * 4, bytes([51, 34, 17, 0]))
        meta = buf.add_meta(GstVideo.video_crop_meta_get_info(), None)
        crop = CropMeta.from_address(hash(meta))
        crop.x, crop.y, crop.width, crop.height = 1, 2, 10, 8
        p = Portal()
        p.sink = Mock()
        p.sink.try_pull_sample.return_value = Gst.Sample.new(buf, caps, None, None)
        p.meta = {"size": (10, 6)}
        png, w, h = p.frame(SimpleNamespace(width=10, height=8))
        self.assertEqual(p.mapping, (0, 0, 10, 8, 10, 8))
        loader = GdkPixbuf.PixbufLoader.new_with_type("png")
        loader.write(png)
        loader.close()
        img = loader.get_pixbuf()
        self.assertEqual((img.get_width(), img.get_height(), w, h), (10, 8, 10, 8))
        self.assertEqual(img.get_pixels()[:3], bytes([17, 34, 51]))

    def test_stream_scope(self):
        self.assertEqual(choose_stream([(7, {"source_type": 2})])[0], 7)
        for streams in [[], [(1, {"source_type": 1})], [(1, {})], [(1, {}), (2, {})]]:
            with self.assertRaises(NativeFailure):
                choose_stream(streams)

    def test_window_scale(self):
        self.assertEqual(frame_crop(800, 480, 400, 240), (0, 0, 800, 480))
        self.assertEqual(frame_crop(880, 560, 400, 240), (40, 40, 800, 480))
        with self.assertRaises(NativeFailure):
            frame_crop(900, 100, 400, 240)

    def test_snapshot_isolation(self):
        svc = Service(Mock())
        tree = SimpleNamespace(elements={"e1": 1})
        first = svc.store_snapshot("a", tree)
        self.assertEqual(svc.element("a", first, "e1"), 1)
        with self.assertRaises(NativeFailure):
            svc.element("b", first, "e1")
        svc.store_snapshot("a", tree)
        with self.assertRaises(NativeFailure):
            svc.element("a", first, "e1")

    def test_govern_input(self):
        s = Mock()
        for blocked, explicit in [(True, True), (False, False)]:
            s.input_blocked = blocked
            with self.assertRaisesRegex(NativeFailure, "explicitly"):
                ops_input.handle(
                    s,
                    "pressKey",
                    {"appHandle": "a", "windowId": "w", "useSystemInput": explicit},
                )
        s.backend.share.assert_not_called()

    def test_raw_events(self):
        from cua_linux.portal import Xdp
        from unittest.mock import call

        p = Portal()
        p.session = Mock()
        p.control = True
        p.focus = lambda: True
        p.click("left", 1, 0)
        p.key("a")
        self.assertEqual(
            p.session.pointer_button.call_args_list,
            [call(272, Xdp.ButtonState.PRESSED), call(272, Xdp.ButtonState.RELEASED)],
        )
        self.assertEqual(
            p.session.keyboard_key.call_args_list,
            [
                call(True, 97, Xdp.KeyState.PRESSED),
                call(True, 97, Xdp.KeyState.RELEASED),
            ],
        )
        self.assertFalse(p.held)
        p.allowed = lambda: False
        with self.assertRaises(NativeFailure):
            p.key("a")
        self.assertEqual(p.session.keyboard_key.call_count, 2)

    def test_pointer_scaling_and_focus(self):
        p = Portal()
        p.session = Mock()
        p.node = 3
        p.control = True
        p.focus = lambda: True
        p.extent = (400, 240)
        p.meta = {"size": (2240, 1400)}
        p.mapping = (40, 40, 800, 480, 880, 560)
        p.move(200, 120)
        p.session.pointer_position.assert_called_once_with(3, 220, 140)
        with self.assertRaises(NativeFailure):
            p.move(-1, 0)
        p.focus = lambda: False
        with self.assertRaises(NativeFailure):
            p.move(0, 0)
        p.session.pointer_position.assert_called_once()

    def test_drag_releases_on_error(self):
        s = Mock()
        s.input_blocked = False
        s.window.return_value = Window("a", "id", "demo", 12, 0, 0, 100, 100)
        drv = s.backend.share.return_value
        drv.held = {("mouse", 272)}
        drv.move.side_effect = [None, NativeFailure("INPUT_INTERRUPTED", "lost focus")]
        with self.assertRaisesRegex(NativeFailure, "lost focus"):
            ops_input.handle(
                s,
                "drag",
                dict(
                    appHandle="a",
                    windowId="a",
                    fromX=2,
                    fromY=3,
                    toX=4,
                    toY=5,
                    useSystemInput=True,
                ),
            )
        drv.event.assert_called_once_with("mouse", 272, False)


if __name__ == "__main__":
    unittest.main()
