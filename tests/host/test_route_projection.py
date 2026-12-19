"""Route screen projection and repeated-position rendering checks."""

import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str((Path(__file__).resolve().parents[2] / "firmware/esp32/src")))

from widgets.route import RouteWidget


class Display:
    def __init__(self):
        self.route_lines = []
        self.markers = []

    def fill_rect(self, *args):
        pass

    def line(self, *args):
        self.route_lines.append(args)

    def circle(self, *args):
        self.markers.append(args)

    def h_line(self, *args):
        pass

    def v_line(self, *args):
        pass

    def text(self, *args, **kwargs):
        pass

    def text_width(self, text, font_size=8):
        return len(text) * font_size


class RouteProjectionTests(unittest.TestCase):
    def test_bounds_and_same_pixel_do_not_redraw(self):
        points = [
            (49.01, 8.00, 5),
            (49.00, 8.02, 10),
            (49.02, 8.01, 15),
            (49.01, 8.03, 20),
        ]
        widget = RouteWidget("route", 10, 65, 160, 230)
        widget.set_streamer(SimpleNamespace(gpx_pts=points))
        self.assertEqual(
            (widget.min_lat, widget.max_lat, widget.min_lon, widget.max_lon),
            (49.00, 49.02, 8.00, 8.03),
        )
        self.assertEqual(
            widget.screen_points,
            [widget.project_point(lat, lon) for lat, lon, _ in points],
        )
        widget.update((49.005, 8.005))
        display = Display()
        widget.render(display)
        self.assertFalse(widget.dirty)
        self.assertEqual(len(display.markers), 1)
        lines_before = len(display.route_lines)
        self.assertEqual(
            widget.project_point(49.005, 8.005),
            widget.project_point(49.005000001, 8.005000001),
        )
        widget.update((49.005000001, 8.005000001))
        self.assertFalse(widget.dirty)
        self.assertEqual(len(display.markers), 1)
        self.assertEqual(len(display.route_lines), lines_before)
        widget.update((49.02, 8.01))
        self.assertTrue(widget.dirty)
        widget.render(display)
        self.assertEqual(len(display.markers), 2)
        self.assertEqual(len(display.route_lines), lines_before * 2)
        widget.project_to_screen()  # A changed route window invalidates marker position.
        widget.update((49.02, 8.01))
        self.assertTrue(widget.dirty)


if __name__ == "__main__":
    unittest.main()
