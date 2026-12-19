"""Host-side display tests; no MicroPython hardware or test dependencies required."""

import importlib
import io
import os
import sys
import types
import unittest
from pathlib import Path
from unittest.mock import patch

ESP32 = (Path(__file__).resolve().parents[2] / "firmware/esp32/src")
sys.path.insert(0, str(ESP32))

# Import only the widgets under test, not widgets/__init__ (which imports hardware).
widgets = types.ModuleType("widgets")
widgets.__path__ = [str(ESP32 / "widgets")]
gpx = types.ModuleType("gpx")
gpx.__path__ = [str(ESP32 / "gpx")]
nav = types.ModuleType("gpx.navigation")
nav.NavigationStreamer = type("NavigationStreamer", (), {})
stream = types.ModuleType("gpx.streamer")
stream.GPXStreamer = type("GPXStreamer", (), {})
events = types.ModuleType("events")
events.EventType = type("EventType", (), {})
with patch.dict(
    sys.modules,
    {
        "widgets": widgets,
        "gpx": gpx,
        "gpx.navigation": nav,
        "gpx.streamer": stream,
        "events": events,
    },
):
    NavigationInfoWidget = importlib.import_module(
        "widgets.navigation_info"
    ).NavigationInfoWidget
    ElevationWidget = importlib.import_module("widgets.elevation").ElevationWidget
from arrow_sprites import ArrowSprites
from theme import COLORS, LIGHT


class FakeDisplay:
    def __init__(self, w=320, h=240):
        self.w, self.h = w, h
        self.buffer = bytearray(w * h * 2)
        self.dirty = []
        self.texts = []
        self.lines = []

    def _mark_dirty(self, x, y, w, h):
        self.dirty.append((x, y, w, h))

    def fill_rect(self, x, y, w, h, color):
        x0, y0 = max(0, x), max(0, y)
        x1, y1 = min(self.w, x + w), min(self.h, y + h)
        for row in range(y0, y1):
            start = (row * self.w + x0) * 2
            self.buffer[start : start + (x1 - x0) * 2] = bytes(
                (color & 255, (color >> 8) & 255)
            ) * (x1 - x0)
        if x1 > x0 and y1 > y0:
            self._mark_dirty(x0, y0, x1 - x0, y1 - y0)

    def text_width(self, text, font_size=30):
        return len(text) * 8

    def text(self, x, y, w, h, text, color, font_size=30, bg=0):
        self.texts.append(text)
        self.fill_rect(x, y, w, h, 0)

    def line(self, x1, y1, x2, y2, color):
        self.lines.append((x1, y1, x2, y2))

    def triangle_down(self, x, y, h, color):
        pass


class FakeNavigation:
    def __init__(self, pts, idx=0):
        self.nav_pts = pts
        self.idx = idx

    def get_current(self):
        return self.nav_pts[self.idx] if 0 <= self.idx < len(self.nav_pts) else None


class FakeElevation:
    def __init__(self, points, min_elv=0, max_elv=10, closest=None):
        self.points = points
        self.rcb = types.SimpleNamespace(
            n=len(points), min_elv=min_elv, max_elv=max_elv
        )
        self.closest = closest

    def get_elevation_profile(self):
        return self.points

    def closest_segment_endpoint(self, lat, lon):
        return self.closest


class NavigationDisplayTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cwd = os.getcwd()
        os.chdir(
            ESP32.parent / "assets"
        )  # The firmware resolves nav_icons relative to its working directory.

    @classmethod
    def tearDownClass(cls):
        os.chdir(cls.cwd)

    def test_no_route_empty_route_and_end_clear_previous_arrow(self):
        display = FakeDisplay()
        widget = NavigationInfoWidget("nav", 10, 10, 150, 200)
        widget.render(display)
        self.assertEqual(display.texts[-1], "No route selected")
        route = FakeNavigation([{"desc": "Turn ahead", "sign": 0}])
        widget.nav_streamer = route
        widget.update(None)
        widget.render(display)
        self.assertEqual(display.texts[-1], "Turn ahead")
        self.assertTrue(any(display.buffer))

        route.idx = 1
        widget.update(None)
        widget.render(display)
        self.assertEqual(display.texts[-1], "Navigation complete")
        self.assertFalse(any(display.buffer))
        self.assertFalse(widget.dirty)

        widget.nav_streamer = FakeNavigation([])
        widget.update(None)
        widget.render(display)
        self.assertEqual(display.texts[-1], "No instructions available")
        widget.nav_streamer = None
        widget.update(None)
        widget.render(display)
        self.assertEqual(display.texts[-1], "No route selected")

    def test_unsupported_sign_missing_asset_and_missing_description(self):
        display = FakeDisplay()
        widget = NavigationInfoWidget("nav", 10, 10, 150, 200)
        route = FakeNavigation([{"desc": "Turn ahead", "sign": 0}])
        widget.nav_streamer = route
        widget.update(None)
        widget.render(display)
        route.nav_pts[0] = {"desc": "Continue", "sign": 999}
        widget.update(None)
        widget.render(display)
        self.assertEqual(display.texts[-1], "Continue")
        self.assertFalse(any(display.buffer))

        route.nav_pts[0] = {"sign": 0}
        widget.update(None)
        with patch("builtins.open", side_effect=FileNotFoundError("missing icon")):
            widget.render(display)
        self.assertEqual(display.texts[-1], "Instruction unavailable")
        self.assertFalse(any(display.buffer))

    def test_distance_is_live_and_lost_position_clears_old_arrow(self):
        display = FakeDisplay()
        widget = NavigationInfoWidget("nav", 10, 10, 150, 200)
        widget.nav_streamer = FakeNavigation(
            [{"desc": "Turn", "sign": 0, "lat": 0, "lon": 0}]
        )
        widget.update((0.001, 0))
        widget.render(display)
        self.assertEqual(display.texts[-1], "110 m")
        self.assertTrue(any(display.buffer))
        widget.position_status = "Waiting for GPS"
        widget.update(None)
        widget.render(display)
        self.assertIn("Waiting for GPS", display.texts)
        self.assertEqual(widget.distance.text, "")
        self.assertFalse(any(display.buffer))

    def test_small_panel_only_renders_text(self):
        display = FakeDisplay()
        widget = NavigationInfoWidget("nav", 0, 0, 100, 100)
        widget.nav_streamer = FakeNavigation([{"desc": "Continue", "sign": 0}])
        widget.update(None)
        widget.render(display)
        self.assertFalse(widget.show_arrow)
        self.assertEqual(display.texts[-1], "Continue")
        self.assertFalse(any(display.buffer))

    def test_sprite_blit_clips_all_display_edges_and_preserves_buffer_length(self):
        for x, y in ((-10, -12), (12, 15), (25, 26), (-150, 0), (40, 0)):
            with self.subTest(x=x, y=y):
                display = FakeDisplay(40, 35)
                arrow = ArrowSprites(display, 0)
                expected = bytearray(display.buffer)
                x0, y0 = max(0, x), max(0, y)
                x1, y1 = min(display.w, x + arrow.w), min(display.h, y + arrow.h)
                if x0 < x1 and y0 < y1:
                    for row in range(y0, y1):
                        src = ((row - y) * arrow.w + x0 - x) * 2
                        dst = (row * display.w + x0) * 2
                        expected[dst : dst + (x1 - x0) * 2] = arrow.pixels[
                            src : src + (x1 - x0) * 2
                        ]
                    self.assertEqual(display.dirty, [])
                    arrow.blit(x, y)
                    self.assertEqual(display.dirty, [(x0, y0, x1 - x0, y1 - y0)])
                else:
                    arrow.blit(x, y)
                    self.assertEqual(display.dirty, [])
                self.assertEqual(display.buffer, expected)
                self.assertEqual(len(display.buffer), display.w * display.h * 2)

    def test_light_theme_recolors_navigation_sprite(self):
        runs = bytes.fromhex("01000000 0100ffff 0100cb5a")
        with patch.dict(COLORS, LIGHT), patch("builtins.open", return_value=io.BytesIO(runs)):
            arrow = ArrowSprites(FakeDisplay(), 0, w=3, h=1)
        expected = b"".join(LIGHT[role].to_bytes(2, "little") for role in (
            "background", "navigation_arrow", "navigation_arrow_edge",
        ))
        self.assertEqual(arrow.pixels, expected)

    def test_sprite_rejects_bad_sign_and_corrupt_data(self):
        display = FakeDisplay()
        with self.assertRaises(ValueError):
            ArrowSprites(display, 999)
        for payload in (b"\x01", b"\x01\x00\x00\x00", b"\xff\xff\x00\x00"):
            with self.subTest(payload=payload):
                with patch("builtins.open", return_value=io.BytesIO(payload)):
                    with self.assertRaises(ValueError):
                        ArrowSprites(display, 0)

    def test_elevation_empty_single_point_flat_and_collapsed_profiles(self):
        display = FakeDisplay()
        widget = ElevationWidget("elevation", 0, 0, 100, 60)
        route = FakeElevation([])
        with patch.object(
            route,
            "get_elevation_profile",
            side_effect=AssertionError("zero-point cache read"),
        ):
            widget.set_streamer(route)
        self.assertEqual(widget.screen_points, [])
        widget.update((1, 2))
        widget.render(display)
        self.assertFalse(widget.dirty)
        self.assertEqual(display.lines, [])

        route.points = [(0, 10)]
        route.rcb.n = 1
        widget.project_to_screen()
        widget.dirty = True
        widget.update((1, 2))
        widget.render(display)
        self.assertFalse(widget.dirty)
        self.assertEqual(display.lines, [])

        route.points = [(0, 10), (0, 10)]
        route.rcb.n = 2
        route.rcb.min_elv = route.rcb.max_elv = 10
        widget.project_to_screen()
        self.assertEqual(len(widget.screen_points), 1)
        self.assertEqual(widget.project_point(0, 10), (10, 30))
        widget.dirty = True
        widget.render(display)
        self.assertFalse(widget.dirty)

        route.points = [(0, 10), (20, 10)]
        route.closest = (1, 0, 0, 0)
        widget.project_to_screen()
        widget.update((1, 2))
        widget.render(display)
        self.assertFalse(widget.dirty)
        self.assertEqual(len(display.lines), 1)
        self.assertEqual(widget.project_point(20, 10), (90, 30))


if __name__ == "__main__":
    unittest.main()
