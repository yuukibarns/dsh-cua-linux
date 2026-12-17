"""Metadata-only tests. Never access a real display."""

import os
import pathlib
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent / "helper"))
from cua_linux.backends import xwayland
from cua_linux.backends.gnome import GnomeBackend
from cua_linux.service import Service
from cua_linux.windows import Window

ROOT = "_NET_CLIENT_LIST_STACKING: window id # 0xabc"
PROPS = """_NET_WM_PID = 42
WM_CLASS = "Example", "Example Game"
_NET_WM_NAME = "A Fullscreen Test"
_NET_WM_STATE = _NET_WM_STATE_FULLSCREEN, _NET_WM_STATE_FOCUSED
_NET_WM_WINDOW_TYPE = _NET_WM_WINDOW_TYPE_NORMAL"""
GEOMETRY = "WINDOW=2748\nWIDTH=2240\nHEIGHT=1400\n"


def read(*args):
    if args[0] == "xdotool":
        return GEOMETRY
    return ROOT if "-root" in args else PROPS


@patch.dict(os.environ, {"DISPLAY": ":77", "CUA_ONLY_PID": "0"})
@patch.object(xwayland.shutil, "which", lambda cmd: cmd)
class Discovery(unittest.TestCase):
    @patch.object(xwayland, "_read", read)
    def test_missing_accessibility(self):
        backend = GnomeBackend(None)
        backend.ax._apps = lambda: []
        svc = Service(backend)
        svc.catalog._loaded = True
        (row,) = svc.dispatch("listApps", {})
        self.assertEqual(row["name"], "Example Game")
        for query in ["example", "FULLSCREEN"]:
            self.assertEqual(
                svc.dispatch("findApps", {"query": query})[0]["id"], row["id"]
            )
        handle = svc.dispatch("getApp", {"selector": row["id"]})["appHandle"]
        (w,) = svc.dispatch("listWindows", {"appHandle": handle})
        self.assertEqual(w["bounds"]["width"], 2240)
        with patch.object(svc.accessibility, "app_for", side_effect=AssertionError):
            result = svc.dispatch(
                "getState", dict(appHandle=handle, windowId=w["windowId"])
            )
        self.assertTrue(result["hasUnreadableElements"])
        self.assertIn("screenshot", result["tree"])
        self.assertEqual(result["focusedWindowId"], w["windowId"])

    @patch.object(xwayland, "_read", read)
    def test_dedup_and_pid_scope(self):
        match = Window("a", "test", "A Fullscreen Test", 42, 0, 0, 2240, 1400)
        self.assertEqual(xwayland.extra_windows([match]), [])
        self.assertIsNone(xwayland.read_window("0xabc", 43))

    def test_missing_or_invalid_client(self):
        for props in [
            "",
            PROPS.replace("NORMAL", "DOCK"),
            PROPS.replace("42", "0"),
            PROPS.replace("WM_CLASS", "IGNORE"),
        ]:
            with patch.object(xwayland, "_read", return_value=props):
                self.assertIsNone(xwayland.read_window("0xabc"))


if __name__ == "__main__":
    unittest.main()
